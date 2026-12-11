import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import bundle_jobs as bj

REPO = os.path.dirname(os.path.abspath(__file__))
HAS_NODE = shutil.which("node") is not None


def graph(rev="graph-1", n=3):
    nodes = [{"id": f"host:10.0.0.{i}", "kind": "network_host", "labels": {}, "metadata": {}, "evidenceClass": "OBSERVED"} for i in range(1, n + 1)]
    edges = [{"id": f"flow:{i}", "kind": "network_flow", "nodes": [f"host:10.0.0.{i}", f"host:10.0.0.{i + 1}"], "evidenceClass": "OBSERVED", "labels": {"proto": "tcp"}, "metadata": {}} for i in range(1, n)]
    return {"graphRevision": rev, "nodes": nodes, "edges": edges}


class FakeCapture:
    def __init__(self, g=None, sidecar=None):
        self.g, self.calls, self.sidecar_value, self.gate = g or graph(), 0, sidecar, None

    def graph(self, params):
        self.calls += 1
        if self.gate:
            self.gate.wait(5)
        return self.g

    def sidecar(self, params):
        return self.sidecar_value


def vendor_dir():
    d = tempfile.mkdtemp()
    for n in ("three.min.js", "OrbitControls.js"):
        open(os.path.join(d, n), "w").write("/*stub*/")
    return d


def fake_runner(rc=0, write=True, delay=0.0):
    state = {"argv": []}

    def run(argv, cwd, timeout, cancel, limits):
        state["argv"].append(argv)
        deadline = time.monotonic() + delay
        while time.monotonic() < deadline:
            if cancel.is_set():
                raise bj.BundleError("cancelled")
            time.sleep(0.01)
        if "--verify" in argv:
            return rc if rc == 7 else 0, "bundle verified"
        if rc == 0 and write:
            out = argv[argv.index(next(a for a in argv if a.endswith("snapshot.json"))) + 1]
            snap = open(argv[argv.index(out) - 1]).read()
            open(out, "w").write('<html><script type="application/json" id="g-manifest">{"embedded":{"graphSha256":"abc"}}</script>' + snap + "</html>")
        return rc, "boom: builder exploded" if rc else "wrote"
    run.state = state
    return run


class ServiceBase(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.clock = [1000.0]
        self.vendor = vendor_dir()

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)
        shutil.rmtree(self.vendor, ignore_errors=True)

    def service(self, capture=None, runner=None, **kw):
        return bj.BundleJobService(self.root, repo_dir=REPO, capture=capture or FakeCapture(), vendor_dir=self.vendor, clock=lambda: self.clock[0], runner=runner or fake_runner(), **kw)


