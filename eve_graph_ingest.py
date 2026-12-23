"""Authority-preserving Eve Streamer event ingestion for the live graph.

Only normalized protobuf summaries enter this boundary. Packet payloads and raw
bytes are not accepted. Each accepted flow is committed through WriteBus as two
host nodes and one stable flow edge with explicit observation provenance.

Optional host-pair aggregation (``SCYTHE_EVE_EDGE_AGGREGATION=host_pair_proto``): instead of one edge per
five-tuple, which grows without bound under scanner traffic (every ephemeral source port is a new edge), one
edge per (source host, destination host, protocol) carries counters. The counters are sums over Suricata
``flow`` records only (one per flow, written when it ends), so a flow is never counted twice by the TLS, HTTP or
DNS events that describe it. Off by default: the edge id changes, and so does what a selection resolves to.
"""

from __future__ import annotations

import contextlib
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import ipaddress
import math
import os
import re
import threading
import time
from typing import Any, Callable, Dict, Iterable, Optional


MAX_BATCH_EVENTS = 500
MAX_ENTITIES_PER_EVENT = 32
MAX_STRING = 1024
ALLOWED_EVENT_FIELDS = {"event_id", "type", "entities", "edges", "timestamp"}
ALLOWED_ENTITY_FIELDS = {"key", "value"}

AGGREGATION_ENV = "SCYTHE_EVE_EDGE_AGGREGATION"
AGGREGATION_HOST_PAIR_PROTO = "host_pair_proto"
AGGREGATE_EDGE_PREFIX = "flowagg"
MAX_AGGREGATE_PORTS = 256            # distinct destination ports kept per aggregate edge; beyond it, flagged truncated

# Fields Suricata writes as integers. A streamer that decoded them as floats may have printed large ones in
# scientific notation ("1.43437136420112e+15"), which cannot be matched against the logs by string.
_INTEGRAL_KEYS = frozenset({"flow_id", "flow_pkts_toserver", "flow_pkts_toclient",
                            "flow_bytes_toserver", "flow_bytes_toclient", "flow_age"})
_EXPONENT_NUMBER = re.compile(r"[+-]?\d+(?:\.\d+)?[eE][+-]?\d+\Z")
# Per-flow labels that make no sense on an edge that stands for many flows; the totals replace them.
_AGGREGATE_LOCK = threading.Lock()
_PER_FLOW_LABELS = frozenset({"flow_id", "flow_pkts_toserver", "flow_pkts_toclient", "flow_bytes_toserver",
                              "flow_bytes_toclient", "flow_state", "flow_age", "tcp_flags", "tcp_state"})


class EveIngestError(ValueError):
    pass


def _bounded_string(value: Any, name: str, *, required: bool = False) -> str:
    if value is None:
        value = ""
    if not isinstance(value, str) or len(value) > MAX_STRING or (required and not value):
        raise EveIngestError(f"{name} must be a{' non-empty' if required else ''} string of at most {MAX_STRING} characters")
    return value


def _timestamp(value: Any) -> tuple[float, str]:
    text = _bounded_string(value, "timestamp", required=True)
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        epoch = parsed.timestamp()
    except (ValueError, OverflowError) as exc:
        raise EveIngestError("timestamp must be ISO-8601") from exc
    if not math.isfinite(epoch):
        raise EveIngestError("timestamp must be finite")
    return epoch, parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def validate_eve_event(value: Any) -> Dict[str, Any]:
    if not isinstance(value, dict):
        raise EveIngestError("event must be an object")
    unknown = set(value) - ALLOWED_EVENT_FIELDS
    if unknown:
        raise EveIngestError(f"event contains unknown fields: {sorted(unknown)}")
    event_id = _bounded_string(value.get("event_id"), "event_id", required=True)
    event_type = _bounded_string(value.get("type"), "type", required=True)
    observed_at, timestamp = _timestamp(value.get("timestamp"))
    entities = value.get("entities")
    if not isinstance(entities, list) or len(entities) > MAX_ENTITIES_PER_EVENT:
        raise EveIngestError(f"entities must be an array of at most {MAX_ENTITIES_PER_EVENT} items")
    normalized_entities = []
    for index, entity in enumerate(entities):
        if not isinstance(entity, dict) or set(entity) - ALLOWED_ENTITY_FIELDS:
            raise EveIngestError(f"entities[{index}] contains unknown fields")
        normalized_entities.append({
            "key": _bounded_string(entity.get("key"), f"entities[{index}].key", required=True),
            "value": _bounded_string(entity.get("value"), f"entities[{index}].value"),
        })
    edges = value.get("edges") or []
    if not isinstance(edges, list) or len(edges) > 32:
        raise EveIngestError("edges must be an array of at most 32 strings")
    return {"event_id": event_id, "type": event_type, "entities": normalized_entities,
            "edges": [_bounded_string(item, "edge") for item in edges],
            "timestamp": timestamp, "observed_at": observed_at}


