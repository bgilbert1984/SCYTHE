import json
import os
import socket
import tempfile
import threading
import unittest
from unittest.mock import patch

from test_graphops_full_fidelity import evidence_fixture

import vantage_selftest as vs
from vantage_selftest import (STATUS_CONTRADICTED, STATUS_NOT_CHECKED, STATUS_NOT_REFUTED, AnchorFileError,
                              evaluate, load_anchors, public_summary, run_selftest, vantage_with_selftest)

BUFFALO = {"lat": 42.893, "lon": -78.873, "accuracy_km": 10}
SEATTLE = {"lat": 47.6062, "lon": -122.3321, "accuracy_km": 10}
GAITHERSBURG = {"name": "NIST Gaithersburg MD", "lat": 39.134, "lon": -77.215, "accuracy_km": 10}
BOULDER = {"name": "NIST Boulder CO", "lat": 39.995, "lon": -105.263, "accuracy_km": 10}


def measured(anchor, rtt):
    return {**anchor, "rtt_min_ms": rtt}


class EvaluateTests(unittest.TestCase):
    def test_a_position_the_rtt_cannot_reach_is_contradicted(self):
        # Buffalo to Gaithersburg is about 440 km; 1 ms of round trip covers at most 150 km.
        result = evaluate(BUFFALO, [measured(GAITHERSBURG, 1.0)])
        self.assertEqual(result["status"], STATUS_CONTRADICTED)
        self.assertEqual(result["anchorsContradicted"], 1)
        # and a Seattle claim cannot answer Gaithersburg in 22 ms (3,700 km needs 24.7 ms even in vacuum)
        self.assertEqual(evaluate(SEATTLE, [measured(GAITHERSBURG, 22.0)])["status"], STATUS_CONTRADICTED)

    def test_a_plausible_position_is_not_refuted_and_a_slow_answer_never_refutes(self):
        self.assertEqual(evaluate(BUFFALO, [measured(GAITHERSBURG, 22.0)])["status"], STATUS_NOT_REFUTED)
        for rtt in (50.0, 500.0, 5000.0):
            self.assertEqual(evaluate(SEATTLE, [measured(GAITHERSBURG, rtt)])["status"], STATUS_NOT_REFUTED)

    def test_one_contradicting_anchor_is_enough_and_the_rest_do_not_outvote_it(self):
        result = evaluate(SEATTLE, [measured(GAITHERSBURG, 22.0), measured(BOULDER, 33.0)])
        self.assertEqual((result["status"], result["anchorsMeasured"], result["anchorsContradicted"]),
                         (STATUS_CONTRADICTED, 2, 1))

    def test_tight_anchors_are_counted_so_a_weak_pass_is_visible(self):
        weak = evaluate(BUFFALO, [measured(GAITHERSBURG, 22.0), measured(BOULDER, 33.0)])
        self.assertEqual((weak["status"], weak["tightAnchors"]), (STATUS_NOT_REFUTED, 0))
        near = {"name": "near", "lat": 42.9, "lon": -78.9, "accuracy_km": 5}
        self.assertEqual(evaluate(BUFFALO, [measured(near, 2.0)])["tightAnchors"], 1)

    def test_tight_means_the_whole_admissible_bound_not_just_the_light_reach(self):
        # 6.0 ms is 899 km of light reach: under 1,000. Slack (50) + anchor (30) + vantage (100) make the bound
        # 1,079 km, so this anchor does not constrain the probe tightly and must not be counted as if it did.
        anchor = {"name": "wide", "lat": 42.9, "lon": -78.9, "accuracy_km": 30}
        vague = {**BUFFALO, "accuracy_km": 100}
        detail = evaluate(vague, [measured(anchor, 6.0)])
        self.assertLess(vs.geo_physics.C_KM_PER_RTT_MS * 6.0, vs.TIGHT_KM)
        self.assertGreater(detail["details"][0]["max_km"], vs.TIGHT_KM)
        self.assertEqual(detail["tightAnchors"], 0)
        self.assertEqual(evaluate(BUFFALO, [measured({**anchor, "accuracy_km": 5}, 6.0)])["tightAnchors"], 1)

    def test_unusable_inputs_are_not_checked_not_passed(self):
        self.assertEqual(evaluate(None, [measured(GAITHERSBURG, 5.0)])["status"], STATUS_NOT_CHECKED)
        self.assertEqual(evaluate({"lat": 95, "lon": 0}, [measured(GAITHERSBURG, 5.0)])["status"], STATUS_NOT_CHECKED)
        self.assertEqual(evaluate(BUFFALO, [])["status"], STATUS_NOT_CHECKED)
        for rtt in (None, 0, -1, float("nan"), float("inf"), "x"):
            result = evaluate(BUFFALO, [measured(GAITHERSBURG, rtt)])
            self.assertEqual(result["status"], STATUS_NOT_CHECKED, rtt)
            self.assertEqual(result["anchorsMeasured"], 0)

    def test_the_public_summary_has_a_status_and_counts_and_no_range(self):
        result = evaluate(BUFFALO, [measured(GAITHERSBURG, 1.0), measured(BOULDER, 33.0)])
        public = public_summary(result)
        self.assertEqual(set(public), {"status", "evidence_class", "anchorsMeasured", "anchorsContradicted",
                                       "tightAnchors"})
        blob = json.dumps(public)
        for detail in result["details"]:
            for key in ("distance_km", "max_km"):
                self.assertNotIn(str(detail[key]), blob)
        self.assertNotIn("42.893", blob)
        self.assertIn("distance_km", result["details"][0])        # the local detail keeps them


