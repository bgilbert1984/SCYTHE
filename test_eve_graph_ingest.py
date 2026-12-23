import unittest
import json
from unittest.mock import patch

import eve_graph_ingest
from eve_graph_ingest import (AGGREGATION_ENV, EveIngestError, _integral_text, aggregation_mode, commit_eve_events,
                              validate_eve_batch)
from graphops_graph_resolver import GraphSelectionResolver
from hypergraph_engine import HypergraphEngine


def event(event_type="flow"):
    return {"event_id": "eve-1", "type": event_type, "timestamp": "2026-08-07T01:00:00Z",
            "entities": [{"key": "src_ip", "value": "10.0.0.1"},
                         {"key": "dest_ip", "value": "8.8.8.8"},
                         {"key": "src_port", "value": "50000"},
                         {"key": "dest_port", "value": "443"},
                         {"key": "proto", "value": "tcp"}],
            "edges": ["10.0.0.1 -> 8.8.8.8"]}


class _Result:
    ok = True
    errors = []
    debug = {}


class _Bus:
    def __init__(self): self.calls = []
    def commit(self, **kwargs): self.calls.append(kwargs); return _Result()


class _DuplicateBus(_Bus):
    def commit(self, **kwargs):
        self.calls.append(kwargs)
        return type("DuplicateResult", (), {"ok": True, "errors": [],
                    "debug": {"idempotent_replay": True}})()


class _Store:
    def __init__(self, engine): self.nodes = {}; self.hyperedges = []; self.hypergraph_engine = engine


