"""Bounded, exact-evidence capsules for explicit GraphOps Cloud analysis."""

from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Optional
from urllib import error, request


_CLOUD_ENDPOINT = "https://ollama.com"
_MISTRAL_ENDPOINT = "https://api.mistral.ai"
_DEFAULT_MISTRAL_MODEL = "mistral-small-latest"
# Each provider is a fixed, named destination: the credential is only ever sent to the
# endpoint listed here, and the disclosure receipt names the same destination.
PROVIDERS = {
    "ollama-cloud": {"label": "OLLAMA CLOUD", "destination": "OLLAMA_CLOUD",
                     "endpoint": _CLOUD_ENDPOINT, "route": "OLLAMA_CLOUD_FULL_FIDELITY"},
    "mistral": {"label": "MISTRAL", "destination": "MISTRAL",
                "endpoint": _MISTRAL_ENDPOINT, "route": "MISTRAL_FULL_FIDELITY"},
}
DEFAULT_PROVIDER = "ollama-cloud"
_DEFAULT_MODEL = "gpt-oss:20b"
_DEFAULT_CLOUD_TIMEOUT_SECONDS = 75
_DEFAULT_CLOUD_MAX_TOKENS = 1600
# Reasoning-capable cloud models bill their private reasoning against the same
# generation budget as the report. An unbounded reasoning effort exhausts the
# budget and truncates the seven-field report mid-object.
_DEFAULT_CLOUD_REASONING_EFFORT = "low"
_REASONING_EFFORTS = ("low", "medium", "high")
_REASONING_UNSUPPORTED = re.compile(r"think|reasoning", re.IGNORECASE)
_SECRET_KEY = re.compile(
    r"(?:authorization|password|passwd|secret|api[_-]?key|access[_-]?token|"
    r"refresh[_-]?token|cookie|set-cookie|credential|environment|packet[_-]?payload|raw[_-]?packet)",
    re.IGNORECASE,
)
_SECRET_VALUE = re.compile(
    r"(?:\bBearer\s+[A-Za-z0-9._~+/=-]+|"
    r"\b(?:access[_-]?token|api[_-]?key|password|passwd|secret)\s*[=:]\s*[^\s&]+|"
    r"\beyJ[A-Za-z0-9_-]+\.eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+)",
    re.IGNORECASE,
)


class OllamaCloudTimeoutError(RuntimeError):
    """The disclosed request reached Ollama Cloud but generation never started in time."""

    def __init__(self, timeout_seconds: int, provider: str = "Ollama Cloud"):
        self.timeout_seconds = timeout_seconds
        super().__init__(
            f"{provider} did not start a response within {timeout_seconds} seconds; "
            "the provider chat queue or model is unavailable. No automatic model retry was attempted."
        )


class OllamaCloudReportError(RuntimeError):
    """The provider responded, but no unambiguous evidence report was present."""

    retryable = False
    failure_stage = "OLLAMA_CLOUD_REPORT_VALIDATION"

    def __init__(self, reason: str, provider: str = "Ollama Cloud"):
        self.reason = reason
        super().__init__(f"{provider} returned an invalid evidence report: {reason}")


class OllamaCloudTruncatedReportError(OllamaCloudReportError):
    """Generation reached the token budget before the evidence report closed."""

    retryable = True
    failure_stage = "OLLAMA_CLOUD_GENERATION_BUDGET"

    def __init__(self, budget_tokens: int, reasoning_characters: int = 0,
                 provider: str = "Ollama Cloud", budget_setting: str = (
                     "OLLAMA_CLOUD_MAX_TOKENS or lower OLLAMA_CLOUD_REASONING_EFFORT")):
        self.budget_tokens = int(budget_tokens)
        self.reasoning_characters = int(reasoning_characters)
        reasoning = (f" {self.reasoning_characters} characters of provider reasoning preceded it."
                     if self.reasoning_characters else "")
        RuntimeError.__init__(
            self,
            f"{provider} stopped generating at the {self.budget_tokens}-token budget before the "
            f"evidence report closed.{reasoning} The partial report was discarded rather than "
            f"completed by inference; raise {budget_setting} and retry the same capsule."
        )
        self.reason = "generation budget exhausted before the report closed"


def _bounded_environment_integer(name: str, default: int, minimum: int, maximum: int) -> int:
    try:
        value = int(os.environ.get(name, default))
    except (TypeError, ValueError):
        value = default
    return min(max(value, minimum), maximum)


def _cloud_reasoning_effort() -> Optional[str]:
    """Bound provider reasoning so it cannot consume the report's generation budget."""
    value = os.environ.get("OLLAMA_CLOUD_REASONING_EFFORT", _DEFAULT_CLOUD_REASONING_EFFORT)
    value = str(value or "").strip().lower()
    if value in {"off", "none", "disabled"}:
        return None
    return value if value in _REASONING_EFFORTS else _DEFAULT_CLOUD_REASONING_EFFORT


def _provider_error_text(exc: "error.HTTPError") -> str:
    """Read the bounded provider error body once; the stream yields nothing on reread."""
    cached = getattr(exc, "_scythe_provider_error", None)
    if cached is not None:
        return cached
    try:
        detail = str(json.loads(exc.read(4096)).get("error") or "")
    except (json.JSONDecodeError, AttributeError, UnicodeDecodeError, ValueError, OSError):
        detail = ""
    try:
        exc._scythe_provider_error = detail
    except AttributeError:
        pass
    return detail


def load_ollama_api_key() -> Optional[str]:
    """Load the credential without placing it in argv, responses, or logs."""
    direct = os.environ.get("OLLAMA_API_KEY", "").strip()
    if direct:
        return direct
    path = os.environ.get("OLLAMA_API_KEY_FILE", "").strip()
    if not path:
        return None
    with open(path, "r", encoding="utf-8") as handle:
        contents = handle.read(16_385)
    if len(contents) > 16_384:
        raise ValueError("Ollama credential file exceeds 16 KiB")
    for line in contents.splitlines():
        candidate = line.strip()
        if not candidate or candidate.startswith("#"):
            continue
        if "=" in candidate:
            name, value = candidate.split("=", 1)
            if name.strip() not in {"OLLAMA_API_KEY", "API"}:
                continue
            candidate = value.strip()
        if len(candidate) >= 2 and candidate[0] == candidate[-1] and candidate[0] in "\"'":
            candidate = candidate[1:-1]
        if candidate:
            return candidate
    return None


def load_mistral_api_key() -> Optional[str]:
    """Load the Mistral credential from the environment or an operator-named file.

    The file may hold the bare key or a ``MISTRAL_API_KEY=...`` line. No default path is
    read implicitly: the operator must name the file, and the value never reaches argv,
    responses, or logs.
    """
    direct = os.environ.get("MISTRAL_API_KEY", "").strip()
    if direct:
        return direct
    path = os.environ.get("MISTRAL_API_KEY_FILE", "").strip()
    if not path:
        return None
    with open(path, "r", encoding="utf-8") as handle:
        contents = handle.read(16_385)
    if len(contents) > 16_384:
        raise ValueError("Mistral credential file exceeds 16 KiB")
    for line in contents.splitlines():
        candidate = line.strip()
        if not candidate or candidate.startswith("#"):
            continue
        if "=" in candidate:
            name, value = candidate.split("=", 1)
            if name.strip() != "MISTRAL_API_KEY":
                continue
            candidate = value.strip()
        if len(candidate) >= 2 and candidate[0] == candidate[-1] and candidate[0] in "\"'":
            candidate = candidate[1:-1]
        if candidate:
            return candidate
    return None