def validate_eve_batch(payload: Any) -> list[Dict[str, Any]]:
    if not isinstance(payload, dict) or set(payload) != {"events"}:
        raise EveIngestError("payload must contain only an events array")
    events = payload["events"]
    if not isinstance(events, list) or not 1 <= len(events) <= MAX_BATCH_EVENTS:
        raise EveIngestError(f"events must contain 1-{MAX_BATCH_EVENTS} items")
    return [validate_eve_event(event) for event in events]


def _integral_text(value: Any) -> Any:
    """An integer-valued number printed in scientific notation, restated as the integer it is. Exact: the
    shortest float64 representation of an integer below 2**53 round-trips, so no digit is invented."""
    if not isinstance(value, str) or not _EXPONENT_NUMBER.match(value):
        return value
    try:
        number = Decimal(value)
    except InvalidOperation:
        return value
    if not number.is_finite() or number.adjusted() >= 21 or number != number.to_integral_value():
        return value
    return str(int(number))


def _entity_map(event: Dict[str, Any]) -> Dict[str, str]:
    return {item["key"]: (_integral_text(item["value"]) if item["key"] in _INTEGRAL_KEYS else item["value"])
            for item in event["entities"]}


def _ip(value: str, name: str) -> str:
    try:
        return str(ipaddress.ip_address(value))
    except ValueError as exc:
        raise EveIngestError(f"{name} is not a valid IP address") from exc


def _port(value: str | None) -> int:
    if value in (None, ""):
        return 0
    try:
        port = int(value)
    except (TypeError, ValueError) as exc:
        raise EveIngestError("ports must be integers") from exc
    if not 0 <= port <= 65535:
        raise EveIngestError("ports must be between 0 and 65535")
    return port


def _address_node_kind(value: str) -> tuple[str, str]:
    address = ipaddress.ip_address(value)
    if address.is_multicast:
        return "network_multicast_group", "MULTICAST_GROUP"
    if address.is_unspecified:
        return "network_unspecified_address", "UNSPECIFIED_ADDRESS"
    return "network_host", "UNICAST_HOST"


def temporal_ring_id(event: Dict[str, Any], mode: Optional[str] = None) -> str:
    """The id of the edge an event's decoded tail belongs to: the five-tuple flow edge, or under host-pair
    aggregation the aggregate edge (so selecting that edge finds its tail). Synthetic events keep their own."""
    flow_id, record = temporal_dissection_for_event(event)
    if mode != AGGREGATION_HOST_PAIR_PROTO or record["evidenceClass"] != "OBSERVED":
        return flow_id
    fields = _entity_map(event)
    return aggregate_edge_id((fields.get("proto") or "unknown").lower()[:32],
                             _ip(fields.get("src_ip", ""), "src_ip"),
                             _ip(fields.get("dest_ip") or fields.get("dst_ip") or "", "dest_ip"))


def temporal_dissection_for_event(event: Dict[str, Any]) -> tuple[str, Dict[str, Any]]:
    """Project one validated Eve event into a payload-free temporal record."""
    from graphops_flow_evidence import DISSECTION_LABELS
    fields = _entity_map(event)
    src = _ip(fields.get("src_ip", ""), "src_ip")
    dst = _ip(fields.get("dest_ip") or fields.get("dst_ip") or "", "dest_ip")
    src_port = _port(fields.get("src_port")); dst_port = _port(fields.get("dest_port") or fields.get("dst_port"))
    proto = (fields.get("proto") or "unknown").lower()[:32]
    flow_id = f"flow:{proto}:{src}:{src_port}->{dst}:{dst_port}"
    evidence_class = "SYNTHETIC" if event["type"].lower().startswith(("test", "synthetic")) else "OBSERVED"
    decoded = {key: fields[key] for key in DISSECTION_LABELS if fields.get(key)}
    return flow_id, {"eventId": event["event_id"], "eventType": event["type"],
                     "observedAt": event["timestamp"], "observedAtEpoch": event["observed_at"],
                     "evidenceClass": evidence_class, "fields": decoded}


