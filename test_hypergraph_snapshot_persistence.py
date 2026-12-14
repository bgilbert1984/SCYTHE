import io
import json
import os
import tempfile
import unittest

from hypergraph_engine import (SNAPSHOT_BASE_INTERVAL_S, SNAPSHOT_FORCED_REFRESH_S,
                               SNAPSHOT_MAX_INTERVAL_S, HypergraphEngine, snapshot_is_unchanged,
                               snapshot_pause_seconds)


def populated(nodes=12, edges=20):
    engine = HypergraphEngine()
    for i in range(nodes):
        engine.add_node({"id": f"host:10.0.0.{i}", "kind": "network_host",
                         "labels": {"ip": f"10.0.0.{i}", "note": "café ünïcode ☃"}})
    for i in range(edges):
        engine.add_edge({"id": f"edge:{i}", "kind": "network_flow",
                         "nodes": [f"host:10.0.0.{i % nodes}", f"host:10.0.0.{(i + 1) % nodes}"],
                         "weight": 1.0 + i / 7, "labels": {"proto": "tcp"}})
    return engine


class ChunkedWriterTests(unittest.TestCase):
    def encode(self, dump, chunk):
        buffer = io.StringIO()
        HypergraphEngine._write_json_chunked(buffer, dump, chunk)
        return buffer.getvalue()

    def test_output_is_byte_identical_to_json_dump_for_every_chunk_size(self):
        dump = populated().snapshot()
        dump["traces"] = [{"id": "t1", "x": None, "y": [1, 2.5, True]}]
        dump["trace_id"] = "abc"
        reference = json.dumps(dump)
        for chunk in (1, 2, 3, 7, 250, 10_000):
            self.assertEqual(self.encode(dump, chunk), reference, chunk)

    def test_empty_lists_scalars_and_nested_values_are_identical(self):
        for dump in ({"nodes": [], "edges": [], "ts": 1.5},
                     {"nodes": [{"a": [1, [2, 3], {"b": "ü"}]}], "edges": [], "ts": 0},
                     {"ts": 1, "nodes": [1, 2, 3, 4, 5]},
                     {}):
            for chunk in (1, 2, 250):
                self.assertEqual(self.encode(dump, chunk), json.dumps(dump), (dump, chunk))

    def test_a_written_snapshot_loads_back_into_an_engine(self):
        engine = populated()
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "hypergraph_snapshot.json")
            HypergraphEngine.write_snapshot_dump(path, engine.snapshot())
            self.assertFalse(os.path.exists(path + ".tmp"))
            restored = HypergraphEngine()
            self.assertTrue(restored.load_snapshot(path))
            self.assertEqual(sorted(restored.nodes), sorted(engine.nodes))
            self.assertEqual(sorted(restored.edges), sorted(engine.edges))

    def test_an_empty_graph_still_cannot_replace_a_populated_snapshot(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "hypergraph_snapshot.json")
            HypergraphEngine.write_snapshot_dump(path, populated(40, 80).snapshot())
            size = os.path.getsize(path)
            HypergraphEngine.write_snapshot_dump(path, {"nodes": [], "edges": [], "ts": 1})
            self.assertEqual(os.path.getsize(path), size)


class MutationCounterTests(unittest.TestCase):
    def test_every_structural_mutator_bumps_the_counter_and_reads_do_not(self):
        engine = HypergraphEngine()
        self.assertEqual(engine.mutation_seq, 0)
        steps = [
            lambda: engine.add_node({"id": "host:a", "kind": "network_host"}),
            lambda: engine.add_node({"id": "host:b", "kind": "network_host"}),
            lambda: engine.add_edge({"id": "e1", "kind": "network_flow", "nodes": ["host:a", "host:b"]}),
            lambda: engine.update_node("host:a", labels={"x": "1"}),
            lambda: engine.remove_edge("e1"),
            lambda: engine.remove_node("host:b"),
        ]
        seen = 0
        for step in steps:
            before = engine.mutation_seq
            step()
            self.assertGreater(engine.mutation_seq, before)
            seen = engine.mutation_seq
        for read in (engine.snapshot, lambda: engine.get_node("host:a"), lambda: list(engine.nodes)):
            read()
        self.assertEqual(engine.mutation_seq, seen)


class SnapshotPolicyTests(unittest.TestCase):
    def test_pause_is_at_least_the_base_interval_and_scales_with_a_slow_write(self):
        self.assertEqual(snapshot_pause_seconds(0.0), SNAPSHOT_BASE_INTERVAL_S)
        self.assertEqual(snapshot_pause_seconds(5.0), SNAPSHOT_BASE_INTERVAL_S)
        self.assertEqual(snapshot_pause_seconds(90.0), 270.0)          # the 93 s writes seen on 2026-12-13
        self.assertEqual(snapshot_pause_seconds(10_000.0), SNAPSHOT_MAX_INTERVAL_S)
        self.assertEqual(snapshot_pause_seconds(-5.0), SNAPSHOT_BASE_INTERVAL_S)
        for elapsed in (1, 20, 90, 150):
            self.assertLessEqual(elapsed / (elapsed + snapshot_pause_seconds(elapsed)), 0.25 + 1e-9)

    def test_an_unchanged_graph_is_skipped_but_never_for_longer_than_the_forced_refresh(self):
        self.assertTrue(snapshot_is_unchanged(7, 7, 30.0, True))
        self.assertFalse(snapshot_is_unchanged(8, 7, 30.0, True))                       # changed
        self.assertFalse(snapshot_is_unchanged(7, 7, SNAPSHOT_FORCED_REFRESH_S, True))  # forced refresh
        self.assertFalse(snapshot_is_unchanged(7, 7, 30.0, False))                      # file is missing
        self.assertFalse(snapshot_is_unchanged(7, None, 30.0, True))                    # nothing written yet
        self.assertFalse(snapshot_is_unchanged(None, None, 30.0, True))                 # no counter available
        self.assertFalse(snapshot_is_unchanged(7, 7, -1.0, True))                       # clock went backwards


if __name__ == "__main__":
    unittest.main()