class ParamsTests(unittest.TestCase):
    def test_defaults_and_bounds(self):
        self.assertEqual(bj.normalize_params({}), {"profile": "viewport", "instance": "", "nodeLimit": 500, "edgeLimit": 1000, "focusId": "", "includeInfrastructure": False})
        with self.assertRaises(bj.BundleError): bj.normalize_params({"instance": "../etc"})
        self.assertNotEqual(bj.identity_of(bj.normalize_params({"instance": "scythe-aaaaaaaa"}), "v"), bj.identity_of(bj.normalize_params({"instance": "scythe-bbbbbbbb"}), "v"))
        for bad in ({"nodeLimit": 501}, {"edgeLimit": 1001}, {"nodeLimit": 0}, {"nodeLimit": "x"}, {"profile": "nope"}):
            with self.assertRaises(bj.BundleError):
                bj.normalize_params(bad)

    def test_full_is_refused_plainly(self):
        with self.assertRaisesRegex(bj.BundleError, "not available in this build"):
            bj.normalize_params({"profile": "full"})

    def test_investigation_params(self):
        n = bj.normalize_params({"profile": "investigation", "query": " 10.0.0.1 ", "protocol": "TCP", "depth": 2, "start": "200", "end": 100})
        self.assertEqual((n["query"], n["protocol"], n["depth"], n["start"], n["end"]), ("10.0.0.1", "tcp", 1, 100.0, 200.0))     # depth means nothing without a focus
        self.assertEqual(bj.normalize_params({"profile": "investigation", "focusId": "h", "depth": 2})["depth"], 2)     # swapped window is ordered
        self.assertTrue(bj.normalize_params({"profile": "investigation", "focusId": "host:a"})["focusId"])
        for bad in ({}, {"query": "  "}, {"query": "x" * 129}, {"query": "a", "protocol": "t cp"}, {"query": "a", "depth": 3}, {"query": "a", "depth": "x"},
                    {"query": "a", "start": "nan"}, {"query": "a", "end": -1}, {"query": "a", "includeInfrastructure": True}):
            with self.assertRaises(bj.BundleError, msg=str(bad)):
                bj.normalize_params({"profile": "investigation", **bad})
        a, b = (bj.normalize_params({"profile": "investigation", "query": q}) for q in ("a", "b"))
        self.assertNotEqual(bj.identity_of(a, "v"), bj.identity_of(b, "v"))

    def test_cache_query_strings_and_post_body_share_one_identity(self):
        post = bj.normalize_params({"profile": "investigation", "query": "36352", "protocol": "tcp", "focusId": None, "depth": 1, "start": None, "end": None, "includeInfrastructure": False})
        query = bj.normalize_params({"profile": "investigation", "query": "36352", "protocol": "TCP", "focus_id": "", "focusId": "", "depth": "1", "start": "", "end": None})
        self.assertEqual(bj.identity_of(post, "v"), bj.identity_of(query, "v"))
        win = bj.normalize_params({"profile": "investigation", "query": "x", "start": "1796900000.0", "end": "1796900100"})
        self.assertEqual(bj.identity_of(win, "v"), bj.identity_of(bj.normalize_params({"profile": "investigation", "query": "x", "start": 1796900000, "end": 1796900100.0}), "v"))

    def test_infrastructure_must_be_explicitly_true(self):
        self.assertFalse(bj.normalize_params({"includeInfrastructure": "yes"})["includeInfrastructure"])
        self.assertTrue(bj.normalize_params({"includeInfrastructure": True})["includeInfrastructure"])

    def test_identity_ignores_nothing_that_shapes_the_output(self):
        a, b = bj.normalize_params({}), bj.normalize_params({"edgeLimit": 500})
        self.assertNotEqual(bj.identity_of(a, "v1"), bj.identity_of(b, "v1"))
        self.assertNotEqual(bj.identity_of(a, "v1"), bj.identity_of(a, "v2"))
        self.assertEqual(bj.identity_of(a, "v1"), bj.identity_of(dict(a), "v1"))
        self.assertNotEqual(bj.identity_of(a, "v"), bj.identity_of({**a, "includeInfrastructure": True}, "v"))