class EveGraphIngestTests(unittest.TestCase):
    def test_batch_rejects_raw_or_unknown_payload_fields(self):
        with self.assertRaisesRegex(EveIngestError, "unknown fields"):
            validate_eve_batch({"events": [{**event(), "payload": "raw"}]})
        invalid = validate_eve_batch({"events": [{**event(), "entities": [
            {"key": "src_ip", "value": "not-an-ip"},
            {"key": "dest_ip", "value": "8.8.8.8"}]}]})
        result = commit_eve_events(invalid, _Bus())
        self.assertEqual(len(result["rejected"]), 1)
        self.assertIn("valid IP", result["rejected"][0]["error"])

    def test_commit_uses_writebus_and_observed_provenance(self):
        bus = _Bus(); normalized = validate_eve_batch({"events": [event()]})
        result = commit_eve_events(normalized, bus)
        self.assertEqual(result["committed"], 1)
        self.assertEqual(len(bus.calls), 1)
        self.assertFalse(bus.calls[0]["persist"])
        self.assertTrue(bus.calls[0]["audit"])
        self.assertEqual(bus.calls[0]["graph_ops"][-1].entity_data["metadata"]["evidence_class"], "OBSERVED")

    def test_allow_listed_packet_dissections_enter_flow_labels_without_payloads(self):
        bus = _Bus(); decoded = event("tls")
        decoded["entities"].extend([
            {"key": "app_proto", "value": "tls"},
            {"key": "tls_sni", "value": "example.org"},
            {"key": "tls_version", "value": "TLS 1.3"},
        ])
        commit_eve_events(validate_eve_batch({"events": [decoded]}), bus)
        labels = bus.calls[0]["graph_ops"][-1].entity_data["labels"]
        self.assertEqual(labels["app_proto"], "tls")
        self.assertEqual(labels["tls_sni"], "example.org")
        self.assertEqual(labels["flow_type"], "TLS")
        self.assertEqual(labels["flow_type_basis"], "OBSERVED_DECODED")
        self.assertNotIn("payload", labels)

    def test_multicast_ssdp_tuple_is_display_classified_without_claiming_decoder_authority(self):
        bus = _Bus(); discovery = event()
        discovery["entities"][1] = {"key": "dest_ip", "value": "239.255.255.250"}
        discovery["entities"][3] = {"key": "dest_port", "value": "1900"}
        commit_eve_events(validate_eve_batch({"events": [discovery]}), bus)
        labels = bus.calls[0]["graph_ops"][-1].entity_data["labels"]
        self.assertEqual(labels["flow_type"], "SERVICE_DISCOVERY")
        self.assertEqual(labels["flow_type_basis"], "INFERRED_TUPLE")

    @patch.dict("os.environ", {"SCYTHE_SENSOR_LOCAL_CIDRS": "10.0.0.0/24"}, clear=False)
    def test_flow_direction_is_boundary_relative_and_tuple_provenance_is_retained(self):
        bus = _Bus()
        commit_eve_events(validate_eve_batch({"events": [event()]}), bus)
        labels = bus.calls[0]["graph_ops"][-1].entity_data["labels"]
        self.assertEqual(labels["tuple_direction"], "SOURCE_TO_DESTINATION")
        self.assertEqual(labels["tuple_direction_basis"], "OBSERVED_EVE_TUPLE")
        self.assertEqual(labels["operational_direction"], "OUTBOUND")
        self.assertEqual(labels["direction_basis"], "CONFIGURED_SENSOR_BOUNDARY")

    def test_reinforced_flow_retains_latest_decoded_summary(self):
        engine = HypergraphEngine()
        base = {"id": "flow:a", "kind": "network_flow",
                "nodes": ["host:a", "host:b"], "metadata": {"source": "eve-streamer"}}
        engine.add_edge({**base, "labels": {"app_proto": "unknown"}})
        engine.add_edge({**base, "labels": {"app_proto": "tls", "tls_sni": "example.org"}})
        edge = engine.edges["flow:a"]
        self.assertEqual(edge.labels["app_proto"], "tls")
        self.assertEqual(edge.labels["tls_sni"], "example.org")
        self.assertEqual(edge.metadata["reinforcement_count"], 2)

    def test_idempotency_is_scoped_to_the_graph_session(self):
        bus = _Bus(); normalized = validate_eve_batch({"events": [event()]})
        commit_eve_events(normalized, bus, idempotency_scope="session-42")
        self.assertEqual(bus.calls[0]["idempotency_key"], "eve:session-42:eve-1")

    def test_idempotent_replay_is_counted_without_claiming_a_second_commit(self):
        result = commit_eve_events(validate_eve_batch({"events": [event()]}), _DuplicateBus())
        self.assertEqual(result["committed"], 0)
        self.assertEqual(result["deduplicated"], 1)
        self.assertEqual(result["received"], 1)

    def test_controlled_feed_remains_synthetic(self):
        bus = _Bus(); normalized = validate_eve_batch({"events": [event("test_flow")]})
        result = commit_eve_events(normalized, bus)
        self.assertEqual(result["evidenceClasses"], ["SYNTHETIC"])

    def test_multicast_and_unspecified_addresses_are_not_typed_as_hosts(self):
        bus = _Bus(); multicast = event()
        multicast["entities"][1] = {"key": "dest_ip", "value": "ff02::1:3"}
        commit_eve_events(validate_eve_batch({"events": [multicast]}), bus)
        nodes = bus.calls[0]["graph_ops"][:2]
        self.assertEqual(nodes[1].entity_data["kind"], "network_multicast_group")
        self.assertEqual(nodes[1].entity_data["labels"]["addressClass"], "MULTICAST_GROUP")

        bus = _Bus(); unspecified = event()
        unspecified["entities"][1] = {"key": "dest_ip", "value": "0.0.0.0"}
        commit_eve_events(validate_eve_batch({"events": [unspecified]}), bus)
        self.assertEqual(bus.calls[0]["graph_ops"][1].entity_data["kind"],
                         "network_unspecified_address")

    def test_bootstrap_replay_is_observed_history_with_explicit_ingest_mode(self):
        bus = _Bus(); replay = event()
        replay["entities"].append({"key": "scythe_ingest_mode", "value": "bootstrap_replay"})
        result = commit_eve_events(validate_eve_batch({"events": [replay]}), bus)
        self.assertEqual(result["replayed"], 1)
        edge = bus.calls[0]["graph_ops"][-1].entity_data
        self.assertEqual(edge["metadata"]["ingest_mode"], "BOOTSTRAP_REPLAY")
        self.assertEqual(edge["metadata"]["evidence_class"], "OBSERVED")

    def test_selection_projection_includes_attached_eve_graph(self):
        engine = HypergraphEngine()
        metadata = {"source": "eve-streamer", "evidence_class": "OBSERVED", "observed_at": 100.0}
        engine.add_node({"id": "host:10.0.0.1", "kind": "network_host", "metadata": metadata})
        engine.add_node({"id": "host:8.8.8.8", "kind": "network_host", "metadata": metadata})
        engine.add_edge({"id": "flow:a", "kind": "network_flow",
                         "nodes": ["host:10.0.0.1", "host:8.8.8.8"], "metadata": metadata, "timestamp": 100})
        snapshot = GraphSelectionResolver(_Store(engine)).snapshot()
        self.assertEqual(snapshot["nodeCount"], 2)
        self.assertEqual(snapshot["edgeCount"], 1)
        self.assertEqual({node["evidenceClass"] for node in snapshot["nodes"]}, {"OBSERVED"})

    def test_writebus_metadata_alias_does_not_create_circular_graph_state(self):
        engine = HypergraphEngine()
        metadata = {"source": "eve-streamer", "evidence_class": "OBSERVED"}
        engine.apply_graph_event({
            "event_type": "NODE_UPDATE", "entity_id": "host:10.0.0.1",
            "entity_data": {"id": "host:10.0.0.1", "kind": "network_host",
                            "metadata": metadata, "meta": metadata},
        })
        node = engine.nodes["host:10.0.0.1"].to_dict()
        self.assertNotIn("meta", node["metadata"])
        json.dumps(node)


