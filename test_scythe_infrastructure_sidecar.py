import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "scripts"))
import capture_infrastructure_sidecar as cap  # noqa: E402

GOOD = json.dumps({"schemaVersion": "graphops.infrastructure.v1", "status": "ok", "graphRevision": "graph-abc", "capturedAt": 1.5,
                   "domains": [], "sourceFreshness": {"liveGraphCapturedAt": 1.5}}, ensure_ascii=False)


class SidecarTests(unittest.TestCase):
    def test_envelope_keeps_exact_text_and_its_hash(self):
        env = cap.build_envelope(GOOD, 200, {"node_limit": 500}, fetched_at="2026-12-10T00:00:00Z")
        self.assertEqual(env["responseText"], GOOD)
        self.assertEqual(env["acquisition"]["responseSha256"], cap.sha256_text(GOOD))
        self.assertEqual(env["lens"]["graphRevision"], "graph-abc")
        self.assertEqual(cap.validate_envelope(env), [])

    def test_non_200_or_wrong_schema_or_error_status_is_refused(self):
        with self.assertRaises(ValueError):
            cap.build_envelope(GOOD, 502, {})
        with self.assertRaises(ValueError):
            cap.build_envelope(json.dumps({"schemaVersion": "other"}), 200, {})
        with self.assertRaises(ValueError):
            cap.build_envelope(json.dumps({"schemaVersion": "graphops.infrastructure.v1", "status": "error"}), 200, {})
        with self.assertRaises(ValueError):
            cap.build_envelope("not json", 200, {})

    def test_tampered_text_is_detected(self):
        env = cap.build_envelope(GOOD, 200, {})
        env["responseText"] = GOOD.replace("graph-abc", "graph-xyz")
        self.assertTrue(any("sha256" in p.lower() for p in cap.validate_envelope(env)))
        env2 = cap.build_envelope(GOOD, 200, {})
        env2["acquisition"]["responseBytes"] = 1
        self.assertTrue(any("bytes" in p.lower() for p in cap.validate_envelope(env2)))
        self.assertEqual(cap.validate_envelope({"schema": "x"}), ["schema is not " + cap.SCHEMA])

    def test_query_window_is_bounded_like_the_endpoint(self):
        self.assertEqual(cap.build_query(), {"node_limit": 500, "edge_limit": 1000})
        self.assertEqual(cap.build_query(focus_id="host:1", since=10, until=20)["since"], 10)
        with self.assertRaises(ValueError):
            cap.build_query(since=20, until=10)
        with self.assertRaises(ValueError):
            cap.build_query(since=0, until=700000)

    def test_envelope_records_no_host_or_credential(self):
        env = cap.build_envelope(GOOD, 200, {"node_limit": 500})
        blob = json.dumps({k: v for k, v in env.items() if k != "responseText"})
        for needle in ("127.0.0.1", "token", "dedirock", "scythe-"):
            self.assertNotIn(needle, blob.lower())
        self.assertIn("PeeringDB", env["acquisition"]["hostSideEffect"])


if __name__ == "__main__":
    unittest.main()