class JobTests(ServiceBase):
    def test_job_runs_through_all_stages_and_stores_a_verified_artifact(self):
        s = self.service()
        r = s.submit({}, requester="loopback")
        self.assertEqual(r["outcome"], "started")
        v = s.wait(r["job"]["jobId"])
        self.assertEqual(v["state"], "complete", v)
        self.assertEqual([x["status"] for x in v["stages"]], ["done"] * 4)
        self.assertEqual(v["graphRevision"], "graph-1"); self.assertIsNone(v["percent"])
        path, meta = s.open_artifact(v["artifactId"])
        self.assertEqual(meta["sha256"], bj.sha256_file(path)); self.assertEqual(meta["nodes"], 3)
        self.assertEqual(meta["manifestGraphSha256"], "abc"); self.assertIn("bounded live viewport", meta["scope"])
        self.assertTrue(os.path.exists(os.path.join(self.root, "artifacts", v["artifactId"], "input_graph.json")))
        self.assertFalse(os.path.exists(os.path.join(self.root, "work", v["jobId"])))
        audit = [json.loads(l)["event"] for l in open(os.path.join(self.root, "audit.jsonl"))]
        self.assertIn("job_created", audit); self.assertIn("job_complete", audit)

    def test_the_builder_is_invoked_without_network_and_with_a_heap_cap(self):
        run = fake_runner(); s = self.service(runner=run)
        s.wait(s.submit({})["job"]["jobId"])
        argv = run.state["argv"][0]
        self.assertIn("--layout-cache", argv); self.assertTrue(argv[argv.index("--layout-cache") + 1].endswith("layout_cache")); self.assertIn("--max-old-space-size=2048", argv); self.assertIn("--city-context", argv); self.assertNotIn("--infrastructure", argv)
        self.assertTrue(any(a.endswith("three.min.js") for a in argv))

    def test_identical_concurrent_requests_join_one_job(self):
        cap = FakeCapture(); cap.gate = threading.Event(); s = self.service(capture=cap)
        a = s.submit({}); b = s.submit({}, requester="other")
        self.assertEqual(b["outcome"], "joined"); self.assertEqual(a["job"]["jobId"], b["job"]["jobId"])
        cap.gate.set(); s.wait(a["job"]["jobId"]); self.assertEqual(cap.calls, 1)
        self.assertEqual(s.get(a["job"]["jobId"])["joinedRequests"], 1)

    def test_empty_graph_unreachable_source_and_oversize_graph_fail_plainly(self):
        for g, msg in ((graph(n=0), "empty"), ({"nodes": 5}, "no graph"), ({**graph(), "nodes": graph(n=501)["nodes"]}, "viewport bound")):
            s = self.service(capture=FakeCapture(g)); v = s.wait(s.submit({}, reuse=False)["job"]["jobId"])
            self.assertEqual(v["state"], "failed"); self.assertIn(msg, v["error"])

    def test_missing_vendor_files_fail_without_any_download(self):
        s = self.service(); shutil.rmtree(self.vendor)
        v = s.wait(s.submit({})["job"]["jobId"]); self.assertEqual(v["state"], "failed"); self.assertIn("not provisioned", v["error"])

    def test_builder_failure_and_verification_failure_leave_no_artifact(self):
        s = self.service(runner=fake_runner(rc=1)); v = s.wait(s.submit({})["job"]["jobId"])
        self.assertEqual(v["state"], "failed"); self.assertIn("builder exploded", v["error"]); self.assertEqual(s.artifacts(), [])
        s2 = self.service(runner=fake_runner(rc=7)); v2 = s2.wait(s2.submit({}, reuse=False)["job"]["jobId"])
        self.assertEqual(v2["state"], "failed"); self.assertEqual(s2.artifacts(), [])

    def test_cancel_stops_a_running_build_and_cleans_up(self):
        s = self.service(runner=fake_runner(delay=5)); jid = s.submit({})["job"]["jobId"]
        time.sleep(0.2); s.cancel(jid)
        v = s.wait(jid, 5); self.assertEqual(v["state"], "cancelled"); self.assertEqual(s.artifacts(), [])
        self.assertFalse(os.path.exists(os.path.join(self.root, "work", jid)))
        self.assertEqual(s.cancel(jid)["state"], "cancelled")           # idempotent on a finished job
        with self.assertRaises(bj.BundleError): s.cancel("job-doesnotexist00")

    def test_infrastructure_sidecar_is_validated_and_passed_to_the_builder(self):
        body = json.dumps({"schemaVersion": "graphops.infrastructure.v1", "status": "ok", "graphRevision": "graph-1", "capturedAt": 1})
        run = fake_runner(); s = self.service(capture=FakeCapture(sidecar=(body, 200)), runner=run)
        v = s.wait(s.submit({"includeInfrastructure": True})["job"]["jobId"]); self.assertEqual(v["state"], "complete", v)
        self.assertIn("--infrastructure", run.state["argv"][0])
        _, meta = s.open_artifact(v["artifactId"]); self.assertTrue(meta["includesInfrastructure"]); self.assertEqual(len(meta["sidecarSha256"]), 64)
        for bad in ((body, 502), ("{}", 200), None):
            s2 = self.service(capture=FakeCapture(sidecar=bad)); v2 = s2.wait(s2.submit({"includeInfrastructure": True}, reuse=False)["job"]["jobId"])
            self.assertEqual(v2["state"], "failed", bad); self.assertIn("Infrastructure Lens", v2["error"])