class _EngineBus:
    """Applies committed graph ops to a real engine the way WriteBus does (EDGE_UPDATE replaces the edge),
    with idempotency, and exposes it as `.hypergraph` like WriteBus does."""
    def __init__(self):
        self.hypergraph = HypergraphEngine(); self.seen = set(); self.commits = 0

    def commit(self, **kwargs):
        key = kwargs["idempotency_key"]
        if key in self.seen:
            return type("Dup", (), {"ok": True, "errors": [], "debug": {"idempotent_replay": True}})()
        self.seen.add(key); self.commits += 1
        for op in kwargs["graph_ops"]:
            self.hypergraph.apply_graph_event({"event_type": op.event_type, "entity_id": op.entity_id,
                                               "entity_data": op.entity_data})
        return _Result()


def flow_event(n, *, src="10.0.0.1", dst="8.8.8.8", sport=None, dport=443, proto="tcp", ts=None, kind="flow",
               pkts=(1, 0), size=(60, 0), extra=()):
    entities = [{"key": "src_ip", "value": src}, {"key": "dest_ip", "value": dst},
                {"key": "src_port", "value": str(sport if sport is not None else 40000 + n)},
                {"key": "dest_port", "value": str(dport)}, {"key": "proto", "value": proto}]
    if kind == "flow":
        entities += [{"key": "flow_pkts_toserver", "value": str(pkts[0])}, {"key": "flow_pkts_toclient", "value": str(pkts[1])},
                     {"key": "flow_bytes_toserver", "value": str(size[0])}, {"key": "flow_bytes_toclient", "value": str(size[1])}]
    entities += [{"key": k, "value": v} for k, v in extra]
    return {"event_id": f"eve-{kind}-{n}", "type": kind, "entities": entities, "edges": [],
            "timestamp": ts or f"2026-12-22T01:00:{n % 60:02d}Z"}


def run(events, bus, aggregate):
    env = {AGGREGATION_ENV: "host_pair_proto"} if aggregate else {}
    with patch.dict("os.environ", env, clear=False):
        if not aggregate:
            import os; os.environ.pop(AGGREGATION_ENV, None)
        return commit_eve_events(validate_eve_batch({"events": events}), bus)