def aggregation_mode(environ: Optional[Dict[str, str]] = None) -> Optional[str]:
    """The configured edge aggregation, or None. Anything unrecognised is off, never a guess."""
    value = str((os.environ if environ is None else environ).get(AGGREGATION_ENV, "")).strip().lower()
    return AGGREGATION_HOST_PAIR_PROTO if value == AGGREGATION_HOST_PAIR_PROTO else None


def _count(value: Any) -> int:
    try:
        number = int(float(value))
    except (TypeError, ValueError, OverflowError):
        return 0
    return number if number > 0 else 0


def _flow_counters(fields: Dict[str, str]) -> Optional[Dict[str, int]]:
    """Per-direction packet and byte counts of one Suricata flow record, or None when the event has none."""
    if fields.get("flow_pkts_toserver") in (None, "") and fields.get("flow_pkts_toclient") in (None, ""):
        return None
    return {"pkts_s": _count(fields.get("flow_pkts_toserver")), "pkts_c": _count(fields.get("flow_pkts_toclient")),
            "bytes_s": _count(fields.get("flow_bytes_toserver")), "bytes_c": _count(fields.get("flow_bytes_toclient"))}


def aggregate_edge_id(proto: str, src: str, dst: str) -> str:
    return f"{AGGREGATE_EDGE_PREFIX}:{proto}:{src}->{dst}"


def _aggregate_labels(existing: Dict[str, Any], event: Dict[str, Any], fields: Dict[str, str],
                      src: str, dst: str, proto: str, dst_port: int) -> Dict[str, str]:
    """The next label set of a host-pair edge: the previous one plus this event. Every value is a string."""
    labels: Dict[str, str] = {key: str(value) for key, value in (existing or {}).items()}
    labels.update({"src_ip": src, "dest_ip": dst, "proto": proto, "aggregation": "HOST_PAIR_PROTO",
                   "aggregation_basis": "EVE_FLOW_RECORD_COUNTERS"})
    labels["events_observed"] = str(_count(labels.get("events_observed")) + 1)
    counters = _flow_counters(fields) if event["type"] == "flow" else None
    if counters is not None:
        total = counters["pkts_s"] + counters["pkts_c"]
        for label, key in (("flow_records", None), ("pkts_toserver_total", "pkts_s"), ("pkts_toclient_total", "pkts_c"),
                           ("bytes_toserver_total", "bytes_s"), ("bytes_toclient_total", "bytes_c")):
            labels[label] = str(_count(labels.get(label)) + (1 if key is None else counters[key]))
        labels["flows_single_packet"] = str(_count(labels.get("flows_single_packet")) + (1 if total == 1 else 0))
        labels["flows_no_reply"] = str(_count(labels.get("flows_no_reply")) + (1 if counters["pkts_c"] == 0 else 0))
    ports = {int(item) for item in str(labels.get("dest_ports", "")).split(",") if item.strip().isdigit()}
    if dst_port and proto in ("tcp", "udp", "sctp"):
        if dst_port in ports or len(ports) < MAX_AGGREGATE_PORTS:
            ports.add(dst_port)
        else:
            labels["dest_ports_truncated"] = "true"
    labels["dest_ports"] = ",".join(str(port) for port in sorted(ports))
    labels["dest_ports_distinct"] = str(len(ports))
    observed = float(event["observed_at"])
    if not labels.get("first_seen_epoch") or observed < float(labels["first_seen_epoch"]):
        labels["first_seen_epoch"], labels["first_seen_at"] = repr(observed), event["timestamp"]
    if not labels.get("last_seen_epoch") or observed >= float(labels["last_seen_epoch"]):
        labels["last_seen_epoch"], labels["last_seen_at"] = repr(observed), event["timestamp"]
    from graphops_flow_evidence import DISSECTION_LABELS
    for key in DISSECTION_LABELS:                       # the latest decoded application-layer summary survives
        if key in _PER_FLOW_LABELS:
            labels.pop(key, None)
        elif fields.get(key):
            labels[key] = str(fields[key])
    labels["packets"] = str(_count(labels.get("pkts_toserver_total")) + _count(labels.get("pkts_toclient_total")))
    labels["bytes"] = str(_count(labels.get("bytes_toserver_total")) + _count(labels.get("bytes_toclient_total")))
    return labels