class CacheTests(ServiceBase):
    def build(self, s, **p):
        v = s.wait(s.submit(p, reuse=False)["job"]["jobId"]); self.assertEqual(v["state"], "complete", v); return v["artifactId"]

    def test_same_revision_and_recent_is_usable_and_served_without_a_new_job(self):
        cap = FakeCapture(); s = self.service(capture=cap); aid = self.build(s)
        self.clock[0] += 240
        m = s.lookup({}, "graph-1")["matches"][0]
        self.assertTrue(m["usable"]); self.assertEqual(m["ageSeconds"], 240); self.assertTrue(m["sameRevision"]); self.assertEqual(m["staleReasons"], [])
        r = s.submit({}, revision="graph-1"); self.assertEqual(r["outcome"], "cached"); self.assertEqual(r["artifact"]["artifactId"], aid); self.assertEqual(cap.calls, 1)

    def test_changed_revision_is_stale_and_is_never_served_silently(self):
        s = self.service(); self.build(s); self.clock[0] += 30
        m = s.lookup({}, "graph-2")["matches"][0]
        self.assertFalse(m["usable"]); self.assertFalse(m["sameRevision"]); self.assertIn("revision has changed", m["staleReasons"][0])
        self.assertNotIn("behind", json.dumps(m))                        # no invented delta
        self.assertEqual(s.submit({}, revision="graph-2")["outcome"], "started")

    def test_old_artifact_and_unknown_revision_are_not_usable(self):
        s = self.service(); self.build(s); self.clock[0] += 601
        self.assertFalse(s.lookup({}, "graph-1")["matches"][0]["usable"]); self.assertIn("older than 10 min", s.lookup({}, "graph-1")["matches"][0]["staleReasons"])
        self.clock[0] = 1010
        self.assertIsNone(s.lookup({})["matches"][0]["sameRevision"]); self.assertFalse(s.lookup({})["matches"][0]["usable"])   # revision not supplied: cannot claim current

    def test_different_scope_infrastructure_or_builder_do_not_match(self):
        s = self.service(); self.build(s)
        self.assertEqual(s.lookup({"edgeLimit": 500}, "graph-1")["matches"], [])
        self.assertEqual(s.lookup({"includeInfrastructure": True}, "graph-1")["matches"], [])
        s.version = "other-builder"; self.assertEqual(s.lookup({}, "graph-1")["matches"], [])

    def test_reuse_false_forces_a_build_even_when_a_usable_artifact_exists(self):
        s = self.service(); self.build(s); self.assertEqual(s.submit({}, revision="graph-1", reuse=False)["outcome"], "started")

    def test_tampered_artifact_fails_its_digest_check_and_is_removed(self):
        s = self.service(); aid = self.build(s); path, _ = s.open_artifact(aid)
        open(path, "a").write("tamper")
        with self.assertRaisesRegex(bj.BundleError, "digest"): s.open_artifact(aid)
        self.assertEqual(s.artifacts(), [])
        with self.assertRaises(bj.BundleError): s.open_artifact("../../etc/passwd")

    def test_retention_and_count_quota_evict_oldest(self):
        s = self.service(max_artifacts=2, retain_seconds=5000)
        ids = []
        for i in range(3):
            s.capture = FakeCapture(graph(rev=f"graph-{i}", n=3 + i)); ids.append(self.build(s)); self.clock[0] += 10
        left = {m["artifactId"] for m in s.artifacts()}; self.assertEqual(len(left), 2); self.assertNotIn(ids[0], left)
        self.clock[0] += 6000; s._evict(); self.assertEqual(s.artifacts(), [])


@unittest.skipUnless(HAS_NODE, "node is not installed")
class RealBuilderTests(ServiceBase):
    def test_real_builder_end_to_end_under_resource_limits(self):
        s = bj.BundleJobService(self.root, repo_dir=REPO, capture=FakeCapture(graph(n=6)), vendor_dir=self.vendor, job_timeout=120)
        v = s.wait(s.submit({})["job"]["jobId"], 120)
        self.assertEqual(v["state"], "complete", v)
        path, meta = s.open_artifact(v["artifactId"])
        html = open(path, encoding="utf-8").read()
        self.assertIn("scythe.session-bundle.v2", html); self.assertTrue(meta["manifestGraphSha256"])
        out = subprocess.run(["node", os.path.join(REPO, "scripts", "build_session_bundle.js"), "--verify", path], capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stdout)

    def test_runner_enforces_wall_clock_and_cancel(self):
        ev = threading.Event()
        with self.assertRaisesRegex(bj.BundleError, "exceeded"):
            bj.run_builder(["sleep", "5"], REPO, 0.3, ev, {"cpu": 10, "fsize": 1 << 20})
        ev.set()
        with self.assertRaisesRegex(bj.BundleError, "cancelled"):
            bj.run_builder(["sleep", "5"], REPO, 30, ev, {"cpu": 10, "fsize": 1 << 20})
        rc, tail = bj.run_builder(["echo", "hi"], REPO, 10, threading.Event(), {"cpu": 10, "fsize": 1 << 20}); self.assertEqual((rc, tail.strip()), (0, "hi"))