class IntegralFormattingTests(unittest.TestCase):
    def test_scientific_notation_integers_are_restated_exactly(self):
        self.assertEqual(_integral_text("1.43437136420112e+15"), "1434371364201120")
        self.assertEqual(_integral_text("1.234567e+06"), "1234567")
        self.assertEqual(_integral_text("5E3"), "5000")

    def test_everything_else_is_left_alone(self):
        for value in ("12", "0", "1.5e+00", "2.5e-3", "1e999999", "1e21", "abc", "", " 1e3", "1e3 ", "--1e3", None, 7):
            self.assertEqual(_integral_text(value), value, value)

    def test_only_the_integral_fields_are_rewritten(self):
        from eve_graph_ingest import _entity_map
        fields = _entity_map({"entities": [{"key": "flow_id", "value": "1.43437136420112e+15"},
                                           {"key": "flow_bytes_toserver", "value": "2.5e+06"},
                                           {"key": "tls_sni", "value": "1e3"}]})
        self.assertEqual(fields["flow_id"], "1434371364201120")
        self.assertEqual(fields["flow_bytes_toserver"], "2500000")
        self.assertEqual(fields["tls_sni"], "1e3")                 # a name that merely looks numeric is untouched

    def test_the_flow_id_label_is_the_integer_suricata_wrote(self):
        bus = _Bus()
        commit_eve_events(validate_eve_batch({"events": [flow_event(1, extra=[("flow_id", "1.43437136420112e+15")])]}), bus)
        labels = bus.calls[0]["graph_ops"][-1].entity_data["labels"]
        self.assertEqual(labels["flow_id"], "1434371364201120")


class PacketAndByteLabelTests(unittest.TestCase):
    def test_packets_and_bytes_are_the_flow_totals_not_an_empty_string(self):
        bus = _Bus()
        commit_eve_events(validate_eve_batch({"events": [flow_event(1, pkts=(3, 2), size=(180, 940))]}), bus)
        labels = bus.calls[0]["graph_ops"][-1].entity_data["labels"]
        self.assertEqual((labels["packets"], labels["bytes"]), ("5", "1120"))
        self.assertEqual(labels["flow_pkts_toserver"], "3")             # the per-direction counts are still there

    def test_an_event_without_counters_leaves_them_empty_rather_than_inventing_zero(self):
        bus = _Bus()
        commit_eve_events(validate_eve_batch({"events": [flow_event(1, kind="tls")]}), bus)
        labels = bus.calls[0]["graph_ops"][-1].entity_data["labels"]
        self.assertEqual((labels["packets"], labels["bytes"]), ("", ""))


class TemporalRingIdTests(unittest.TestCase):
    def test_the_ring_follows_the_edge_the_event_lands_on(self):
        from eve_graph_ingest import temporal_ring_id
        normalised = validate_eve_batch({"events": [flow_event(1, sport=40001), flow_event(2, kind="synthetic_probe")]})
        observed, synthetic = normalised
        self.assertEqual(temporal_ring_id(observed), "flow:tcp:10.0.0.1:40001->8.8.8.8:443")
        self.assertEqual(temporal_ring_id(observed, "host_pair_proto"), "flowagg:tcp:10.0.0.1->8.8.8.8")
        self.assertTrue(temporal_ring_id(synthetic, "host_pair_proto").startswith("flow:"))   # synthetic is never folded in
        self.assertEqual(temporal_ring_id(observed, None), temporal_ring_id(observed, "bogus"))