class AnchorFileTests(unittest.TestCase):
    def write(self, document):
        handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        self.addCleanup(os.unlink, handle.name)
        json.dump(document, handle)
        handle.close()
        return handle.name

    def good(self, **extra):
        return {"name": "a", "host": "time-a-g.nist.gov", "lat": 39.1, "lon": -77.2, **extra}

    def test_a_valid_file_loads_with_defaults(self):
        anchors = load_anchors(self.write({"anchors": [self.good()]}))
        self.assertEqual(anchors[0]["method"], "ntp")
        self.assertEqual(anchors[0]["accuracy_km"], 30.0)

    def test_the_shipped_example_loads(self):
        anchors = load_anchors(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                            "config", "vantage_anchors.example.json"))
        self.assertGreaterEqual(len(anchors), 3)

    def test_anything_malformed_raises_rather_than_shrinking_the_test(self):
        bad_items = [self.good(host="-c 1000 evil"), self.good(host="a b"), self.good(host="x;rm"),
                     self.good(host=""), self.good(name=""), self.good(lat=91), self.good(lon="x"),
                     self.good(method="tcp"), self.good(accuracy_km=-1), self.good(accuracy_km="x"), "string"]
        for item in bad_items:
            with self.assertRaises(AnchorFileError, msg=str(item)):
                load_anchors(self.write({"anchors": [self.good(name="ok"), item]}))
        for document in ({}, {"anchors": []}, {"anchors": "x"}, [], "x"):
            with self.assertRaises(AnchorFileError):
                load_anchors(self.write(document))
        with self.assertRaises(AnchorFileError):
            load_anchors(self.write({"anchors": [self.good(), self.good()]}))          # duplicate
        with self.assertRaises(AnchorFileError):
            load_anchors("/nonexistent/anchors.json")