def graph_ops_for_event(event: Dict[str, Any],
                       existing_edge_labels: Optional[Callable[[str], Optional[Dict[str, Any]]]] = None,
                       mode: Optional[str] = None):
    from writebus import GraphOp

    fields = _entity_map(event)
    src = _ip(fields.get("src_ip", ""), "src_ip")
    dst = _ip(fields.get("dest_ip") or fields.get("dst_ip") or "", "dest_ip")
    src_port = _port(fields.get("src_port")); dst_port = _port(fields.get("dest_port") or fields.get("dst_port"))
    proto = (fields.get("proto") or "unknown").lower()[:32]
    evidence_class = "SYNTHETIC" if event["type"].lower().startswith(("test", "synthetic")) else "OBSERVED"
    provenance = {"source": "eve-streamer", "tool": "eve_event_stream",
                  "evidence_refs": [event["event_id"]], "timestamp": event["timestamp"]}
    metadata = {"source": "eve-streamer", "evidence_class": evidence_class,
                "observed_at": event["observed_at"], "provenance_write": provenance,
                "geospatialAuthority": "ABSENT"}
    if fields.get("scythe_ingest_mode") == "bootstrap_replay":
        metadata["ingest_mode"] = "BOOTSTRAP_REPLAY"
    node_ops = []
    for role, address in (("source", src), ("destination", dst)):
        entity_id = f"host:{address}"
        node_kind, address_class = _address_node_kind(address)
        node_ops.append(GraphOp(event_type="NODE_UPDATE", entity_id=entity_id, entity_data={
            "id": entity_id, "kind": node_kind,
            "labels": {"ip": address, "flowRole": role, "addressClass": address_class},
            "metadata": dict(metadata), "created_at": event["observed_at"],
        }))
    flow_id, temporal_record = temporal_dissection_for_event(event)
    dissection = temporal_record["fields"]
    from graphops_flow_evidence import classify_flow_type
    from graphops_flow_direction import classify_flow_direction, preview_flow_motion
    flow_type, flow_type_basis = classify_flow_type(fields)
    direction = classify_flow_direction(src, dst)
    # Totals for this one flow, from the counters Suricata reports (the streamer sends them as flow_pkts_* and
    # flow_bytes_*; the plain "packets"/"bytes" names were never sent, so these labels used to stay empty).
    counters = _flow_counters(fields)
    packets = str(counters["pkts_s"] + counters["pkts_c"]) if counters else fields.get("packets", "")
    byte_total = str(counters["bytes_s"] + counters["bytes_c"]) if counters else fields.get("bytes", "")
    if mode == AGGREGATION_HOST_PAIR_PROTO and evidence_class == "OBSERVED":
        agg_id = aggregate_edge_id(proto, src, dst)
        labels = _aggregate_labels((existing_edge_labels(agg_id) if existing_edge_labels else None) or {},
                                   event, fields, src, dst, proto, dst_port)
        labels.update({"flow_type": flow_type, "flow_type_basis": flow_type_basis, **direction})
        edge = {"id": agg_id, "kind": "network_flow", "nodes": [f"host:{src}", f"host:{dst}"],
                "labels": labels, "metadata": dict(metadata), "timestamp": event["observed_at"]}
        return [*node_ops, GraphOp(event_type="EDGE_UPDATE", entity_id=agg_id, entity_data=edge)], flow_id, evidence_class
    motion = preview_flow_motion(flow_id, fields, event["observed_at"])
    edge = {"id": flow_id, "kind": "network_flow", "nodes": [f"host:{src}", f"host:{dst}"],
            "labels": {"src_ip": src, "dest_ip": dst, "src_port": str(src_port),
                       "dest_port": str(dst_port), "proto": proto,
                       "flow_type": flow_type, "flow_type_basis": flow_type_basis,
                       "packets": packets, "bytes": byte_total,
                       **direction, **motion, **dissection},
            "metadata": dict(metadata), "timestamp": event["observed_at"]}
    return [*node_ops, GraphOp(event_type="EDGE_UPDATE", entity_id=flow_id, entity_data=edge)], flow_id, evidence_class