def _safe_mapping(value: Any) -> Any:
    """Remove secret-bearing/raw fields while retaining exact analytic values."""
    if isinstance(value, dict):
        return {str(key): _safe_mapping(item) for key, item in value.items()
                if not _SECRET_KEY.search(str(key))}
    if isinstance(value, list):
        return [_safe_mapping(item) for item in value]
    if isinstance(value, tuple):
        return [_safe_mapping(item) for item in value]
    if isinstance(value, str):
        return _SECRET_VALUE.sub("[EXCLUDED_SECRET]", value)
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return str(value)


def _entity_frame(entity: Dict[str, Any]) -> Dict[str, Any]:
    """Retain exact graph facts but deliberately omit engine-internal metadata."""
    return _safe_mapping({key: entity.get(key) for key in
                          ("id", "kind", "labels", "enrichment", "display", "source", "target")
                          if entity.get(key) is not None})


def _trace_frame(trace: Dict[str, Any]) -> Dict[str, Any]:
    probe = trace.get("probe") or {}
    traceroute = trace.get("traceroute") or {}
    hops = []
    for hop in list(traceroute.get("hops") or [])[:30]:
        frame = {key: hop.get(key) for key in (
            "hop", "ip", "rtt_ms", "lat", "lon", "geo", "anomaly",
            "anomaly_evidence_class", "anomaly_interpretation", "hostname", "asn", "org", "prefix",
            "geo_physically_impossible", "geo_check",
        ) if hop.get(key) is not None}
        # The producer's `physics_anomaly` is a differential-RTT check against the previous located hop.
        # It is exposed under that name so it cannot be mistaken for geoPhysics (the pairwise
        # speed-of-light check, `geo_physically_impossible` / `geo_check`).
        if hop.get("physics_anomaly") is not None:
            frame["differential_rtt_anomaly"] = hop["physics_anomaly"]
        check = frame.get("geo_check")
        if isinstance(check, dict) and isinstance(check.get("vantage_bound"), dict):
            # The probe-to-claim distance and its limit are local evidence: with the claim's coordinates in
            # this same capsule they are range circles that locate the probe. Whitelist what may leave.
            from geo_physics import VANTAGE_BOUND_DISCLOSED_KEYS
            frame["geo_check"] = {**check, "vantage_bound": {
                key: check["vantage_bound"][key] for key in VANTAGE_BOUND_DISCLOSED_KEYS
                if key in check["vantage_bound"]}}
        hops.append(_safe_mapping(frame))
    return {
        "evidenceId": trace.get("evidenceId"),
        "target": trace.get("target"),
        "capturedAt": trace.get("capturedAt"),
        "probe": _safe_mapping({key: probe.get(key) for key in (
            "status", "rtt_avg_ms", "rtt_ms", "rtt_min_ms", "rtt_max_ms", "packet_loss",
            "count", "tool_used", "reason",
        ) if probe.get(key) is not None}),
        "traceroute": _safe_mapping({
            "status": traceroute.get("status"),
            "tool_used": traceroute.get("tool_used"),
            "simulated": traceroute.get("simulated", False),
            "hops": hops,
        }),
        "evidenceClasses": _safe_mapping(trace.get("evidenceClasses") or {}),
        "geoPhysics": _safe_mapping(trace.get("geoPhysics")) if trace.get("geoPhysics") else None,
        "measurementSummary": _safe_mapping(trace.get("measurementSummary") or {}),
        "boundary": trace.get("boundary"),
        "rawPacketsExposed": False,
    }