class NtpProbeTests(unittest.TestCase):
    def setUp(self):
        vs._NTP_LAST_SENT.clear()

    def serve(self, reply):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.bind(("127.0.0.1", 0))
        sock.settimeout(5)
        self.addCleanup(sock.close)
        self.requests = []

        def loop():
            while True:
                try:
                    data, peer = sock.recvfrom(512)
                except OSError:
                    return
                self.requests.append(data)
                answer = reply(data)
                if answer is not None:
                    sock.sendto(answer, peer)
        threading.Thread(target=loop, daemon=True).start()
        return sock.getsockname()[1]

    @staticmethod
    def proper(data):
        out = bytearray(48)
        out[0] = 0x1C                       # version 3, mode 4 (server)
        out[24:32] = data[40:48]            # originate timestamp echoes the client's transmit timestamp
        return bytes(out)

    def test_a_proper_reply_gives_a_small_positive_rtt_from_one_request(self):
        port = self.serve(self.proper)
        rtt = vs.measure_ntp("127.0.0.1", timeout=1.0, port=port, min_interval=0)
        self.assertIsNotNone(rtt)
        self.assertGreater(rtt, 0)
        self.assertLess(rtt, 500)
        self.assertEqual(len(self.requests), 1)           # one request per anchor by default, not five

    def test_silence_is_retried_once_and_never_more_often_than_the_nist_interval(self):
        port = self.serve(lambda data: None)
        waits, clock = [], [100.0]
        sleeper = lambda seconds: (waits.append(seconds), clock.__setitem__(0, clock[0] + seconds))
        self.assertIsNone(vs.measure_ntp("127.0.0.1", timeout=0.2, port=port, sleep=sleeper,
                                         clock=lambda: clock[0]))
        time_left = 2.0
        deadline = time_left
        while len(self.requests) < 2 and deadline > 0:
            threading.Event().wait(0.05); deadline -= 0.05
        self.assertEqual(len(self.requests), 2)           # the first try plus one retry, no more
        self.assertEqual(len(waits), 1)
        self.assertAlmostEqual(waits[0], vs.NTP_MIN_INTERVAL_SECONDS, places=3)

    def test_two_calls_to_the_same_host_are_spaced_by_the_interval(self):
        port = self.serve(self.proper)
        waits, clock = [], [50.0]
        sleeper = lambda seconds: (waits.append(seconds), clock.__setitem__(0, clock[0] + seconds))
        for _ in range(2):
            vs.measure_ntp("127.0.0.1", timeout=1.0, port=port, sleep=sleeper, clock=lambda: clock[0])
        self.assertEqual(len(waits), 1)
        self.assertGreaterEqual(waits[0], vs.NTP_MIN_INTERVAL_SECONDS - 0.001)
        # a different host has its own slot (checked on the spacing function: no network, no name resolution)
        vs._space_ntp_request("another.example", vs.NTP_MIN_INTERVAL_SECONDS, sleeper, lambda: clock[0])
        self.assertEqual(len(waits), 1)

    def test_a_reply_that_does_not_echo_the_stamp_or_is_not_a_server_reply_is_ignored(self):
        def wrong_stamp(data):
            out = bytearray(self.proper(data)); out[24:32] = b"\0" * 8; return bytes(out)

        def wrong_mode(data):
            out = bytearray(self.proper(data)); out[0] = 0x1B; return bytes(out)
        for reply in (wrong_stamp, wrong_mode, lambda data: b"short", lambda data: None):
            vs._NTP_LAST_SENT.clear()
            port = self.serve(reply)
            self.assertIsNone(vs.measure_ntp("127.0.0.1", timeout=0.2, port=port, min_interval=0))

    def test_an_unresolvable_host_is_none_and_sends_nothing(self):
        self.assertIsNone(vs.measure_ntp("no-such-host.invalid", timeout=0.2, min_interval=0))

    def test_the_defaults_respect_nist(self):
        self.assertEqual(vs.NTP_SAMPLES, 1)
        self.assertLessEqual(vs.NTP_MAX_ATTEMPTS, 2)
        self.assertGreaterEqual(vs.NTP_MIN_INTERVAL_SECONDS, 4.0)


