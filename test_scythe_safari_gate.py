"""Safari (public read-only) gate: state-changing GET routes and mutating Socket.IO events.

S1 (scripts/s521_safari, docs/521_SAFARI_CONTAINMENT_S1.md) showed that the method-based gate lets GET /api/rf-hypergraph/generate-test
create and persist nodes, and that join_room / leave_room (shared room membership) and list_rooms(include_private) were not gated.

Importing rf_scythe_api_server.py has real side effects, so the HTTP probes run in a subprocess with a throwaway working directory (same
pattern as test_rf_scythe_api_server_mission_identifier.py). The Socket.IO checks are static, because Flask-SocketIO is optional in CI.
"""
import ast
import json
import os
import re
import subprocess
import sys
import tempfile
import textwrap
import unittest

REPO = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.join(REPO, "rf_scythe_api_server.py")

# GET routes with an action-like name that were read and are read-only, so they stay public. A new one has to be added here or to the
# server's _SAFARI_STATE_CHANGING_GET_RULES after someone reads it.
REVIEWED_READ_ONLY_GET_RULES = frozenset({
    "/api/inference/runtime-metrics",
    "/api/capture/policy/rules",
    "/api/infrastructure/emergent-kill-chain",
    "/api/killchain/slope",
})
ACTION_WORDS = re.compile(r"(generate|refresh|populate|ingest|start|stop|clear|reset|delete|create|simulate|trigger|run|purge|flush|rebuild|reload|sync|import|load|scan|spawn|restart|kill|train|record|capture)", re.I)

PROBE = textwrap.dedent("""
    import json, sys
    sys.path.insert(0, sys.argv[1])
    import rf_scythe_api_server as server
    app = server.app
    app.config["INTERNAL_TOKEN"] = "tok"
    rules = {
        "/api/rf-hypergraph/generate-test": "/api/rf-hypergraph/generate-test",
        "/api/network-hypergraph/quick-scan": "/api/network-hypergraph/quick-scan",
        "/api/satellites/refresh": "/api/satellites/refresh",
        "/api/collection/tasks/<task_id>/capture-command": "/api/collection/tasks/t1/capture-command",
        "/api/collection/capture-commands": "/api/collection/capture-commands",
    }
    out = {"routes_exist": {r: any(x.rule == r for x in app.url_map.iter_rules()) for r in rules}}
    calls = []
    for x in app.url_map.iter_rules():
        if x.rule in rules and "GET" in x.methods:
            app.view_functions[x.endpoint] = (lambda rule: (lambda **kw: (calls.append(rule), ("handler", 200))[1]))(x.rule)   # the gate is under test, not the handlers
    c = app.test_client()
    res = {}
    for mode in (True, False):
        app.config["SAFARI_MODE"] = mode
        for rule, url in rules.items():
            for method in ("GET", "HEAD"):
                n = len(calls)
                res["%s|%s|%s|none" % (mode, rule, method)] = [c.open(url, method=method).status_code, len(calls) - n]
            n = len(calls)
            res["%s|%s|GET|internal" % (mode, rule)] = [c.get(url, headers={"X-Internal-Token": "tok"}).status_code, len(calls) - n]
            n = len(calls)
            res["%s|%s|GET|wrong" % (mode, rule)] = [c.get(url, headers={"X-Internal-Token": "nope"}).status_code, len(calls) - n]
    app.config["SAFARI_MODE"] = True
    res["True|public read|GET"] = [c.get("/api/adsb/status").status_code, 0]
    out["status"] = res
    print(json.dumps(out))
""")