def evaluate_evidence_compatibility(question: str, infrastructure: Optional[Dict[str, Any]] = None,
                                    flow_evidence: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Declare whether this capsule contains the evidence classes a question requires."""
    lower = question.lower()
    requirements = []
    checks = (
        (("stale", "freshness", "claim time", "analysis window"), "TEMPORAL_FRESHNESS",
         "claim timestamps, source freshness, and an explicit analysis window"),
        (("absence", "missing evidence", "inference made from absence"), "SENSOR_NEGATIVE_EVIDENCE",
         "sensor capability, active status, coverage, position, and temporal alignment"),
        (("quantization", "quantized"), "QUANTIZATION_PROVENANCE",
         "encoding scale/offset and neighboring authoritative raw samples"),
        (("interpolation", "interpolated"), "INTERPOLATION_PROVENANCE",
         "interpolation algorithm and neighboring authoritative raw samples"),
        (("infrastructure", "cable"), "INFRASTRUCTURE",
         "observed flows plus inference/model provenance"),
        (("bgp", "ris", "control-plane", "control plane", "as path"), "CONTROL_PLANE",
         "prefix-relevant RIS messages with collector vantage and timestamps"),
        (("peeringdb", "exchange point", " ix ", "facility", "peering policy"), "PEERINGDB_DECLARED",
         "ASN-scoped, versioned PeeringDB declarations"),
        (("caida", "as relationship"), "CAIDA_RELATIONSHIPS",
         "versioned CAIDA relationship research inference"),
        (("contradiction", "source disagreement", "evidence tension", "origin change"),
         "INFRASTRUCTURE_CONTRADICTIONS",
         "revision-pinned contradiction findings, alternatives, falsifiers, and withheld tests"),
        (("activity", "application", "packet", "dissection", "protocol", "malicious"),
         "FLOW_DISSECTION",
         "allow-listed decoded flow fields with counters, direction, and capture provenance"),
        (("cadence", "sequence", "temporal dissection", "event timing"),
         "FLOW_TEMPORAL_DISSECTION",
         "at least two ordered decoded events inside the bounded temporal ring"),
    )
    for keywords, name, needed in checks:
        if any(keyword in lower for keyword in keywords):
            requirements.append({"class": name, "needed": needed})
    available = {"PINNED_GRAPH_ENTITY"}
    if flow_evidence:
        available.add("FLOW_TRANSPORT_SUMMARY")
        if flow_evidence.get("packetDissections"):
            available.add("FLOW_DISSECTION")
        if len(flow_evidence.get("packetDissections") or []) >= 2:
            available.add("FLOW_TEMPORAL_DISSECTION")
    else:
        available.add("HOST_TRACE")
    if infrastructure and infrastructure.get("schemaVersion") == "graphops.infrastructure.v1":
        available.add("INFRASTRUCTURE")
        if (infrastructure.get("peeringdbEvidence") or {}).get("networks"):
            available.add("PEERINGDB_DECLARED")
        if (infrastructure.get("controlPlaneEvidence") or {}).get("controlPlanePaths"):
            available.add("CONTROL_PLANE")
        if (infrastructure.get("infrastructureContradictions") or {}).get("schemaVersion") == \
                "graphops.infrastructure-contradictions.v1":
            available.add("INFRASTRUCTURE_CONTRADICTIONS")
    # A host trace has capture time, but it does not establish source freshness or an analysis window.
    missing = [item for item in requirements if item["class"] not in available]
    return {"compatible": not missing, "required": requirements, "available": sorted(available),
            "missing": missing,
            "boundary": "FULL FIDELITY PRESERVES VALUES; IT DOES NOT CREATE ABSENT EVIDENCE"}


def _origin_asns(value: Any) -> set[int]:
    values = value if isinstance(value, list) else [value]; result = set()
    for item in values:
        if isinstance(item, list): result.update(_origin_asns(item))
        else:
            try: result.add(int(item))
            except (TypeError, ValueError): pass
    return result


def _prefix_overlaps(value: Any, prefixes: list[str]) -> bool:
    try: observed = ipaddress.ip_network(str(value), strict=False)
    except ValueError: return False
    for prefix in prefixes:
        try: scoped = ipaddress.ip_network(str(prefix), strict=False)
        except ValueError: continue
        if observed.version == scoped.version and observed.overlaps(scoped): return True
    return False


def _focused_infrastructure_frame(infrastructure: Optional[Dict[str, Any]],
                                  selection: Dict[str, Any]) -> Dict[str, Any]:
    """Retain exact selection-relevant records with an auditable omission receipt."""
    source = infrastructure or {"status": "unavailable", "domains": [], "observedFlows": []}
    entity_id = str(selection.get("entityId") or "")
    all_domains = list(source.get("domains") or [])
    focus_domains = [row for row in all_domains if entity_id in (row.get("observedHostIds") or [])]
    focus_ids = {row.get("id") for row in focus_domains if row.get("id")}
    all_flows = list(source.get("observedFlows") or [])
    incident_flows = [row for row in all_flows if not focus_ids or
                      focus_ids.intersection({row.get("sourceDomain"), row.get("targetDomain")})][:32]
    relevant_ids = set(focus_ids)
    for row in incident_flows:
        relevant_ids.update(filter(None, (row.get("sourceDomain"), row.get("targetDomain"))))
    domains = ([row for row in all_domains if row.get("id") in relevant_ids] if relevant_ids
               else all_domains[:16])[:16]
    relevant_asns = {int(row["asn"]) for row in domains if row.get("asn") is not None}
    focus_prefixes = [prefix for row in (focus_domains or domains) for prefix in row.get("prefixes") or []]

    pdb_source = source.get("peeringdbEvidence") or {}
    networks = [row for row in pdb_source.get("networks") or []
                if not relevant_asns or int(row.get("asn") or 0) in relevant_asns][:16]
    ix_memberships = [row for row in pdb_source.get("ixMemberships") or []
                      if not relevant_asns or int(row.get("asn") or 0) in relevant_asns][:32]
    facility_presences = [row for row in pdb_source.get("facilityPresences") or []
                          if not relevant_asns or int(row.get("asn") or 0) in relevant_asns][:32]
    ix_ids = {row.get("ix_id") for row in ix_memberships}; facility_ids = {
        row.get("fac_id") for row in facility_presences}
    exchanges = [row for row in pdb_source.get("exchanges") or [] if row.get("id") in ix_ids][:32]
    facilities = [row for row in pdb_source.get("facilities") or [] if row.get("id") in facility_ids][:32]
    pdb = {key: pdb_source.get(key) for key in ("status", "schemaVersion", "datasetRevision",
           "retrievedAt", "retrievedEpoch", "recordUpdatedThrough", "provenance", "boundary", "scope")
           if pdb_source.get(key) is not None}
    pdb.update({"networks": networks, "ixMemberships": ix_memberships,
                "facilityPresences": facility_presences, "exchanges": exchanges,
                "facilities": facilities})

    ris_source = source.get("controlPlaneEvidence") or {}
    all_paths = list(ris_source.get("controlPlanePaths") or [])
    relevant_paths = [row for row in all_paths if
                      _origin_asns(row.get("originAsn")).intersection(relevant_asns) or
                      _prefix_overlaps(row.get("prefix"), focus_prefixes)]
    # Never fill a focused capsule with unrelated control-plane observations.
    # Absence of a relevant row remains absence, not permission to sample globally.
    paths = relevant_paths[-32:]
    ris = {key: ris_source.get(key) for key in ("status", "schemaVersion", "snapshotRevision",
           "capturedAt", "observationWindow", "scope", "collectors", "provenance", "boundary")
           if ris_source.get(key) is not None}
    ris["controlPlanePaths"] = paths

    contradiction_source = source.get("infrastructureContradictions") or {}
    contradictions = {key: contradiction_source.get(key) for key in ("status", "schemaVersion",
        "revision", "capturedAt", "window", "sourceRevisions", "boundary")
        if contradiction_source.get(key) is not None}
    contradictions["findings"] = [row for row in contradiction_source.get("findings") or []
        if not relevant_ids or row.get("subject") in relevant_ids][:32]
    path_prefixes = {row.get("prefix") for row in paths}
    contradictions["changes"] = ([row for row in contradiction_source.get("changes") or []
        if row.get("prefix") in path_prefixes][:32] if path_prefixes else [])
    contradictions["withheld"] = list(contradiction_source.get("withheld") or [])[:16]

    canonical_source = json.dumps(_safe_mapping(source), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    source_counts = {"domains": len(all_domains), "observedFlows": len(all_flows),
        "peeringdbNetworks": len(pdb_source.get("networks") or []),
        "ixMemberships": len(pdb_source.get("ixMemberships") or []),
        "facilityPresences": len(pdb_source.get("facilityPresences") or []),
        "facilities": len(pdb_source.get("facilities") or []),
        "exchanges": len(pdb_source.get("exchanges") or []), "controlPlanePaths": len(all_paths),
        "contradictionFindings": len(contradiction_source.get("findings") or []),
        "controlPlaneChanges": len(contradiction_source.get("changes") or [])}
    included_counts = {"domains": len(domains), "observedFlows": len(incident_flows),
        "peeringdbNetworks": len(networks), "ixMemberships": len(ix_memberships),
        "facilityPresences": len(facility_presences), "facilities": len(facilities),
        "exchanges": len(exchanges), "controlPlanePaths": len(paths),
        "contradictionFindings": len(contradictions["findings"]),
        "controlPlaneChanges": len(contradictions["changes"])}
    return _safe_mapping({key: source.get(key) for key in ("status", "schemaVersion", "graphRevision",
        "capturedAt", "focus", "authority", "sourceFreshness", "referenceCatalog", "boundary", "bounded")
        if source.get(key) is not None} | {"domains": domains, "observedFlows": incident_flows,
        "modeledPathCandidates": list(source.get("modeledPathCandidates") or [])[:16],
        "declaredSharedIxCandidates": list(source.get("declaredSharedIxCandidates") or [])[:16],
        "peeringdbEvidence": pdb, "controlPlaneEvidence": ris,
        "infrastructureContradictions": contradictions, "capsuleProjection": {
            "mode": "SELECTION_FOCUSED_EXACT_RECORDS", "selectedEntity": entity_id,
            "sourceSnapshotSha256": hashlib.sha256(canonical_source.encode()).hexdigest(),
            "sourceCounts": source_counts, "includedCounts": included_counts,
            "omittedCounts": {key: max(source_counts[key] - included_counts[key], 0)
                              for key in source_counts},
            "boundary": "INCLUDED RECORDS RETAIN EXACT VALUES; OMITTED ENVIRONMENT RECORDS ARE COUNTED AND HASH-BOUND, NOT SUMMARIZED OR DISCLOSED",
        }})


def build_full_fidelity_capsule(question: str, selection: Dict[str, Any],
                                resolved: Dict[str, Any], trace: Dict[str, Any],
                                infrastructure: Optional[Dict[str, Any]] = None,
                                flow_evidence: Optional[Dict[str, Any]] = None,
                                provider: str = DEFAULT_PROVIDER) -> Dict[str, Any]:
    """Build a deterministic-content, exact-value capsule from server-owned evidence."""
    provider_label = PROVIDERS[provider]["label"]
    entity = resolved.get("node") or resolved.get("edge") or {}
    capsule = {
        "schemaVersion": "graphops.full-fidelity.v2",
        "capsuleId": f"ffc-{uuid.uuid4().hex}",
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "operatorQuestion": _safe_mapping(question),
        "selection": {
            "kind": selection.get("kind"),
            "entityId": selection.get("entityId"),
            "graphRevision": resolved.get("graphRevision") or selection.get("graphRevision"),
        },
        "selectedEntity": _entity_frame(entity),
        "incidentEdges": [_entity_frame(item) for item in
                          list(resolved.get("incidentEdges") or [])[:24]],
        "memberNodes": [_entity_frame(item) for item in
                        list(resolved.get("memberNodes") or [])[:24]],
        "hostTrace": _trace_frame(trace) if trace else None,
        "flowEvidence": _safe_mapping(flow_evidence) if flow_evidence else None,
        "infrastructureEvidence": _focused_infrastructure_frame(infrastructure, selection),
        "authority": {
            "graph": "REVISION_PINNED_SERVER_RESOLVED",
            "target": "OBSERVED" if trace else None,
            "routeAndRtt": (trace.get("evidenceClasses") or {}),
            "flowDissection": ((flow_evidence or {}).get("flow") or {}).get("evidenceClass", "UNAVAILABLE"),
            "model": "INTERPRETIVE_ONLY",
        },
        "exclusions": [
            "CREDENTIALS", "AUTHORIZATION_HEADERS", "COOKIES", "PROCESS_ENVIRONMENT",
            "RAW_PACKET_PAYLOADS", "UNRELATED_LOCAL_FILES", "DIRECTIVE_EXECUTION_AUTHORITY",
        ],
        "boundary": (
            f"EXACT BOUNDED OPERATIONAL EVIDENCE IS DISCLOSED TO {provider_label}; GEOIP REMAINS "
            "INFERRED; GRAPH ADJACENCY AND MODEL OUTPUT DO NOT ESTABLISH CAUSALITY"
        ),
    }
    capsule["evidenceCompatibility"] = evaluate_evidence_compatibility(
        question, capsule["infrastructureEvidence"], flow_evidence)
    canonical = json.dumps(capsule, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    capsule["sha256"] = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return capsule


def disclosure_receipt(capsule: Dict[str, Any], model: str,
                       provider: str = DEFAULT_PROVIDER) -> Dict[str, Any]:
    target_provider = PROVIDERS[provider]
    hops = (capsule.get("hostTrace") or {}).get("traceroute", {}).get("hops", [])
    addresses = {str(item.get("ip")) for item in hops if item.get("ip")}
    target = (capsule.get("hostTrace") or {}).get("target")
    if target:
        addresses.add(str(target))
    flow_evidence = capsule.get("flowEvidence") or {}
    for endpoint in (flow_evidence.get("flow") or {}).get("endpoints") or []:
        if endpoint.get("ip"):
            addresses.add(str(endpoint["ip"]))
    dissection_fields = sum(len(item.get("fields") or {}) for item in
                             flow_evidence.get("packetDissections") or [])
    locations = sum(1 for item in hops if item.get("geo") or
                    (item.get("lat") is not None and item.get("lon") is not None))
    locations += sum(1 for endpoint in (flow_evidence.get("flow") or {}).get("endpoints") or []
                     if (endpoint.get("geoip") or {}).get("latitude") is not None and
                     (endpoint.get("geoip") or {}).get("longitude") is not None)
    infrastructure = capsule.get("infrastructureEvidence") or {}
    projection = infrastructure.get("capsuleProjection") or {}
    return {
        "capsuleId": capsule["capsuleId"],
        "capsuleSha256": capsule["sha256"],
        "destination": target_provider["destination"],
        "endpoint": target_provider["endpoint"],
        "model": model,
        "route": target_provider["route"],
        "disclosed": {
            "exactIpAddresses": len(addresses),
            "exactLocations": locations,
            "exactTimestamps": True,
            "selectedEntities": 1,
            "incidentEdges": len(capsule.get("incidentEdges") or []),
            "memberNodes": len(capsule.get("memberNodes") or []),
            "infrastructureDomains": len(infrastructure.get("domains") or []),
            "observedInfrastructureFlows": len(infrastructure.get("observedFlows") or []),
            "modeledPathCandidates": len(infrastructure.get("modeledPathCandidates") or []),
            "peeringdbNetworks": len((infrastructure.get("peeringdbEvidence") or {}).get("networks") or []),
            "declaredIxMemberships": len((infrastructure.get("peeringdbEvidence") or {}).get("ixMemberships") or []),
            "controlPlaneObservations": len((infrastructure.get("controlPlaneEvidence") or {}).get("controlPlanePaths") or []),
            "infrastructureContradictions": len((infrastructure.get("infrastructureContradictions") or {}).get("findings") or []),
            "controlPlaneChanges": len((infrastructure.get("infrastructureContradictions") or {}).get("changes") or []),
            "withheldInfrastructureTests": len((infrastructure.get("infrastructureContradictions") or {}).get("withheld") or []),
            "packetDissections": len(flow_evidence.get("packetDissections") or []),
            "decodedPacketFields": dissection_fields,
            "temporalRingLimit": int((flow_evidence.get("temporalDissection") or {}).get("ringLimit") or 0),
            "temporalEventsOmitted": int((flow_evidence.get("temporalDissection") or {}).get("eventsOmittedBeforeRing") or 0),
            "rawPacketPayloads": 0,
        },
        "capsuleProjection": {key: projection.get(key) for key in
                              ("mode", "sourceSnapshotSha256", "sourceCounts", "includedCounts", "omittedCounts", "boundary")},
        "excluded": capsule["exclusions"],
        "modelAuthority": "INTERPRETIVE_ONLY",
        "directiveExecution": False,
    }


_SYSTEM_PROMPT = """You are GraphOps Cloud, an evidence-disciplined network analyst.
Analyze only the supplied full-fidelity evidence capsule. Exact IPs, timestamps, coordinates,
RTTs, and graph identities may be cited. Preserve every evidence class: MEASURED, OBSERVED,
INFERRED, SYNTHETIC, or UNAVAILABLE. Never describe GEOIP as physical device location, never
claim graph adjacency proves causality, and never invent missing measurements. Identify route
anomalies, distinguish measured latency from inferred geography, and give the single next
observation most capable of falsifying your interpretation.

ICMP RTTs at different TTLs are independent control-plane response samples, not additive
segment delays. A slower intermediate response followed by a faster destination is common
and does not establish a route change, load balancing, congestion, or misidentified target.
differential_rtt_anomaly values (types rtt_distance_minor, rtt_distance_major or rtt_distance_severe, which only bin how far the
claimed distance is beyond the RTT bound and name no cause; older results say spoofed_topology, vpn_tunnel or relay_chain, with actual_km, max_km
and a from hop) are DERIVED_INFERENCE consistency warnings that compare one hop's GeoIP and ICMP
RTT with the previous located hop; they never prove physical distance, a long-haul leg, relay, or
VPN. When one carries anchor_contradicted, it compares against a GeoIP claim geoPhysics has already
contradicted: it is that same error again, not an independent anomaly, and must not be reported as one. hop and from
in it are hop numbers like every other hop in the trace (trace_index is a list position, not a hop). They are a different check from geoPhysics, which is the pairwise speed-of-light check
(geo_physically_impossible and geo_check). Never present one check's hops, distances or limits as
the other's: a hop-pair conflict exists only if geoPhysics or geo_check.conflicts lists it. A city sequence
from interface GeoIP must never be narrated as a physical itinerary without independent
corroboration. RTT magnitude alone cannot classify a path as local, nearby, short-haul, or
long-haul. A traceroute's last responding hop is not evidence that the packet path ended there.
A hop flagged geo_physically_impossible (see geoPhysics) has a GeoIP claim that cannot coexist with
another hop's claim under the speed-of-light bound on the two measured RTTs: at least one claim of each
conflicting pair is wrong, and a claim whose geo_check.basis is only PAIRWISE_BOUND is the one a greedy minimal
cover selected, not a proven culprit. A claim whose basis includes VANTAGE_BOUND is farther from the probe than
the speed of light allows in half its RTT (geo_check.vantage_bound.light_limit_km is that bound, ignoring slack
and uncertainty): that is a finding about that claim alone, resting on the probe's configured position, which
is never named and from which no distance to any hop is given. Do not use a flagged hop's location.
geoPhysics.vantageSelfTest, when present, reports whether anchors of known position contradicted the
configured probe position: NOT_REFUTED means only that no anchor's RTT ruled the position out (the bound is
loose, tightAnchors counts the anchors that constrain it, and 0 means the pass says almost nothing), never that
the probe's location is verified or confirmed; CONTRADICTED or NOT_CHECKED with vantageBoundApplied false means
the vantage bound was not used and only the pairwise check ran; NOT_CHECKED with reason NO_ANCHORS_CONFIGURED
means the position was taken as configured and untested. Never state or imply where the probe is. NOT_REFUTED means only that no conflict was found, never
that the location is confirmed; NOT_CHECKED means a located claim or an RTT was missing.
The capsule does not say where the traceroute was run from: never name the probe's vantage, and the
target host is the destination, not the source.
Do not infer the absence of a VPN, relay, distant leg, or route merely because it was not observed.
Use "could be consistent with" for hypotheses and name alternatives.