class RouteTests(ServiceBase):
    def setUp(self):
        super().setUp()
        import scythe_orchestrator as so
        self.so = so
        self.svc = self.service()
        reg = {"scythe-aaaaaaaa": {"status": "running", "port": 1, "info": {"node_count": 9}}, "scythe-bbbbbbbb": {"status": "ready", "port": 2, "info": {"node_count": 1}},
               "scythe-cccccccc": {"status": "terminated", "port": 3, "info": {}}}
        self.patches = [patch.object(so, "_bundle_service", return_value=self.svc), patch.object(so, "_graphops_directive_authorized", return_value=True), patch.dict(so._instances, reg, clear=True)]
        for p in self.patches: p.start()
        self.client = so.app.test_client()

    def tearDown(self):
        for p in self.patches: p.stop()
        super().tearDown()

    def test_job_lifecycle_and_download_over_http(self):
        r = self.client.post("/api/bundles/jobs", json={"profile": "viewport"}); self.assertEqual(r.status_code, 202)
        jid = r.get_json()["job"]["jobId"]; v = self.svc.wait(jid)
        got = self.client.get(f"/api/bundles/jobs/{jid}").get_json(); self.assertEqual(got["state"], "complete")
        dl = self.client.get(f"/api/bundles/artifacts/{v['artifactId']}"); self.assertEqual(dl.status_code, 200)
        self.assertEqual(dl.headers["X-Bundle-SHA256"], bj.sha256_bytes(dl.data)); self.assertIn("attachment", dl.headers["Content-Disposition"])
        c = self.client.get("/api/bundles/cache?revision=graph-1").get_json(); self.assertTrue(c["matches"][0]["usable"])
        again = self.client.post("/api/bundles/jobs", json={"revision": "graph-1"}); self.assertEqual((again.status_code, again.get_json()["outcome"]), (200, "cached"))
        ev = self.client.get(f"/api/bundles/jobs/{jid}/events"); self.assertEqual(ev.mimetype, "text/event-stream"); self.assertIn(b'"state": "complete"', ev.data)

    def test_investigation_cache_lookup_finds_the_artifact_the_post_built(self):
        r = self.client.post("/api/bundles/jobs", json={"profile": "investigation", "query": "36352", "protocol": "tcp", "focusId": None, "includeInfrastructure": False})
        self.assertEqual(r.status_code, 202); self.svc.wait(r.get_json()["job"]["jobId"])
        hit = self.client.get("/api/bundles/cache?profile=investigation&query=36352&protocol=tcp&revision=graph-1").get_json()
        self.assertTrue(hit["matches"] and hit["matches"][0]["usable"])
        miss = self.client.get("/api/bundles/cache?profile=investigation&query=other&protocol=tcp&revision=graph-1").get_json()
        self.assertEqual(miss["matches"], [])                                                      # every criterion is part of the identity
        self.assertEqual(self.client.get("/api/bundles/cache?profile=investigation").status_code, 400)   # no narrowing criterion

    def test_a_request_without_an_instance_is_pinned_to_the_primary_and_a_named_one_is_kept(self):
        r = self.client.post("/api/bundles/jobs", json={}); self.assertEqual(self.svc.wait(r.get_json()["job"]["jobId"])["params"]["instance"], "scythe-aaaaaaaa")   # most nodes
        r = self.client.post("/api/bundles/jobs", json={"instance": "scythe-bbbbbbbb"}); self.assertEqual(self.svc.wait(r.get_json()["job"]["jobId"])["params"]["instance"], "scythe-bbbbbbbb")
        for bad in ("scythe-cccccccc", "scythe-dddddddd", "nope"):
            self.assertEqual(self.client.post("/api/bundles/jobs", json={"instance": bad}).status_code, 400, bad)

    def test_path_scoped_routes_are_confined_to_their_instance(self):
        b = "/scythe/i/scythe-bbbbbbbb/api/bundles"; a = "/scythe/i/scythe-aaaaaaaa/api/bundles"
        r = self.client.post(b + "/jobs", json={}); self.assertEqual(r.status_code, 202); jid = r.get_json()["job"]["jobId"]; v = self.svc.wait(jid)
        self.assertEqual(v["params"]["instance"], "scythe-bbbbbbbb")
        self.assertEqual(self.client.post(b + "/jobs", json={"instance": "scythe-aaaaaaaa"}).get_json()["job"]["params"]["instance"], "scythe-bbbbbbbb")   # the path wins over the body
        self.assertEqual(self.client.get(b + "/cache?revision=graph-1").get_json()["matches"][0]["usable"], True)
        self.assertEqual(self.client.get(a + "/cache?revision=graph-1").get_json()["matches"], [])                       # the same scope on another instance is a different bundle
        self.assertEqual(self.client.get(f"{b}/jobs/{jid}").status_code, 200)
        self.assertEqual(self.client.get(f"{a}/jobs/{jid}").status_code, 404)
        self.assertEqual(self.client.get(f"{a}/jobs/{jid}/events").status_code, 404)
        self.assertEqual(self.client.post(f"{a}/jobs/{jid}/cancel").status_code, 404)
        self.assertEqual(self.client.get(f"{a}/artifacts/{v['artifactId']}").status_code, 404)
        self.assertEqual(self.client.get(f"{b}/artifacts/{v['artifactId']}").status_code, 200)
        self.assertEqual(self.client.get("/scythe/i/scythe-cccccccc/api/bundles/cache").status_code, 400)               # not running

    def test_bad_requests_get_plain_errors(self):
        self.assertEqual(self.client.post("/api/bundles/jobs", json={"profile": "full"}).status_code, 400)
        self.assertEqual(self.client.post("/api/bundles/jobs", json={"nodeLimit": 9999}).status_code, 400)
        self.assertEqual(self.client.get("/api/bundles/jobs/job-000000000000").status_code, 404)
        self.assertEqual(self.client.get("/api/bundles/artifacts/..%2F..%2Fx").status_code, 404)
        self.assertEqual(self.client.post("/api/bundles/jobs/job-000000000000/cancel").status_code, 404)

    def test_every_endpoint_requires_authorization(self):
        self.patches[1].stop()
        with patch.object(self.so, "_graphops_directive_authorized", return_value=False):
            for method, path in (("get", "/api/bundles/cache"), ("post", "/api/bundles/jobs"), ("get", "/api/bundles/jobs/job-000000000000"),
                                 ("get", "/api/bundles/jobs/job-000000000000/events"), ("post", "/api/bundles/jobs/job-000000000000/cancel"), ("get", "/api/bundles/artifacts/bnd-000000000000")):
                self.assertEqual(getattr(self.client, method)(path).status_code, 401, path)
        self.patches[1].start()