class GateTests(unittest.TestCase):
    ENV = {"SCYTHE_PROBE_VANTAGE_LAT": "42.893", "SCYTHE_PROBE_VANTAGE_LON": "-78.873",
           "SCYTHE_PROBE_VANTAGE_ACCURACY_KM": "10", "SCYTHE_PROBE_VANTAGE_ID": "gate-test-v1"}

    def setUp(self):
        vs._CACHE.update(key=None, at=0.0, result=None)
        handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        json.dump({"anchors": [{"name": "g", "host": "gaithersburg.invalid", "lat": 39.134, "lon": -77.215,
                                "accuracy_km": 10}]}, handle)
        handle.close()
        self.anchors = handle.name
        self.addCleanup(os.unlink, handle.name)

    def probes(self, rtt, calls=None):
        def probe(host, *args, **kwargs):
            if calls is not None:
                calls.append(host)
            return rtt
        return {"ntp": probe}

    def test_without_a_vantage_there_is_nothing_to_test(self):
        self.assertEqual(vantage_with_selftest({}), (None, None))

    def test_without_anchors_the_vantage_is_used_and_the_summary_says_so(self):
        vantage, summary = vantage_with_selftest(self.ENV)
        self.assertEqual(vantage["lat"], 42.893)
        self.assertEqual((summary["status"], summary["reason"]), (STATUS_NOT_CHECKED, "NO_ANCHORS_CONFIGURED"))

    def test_a_contradicted_vantage_is_not_used(self):
        env = {**self.ENV, "SCYTHE_PROBE_VANTAGE_ANCHORS": self.anchors}
        vantage, summary = vantage_with_selftest(env, probes=self.probes(1.0))
        self.assertIsNone(vantage)
        self.assertEqual((summary["status"], summary["anchorsContradicted"]), (STATUS_CONTRADICTED, 1))

    def test_a_consistent_vantage_is_used(self):
        env = {**self.ENV, "SCYTHE_PROBE_VANTAGE_ANCHORS": self.anchors}
        vantage, summary = vantage_with_selftest(env, probes=self.probes(22.0))
        self.assertEqual(vantage["config_id"], "gate-test-v1")
        self.assertEqual(summary["status"], STATUS_NOT_REFUTED)

    def test_anchors_that_cannot_be_tested_fail_closed(self):
        env = {**self.ENV, "SCYTHE_PROBE_VANTAGE_ANCHORS": self.anchors}
        vantage, summary = vantage_with_selftest(env, probes=self.probes(None))
        self.assertIsNone(vantage)                     # a firewall, DNS or an outage must not restore the risk
        self.assertEqual((summary["status"], summary["reason"]), (STATUS_NOT_CHECKED, "NO_ANCHOR_ANSWERED"))

    def test_fail_open_is_an_explicit_choice_and_never_keeps_a_contradicted_vantage(self):
        env = {**self.ENV, "SCYTHE_PROBE_VANTAGE_ANCHORS": self.anchors, vs.FAIL_OPEN_ENV: "1"}
        vantage, summary = vantage_with_selftest(env, probes=self.probes(None))
        self.assertIsNotNone(vantage)
        self.assertEqual(summary["status"], STATUS_NOT_CHECKED)
        vs._CACHE.update(key=None, at=0.0, result=None)
        vantage, summary = vantage_with_selftest(env, probes=self.probes(1.0))
        self.assertIsNone(vantage)
        self.assertEqual(summary["status"], STATUS_CONTRADICTED)
        for off in ("", "0", "no", "false", "maybe"):
            vs._CACHE.update(key=None, at=0.0, result=None)
            self.assertIsNone(vantage_with_selftest({**env, vs.FAIL_OPEN_ENV: off}, probes=self.probes(None))[0], off)

    def test_a_test_that_could_not_run_is_retried_soon_and_a_good_one_is_kept_longer(self):
        env = {**self.ENV, "SCYTHE_PROBE_VANTAGE_ANCHORS": self.anchors}
        calls, clock = [], [1000.0]
        vantage_with_selftest(env, now=lambda: clock[0], probes=self.probes(None, calls))
        clock[0] += vs.UNCHECKED_TTL_SECONDS - 1
        vantage_with_selftest(env, now=lambda: clock[0], probes=self.probes(None, calls))
        self.assertEqual(len(calls), 1)
        clock[0] += 2
        vantage_with_selftest(env, now=lambda: clock[0], probes=self.probes(22.0, calls))
        self.assertEqual(len(calls), 2)                # the unanswered result expired after a minute
        clock[0] += vs.UNCHECKED_TTL_SECONDS + 1
        vantage_with_selftest(env, now=lambda: clock[0], probes=self.probes(22.0, calls))
        self.assertEqual(len(calls), 2)                # a real answer is still cached

    def test_a_changed_route_invalidates_the_cache_at_once(self):
        env = {**self.ENV, "SCYTHE_PROBE_VANTAGE_ANCHORS": self.anchors}
        calls, state = [], ["route-a"]
        for _ in range(2):
            vantage_with_selftest(env, now=lambda: 1000.0, probes=self.probes(22.0, calls),
                                  route_state=lambda: state[0])
        self.assertEqual(len(calls), 1)
        state[0] = "route-b"                           # a moved VM, a new VPN or default route
        vantage_with_selftest(env, now=lambda: 1001.0, probes=self.probes(22.0, calls), route_state=lambda: state[0])
        self.assertEqual(len(calls), 2)

    def test_the_real_route_fingerprint_is_stable_and_carries_no_position(self):
        first, second = vs.route_fingerprint(), vs.route_fingerprint()
        self.assertEqual(first, second)
        self.assertIsInstance(first, tuple)
        self.assertLessEqual(vs.CACHE_TTL_SECONDS, 900)

    def test_a_broken_anchor_file_disables_the_bound_rather_than_passing(self):
        bad = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        bad.write("{not json"); bad.close(); self.addCleanup(os.unlink, bad.name)
        vantage, summary = vantage_with_selftest({**self.ENV, "SCYTHE_PROBE_VANTAGE_ANCHORS": bad.name})
        self.assertIsNone(vantage)
        self.assertEqual(summary["reason"], "ANCHORS_FILE_INVALID")
        vantage, summary = vantage_with_selftest({**self.ENV, "SCYTHE_PROBE_VANTAGE_ANCHORS": "/nonexistent.json"})
        self.assertIsNone(vantage)

    def test_results_are_cached_until_the_ttl_the_file_or_the_vantage_changes(self):
        env = {**self.ENV, "SCYTHE_PROBE_VANTAGE_ANCHORS": self.anchors}
        calls, clock = [], [1000.0]
        for _ in range(3):
            vantage_with_selftest(env, now=lambda: clock[0], probes=self.probes(22.0, calls))
        self.assertEqual(len(calls), 1)
        clock[0] += vs.CACHE_TTL_SECONDS + 1
        vantage_with_selftest(env, now=lambda: clock[0], probes=self.probes(22.0, calls))
        self.assertEqual(len(calls), 2)
        vantage_with_selftest({**env, "SCYTHE_PROBE_VANTAGE_LAT": "47.6", "SCYTHE_PROBE_VANTAGE_LON": "-122.3"},
                              now=lambda: clock[0], probes=self.probes(22.0, calls))
        self.assertEqual(len(calls), 3)

    def test_run_selftest_probes_each_anchor_by_its_own_method(self):
        anchors = [{"name": "a", "host": "h1", "lat": 39.1, "lon": -77.2, "accuracy_km": 5, "method": "ntp"},
                   {"name": "b", "host": "h2", "lat": 40.0, "lon": -105.2, "accuracy_km": 5, "method": "icmp"}]
        seen = []
        probes = {"ntp": lambda host: seen.append(("ntp", host)) or 22.0,
                  "icmp": lambda host: seen.append(("icmp", host)) or 33.0}
        result = run_selftest(vs.geo_physics.vantage_from_env(self.ENV), anchors, probes=probes)
        self.assertEqual(sorted(seen), [("icmp", "h2"), ("ntp", "h1")])
        self.assertEqual(result["status"], STATUS_NOT_REFUTED)