InfrastructureEvidence has strict partitions. observedFlows are observed graph traffic between
endpoints whose ASN ownership and locations remain INFERRED. modeledPathCandidates are reference-
model candidates, never observed BGP paths. Cesium arcs are DISPLAY_ONLY and never routes. Consult
evidenceCompatibility before answering: when compatible is false, identify the missing evidence
and refuse conclusions that require it. Full fidelity preserves disclosed values; it does not make
the capsule complete for every question.

PeeringDB evidence is self-reported declared infrastructure. Shared IX or facility presence does
not establish adjacency, traffic, or routing. RIS Live paths are CONTROL_PLANE_OBSERVATION at the
named collector vantage and are NON_AUTHORITATIVE for data-plane inference. Never merge either
source into the traceroute hop graph. CAIDA relationship evidence is absent unless explicitly
present with a dataset version and provenance. infrastructureContradictions contains deterministic
UNRESOLVED source disagreements or evidence tensions, not security verdicts. Preserve its alternatives,
falsifier, boundary, time window, source revisions, and withheld tests. Never translate an origin
disagreement into a route hijack claim or a collector withdrawal into global unreachability.
capsuleProjection declares the exact records retained for this selected investigation, the counts
omitted from the wider environment, and a SHA-256 binding to the complete source snapshot. Never
infer anything from an omitted record. "Full fidelity" means included values are exact; it does not
mean the entire unrelated environment was disclosed.