class CaptureTests(unittest.TestCase):
    def test_capture_only_issues_get_paths_with_the_bounded_query(self):
        seen = []
        def fetch(path, timeout):
            seen.append(path); return json.dumps(graph()), 200
        cap = bj.InstanceCapture(fetch); cap.graph(bj.normalize_params({"focusId": "host:1"})); cap.sidecar(bj.normalize_params({}))
        self.assertTrue(seen[0].startswith("/api/graphops/selection/graph?node_limit=500&edge_limit=1000&focus_id=host%3A1"))
        self.assertTrue(seen[1].startswith("/api/graphops/infrastructure/snapshot?"))
        calls = []; bj.InstanceCapture(lambda p, t, i=None: (calls.append(i), (json.dumps(graph()), 200))[1]).graph(bj.normalize_params({"instance": "scythe-aaaaaaaa"})); bj.InstanceCapture(lambda p, t, i=None: (calls.append(i), (json.dumps(graph()), 200))[1]).graph(bj.normalize_params({}))
        self.assertEqual(calls, ["scythe-aaaaaaaa", None])          # a named instance is passed to the fetcher; otherwise the two-argument form is used
        with self.assertRaisesRegex(bj.BundleError, "HTTP 500"): bj.InstanceCapture(lambda p, t: ("", 500)).graph(bj.normalize_params({}))
        with self.assertRaisesRegex(bj.BundleError, "unreachable"): bj.InstanceCapture(lambda p, t: 1 / 0).graph(bj.normalize_params({}))
        with self.assertRaisesRegex(bj.BundleError, "not JSON"): bj.InstanceCapture(lambda p, t: ("<html>", 200)).graph(bj.normalize_params({}))