def _probe():
    with tempfile.TemporaryDirectory(prefix="rf-api-safari-") as cwd:
        r = subprocess.run([sys.executable, "-I", "-c", PROBE, REPO], cwd=cwd, capture_output=True, text=True, timeout=240,
                           env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
    if r.returncode != 0:
        raise AssertionError(r.stderr[-2000:])
    return json.loads(r.stdout.strip().splitlines()[-1])


class HttpGate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = _probe()
        cls.st = cls.out["status"]

    def test_listed_routes_exist(self):
        self.assertTrue(all(self.out["routes_exist"].values()), self.out["routes_exist"])

    def test_safari_refuses_state_changing_gets_for_get_and_head_and_never_runs_the_handler(self):
        checked = 0
        for key, (code, ran) in self.st.items():
            if key.startswith("True|/api/") and key.split("|")[-1] in ("none", "wrong"):
                self.assertEqual((code, ran), (403, 0), key)
                checked += 1
        self.assertEqual(checked, 5 * 3)                    # 5 routes x (GET, HEAD, wrong token)

    def test_internal_token_still_passes_the_gate(self):
        for key, (code, ran) in self.st.items():
            if key.startswith("True|") and key.endswith("|GET|internal"):
                self.assertEqual((code, ran), (200, 1), key)

    def test_without_safari_the_gate_is_not_involved(self):
        for key, (code, ran) in self.st.items():
            if key.startswith("False|"):
                self.assertEqual((code, ran), (200, 1), key)

    def test_ordinary_public_reads_still_work(self):
        self.assertEqual(self.st["True|public read|GET"][0], 200)


def _source():
    with open(SERVER, encoding="utf8") as f:
        return f.read()


def _tree():
    return ast.parse(_source())


def _decorator_names(fn):
    names = []
    for d in fn.decorator_list:
        if isinstance(d, ast.Name):
            names.append(d.id)
        elif isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute):
            names.append("%s(%s)" % (d.func.attr, ast.literal_eval(d.args[0]) if d.args and isinstance(d.args[0], ast.Constant) else "?"))
    return names


class SocketEvents(unittest.TestCase):
    def handlers(self):
        out = {}
        for fn in (n for n in ast.walk(_tree()) if isinstance(n, ast.FunctionDef)):
            for name in _decorator_names(fn):
                if name.startswith("on("):
                    out[name[3:-1]] = (fn, _decorator_names(fn))
        return out

    def test_membership_and_publishing_events_are_gated(self):
        h = self.handlers()
        for ev in ("create_room", "join_room", "leave_room", "publish_entity", "send_message", "scrub_edges"):
            self.assertIn(ev, h)
            self.assertIn("_safari_socket_gate", h[ev][1], ev)

    def test_read_and_own_session_events_stay_open_and_are_listed(self):
        h = self.handlers()
        for ev in ("heartbeat", "list_rooms", "subscribe_edges", "unsubscribe_edges"):
            self.assertIn(ev, h)
            self.assertNotIn("_safari_socket_gate", h[ev][1], ev)

    def test_every_socket_event_is_classified(self):
        known = {"connect", "disconnect", "create_room", "join_room", "leave_room", "publish_entity", "send_message", "scrub_edges",
                 "heartbeat", "list_rooms", "subscribe_edges", "unsubscribe_edges"}
        self.assertEqual(set(self.handlers()) - known, set(), "a new Socket.IO event must be gated or added to this reviewed list")

    def test_list_rooms_never_lists_private_rooms_for_a_public_client(self):
        fn = self.handlers()["list_rooms"][0]
        src = ast.get_source_segment(_source(), fn)
        self.assertIn("SAFARI_MODE", src)
        self.assertNotIn("include_private=data.get('include_private', False)", src)


class GetRouteReview(unittest.TestCase):
    def test_action_named_get_routes_are_classified(self):
        src = _source()
        deny = set(re.findall(r"'(/api/[^']+)'", src[src.index("_SAFARI_STATE_CHANGING_GET_RULES = frozenset"):][:700]))
        self.assertGreaterEqual(len(deny), 5)
        unreviewed = []
        for fn in (n for n in ast.walk(_tree()) if isinstance(n, ast.FunctionDef)):
            for d in fn.decorator_list:
                if isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr == "route" and d.args:
                    rule = ast.literal_eval(d.args[0])
                    methods = [m for kw in d.keywords if kw.arg == "methods" for m in ast.literal_eval(kw.value)]
                    if methods == ["GET"] and ACTION_WORDS.search(rule) and rule not in deny and rule not in REVIEWED_READ_ONLY_GET_RULES:
                        unreviewed.append(rule)
        self.assertEqual(unreviewed, [], "read each route: it goes in _SAFARI_STATE_CHANGING_GET_RULES or REVIEWED_READ_ONLY_GET_RULES")


if __name__ == "__main__":
    unittest.main(verbosity=2)