When flowEvidence is present, classify only what its allow-listed packetDissections, temporalDissection,
and flow counters
support. Transport tuples, byte/packet counters, DNS names, HTTP fields, TLS SNI/version/fingerprints,
and Suricata alert labels are OBSERVED decoded summaries at the named sensor boundary. They can support
candidate activity classes, but application purpose, user identity or intent, compromise, malware,
and maliciousness remain INFERRED. A port number alone is not an application identification. TLS SNI
does not reveal encrypted content. An alert signature is a sensor observation, not a verdict. Never
claim that absent decoded fields were absent on the wire. A zero directional counter describes only
the retained flow summary; it does not establish that no response, error, timeout, or retransmission
occurred outside that boundary. Suricata app_proto="failed" means decoder classification was
unsuccessful, not that the application or flow failed. Raw payloads and a complete packet sequence are
excluded. temporalDissection is an ordered tail ring of at most 32 decoded Eve summaries, not a complete
packet capture; reason about cadence only inside its declared window and account for omitted earlier events.
For 239.255.255.250:1900, SSDP is a strong protocol hypothesis, but normal unicast discovery
responses do not falsify it and an unrelated packet on another port is not a falsifier. Prefer a bounded
header/signature observation that can distinguish SSDP M-SEARCH/NOTIFY/HTTP response syntax from an
alternative protocol. State at least one benign and one adverse alternative when the evidence permits both.

Return one JSON object only, with no Markdown fence, analysis preamble, or trailing prose, using
exactly these string fields plus numeric confidence:
{"situation":"...","anomalies":"...","measuredVsInferred":"...","assessment":"...",
 "falsifier":"...","direction":"...","confidence":0.0}