class HostPairAggregationTests(unittest.TestCase):
    def test_the_mode_is_opt_in_and_unknown_values_are_off(self):
        self.assertIsNone(aggregation_mode({}))
        for value in ("", "off", "0", "bogus", "five_tuple", "host_pair"):
            self.assertIsNone(aggregation_mode({AGGREGATION_ENV: value}), value)
        for value in ("host_pair_proto", " HOST_PAIR_PROTO "):
            self.assertEqual(aggregation_mode({AGGREGATION_ENV: value}), "host_pair_proto")

    def test_off_by_default_keeps_one_edge_per_five_tuple(self):
        bus = _EngineBus()
        run([flow_event(n) for n in range(5)], bus, aggregate=False)
        self.assertEqual(len(bus.hypergraph.edges), 5)
        self.assertTrue(all(i.startswith("flow:tcp:") for i in bus.hypergraph.edges))

    def test_scanner_traffic_collapses_to_one_edge_with_exact_totals(self):
        bus = _EngineBus()
        events = [flow_event(n, dport=(22, 80, 443)[n % 3], pkts=(1, 0) if n % 2 else (2, 1), size=(60, 0) if n % 2 else (120, 66))
                  for n in range(200)]
        run(events, bus, aggregate=True)
        self.assertEqual(len(bus.hypergraph.edges), 1)
        edge = bus.hypergraph.edges["flowagg:tcp:10.0.0.1->8.8.8.8"]
        L = edge.labels
        self.assertEqual(edge.kind, "network_flow")
        self.assertEqual((L["flow_records"], L["events_observed"]), ("200", "200"))
        self.assertEqual(L["pkts_toserver_total"], str(100 * 1 + 100 * 2))
        self.assertEqual(L["pkts_toclient_total"], str(100 * 0 + 100 * 1))
        self.assertEqual(L["bytes_toserver_total"], str(100 * 60 + 100 * 120))
        self.assertEqual(L["bytes_toclient_total"], str(100 * 0 + 100 * 66))
        self.assertEqual((L["packets"], L["bytes"]), ("400", str(100 * 60 + 100 * (120 + 66))))
        self.assertEqual(L["flows_single_packet"], "100")
        self.assertEqual(L["flows_no_reply"], "100")
        self.assertEqual((L["dest_ports"], L["dest_ports_distinct"]), ("22,80,443", "3"))
        self.assertEqual(L["aggregation"], "HOST_PAIR_PROTO")
        self.assertEqual(len(bus.hypergraph.nodes), 2)

    def test_hosts_protocols_and_directions_stay_separate_edges(self):
        bus = _EngineBus()
        run([flow_event(1), flow_event(2, proto="udp"), flow_event(3, dst="1.1.1.1"),
             flow_event(4, src="8.8.8.8", dst="10.0.0.1")], bus, aggregate=True)
        self.assertEqual(sorted(bus.hypergraph.edges), [
            "flowagg:tcp:10.0.0.1->1.1.1.1", "flowagg:tcp:10.0.0.1->8.8.8.8",
            "flowagg:tcp:8.8.8.8->10.0.0.1", "flowagg:udp:10.0.0.1->8.8.8.8"])

    def test_only_flow_records_feed_the_counters_so_a_flow_is_not_counted_twice(self):
        bus = _EngineBus()
        run([flow_event(1, kind="tls", extra=[("app_proto", "tls"), ("tls_sni", "example.org")]),
             flow_event(2, pkts=(4, 3), size=(400, 300)),
             flow_event(3, kind="http", extra=[("http_hostname", "example.org")])], bus, aggregate=True)
        L = bus.hypergraph.edges["flowagg:tcp:10.0.0.1->8.8.8.8"].labels
        self.assertEqual((L["flow_records"], L["events_observed"], L["packets"]), ("1", "3", "7"))

    def test_a_non_flow_event_that_happens_to_carry_counters_still_does_not_feed_them(self):
        # the guard is on the event type, not on the presence of counters: another record type that repeated a
        # flow's counters would otherwise count the same flow twice
        bus = _EngineBus()
        run([flow_event(1, pkts=(4, 3), size=(400, 300)),
             flow_event(2, kind="tls", extra=[("flow_pkts_toserver", "4"), ("flow_pkts_toclient", "3"),
                                              ("flow_bytes_toserver", "400"), ("flow_bytes_toclient", "300")])],
            bus, aggregate=True)
        L = bus.hypergraph.edges["flowagg:tcp:10.0.0.1->8.8.8.8"].labels
        self.assertEqual((L["flow_records"], L["events_observed"], L["packets"], L["bytes"]), ("1", "2", "7", "700"))

    def test_the_latest_decoded_names_survive_a_later_event_that_has_none(self):
        bus = _EngineBus()
        run([flow_event(1, kind="tls", extra=[("app_proto", "tls"), ("tls_sni", "example.org")]),
             flow_event(2)], bus, aggregate=True)                 # EDGE_UPDATE replaces the edge: carried by the ingest
        L = bus.hypergraph.edges["flowagg:tcp:10.0.0.1->8.8.8.8"].labels
        self.assertEqual((L["tls_sni"], L["app_proto"]), ("example.org", "tls"))
        self.assertNotIn("flow_id", L); self.assertNotIn("flow_pkts_toserver", L)      # per-flow labels are not carried

    def test_the_port_list_is_bounded_and_says_when_it_was_cut(self):
        bus = _EngineBus()
        with patch.object(eve_graph_ingest, "MAX_AGGREGATE_PORTS", 3):
            run([flow_event(n, dport=1000 + n) for n in range(10)], bus, aggregate=True)
        L = bus.hypergraph.edges["flowagg:tcp:10.0.0.1->8.8.8.8"].labels
        self.assertEqual((L["dest_ports"], L["dest_ports_distinct"], L["dest_ports_truncated"]), ("1000,1001,1002", "3", "true"))
        self.assertEqual(L["flow_records"], "10")                  # the counters are not bounded, only the port list

    def test_a_replayed_event_is_not_counted_twice(self):
        bus = _EngineBus()
        run([flow_event(1)], bus, aggregate=True)
        again = run([flow_event(1)], bus, aggregate=True)
        self.assertEqual(again["deduplicated"], 1)
        self.assertEqual(bus.hypergraph.edges["flowagg:tcp:10.0.0.1->8.8.8.8"].labels["flow_records"], "1")

    def test_first_and_last_seen_follow_the_event_time_not_the_arrival_order(self):
        bus = _EngineBus()
        run([flow_event(1, ts="2026-12-22T01:00:30Z"), flow_event(2, ts="2026-12-22T01:00:10Z"),
             flow_event(3, ts="2026-12-22T01:00:50Z"), flow_event(4, ts="2026-12-22T01:00:20Z")], bus, aggregate=True)
        L = bus.hypergraph.edges["flowagg:tcp:10.0.0.1->8.8.8.8"].labels
        self.assertEqual((L["first_seen_at"], L["last_seen_at"]), ("2026-12-22T01:00:10Z", "2026-12-22T01:00:50Z"))

    def test_icmp_has_no_ports_and_synthetic_events_are_never_folded_into_observed_ones(self):
        bus = _EngineBus()
        run([flow_event(1, proto="icmp", dport=0), flow_event(2), flow_event(3, kind="synthetic_probe")], bus, aggregate=True)
        self.assertEqual(bus.hypergraph.edges["flowagg:icmp:10.0.0.1->8.8.8.8"].labels["dest_ports"], "")
        self.assertEqual(bus.hypergraph.edges["flowagg:tcp:10.0.0.1->8.8.8.8"].labels["events_observed"], "1")
        synthetic = [i for i in bus.hypergraph.edges if i.startswith("flow:")]
        self.assertEqual(len(synthetic), 1)                        # the synthetic one keeps its own five-tuple edge
        self.assertEqual(bus.hypergraph.edges[synthetic[0]].metadata["evidence_class"], "SYNTHETIC")

    def test_a_bus_without_an_engine_still_commits(self):
        bus = _Bus()
        result = run([flow_event(1)], bus, aggregate=True)
        self.assertEqual(result["committed"], 1)
        self.assertEqual(bus.calls[0]["graph_ops"][-1].entity_id, "flowagg:tcp:10.0.0.1->8.8.8.8")


if __name__ == "__main__":
    unittest.main()