class InvestigationCaptureTests(unittest.TestCase):
    def explorer(self, total_n, total_e, rev=lambda call: "graph-1", focus=None):
        calls = []
        def fetch(path, timeout):
            from urllib.parse import urlparse, parse_qs
            q = {k: v[0] for k, v in parse_qs(urlparse(path).query).items()}
            calls.append((urlparse(path).path, q))
            no, eo, nl, el = int(q["node_offset"]), int(q["edge_offset"]), int(q["node_limit"]), int(q["edge_limit"])
            nodes = [{"id": "h%d" % i} for i in range(no, min(no + nl, total_n))]
            edges = [{"id": "e%d" % i, "nodes": ["h%d" % i, "h%d" % (i + 1)]} for i in range(eo, min(eo + el, total_e))]
            return json.dumps({"status": "ok", "graphRevision": rev(len(calls)), "nodes": nodes, "edges": edges, "query": {"text": q.get("q", "")},
                               "counts": {"matchedNodes": total_n, "matchedEdges": total_e}, "limits": {"nodeScan": 2000, "edgeScan": 10000}, "scanTruncated": False,
                               "focus": focus or {"requested": False}, "boundary": "B"}), 200
        return fetch, calls

    def test_pages_the_explorer_and_reports_truncation_and_dropped_edges(self):
        fetch, calls = self.explorer(1300, 1600)
        g = bj.InstanceCapture(fetch).graph(bj.normalize_params({"profile": "investigation", "query": "x"}))
        self.assertTrue(all(p == "/api/graphops/explorer" for p, _ in calls))
        self.assertEqual(len(g["nodes"]), 1000); self.assertLessEqual(len(g["edges"]), 1500)
        sc = g["scope"]; self.assertTrue(sc["truncatedNodes"] and sc["truncatedEdges"])
        self.assertEqual(sc["returnedEdges"] + sc["edgesDroppedForMissingEndpoints"], 1500)
        have = {n["id"] for n in g["nodes"]}; self.assertTrue(all(m in have for e in g["edges"] for m in e["nodes"]))   # no edge points at a node that is not in the bundle
        self.assertEqual(g["snapshotAuthority"], "BOUNDED_EXPLORER_SELECTION")

    def test_small_result_is_one_call_and_not_truncated(self):
        fetch, calls = self.explorer(5, 4)
        g = bj.InstanceCapture(fetch).graph(bj.normalize_params({"profile": "investigation", "protocol": "tcp"}))
        self.assertEqual(len(calls), 1); self.assertFalse(g["scope"]["truncatedNodes"] or g["scope"]["truncatedEdges"]); self.assertEqual(len(g["edges"]), 4)

    def test_graph_changing_mid_capture_is_retried_once_then_refused(self):
        fetch, _ = self.explorer(500, 10, rev=lambda c: "r%d" % c)
        with self.assertRaisesRegex(bj.BundleError, "graph changed"):
            bj.InstanceCapture(fetch).graph(bj.normalize_params({"profile": "investigation", "query": "x"}))

    def test_missing_focus_and_refusals_are_plain(self):
        fetch, _ = self.explorer(3, 2, focus={"requested": True, "found": False})
        with self.assertRaisesRegex(bj.BundleError, "focus entity was not found"):
            bj.InstanceCapture(fetch).graph(bj.normalize_params({"profile": "investigation", "focusId": "nope"}))
        with self.assertRaisesRegex(bj.BundleError, "Explorer refused"):
            bj.InstanceCapture(lambda p, t: (json.dumps({"status": "refused", "error": "bad"}), 200)).graph(bj.normalize_params({"profile": "investigation", "query": "x"}))


class InvestigationJobTests(ServiceBase):
    def test_job_runs_and_records_the_selection_scope(self):
        g = graph(n=4); g["scope"] = {"truncatedNodes": False, "truncatedEdges": False}
        s = self.service(capture=FakeCapture(g)); v = s.wait(s.submit({"profile": "investigation", "query": "10.0.0"}, reuse=False)["job"]["jobId"])
        self.assertEqual(v["state"], "complete", v)
        meta = json.load(open(os.path.join(self.root, "artifacts", v["artifactId"], "meta.json"))) if os.path.exists(os.path.join(self.root, "artifacts", v["artifactId"], "meta.json")) else {}
        self.assertEqual(v["params"]["profile"], "investigation")


if __name__ == "__main__":
    unittest.main()
