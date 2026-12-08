import copy
import importlib.util
import os
import unittest

_spec = importlib.util.spec_from_file_location(
    "enrich_snapshot_geo", os.path.join(os.path.dirname(__file__), "scripts", "enrich_snapshot_geo.py"))
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)


def host(ip):
    return {"id": f"host:{ip}", "kind": "network_host", "labels": {"ip": ip}, "metadata": {}}


class EnrichSnapshotGeoTests(unittest.TestCase):
    def setUp(self):
        self.snap = {"nodes": [host("8.8.8.8"), host("192.168.1.5"),
                               {"id": "flow:x", "kind": "network_flow", "labels": {}}],
                     "edges": [{"id": "e", "kind": "network_flow", "nodes": ["host:8.8.8.8", "host:192.168.1.5"]}],
                     "ts": 1.0}

    def test_input_unmodified_and_edges_kept(self):
        before = copy.deepcopy(self.snap)
        out, _ = mod.enrich_snapshot(self.snap)
        self.assertEqual(self.snap, before)
        self.assertEqual(out["edges"], before["edges"])
        self.assertEqual(len(out["nodes"]), 3)

    def test_private_host_gets_no_geo_and_estimates_are_inferred(self):
        out, stats = mod.enrich_snapshot(self.snap)
        by_id = {n["id"]: n for n in out["nodes"]}
        self.assertNotIn("geo", (by_id["host:192.168.1.5"].get("enrichment") or {}))
        geo = (by_id["host:8.8.8.8"].get("enrichment") or {}).get("geo")
        if geo:  # database coverage may vary; when present it must be labelled an estimate
            self.assertEqual(geo["evidenceClass"], "INFERRED")
            self.assertEqual(geo["authority"], "GEOIP_ESTIMATE")
        self.assertEqual(stats["nodes"], 3)
        self.assertNotIn("enrichment", by_id["flow:x"])


if __name__ == "__main__":
    unittest.main()