class EveIngestStats:
    def __init__(self):
        self._lock = threading.Lock()
        self.received = 0; self.committed = 0; self.replayed = 0
        self.deduplicated = 0; self.rejected = 0
        self.last_received_at = None; self.last_event_at = None; self.last_error = None

    def record(self, *, received=0, committed=0, replayed=0, deduplicated=0,
               rejected=0, event_at=None, error=None):
        with self._lock:
            self.received += received; self.committed += committed
            self.replayed += replayed; self.deduplicated += deduplicated
            self.rejected += rejected
            self.last_received_at = time.time()
            if event_at is not None: self.last_event_at = event_at
            self.last_error = error

    def snapshot(self):
        with self._lock:
            return {"received": self.received, "committed": self.committed, "replayed": self.replayed,
                    "deduplicated": self.deduplicated, "rejected": self.rejected,
                    "lastReceivedAt": self.last_received_at, "lastEventAt": self.last_event_at,
                    "lastError": self.last_error, "rawPacketsAccepted": False,
                    "authority": "EVE_NORMALIZED_EVENT_SUMMARIES"}


STATS = EveIngestStats()


def commit_eve_events(events: Iterable[Dict[str, Any]], bus: Any,
                      *, idempotency_scope: str = "default") -> Dict[str, Any]:
    from writebus import WriteContext

    accepted = 0; replayed = 0; deduplicated = 0; rejected = []
    evidence_classes = set()
    mode = aggregation_mode()
    engine = getattr(bus, "hypergraph", None)

    def existing_labels(edge_id: str) -> Optional[Dict[str, Any]]:
        edge = (getattr(engine, "edges", None) or {}).get(edge_id)
        return dict(getattr(edge, "labels", None) or {}) if edge is not None else None

    for event in events:
        try:
            is_replay = _entity_map(event).get("scythe_ingest_mode") == "bootstrap_replay"
            # Read-modify-write: an aggregate's next totals come from the edge as it is now, so build and commit
            # happen together under one lock when aggregating. A duplicate commit applies nothing, hence
            # counts nothing twice.
            with (_AGGREGATE_LOCK if mode else contextlib.nullcontext()):
                ops, flow_id, evidence_class = graph_ops_for_event(event, existing_labels, mode)
                ctx = WriteContext(room_name="Global", operator_id="SYSTEM:EVE_STREAMER",
                                   request_id=event["event_id"], source="eve-streamer",
                                   evidence_refs=[event["event_id"]], temporal_state={"observedAt": event["timestamp"]})
                result = bus.commit(entity_id=f"eve:{event['event_id']}", entity_type="NETWORK_FLOW_OBSERVATION",
                                    entity_data={"event_id": event["event_id"], "type": event["type"],
                                                 "timestamp": event["timestamp"], "flow_id": flow_id,
                                                 "evidence_class": evidence_class},
                                    graph_ops=ops, ctx=ctx, persist=False, audit=True,
                                    idempotency_key=f"eve:{idempotency_scope}:{event['event_id']}")
            if not result.ok:
                raise EveIngestError("WriteBus commit failed: " + "; ".join(result.errors))
            is_duplicate = bool((getattr(result, "debug", None) or {}).get("idempotent_replay"))
            if not is_duplicate and not (mode and evidence_class == "OBSERVED"):
                # per-flow motion state describes one five-tuple; an aggregate edge does not publish it
                from graphops_flow_direction import record_flow_motion
                record_flow_motion(flow_id, _entity_map(event), event["observed_at"])
            accepted += int(not is_duplicate); replayed += int(is_replay)
            deduplicated += int(is_duplicate); evidence_classes.add(evidence_class)
            STATS.record(received=1, committed=int(not is_duplicate), replayed=int(is_replay),
                         deduplicated=int(is_duplicate),
                         event_at=event["observed_at"])
        except Exception as exc:
            rejected.append({"eventId": event.get("event_id"), "error": str(exc)})
            STATS.record(received=1, rejected=1, error=str(exc))
    return {"status": "ok" if not rejected else "partial",
            "received": accepted + deduplicated + len(rejected),
            "committed": accepted, "replayed": replayed, "deduplicated": deduplicated,
            "rejected": rejected[:20], "bounded": True,
            "evidenceClasses": sorted(evidence_classes), "rawPacketsAccepted": False,
            "authority": "EVE_NORMALIZED_EVENT_SUMMARIES"}