class CommandLineTests(unittest.TestCase):
    def test_exit_codes(self):
        handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        json.dump({"anchors": [{"name": "g", "host": "x.invalid", "lat": 39.1, "lon": -77.2}]}, handle)
        handle.close(); self.addCleanup(os.unlink, handle.name)
        env = {"SCYTHE_PROBE_VANTAGE_LAT": "42.893", "SCYTHE_PROBE_VANTAGE_LON": "-78.873"}
        self.assertEqual(vs.main([], environ={}), 3)                                     # no vantage
        self.assertEqual(vs.main([], environ=env), 3)                                    # no anchors
        self.assertEqual(vs.main(["--anchors", "/nonexistent.json"], environ=env), 3)    # bad file
        for rtt, code in ((22.0, 0), (1.0, 2), (None, 3)):
            with patch.dict(vs._PROBES, {"ntp": lambda host, r=rtt: r}):
                self.assertEqual(vs.main(["--anchors", handle.name], environ=env), code, rtt)


class HostTraceEndToEndTests(unittest.TestCase):
    """SCYTHE_PROBE_VANTAGE_* + anchors -> /api/graphops/host-trace -> GraphOps capsule."""
    LAT, LON = 42.87654, -78.81234

    def run_trace(self, ntp_rtt, anchors_path):
        from scythe_orchestrator import _HOST_TRACE_CACHE, app
        _HOST_TRACE_CACHE.clear()
        vs._CACHE.update(key=None, at=0.0, result=None)
        _trace, resolved = evidence_fixture()
        hops = [{'hop': 1, 'ip': '10.1.0.1', 'rtt_ms': 1.4, 'geo': {'lat': 42.8864, 'lon': -78.8784, 'city': 'Buffalo'}},
                {'hop': 2, 'ip': '10.1.0.2', 'rtt_ms': 3.8, 'geo': {'lat': 32.7767, 'lon': -96.797, 'city': 'Dallas'}}]
        env = {'SCYTHE_PROBE_VANTAGE_LAT': str(self.LAT), 'SCYTHE_PROBE_VANTAGE_LON': str(self.LON),
               'SCYTHE_PROBE_VANTAGE_ACCURACY_KM': '7.25', 'SCYTHE_PROBE_VANTAGE_ANCHORS': anchors_path}
        with patch('scythe_orchestrator._graphops_directive_authorized', return_value=True), \
                patch('scythe_orchestrator._get_primary_instance_port', return_value=1234), \
                patch('scythe_orchestrator._proxy_post_with_status', return_value=(resolved, 200)), \
                patch('scythe_orchestrator._proxy_post', side_effect=lambda port, path, body=None, timeout=0: (
                    {'status': 'ok', 'rtt_avg_ms': 4.0} if path.endswith('probe') else
                    {'status': 'ok', 'hops': [dict(h) for h in hops]})), \
                patch.dict(os.environ, env), patch.dict(vs._PROBES, {'ntp': lambda host, *a, **k: ntp_rtt}):
            response = app.test_client().post('/api/graphops/host-trace', json={
                'entityId': 'host:20.189.172.33', 'graphRevision': 'graph-exact', 'maxHops': 20})
        self.assertEqual(response.status_code, 200)
        return response.get_json(), resolved

    def anchors_file(self):
        handle = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False)
        json.dump({'anchors': [{'name': 'g', 'host': 'g.invalid', 'lat': 39.134, 'lon': -77.215}]}, handle)
        handle.close(); self.addCleanup(os.unlink, handle.name)
        return handle.name

    def test_a_vantage_the_anchors_contradict_is_not_used_and_the_result_says_so(self):
        # 1 ms to Gaithersburg (440 km from Buffalo) cannot be: the configured position is wrong.
        result, resolved = self.run_trace(1.0, self.anchors_file())
        physics = result['geoPhysics']
        self.assertFalse(physics['vantageBoundApplied'])
        self.assertEqual(physics['vantageSelfTest']['status'], STATUS_CONTRADICTED)
        self.assertEqual(physics['vantageContradictedHops'], [])
        # no claim is refuted on the strength of a position that failed its own test
        for hop in result['traceroute']['hops']:
            self.assertNotIn('VANTAGE_BOUND', (hop.get('geo_check') or {}).get('basis', []))

    def test_anchors_that_do_not_answer_turn_the_vantage_bound_off(self):
        result, _resolved = self.run_trace(None, self.anchors_file())
        physics = result['geoPhysics']
        self.assertFalse(physics['vantageBoundApplied'])
        self.assertEqual(physics['vantageSelfTest']['status'], STATUS_NOT_CHECKED)
        self.assertEqual(physics['vantageContradictedHops'], [])

    def test_a_consistent_vantage_is_used_and_nothing_about_the_test_ranges_the_probe(self):
        from graphops_full_fidelity import build_full_fidelity_capsule
        result, resolved = self.run_trace(22.0, self.anchors_file())
        physics = result['geoPhysics']
        self.assertTrue(physics['vantageBoundApplied'])
        self.assertEqual(physics['vantageSelfTest']['status'], STATUS_NOT_REFUTED)
        self.assertEqual(physics['vantageContradictedHops'], [2])             # Dallas at 3.8 ms from Buffalo
        selection = {'kind': 'graph-node', 'entityId': 'host:20.189.172.33', 'graphRevision': 'graph-exact'}
        capsule = build_full_fidelity_capsule('q', selection, resolved, result)
        self.assertEqual(capsule['hostTrace']['geoPhysics']['vantageSelfTest']['status'], STATUS_NOT_REFUTED)
        blob = json.dumps(capsule)
        for needle in (str(self.LAT), str(self.LON), '7.25', '440.', '439.', '441.'):   # position and anchor range
            self.assertNotIn(needle, blob, needle)
        self.assertEqual(set(capsule['hostTrace']['geoPhysics']['vantageSelfTest']),
                         {'status', 'evidence_class', 'anchorsMeasured', 'anchorsContradicted', 'tightAnchors'})


if __name__ == "__main__":
    unittest.main()