Use capsule evidence paths such as hostTrace.traceroute.hops[3] inline when supporting a claim.
Confidence must reflect evidence coverage and cannot establish causality."""


_REPORT_REQUIRED = {"situation", "anomalies", "measuredVsInferred", "assessment",
                    "falsifier", "direction", "confidence"}


def _parse_cloud_report(content: str) -> Dict[str, Any]:
    """Extract one strict report from exact, fenced, or reasoning-prefixed JSON."""
    text = str(content or "").strip()
    if not text:
        raise OllamaCloudReportError("provider response content was empty")

    candidates: list[Dict[str, Any]] = []

    def retain(value: Any) -> None:
        for _ in range(2):
            if not isinstance(value, str):
                break
            try:
                value = json.loads(value)
            except json.JSONDecodeError:
                break
        if isinstance(value, dict) and _REPORT_REQUIRED.issubset(value) and value not in candidates:
            candidates.append(value)

    try:
        retain(json.loads(text))
    except json.JSONDecodeError:
        pass

    for fenced in re.findall(r"```(?:json)?\s*([\s\S]*?)```", text, flags=re.IGNORECASE):
        try:
            retain(json.loads(fenced.strip()))
        except json.JSONDecodeError:
            continue

    decoder = json.JSONDecoder()
    for index, character in enumerate(text):
        if character != "{":
            continue
        try:
            value, _end = decoder.raw_decode(text[index:])
        except json.JSONDecodeError:
            continue
        retain(value)

    if len(candidates) == 1:
        return candidates[0]
    if len(candidates) > 1:
        raise OllamaCloudReportError("provider response contained multiple evidence reports")
    raise OllamaCloudReportError("no complete seven-field JSON report was found")


_FORBIDDEN_ROUTE_ASSERTIONS = re.compile(
    r"\b(?:actually|likely|appears to)\s+(?:routes?|follows?|traverses?|crosses?|returns?)\b.{0,90}"
    r"\b(?:geoip|city|seattle|virginia|everett|location|long[- ]haul)\b|"
    r"\b(?:reveal|indicate|prove|confirm)s?\b.{0,80}\b(?:actual routing|physical (?:path|distance)|long[- ]haul link)\b",
    re.IGNORECASE | re.DOTALL,
)
_CONCRETE_OBSERVATION = re.compile(
    r"\b(?:repeat|run|collect|capture|measure|traceroute|mtr|ping|probe|compare|observe|resolve|query)\b",
    re.IGNORECASE,
)
_UNCORROBORATED_TIMING_CAUSE = re.compile(
    r"\b(?:spike|non[- ]monotonic|lower rtt|rtt variation).{0,100}"
    r"\b(?:indicates?|suggests?|reveals?|confirms?)\b.{0,80}"
    r"\b(?:congestion|routing change|load[- ]balanc|different path|misidentified)\b|"
    r"\b(?:congestion|routing change|load[- ]balanc|different path).{0,80}"
    r"\b(?:caused?|explains?|indicates?|suggests?)\b",
    re.IGNORECASE | re.DOTALL,
)
_RTT_DISTANCE_PROMOTION = re.compile(
    r"\b(?:rtt|latenc(?:y|ies)|milliseconds?|\bms\b).{0,100}"
    r"\b(?:indicat|suggest|imply|show|consistent with).{0,80}"
    r"\b(?:short[- ]haul|long[- ]haul|local path|nearby|physical distance|distant)\b|"
    r"\b(?:short[- ]haul|long[- ]haul|local path|nearby).{0,80}"
    r"\b(?:because|given|based on|from).{0,40}\b(?:rtt|latency)\b",
    re.IGNORECASE | re.DOTALL,
)
_PATH_END_PROMOTION = re.compile(
    r"\b(?:path|route)\s+(?:ends?|terminates?|stops?)\s+(?:at|with|there)|"
    r"\b(?:reaches?|enters?)\s+(?:an?\s+)?(?:amazon|comcast|isp|edge)\s+(?:edge|network|node)\b",
    re.IGNORECASE,
)
_ABSENCE_TOPOLOGY_PROMOTION = re.compile(
    r"\b(?:no|without|lacks?)\s+(?:direct\s+)?evidence\s+(?:of|for)\s+(?:an?\s+)?"
    r"(?:long[- ]haul|vpn|relay|tunnel|distant leg|route)|"
    r"\b(?:no|not)\s+(?:long[- ]haul|vpn|relay|tunnel)\b",
    re.IGNORECASE,
)
_FLOW_VERDICT_PROMOTION = re.compile(
    r"\b(?:this|the)\s+(?:flow|traffic|activity)\s+(?:is|was|confirms?|proves?|demonstrates?)\s+"
    r"(?:malicious|malware|command[- ]and[- ]control|c2|exfiltration|compromise)|"
    r"\b(?:confirms?|proves?|demonstrates?)\s+(?:maliciousness|malware|compromise|exfiltration)\b",
    re.IGNORECASE,
)
_FLOW_UNBOUNDED_ABSENCE = re.compile(
    r"\bno\s+(?:return traffic|responses?|errors?|retransmissions?|timeouts?)\b|"
    r"\bwithout\s+(?:return traffic|responses?|errors?|retransmissions?|timeouts?)\b",
    re.IGNORECASE,
)
_SSDP_WEAK_FALSIFIER = re.compile(
    r"\bdifferent\s+(?:destination\s+)?port\b|"
    r"\bresponse packet\b.{0,100}\b(?:challenge|falsif|contradict)\b|"
    r"\b(?:challenge|falsif|contradict)\b.{0,100}\bresponse packet\b",
    re.IGNORECASE | re.DOTALL,
)


_CONFUSABLE_PUNCTUATION = {
    # Typographic dashes. Models emit U+2011 in "long‑haul" and "non‑monotonic"; NFKC does
    # not fold it, so every guardrail written as `long[- ]haul` silently stops matching.
    **{character: "-" for character in "‐‑‒–—―−﹘﹣－"},
    **{character: "'" for character in "‘’‚‛′＇"},
    **{character: '"' for character in "“”„‟″＂"},
    **{character: " " for character in "         "
                                       "      　"},
    # Zero-width characters can split a guarded phrase without changing how it reads.
    **{character: "" for character in "​‌‍⁠﻿"},
}
_CONFUSABLE_TABLE = str.maketrans(_CONFUSABLE_PUNCTUATION)


def _fold_confusable_text(value: Any) -> str:
    """Fold look-alike punctuation to ASCII so guardrails cannot be evaded by typography.

    The report's prose is model interpretation, never measured evidence, so folding it
    keeps the text that is checked identical to the text that is retained.
    """
    return str(value or "").translate(_CONFUSABLE_TABLE).strip()


_GEO_CONFLICT_WORDS = (r"(?:conflict\w*\s+with|contradict\w*(?:\s+(?:with|by))?|inconsisten\w*\s+with|"
                       r"incompatible\s+with|\bvs\.?|\bversus)")
_GEO_HOP_PAIR = re.compile(
    # The gap may hold IPs and numbers but never another hop mention, so a pair is always adjacent.
    r"\bhops?\s+(\d+)\b(?:(?!\bhops?\s+\d)[^;]){0,80}?" + _GEO_CONFLICT_WORDS
    + r"\s*(?:\w+\s+){0,3}?hops?\s+(\d+)\b",
    re.IGNORECASE)
_GEO_CLAIM_CONTEXT = re.compile(
    r"speed[- ]of[- ]light|geo[- ]?ip|geolocat|location claim|geo_physic|contradiction", re.IGNORECASE)
_DIFFERENTIAL_CONTEXT = re.compile(
    r"differential|rtt_distance_(?:minor|major|severe)|relay_chain|vpn_tunnel|spoofed_topology|differential_rtt", re.IGNORECASE)
_SENTENCE_BREAK = re.compile(r"(?<=[.;])\s+(?=[A-Z0-9])")
_NOT_REFUTED = re.compile(r"NOT[_ ]REFUTED", re.IGNORECASE)
_NOT_REFUTED_MEANS = re.compile(
    r"\b(?:means|meaning|indicates?|implies|implying|shows?|signif\w+)\b", re.IGNORECASE)
_WRONGNESS = re.compile(r"\b(?:wrong|incorrect|false|contradict\w*|conflict\w*|inconsisten\w*)\b",
                        re.IGNORECASE)
_NEGATION = re.compile(r"\b(?:no|not|never|nor|neither|without|cannot|isn't|doesn't|does n't)\b",
                       re.IGNORECASE)


def _geo_physics_pairs(hops: list) -> set:
    """Unordered hop-number pairs the speed-of-light check actually found in conflict."""
    pairs = set()
    for item in hops:
        for conflict in ((item.get("geo_check") or {}).get("conflicts") or []):
            try:
                pairs.add(tuple(sorted((int(item.get("hop")), int(conflict.get("hop"))))))
            except (TypeError, ValueError):
                continue
    return pairs


def _misstates_not_refuted(text: str) -> bool:
    """True when a sentence defines NOT_REFUTED as a finding that a claim is wrong."""
    for sentence in _SENTENCE_BREAK.split(text):
        if not _NOT_REFUTED.search(sentence):
            continue
        rest = _NOT_REFUTED.sub(" ", sentence)
        means = _NOT_REFUTED_MEANS.search(rest)
        wrong = _WRONGNESS.search(rest, means.end()) if means else None
        # A negation before the wrongness word ("means no claim is wrong", "does not indicate wrong")
        # makes it a correct definition.
        if wrong and not _NEGATION.search(rest[:wrong.start()]):
            return True
    return False


def _unlisted_geo_conflict(text: str, allowed_pairs: set) -> bool:
    """True when a sentence states a GeoIP conflict between two hops that geoPhysics does not list."""
    for sentence in _SENTENCE_BREAK.split(text):
        if not _GEO_CLAIM_CONTEXT.search(sentence) or _DIFFERENTIAL_CONTEXT.search(sentence):
            continue
        for match in _GEO_HOP_PAIR.finditer(sentence):
            pair = tuple(sorted((int(match.group(1)), int(match.group(2)))))
            if pair[0] != pair[1] and pair not in allowed_pairs:
                return True
    return False


def validate_cloud_report(report: Dict[str, Any], capsule: Dict[str, Any]) -> Dict[str, Any]:
    """Apply deterministic epistemic ceilings after model generation."""
    normalized = {key: _fold_confusable_text(report.get(key)) for key in (
        "situation", "anomalies", "measuredVsInferred", "assessment", "falsifier", "direction")}
    if not all(normalized.values()):
        raise RuntimeError("provider report contains empty required findings")
    route = (capsule.get("hostTrace") or {}).get("evidenceClasses", {}).get("route")
    geography = (capsule.get("hostTrace") or {}).get("evidenceClasses", {}).get("geography")
    confidence = min(max(float(report.get("confidence")), 0.0), 1.0)
    constraints = []
    compatibility = capsule.get("evidenceCompatibility") or {}
    missing = compatibility.get("missing") or []
    if missing:
        names = ", ".join(str(item.get("class") or "UNKNOWN") for item in missing)
        details = "; ".join(str(item.get("needed") or "unspecified evidence") for item in missing)
        normalized["situation"] = f"QUESTION-EVIDENCE MISMATCH — required evidence is absent: {names}."
        normalized["anomalies"] = "No anomaly conclusion is supported for the missing evidence classes."
        normalized["measuredVsInferred"] = (
            "The capsule retains its host-trace and graph evidence, but those classes do not answer "
            f"the requested test. Missing: {details}."
        )
        normalized["assessment"] = "INSUFFICIENT COMPATIBLE EVIDENCE — the requested conclusion is refused."
        normalized["falsifier"] = f"Collect the missing evidence before re-querying: {details}."
        normalized["direction"] = f"Instrument and capture: {details}."
        confidence = min(confidence, 0.10)
        constraints.append(f"QUESTION_EVIDENCE_INCOMPATIBLE:{names}")
    if not _CONCRETE_OBSERVATION.search(normalized["direction"]):
        normalized["direction"] = ((
            "Capture the next bounded bidirectional flow window with Suricata application decoding; "
            "compare directional counters, protocol transitions, DNS/TLS/HTTP fields, and alert provenance."
        ) if capsule.get("flowEvidence") else (
            "Run repeated fixed-flow traceroutes or MTR, compare minimum per-hop RTTs, route "
            "stability, reverse DNS, BGP ownership, and independent geolocation sources."
        ))
        constraints.append("NON_ACTIONABLE_DIRECTION_REPLACED")
    if geography == "INFERRED":
        confidence = min(confidence, 0.60)
        constraints.append("GEOIP_UNCORROBORATED_CONFIDENCE_CEILING_0.60")
    if route == "MEASURED" and geography == "INFERRED":
        removed = []
        for key in ("situation", "assessment"):
            if _FORBIDDEN_ROUTE_ASSERTIONS.search(normalized[key]):
                normalized[key] = (
                    "UNSUPPORTED PHYSICAL-ROUTE CLAIM REMOVED — measured RTT/TTL responses do "
                    "not corroborate the interface GeoIP itinerary; retain multiple hypotheses."
                )
                removed.append(key.upper())
        if removed:
            confidence = min(confidence, 0.25)
            constraints.append(f"GEOIP_ROUTE_PROMOTION_REMOVED:{','.join(removed)}")
    timing_removed = []
    for key in ("situation", "assessment"):
        if _UNCORROBORATED_TIMING_CAUSE.search(normalized[key]):
            normalized[key] = (
                "UNCORROBORATED TIMING-CAUSE CLAIM REMOVED — single-trace intermediate ICMP "
                "responses support a timing observation, not congestion, path-change, or "
                "load-balancing attribution."
            )
            timing_removed.append(key.upper())
    if timing_removed:
        confidence = min(confidence, 0.35)
        constraints.append(f"SINGLE_TRACE_CAUSAL_ATTRIBUTION_REMOVED:{','.join(timing_removed)}")
    distance_removed = []
    for key in ("situation", "measuredVsInferred", "assessment", "falsifier"):
        if _RTT_DISTANCE_PROMOTION.search(normalized[key]):
            normalized[key] = (
                "RTT-TO-DISTANCE PROMOTION REMOVED — measured response time does not establish "
                "physical path length, locality, or a short/long-haul classification."
            )
            distance_removed.append(key.upper())
    if distance_removed:
        confidence = min(confidence, 0.25)
        constraints.append(f"RTT_DISTANCE_PROMOTION_REMOVED:{','.join(distance_removed)}")
    path_end_removed = []
    for key in ("situation", "assessment", "falsifier"):
        if _PATH_END_PROMOTION.search(normalized[key]):
            normalized[key] = (
                "TRACEROUTE-TERMINATION CLAIM REMOVED — the last responding TTL is observed; "
                "it does not establish that the packet path ended at that interface or network."
            )
            path_end_removed.append(key.upper())
    if path_end_removed:
        confidence = min(confidence, 0.25)
        constraints.append(f"PATH_TERMINATION_PROMOTION_REMOVED:{','.join(path_end_removed)}")
    absence_removed = []
    for key in ("situation", "assessment"):
        if _ABSENCE_TOPOLOGY_PROMOTION.search(normalized[key]):
            normalized[key] = (
                "TOPOLOGY-ABSENCE CLAIM WITHHELD — an unobserved VPN, relay, distant leg, or "
                "route cannot be excluded without compatible coverage and negative evidence."
            )
            absence_removed.append(key.upper())
    if absence_removed:
        confidence = min(confidence, 0.20)
        constraints.append(f"TOPOLOGY_ABSENCE_INFERENCE_WITHHELD:{','.join(absence_removed)}")
    if capsule.get("flowEvidence"):
        absence_reframed = []
        for key in ("situation", "anomalies", "assessment"):
            if _FLOW_UNBOUNDED_ABSENCE.search(normalized[key]):
                normalized[key] = (
                    "BOUNDED FLOW ABSENCE REFRAMED — the retained directional counters contain no "
                    "packets-to-client; responses, errors, retransmissions, timeouts, and activity "
                    "outside this summarized flow window remain unmeasured."
                )
                absence_reframed.append(key.upper())
        if absence_reframed:
            confidence = min(confidence, 0.45)
            constraints.append(f"FLOW_ABSENCE_BOUNDARY_ENFORCED:{','.join(absence_reframed)}")
        promoted = []
        for key in ("situation", "assessment"):
            if _FLOW_VERDICT_PROMOTION.search(normalized[key]):
                normalized[key] = (
                    "UNSUPPORTED FLOW VERDICT REMOVED — decoded metadata can support candidate "
                    "activity classes, not user intent, compromise, or maliciousness as fact."
                )
                promoted.append(key.upper())
        if promoted:
            confidence = min(confidence, 0.35)
            constraints.append(f"FLOW_VERDICT_PROMOTION_REMOVED:{','.join(promoted)}")
        transport = ((capsule.get("flowEvidence") or {}).get("flow") or {}).get("transport") or {}
        if (str(transport.get("dest_ip")) == "239.255.255.250" and
                str(transport.get("dest_port")) == "1900" and
                _SSDP_WEAK_FALSIFIER.search(normalized["falsifier"])):
            normalized["falsifier"] = (
                "Capture one bounded payload-signature or decoder result for this flow and test for "
                "SSDP M-SEARCH, NOTIFY, or HTTP response start-lines plus HOST/ST/NT/USN headers; a "
                "non-SSDP signature in this same flow would falsify the leading protocol hypothesis."
            )
            confidence = min(confidence, 0.45)
            constraints.append("SSDP_FALSIFIER_REPAIRED")
    hops = (capsule.get("hostTrace") or {}).get("traceroute", {}).get("hops", [])
    geo_status_fields = []
    geo_pair_fields = []
    allowed_pairs = _geo_physics_pairs(hops)
    for key in ("situation", "anomalies", "measuredVsInferred", "assessment", "falsifier", "direction"):
        if _misstates_not_refuted(normalized[key]):
            normalized[key] = (
                "GEO-PHYSICS STATUS MISSTATED — NOT_REFUTED means only that the speed-of-light check "
                "found no conflict for that GeoIP claim; it is not confirmation and not a finding "
                "that any claim is wrong (that is CONTRADICTED)."
            )
            geo_status_fields.append(key.upper())
        elif _unlisted_geo_conflict(normalized[key], allowed_pairs):
            listed = ("; ".join(f"hop {a} vs hop {b}" for a, b in sorted(allowed_pairs))
                      if allowed_pairs else "no conflicting hop pair")
            normalized[key] = (
                "GEO-PHYSICS ATTRIBUTION REMOVED — a GeoIP conflict between hops was stated that the "
                f"speed-of-light check (geoPhysics) does not list. It lists: {listed}. Differential-RTT "
                "anomalies (rtt_distance_*, formerly relay_chain, vpn_tunnel, spoofed_topology) are a separate check."
            )
            geo_pair_fields.append(key.upper())
    if geo_status_fields:
        confidence = min(confidence, 0.35)
        constraints.append(f"GEO_PHYSICS_STATUS_MISSTATED:{','.join(geo_status_fields)}")
    if geo_pair_fields:
        confidence = min(confidence, 0.35)
        constraints.append(f"GEO_PHYSICS_ATTRIBUTION_REMOVED:{','.join(geo_pair_fields)}")
    if any(item.get("differential_rtt_anomaly") or item.get("physics_anomaly") for item in hops):
        confidence = min(confidence, 0.50)
        constraints.append("DIFFERENTIAL_RTT_ANOMALY_CONFIDENCE_CEILING_0.50")
    return {**normalized, "confidence": confidence, "validationConstraints": constraints}


def ask_ollama_cloud(capsule: Dict[str, Any], *, model: Optional[str] = None,
                     timeout: Optional[int] = None) -> Dict[str, Any]:
    """Transmit one explicit full-fidelity capsule to the fixed Ollama Cloud origin."""
    api_key = load_ollama_api_key()
    if not api_key:
        raise RuntimeError("Ollama Cloud API key is unavailable")
    selected_model = (model or os.environ.get("OLLAMA_CLOUD_MODEL") or _DEFAULT_MODEL).strip()
    timeout_seconds = min(max(int(timeout), 5), 120) if timeout is not None else \
        _bounded_environment_integer("OLLAMA_CLOUD_TIMEOUT_SECONDS", _DEFAULT_CLOUD_TIMEOUT_SECONDS, 15, 120)
    max_tokens = _bounded_environment_integer(
        "OLLAMA_CLOUD_MAX_TOKENS", _DEFAULT_CLOUD_MAX_TOKENS, 256, 2048)
    reasoning_effort = _cloud_reasoning_effort()
    reasoning_disposition = reasoning_effort or "disabled_by_operator"

    def post(effort: Optional[str]) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "model": selected_model,
            "stream": False,
            "format": "json",
            "messages": [
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": json.dumps(capsule, sort_keys=True, ensure_ascii=False)},
            ],
            "options": {"temperature": 0.1, "num_predict": max_tokens},
        }
        if effort:
            payload["think"] = effort
        cloud_request = request.Request(
            f"{_CLOUD_ENDPOINT}/api/chat", data=json.dumps(payload).encode("utf-8"), method="POST",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        )
        with request.urlopen(cloud_request, timeout=timeout_seconds) as response:
            return json.loads(response.read())

    try:
        try:
            envelope = post(reasoning_effort)
        except error.HTTPError as exc:
            # A model without a reasoning control rejects `think` outright. Reissue the
            # identical capsule to the identical model without it; this is a transport
            # capability negotiation, never a redisclosure to a different model.
            if not (reasoning_effort and exc.code == 400):
                raise
            detail = _provider_error_text(exc)
            if not _REASONING_UNSUPPORTED.search(detail):
                raise
            reasoning_effort = None
            reasoning_disposition = "unsupported_by_model"
            envelope = post(None)
    except error.HTTPError as exc:
        provider_error = _provider_error_text(exc).lower()
        if "prompt is too long" in provider_error:
            reason = "request exceeded the model context window"
        elif exc.code in {401, 403}:
            reason = "credential was rejected"
        elif "model" in provider_error and ("not found" in provider_error or
                                            "unknown" in provider_error):
            reason = "configured model is unavailable"
        else:
            reason = "request was rejected"
        raise RuntimeError(f"Ollama Cloud {reason} (HTTP {exc.code})") from exc
    except TimeoutError as exc:
        raise OllamaCloudTimeoutError(timeout_seconds) from exc
    except error.URLError as exc:
        if isinstance(getattr(exc, "reason", None), TimeoutError):
            raise OllamaCloudTimeoutError(timeout_seconds) from exc
        raise RuntimeError("Ollama Cloud request failed") from exc
    except json.JSONDecodeError as exc:
        raise RuntimeError("Ollama Cloud request failed") from exc

    message = envelope.get("message") or {}
    content = str(message.get("content") or "").strip()
    try:
        report = _parse_cloud_report(content)
    except OllamaCloudReportError:
        # Only a run that actually hit the ceiling may be reported as truncated; an
        # unparseable report that stopped normally keeps its original, honest reason.
        if str(envelope.get("done_reason") or "").strip().lower() != "length":
            raise
        reasoning = str(message.get("thinking") or message.get("reasoning") or "")
        raise OllamaCloudTruncatedReportError(max_tokens, len(reasoning)) from None
    return {"model": selected_model, "reasoningEffort": reasoning_disposition,
            "report": validate_cloud_report(report, capsule)}


def ask_mistral(capsule: Dict[str, Any], *, model: Optional[str] = None,
                timeout: Optional[int] = None) -> Dict[str, Any]:
    """Transmit one explicit full-fidelity capsule to the fixed Mistral API origin.

    The capsule, system prompt, and report validation are identical to the Ollama Cloud
    path; only the transport differs. The reply is interpretive text, never evidence.
    """
    label = "Mistral"
    try:
        api_key = load_mistral_api_key()
    except (OSError, ValueError):
        raise RuntimeError("Mistral API key is unavailable") from None
    if not api_key:
        raise RuntimeError("Mistral API key is unavailable")
    selected_model = (model or os.environ.get("MISTRAL_MODEL") or _DEFAULT_MISTRAL_MODEL).strip()
    timeout_seconds = min(max(int(timeout), 5), 120) if timeout is not None else \
        _bounded_environment_integer("MISTRAL_TIMEOUT_SECONDS", _DEFAULT_CLOUD_TIMEOUT_SECONDS, 15, 120)
    max_tokens = _bounded_environment_integer(
        "MISTRAL_MAX_TOKENS", _DEFAULT_CLOUD_MAX_TOKENS, 256, 2048)
    payload = {
        "model": selected_model,
        "stream": False,
        "temperature": 0.1,
        "max_tokens": max_tokens,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": json.dumps(capsule, sort_keys=True, ensure_ascii=False)},
        ],
    }
    api_request = request.Request(
        f"{_MISTRAL_ENDPOINT}/v1/chat/completions", data=json.dumps(payload).encode("utf-8"),
        method="POST", headers={"Authorization": f"Bearer {api_key}",
                                "Content-Type": "application/json"},
    )
    try:
        with request.urlopen(api_request, timeout=timeout_seconds) as response:
            envelope = json.loads(response.read())
    except error.HTTPError as exc:
        if exc.code in {401, 403}:
            reason = "credential was rejected"
        elif exc.code == 402:
            reason = "account has no usable credit or billing (payment required)"
        elif exc.code == 429:
            reason = "rate limit or quota reached"
        elif exc.code == 404:
            reason = "configured model is unavailable"
        else:
            reason = "request was rejected"
        raise RuntimeError(f"{label} {reason} (HTTP {exc.code})") from None
    except TimeoutError as exc:
        raise OllamaCloudTimeoutError(timeout_seconds, label) from exc
    except error.URLError as exc:
        if isinstance(getattr(exc, "reason", None), TimeoutError):
            raise OllamaCloudTimeoutError(timeout_seconds, label) from exc
        raise RuntimeError(f"{label} request failed") from None
    except json.JSONDecodeError:
        raise RuntimeError(f"{label} request failed") from None

    choices = envelope.get("choices") if isinstance(envelope, dict) else None
    choice = choices[0] if isinstance(choices, list) and choices and isinstance(choices[0], dict) else {}
    content = str((choice.get("message") or {}).get("content") or "").strip()
    try:
        report = _parse_cloud_report(content)
    except OllamaCloudReportError as exc:
        if str(choice.get("finish_reason") or "").strip().lower() != "length":
            raise OllamaCloudReportError(exc.reason, label) from None
        raise OllamaCloudTruncatedReportError(
            max_tokens, 0, provider=label, budget_setting="MISTRAL_MAX_TOKENS") from None
    return {"model": selected_model, "reasoningEffort": "not_applicable",
            "report": validate_cloud_report(report, capsule)}
