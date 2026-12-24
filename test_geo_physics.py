import json
import sys
import types
import unittest
from unittest import mock

from geo_physics import (differential_records, mark_contradicted_anchors, MIN_CLAIM_ACCURACY_ENV, min_claim_accuracy_from_env, BASIS_PAIRWISE, BASIS_VANTAGE, BOUNDARY, C_KM_PER_RTT_MS, STATUS_CONTRADICTED,
                         STATUS_NOT_CHECKED, STATUS_NOT_REFUTED, check_hops, haversine_km, vantage_from_env)

BUFFALO = (42.8864, -78.8784)
CHICAGO = (41.8781, -87.6298)
DALLAS = (32.7767, -96.7970)
TORONTO = (43.6532, -79.3832)
MONTREAL = (45.5017, -73.5673)
WATTRELOS = (50.7000, 3.2167)
CLEVELAND = (41.4993, -81.6944)
CEDAR_KNOLLS = (40.8200, -74.4500)
NEW_YORK = (40.7128, -74.0060)
LISBON = (38.7223, -9.1393)
SAN_JOSE = (37.3382, -121.8863)
SAO_PAULO = (-23.5505, -46.6333)
DALLAS_VANTAGE = {"lat": DALLAS[0], "lon": DALLAS[1], "accuracy_km": 20}
BUFFALO_PROBE = {"lat": 42.893, "lon": -78.873, "accuracy_km": 10}      # dedirock, BUF1 data center, Buffalo NY


def hop(number, ip, rtt, place=None, **extra):
    item = {"hop": number, "ip": ip, "rtt_ms": rtt, **extra}
    if place:
        item["geo"] = {"lat": place[0], "lon": place[1], "city": "x"}
    return item


def pasted_trace():
    """The Everett-to-Gravelines trace pasted in the 2026-12-12 conversation (private hops and gaps omitted)."""
    return [
        hop(3, "10.8.23.137", 4.34),
        hop(6, "62.115.167.184", 3.36, BUFFALO),
        hop(7, "62.115.141.183", 12.29, CHICAGO),
        hop(8, "62.115.126.159", 12.13, CHICAGO),
        hop(9, "154.54.170.166", 3.69, DALLAS),
        hop(10, "38.32.157.221", 3.21, TORONTO),
        hop(13, "192.99.146.140", 21.42, MONTREAL),
        hop(17, "37.59.16.32", 96.29, WATTRELOS),
    ]


class PhysicsBoundTests(unittest.TestCase):
    def test_bound_is_vacuum_light_over_a_round_trip(self):
        self.assertAlmostEqual(C_KM_PER_RTT_MS, 149.896, places=2)

    def test_the_pasted_trace_flags_the_dallas_claim_only(self):
        annotated, summary = check_hops(pasted_trace())
        flagged = [h["hop"] for h in annotated if h.get("geo_physically_impossible")]
        self.assertEqual(flagged, [9])
        dallas = next(h for h in annotated if h["hop"] == 9)
        self.assertEqual(dallas["geo_check"]["status"], STATUS_CONTRADICTED)
        partners = {c["hop"] for c in dallas["geo_check"]["conflicts"]}
        self.assertEqual(partners, {6, 10})        # Buffalo and Toronto cannot both sit near Dallas
        for conflict in dallas["geo_check"]["conflicts"]:
            self.assertGreater(conflict["distance_km"], conflict["max_km"])
        self.assertEqual(summary["contradictedHops"], [9])
        self.assertEqual(summary["conflictingPairs"], 2)
        self.assertEqual(summary["evidenceClass"], "DERIVED_INFERENCE")
        self.assertEqual(summary["boundary"], BOUNDARY)

    def test_consistent_hops_are_not_refuted_and_missing_data_is_not_checked(self):
        annotated, summary = check_hops(pasted_trace())
        by_hop = {h["hop"]: h for h in annotated}
        for number in (6, 7, 8, 10, 13, 17):
            self.assertEqual(by_hop[number]["geo_check"]["status"], STATUS_NOT_REFUTED)
            self.assertNotIn("geo_physically_impossible", by_hop[number])
        self.assertEqual(by_hop[3]["geo_check"]["status"], STATUS_NOT_CHECKED)   # private hop, no claim
        self.assertEqual(summary["checkedHops"], 7)

    def test_a_high_rtt_never_refutes_anything(self):
        # Inflated RTTs (queueing, slow-path ICMP) loosen the bound: a far claim with a big RTT is fine.
        hops = [hop(1, "a", 3.0, BUFFALO), hop(2, "b", 400.0, DALLAS)]
        annotated, summary = check_hops(hops)
        self.assertEqual(summary["contradictedHops"], [])
        self.assertTrue(all(h["geo_check"]["status"] == STATUS_NOT_REFUTED for h in annotated))

    def test_two_low_rtt_far_claims_are_a_conflict_and_the_pair_flags_exactly_one(self):
        hops = [hop(1, "a", 2.0, BUFFALO), hop(2, "b", 2.0, DALLAS)]
        annotated, summary = check_hops(hops)
        self.assertEqual(summary["conflictingPairs"], 1)
        self.assertEqual(len(summary["contradictedHops"]), 1)   # which of the two is wrong is not decided

    def test_slack_covers_centroid_error_at_the_boundary(self):
        d = haversine_km(*BUFFALO, *TORONTO)                       # about 100 km
        rtt_each = (d - 20) / (2 * C_KM_PER_RTT_MS)                # bound 20 km short of the distance
        annotated, summary = check_hops([hop(1, "a", rtt_each, BUFFALO), hop(2, "b", rtt_each, TORONTO)])
        self.assertEqual(summary["contradictedHops"], [])           # within the 50 km slack
        annotated, summary = check_hops([hop(1, "a", rtt_each, BUFFALO), hop(2, "b", rtt_each, TORONTO)], slack_km=0)
        self.assertEqual(len(summary["contradictedHops"]), 1)

    def test_unusable_inputs_are_skipped_not_guessed(self):
        bad = [hop(1, "a", 0, BUFFALO), hop(2, "b", -3, DALLAS), hop(3, "c", float("nan"), DALLAS),
               hop(4, "d", None, DALLAS), hop(5, "e", 2.0, (95.0, 0.0)), hop(6, "f", True, DALLAS),
               {"hop": 7, "ip": "g", "rtt_ms": 2.0, "geo": "not-a-dict"}]
        annotated, summary = check_hops(bad)
        self.assertEqual(summary["checkedHops"], 0)
        self.assertTrue(all(h["geo_check"]["status"] == STATUS_NOT_CHECKED for h in annotated))

    def test_min_rtt_is_preferred_and_input_is_not_mutated(self):
        original = [hop(1, "a", 90.0, BUFFALO, rtt_min_ms=2.0), hop(2, "b", 90.0, DALLAS, rtt_min_ms=2.0)]
        snapshot = [dict(h) for h in original]
        annotated, summary = check_hops(original)
        self.assertEqual(original, snapshot)
        self.assertEqual(len(summary["contradictedHops"]), 1)       # contradicted only on the 2 ms minima

    def test_top_level_lat_lon_are_accepted_as_well_as_geo(self):
        hops = [{"hop": 1, "ip": "a", "rtt_ms": 2.0, "lat": BUFFALO[0], "lon": BUFFALO[1]},
                {"hop": 2, "ip": "b", "rtt_ms": 2.0, "lat": DALLAS[0], "lon": DALLAS[1]}]
        self.assertEqual(check_hops(hops)[1]["checkedHops"], 2)

    def test_geo_claims_carry_accuracy_into_the_limit(self):
        near_a = hop(1, "a", 1.0, BUFFALO)
        near_b = hop(2, "b", 1.0, DALLAS)
        near_b["geo"]["accuracy_km"] = 5000
        self.assertEqual(check_hops([near_a, near_b])[1]["contradictedHops"], [])


class VantageBoundTests(unittest.TestCase):
    def trace(self):
        """Hops from two observed traces, probed from a vantage near Dallas."""
        return [hop(7, "66.28.4.142", 1.43, BUFFALO), hop(8, "a", 3.83, DALLAS), hop(9, "b", 12.95, DALLAS),
                hop(10, "c", 13.01, CEDAR_KNOLLS), hop(11, "d", 123.18, SAO_PAULO)]

    def test_the_observed_dedirock_traces_blame_the_dallas_hop_not_the_buffalo_one(self):
        # Two host traces from dedirock (Buffalo), whose tooltips list last-seen 2026-12-21T23:19Z and
        # 2026-12-22T00:05Z (UTC; the pasted tooltips do not carry the trace's own time). The pairwise check
        # could not tell which of Buffalo (1.4 ms) and Dallas (3.8 ms) was wrong and picked Buffalo, the
        # correct one.
        first = [hop(7, "66.28.4.142", 1.43, BUFFALO), hop(8, "154.54.168.5", 3.83, DALLAS),
                 hop(9, "154.54.162.170", 12.95, DALLAS), hop(10, "154.54.0.142", 13.01, CEDAR_KNOLLS),
                 hop(11, "154.54.88.2", 123.18, SAO_PAULO), hop(19, "2.18.113.234", 136.76, NEW_YORK)]
        second = [hop(7, "66.28.4.142", 1.37, BUFFALO), hop(8, "154.54.169.181", 3.94, DALLAS),
                  hop(9, "154.54.6.221", 10.19, CLEVELAND), hop(10, "154.54.166.73", 18.72, DALLAS),
                  hop(16, "154.24.30.130", 57.89, TORONTO), hop(18, "185.226.198.23", 66.26, SAN_JOSE)]
        for trace in (first, second):
            self.assertEqual(check_hops(trace)[1]["contradictedHops"], [7])
            annotated, summary = check_hops(trace, vantage=BUFFALO_PROBE)
            self.assertEqual(summary["contradictedHops"], [8])
            by_hop = {h["hop"]: h for h in annotated}
            self.assertEqual(by_hop[7]["geo_check"]["status"], STATUS_NOT_REFUTED)
            self.assertEqual(by_hop[8]["geo_check"]["basis"], [BASIS_VANTAGE, BASIS_PAIRWISE])

    def test_without_a_vantage_nothing_changes(self):
        annotated, summary = check_hops(self.trace())
        self.assertFalse(summary["vantageBoundApplied"])
        self.assertEqual(summary["method"], "PAIRWISE_SPEED_OF_LIGHT_BOUND")
        self.assertEqual(summary["vantageContradictedHops"], [])
        self.assertEqual(summary["contradictedHops"], [7])

    def test_a_claim_closer_in_time_than_in_distance_is_refuted_on_its_own(self):
        # 13 ms round trip is at most 1,950 km at the speed of light; Dallas to Cedar Knolls is about 2,170 km.
        # The pairwise check cannot see this: 13 + 12.95 ms allows 3,900 km between the two hops.
        self.assertEqual(check_hops(self.trace())[1]["contradictedHops"], [7])
        annotated, summary = check_hops(self.trace(), vantage=DALLAS_VANTAGE)
        by_hop = {h["hop"]: h for h in annotated}
        self.assertEqual(summary["contradictedHops"], [7, 10])
        self.assertEqual(summary["vantageContradictedHops"], [7, 10])
        self.assertEqual(summary["method"], "PAIRWISE_AND_VANTAGE_SPEED_OF_LIGHT_BOUND")
        check = by_hop[10]["geo_check"]
        self.assertEqual(check["status"], STATUS_CONTRADICTED)
        self.assertEqual(check["basis"], [BASIS_VANTAGE])
        self.assertGreater(check["vantage_bound"]["distance_km"], check["vantage_bound"]["max_km"])
        self.assertEqual(by_hop[10]["geo_physically_impossible"], True)

    def test_a_vantage_refuted_claim_resolves_its_pairs_so_no_correct_claim_is_blamed(self):
        hops = [hop(1, "a", 2.0, BUFFALO), hop(2, "b", 2.0, DALLAS)]
        self.assertEqual(len(check_hops(hops)[1]["contradictedHops"]), 1)   # pairwise: one of two, undecided
        annotated, summary = check_hops(hops, vantage=DALLAS_VANTAGE)
        self.assertEqual(summary["contradictedHops"], [1])                  # Buffalo cannot be 2 ms from Dallas
        by_hop = {h["hop"]: h for h in annotated}
        self.assertEqual(by_hop[1]["geo_check"]["basis"], [BASIS_VANTAGE, BASIS_PAIRWISE])
        self.assertEqual(by_hop[2]["geo_check"]["status"], STATUS_NOT_REFUTED)
        self.assertEqual(summary["conflictingPairs"], 1)

    def test_possible_but_implausible_claims_are_never_flagged(self):
        # The bound is the speed of light in vacuum: slow routes, detours and far claims at high RTT pass.
        hops = [hop(1, "a", 57.89, TORONTO), hop(2, "b", 136.21, NEW_YORK), hop(3, "c", 66.26, LISBON)]
        annotated, summary = check_hops(hops, vantage=DALLAS_VANTAGE)
        self.assertEqual(summary["contradictedHops"], [])
        self.assertTrue(all(h["geo_check"]["status"] == STATUS_NOT_REFUTED for h in annotated))

    def test_a_vague_vantage_loosens_the_bound(self):
        hops = [hop(1, "a", 13.01, CEDAR_KNOLLS)]
        self.assertEqual(check_hops(hops, vantage=DALLAS_VANTAGE)[1]["contradictedHops"], [1])
        vague = {**DALLAS_VANTAGE, "accuracy_km": 500}
        self.assertEqual(check_hops(hops, vantage=vague)[1]["contradictedHops"], [])

    def test_the_vantage_position_is_not_copied_into_the_result(self):
        secret = {"lat": 32.91234, "lon": -96.63456, "accuracy_km": 21.5}   # distinct from every claim's coordinates
        annotated, summary = check_hops(self.trace(), vantage=secret)
        self.assertEqual(summary["vantageContradictedHops"], [7, 10])
        blob = json.dumps([annotated, summary])
        for needle in ("32.91234", "-96.63456", "21.5"):
            self.assertNotIn(needle, blob)

    def test_an_unusable_vantage_is_ignored_not_guessed(self):
        for bad in ({"lat": 95.0, "lon": 0.0}, {"lat": "x", "lon": 1}, {"lon": 1.0}, "Dallas", 5, {}):
            annotated, summary = check_hops(self.trace(), vantage=bad)
            self.assertFalse(summary["vantageBoundApplied"], bad)
            self.assertEqual(summary["contradictedHops"], [7])

    def test_the_vantage_comes_from_the_environment_and_defaults_its_accuracy(self):
        self.assertIsNone(vantage_from_env({}))
        self.assertIsNone(vantage_from_env({"SCYTHE_PROBE_VANTAGE_LAT": "32.78"}))
        self.assertIsNone(vantage_from_env({"SCYTHE_PROBE_VANTAGE_LAT": "999", "SCYTHE_PROBE_VANTAGE_LON": "1"}))
        found = vantage_from_env({"SCYTHE_PROBE_VANTAGE_LAT": "32.78", "SCYTHE_PROBE_VANTAGE_LON": "-96.8"})
        self.assertEqual(found, {"lat": 32.78, "lon": -96.8, "accuracy_km": 100.0, "config_id": None})
        found = vantage_from_env({"SCYTHE_PROBE_VANTAGE_LAT": "32.78", "SCYTHE_PROBE_VANTAGE_LON": "-96.8",
                                  "SCYTHE_PROBE_VANTAGE_ACCURACY_KM": "30"})
        self.assertEqual(found["accuracy_km"], 30.0)

    def test_a_missing_accuracy_defaults_but_a_malformed_one_disables_the_bound(self):
        base = {"SCYTHE_PROBE_VANTAGE_LAT": "42.893", "SCYTHE_PROBE_VANTAGE_LON": "-78.873"}
        for missing in ({}, {"SCYTHE_PROBE_VANTAGE_ACCURACY_KM": ""}, {"SCYTHE_PROBE_VANTAGE_ACCURACY_KM": "  "}):
            self.assertEqual(vantage_from_env({**base, **missing})["accuracy_km"], 100.0, missing)
        for bad in ("garbage", "-1", "nan", "inf", "-inf", "1e999", "10 km"):
            self.assertIsNone(vantage_from_env({**base, "SCYTHE_PROBE_VANTAGE_ACCURACY_KM": bad}), bad)
            annotated, summary = check_hops(self.trace(), vantage=vantage_from_env(
                {**base, "SCYTHE_PROBE_VANTAGE_ACCURACY_KM": bad}))
            self.assertFalse(summary["vantageBoundApplied"], bad)
        for bad in ("garbage", -1, float("nan"), float("inf"), True):
            self.assertFalse(check_hops(self.trace(), vantage={**BUFFALO_PROBE, "accuracy_km": bad})[1]
                             ["vantageBoundApplied"], bad)
        self.assertEqual(vantage_from_env({**base, "SCYTHE_PROBE_VANTAGE_ACCURACY_KM": "0"})["accuracy_km"], 0.0)

    def test_the_config_id_ties_a_result_to_its_configuration_without_carrying_a_position(self):
        base = {"SCYTHE_PROBE_VANTAGE_LAT": "42.893", "SCYTHE_PROBE_VANTAGE_LON": "-78.873"}
        self.assertIsNone(check_hops(self.trace(), vantage=vantage_from_env(base))[1]["vantageConfigId"])
        with_id = vantage_from_env({**base, "SCYTHE_PROBE_VANTAGE_ID": "dedirock-egress-v1"})
        self.assertEqual(check_hops(self.trace(), vantage=with_id)[1]["vantageConfigId"], "dedirock-egress-v1")
        self.assertIsNone(check_hops(self.trace())[1]["vantageConfigId"])         # no vantage, no id
        for bad in ("42.893,-78.873", "has space", "-leading-dash", "x" * 65, "a/b"):
            self.assertIsNone(vantage_from_env({**base, "SCYTHE_PROBE_VANTAGE_ID": bad}), bad)

    def test_slack_is_applied_once_per_claim_to_the_vantage_bound(self):
        d = haversine_km(*DALLAS, *CLEVELAND)
        rtt = (d - 40) / C_KM_PER_RTT_MS                 # bound 40 km short of the distance
        no_acc = {**DALLAS_VANTAGE, "accuracy_km": 0}
        self.assertEqual(check_hops([hop(1, "a", rtt, CLEVELAND)], vantage=no_acc)[1]["contradictedHops"], [])
        self.assertEqual(check_hops([hop(1, "a", rtt, CLEVELAND)], vantage=no_acc, slack_km=0)[1]["contradictedHops"], [1])


if __name__ == "__main__":
    unittest.main()


class MinAccuracyFloorTests(unittest.TestCase):
    """The floor is off by default and only widens limits by a fixed distance."""
    def _pair(self, km_apart_claim, rtt=1.0):
        near = hop(1, "a", rtt, BUFFALO)
        far = hop(2, "b", rtt, km_apart_claim)
        return [near, far]

    def test_default_is_no_floor_and_changes_nothing(self):
        hops = self._pair(CHICAGO)          # 727 km apart, 2 ms of round trip allows 300 km + slack
        base = check_hops(hops)
        self.assertEqual(base[1]["contradictedHops"], check_hops(hops, min_accuracy_km=0.0)[1]["contradictedHops"])
        self.assertEqual(base[1]["minClaimAccuracyKm"], 0.0)

    def test_a_floor_rescues_a_near_miss_but_not_a_gross_one(self):
        near_miss = [hop(1, "a", 2.0, BUFFALO), hop(2, "b", 2.0, CHICAGO)]   # 599.6 + 50 = 650 < 727
        self.assertEqual(check_hops(near_miss)[1]["contradictedHops"] != [], True)
        self.assertEqual(check_hops(near_miss, min_accuracy_km=40.0)[1]["contradictedHops"], [])
        gross = [hop(1, "a", 1.0, BUFFALO), hop(2, "b", 1.0, DALLAS)]
        self.assertNotEqual(check_hops(gross, min_accuracy_km=250.0)[1]["contradictedHops"], [])

    def test_the_hop_8_dallas_claim_stays_refuted_by_the_vantage_bound_at_a_250_km_floor(self):
        hops = [hop(7, "chi", 12.61, CHICAGO), hop(8, "dal", 3.941, DALLAS)]
        vantage = {"lat": BUFFALO[0], "lon": BUFFALO[1], "accuracy_km": 100.0}
        summary = check_hops(hops, vantage=vantage, min_accuracy_km=250.0)[1]
        self.assertEqual(summary["vantageContradictedHops"], [8])
        self.assertEqual(summary["minClaimAccuracyKm"], 250.0)

    def test_the_floor_never_lowers_a_larger_reported_accuracy(self):
        a = hop(1, "a", 1.0, BUFFALO)
        b = hop(2, "b", 1.0, DALLAS)
        b["geo"]["accuracy_km"] = 5000
        self.assertEqual(check_hops([a, b], min_accuracy_km=10.0)[1]["contradictedHops"], [])

    def test_a_bad_floor_is_no_floor(self):
        hops = [hop(1, "a", 2.0, BUFFALO), hop(2, "b", 2.0, CHICAGO)]
        for bad in (-5.0, float("nan"), float("inf"), True, "250", None):
            self.assertEqual(check_hops(hops, min_accuracy_km=bad)[1]["minClaimAccuracyKm"], 0.0, bad)
        for bad in (None, "", "abc", "-3", "nan", "0"):
            env = {} if bad is None else {MIN_CLAIM_ACCURACY_ENV: bad}
            self.assertEqual(min_claim_accuracy_from_env(env), 0.0, bad)
        self.assertEqual(min_claim_accuracy_from_env({MIN_CLAIM_ACCURACY_ENV: " 200 "}), 200.0)


class RttDistanceLabelTests(unittest.TestCase):
    @staticmethod
    def _geo_inference():
        """geo_inference imports scipy.optimize at module level for its trilateration; the platform CI job does
        not install scipy and fails on skips. detect_relay_anomaly needs only numpy, so where scipy is missing
        the import gets a stand-in for the duration of the import."""
        try:
            import geo_inference
            return geo_inference
        except ModuleNotFoundError as error:
            if (error.name or "").split(".")[0] != "scipy":
                raise
        optimize = types.ModuleType("scipy.optimize")
        optimize.least_squares = optimize.differential_evolution = None
        scipy = types.ModuleType("scipy")
        scipy.optimize = optimize
        with mock.patch.dict(sys.modules, {"scipy": scipy, "scipy.optimize": optimize}):
            import geo_inference
        return geo_inference

    def test_bins_are_named_for_the_ratio_not_a_cause(self):
        gi = self._geo_inference()
        bu, ch = BUFFALO, CHICAGO     # 727 km apart (fibre bound of the differential check, 0.66c)
        for rtt, expect in ((6.0, gi.RTT_DISTANCE_MINOR), (4.0, gi.RTT_DISTANCE_MAJOR), (2.0, gi.RTT_DISTANCE_SEVERE)):
            out = gi.detect_relay_anomaly(bu[0], bu[1], rtt, ch[0], ch[1], tolerance=1.0)
            self.assertFalse(out["plausible"], rtt)
            self.assertEqual(out["anomaly"], expect, (rtt, out))
        ok = gi.detect_relay_anomaly(bu[0], bu[1], 100.0, ch[0], ch[1])
        self.assertTrue(ok["plausible"]); self.assertIsNone(ok["anomaly"])
        for name in (gi.RTT_DISTANCE_MINOR, gi.RTT_DISTANCE_MAJOR, gi.RTT_DISTANCE_SEVERE):
            for cause in ("spoof", "relay", "vpn", "tunnel"):
                self.assertNotIn(cause, name)
        self.assertEqual(set(gi.LEGACY_ANOMALY_NAMES.values()),
                         {gi.RTT_DISTANCE_MINOR, gi.RTT_DISTANCE_MAJOR, gi.RTT_DISTANCE_SEVERE})


def trace_104_233_0_10():
    """The 104.233.0.10 trace pasted on 2026-12-23: hops start at 3, hop 8 is a Dallas claim at 3.94 ms."""
    rows = [(3, "10.8.12.17", 1.23, None), (4, "10.8.3.129", 1.94, None), (5, "10.8.5.101", 0.59, None),
            (6, "62.115.43.198", 3.18, BUFFALO), (7, "62.115.141.183", 12.61, CHICAGO),
            (8, "154.54.168.5", 3.94, DALLAS), (9, "62.115.208.11", 13.79, CHICAGO),
            (10, "154.54.45.18", 10.72, CHICAGO), (11, "38.104.103.73", 14.65, CHICAGO)]
    return [hop(n, ip, rtt, place) for n, ip, rtt, place in rows]


class DifferentialNumberingAndAnchorTests(unittest.TestCase):
    def _subset(self, hops):
        return [{"lat": h["geo"]["lat"], "lon": h["geo"]["lon"], "rtt_ms": h["rtt_ms"],
                 "_trace_index": i, "_ttl": h["hop"]} for i, h in enumerate(hops) if h.get("geo")]

    def test_hop_and_from_are_hop_numbers_not_list_positions(self):
        hops = trace_104_233_0_10()
        subset = self._subset(hops)
        records = differential_records([{"hop": 3, "from": 2, "anomaly": "x", "ratio": 1.2}], subset)
        self.assertEqual(len(records), 1)
        record = records[0]
        self.assertEqual((record["hop"], record["from"]), (9, 8))             # hop numbers
        self.assertEqual((record["trace_index"], record["from_trace_index"]), (6, 5))   # list positions
        self.assertEqual((record["ttl"], record["from_ttl"]), (9, 8))
        self.assertEqual(hops[record["trace_index"]]["hop"], 9)

    def test_a_subset_index_that_does_not_exist_is_skipped(self):
        subset = self._subset(trace_104_233_0_10())
        self.assertEqual(differential_records([{"hop": 99, "from": 1}, {"hop": 2, "from": -1}], subset), [])

    def test_the_hop_9_flag_is_the_hop_8_dallas_claim_counted_again(self):
        gi = RttDistanceLabelTests._geo_inference()
        hops = trace_104_233_0_10()
        subset = self._subset(hops)
        found = gi.GeoInferenceEngine.check_path_anomalies(None, subset)
        records = differential_records(found, subset)
        self.assertEqual([(r["hop"], r["from"]) for r in records], [(9, 8)])
        for record in records:
            hops[record["trace_index"]]["physics_anomaly"] = {**record, "type": record["anomaly"]}
        annotated, summary = check_hops(hops, vantage={"lat": BUFFALO[0], "lon": BUFFALO[1], "accuracy_km": 100})
        self.assertEqual(summary["contradictedHops"], [8])
        marked = mark_contradicted_anchors(annotated)
        self.assertEqual(marked, [9])
        flag = next(h for h in annotated if h["hop"] == 9)["physics_anomaly"]
        self.assertTrue(flag["anchor_contradicted"])
        self.assertEqual(flag["contradicted_hops"], [8])
        self.assertEqual(flag["type"], gi.RTT_DISTANCE_MINOR)       # the record is kept, not deleted
        self.assertIn("SAME ERROR", flag["note"])

    def test_an_anomaly_between_uncontradicted_claims_is_left_alone(self):
        hops = [hop(6, "a", 3.0, BUFFALO), hop(7, "b", 12.0, CHICAGO)]
        hops[1]["physics_anomaly"] = {"hop": 7, "from": 6, "type": "rtt_distance_minor"}
        annotated, _ = check_hops(hops)
        before = json.dumps(annotated, sort_keys=True)
        self.assertEqual(mark_contradicted_anchors(annotated), [])
        self.assertEqual(json.dumps(annotated, sort_keys=True), before)

    def test_the_contradicted_hop_itself_being_the_anomalous_one_is_also_marked(self):
        hops = [hop(6, "a", 3.0, BUFFALO), hop(8, "b", 3.94, DALLAS)]
        hops[1]["physics_anomaly"] = {"hop": 8, "from": 6, "type": "rtt_distance_severe"}
        annotated, _ = check_hops(hops, vantage={"lat": BUFFALO[0], "lon": BUFFALO[1], "accuracy_km": 100})
        self.assertEqual(mark_contradicted_anchors(annotated), [8])

    def test_the_legacy_from_without_from_ttl_is_read_as_a_hop_number_and_missing_hops_are_ignored(self):
        hops = [hop(9, "a", 3.0, BUFFALO)]
        hops[0]["physics_anomaly"] = {"hop": 9, "from": 123, "type": "x"}
        annotated, _ = check_hops(hops)
        self.assertEqual(mark_contradicted_anchors(annotated), [])


class DifferentialMinimumDeltaTests(unittest.TestCase):
    @staticmethod
    def _pair(rtt_a, rtt_b, place_a=BUFFALO, place_b=CHICAGO):
        return [{"lat": place_a[0], "lon": place_a[1], "rtt_ms": rtt_a},
                {"lat": place_b[0], "lon": place_b[1], "rtt_ms": rtt_b}]

    def setUp(self):
        self.gi = RttDistanceLabelTests._geo_inference()
        self.check = lambda hops, **kw: self.gi.GeoInferenceEngine.check_path_anomalies(None, hops, **kw)

    def test_a_tenth_of_a_millisecond_difference_is_not_evaluated_and_is_reported_as_skipped(self):
        # the 2026-12-23 dedirock trace: hops 9 and 10 answered in 10.355 and 10.45 ms
        hops = self._pair(10.355, 10.45)
        self.assertEqual([a["anomaly"] for a in self.check(hops, min_delta_rtt_ms=0.0)],
                         [self.gi.RTT_DISTANCE_SEVERE])          # what it used to flag
        skipped = []
        self.assertEqual(self.check(hops, skipped=skipped), [])
        self.assertEqual(skipped, [{"hop": 1, "from": 0, "delta_rtt_ms": 0.095}])

    def test_the_floor_is_the_calibrated_3_ms(self):
        self.assertEqual(self.gi.MIN_DIFFERENTIAL_RTT_DELTA_MS, 3.0)

    def test_the_boundary_and_larger_differences_are_still_evaluated(self):
        floor = self.gi.MIN_DIFFERENTIAL_RTT_DELTA_MS
        at = self._pair(10.0, 10.0 + floor)
        skipped = []
        self.assertEqual(len(self.check(at, skipped=skipped)), 1)
        self.assertEqual(skipped, [])
        below = self._pair(10.0, 10.0 + floor - 0.001)
        self.assertEqual(self.check(below, skipped=skipped), [])
        self.assertEqual(len(skipped), 1)

    def test_a_2_ms_difference_that_cleared_the_old_1_ms_floor_is_now_skipped(self):
        hops = self._pair(10.0, 12.0)
        self.assertEqual([a["anomaly"] for a in self.check(hops, min_delta_rtt_ms=1.0)],
                         [self.gi.RTT_DISTANCE_SEVERE])
        skipped = []
        self.assertEqual(self.check(hops, skipped=skipped), [])
        self.assertEqual(skipped, [{"hop": 1, "from": 0, "delta_rtt_ms": 2.0}])

    def test_the_hop_8_to_9_pair_of_the_104_233_0_10_trace_is_still_evaluated(self):
        # Dallas claim at 3.94 ms then Chicago at 13.79 ms: 9.85 ms is well above the floor
        found = self.check(self._pair(3.94, 13.79, DALLAS, CHICAGO))
        self.assertEqual([a["anomaly"] for a in found], [self.gi.RTT_DISTANCE_MINOR])

    def test_no_or_negative_difference_is_silent_as_before_and_skipped_is_optional(self):
        skipped = []
        self.assertEqual(self.check(self._pair(10.0, 10.0), skipped=skipped), [])
        self.assertEqual(self.check(self._pair(12.0, 10.0), skipped=skipped), [])
        self.assertEqual(skipped, [])
        self.assertEqual(self.check(self._pair(10.0, 10.2)), [])      # skipped=None works

    def test_a_negative_delta_does_not_flag_even_when_the_absolute_difference_would(self):
        # Buffalo at 14 ms then Dallas at 10 ms: a 4 ms drop. Using abs() or swapping the hops would
        # put 3,500 km against a 4 ms fibre bound and flag rtt_distance_severe.
        hops = self._pair(14.0, 10.0, BUFFALO, DALLAS)
        self.assertEqual([a["anomaly"] for a in self.check(hops, min_delta_rtt_ms=0.0)], [])
        skipped = []
        self.assertEqual(self.check(hops, skipped=skipped), [])
        self.assertEqual(skipped, [])
        swapped = self._pair(10.0, 14.0, DALLAS, BUFFALO)
        self.assertEqual([a["anomaly"] for a in self.check(swapped)], [self.gi.RTT_DISTANCE_SEVERE])


class DifferentialPrivateHopTests(unittest.TestCase):
    NON_PUBLIC = (
        "10.8.12.17", "172.16.4.1", "192.168.1.1", "100.64.0.1",
        "127.0.0.1", "169.254.1.1", "::1", "fc00::1", "fe80::1",
    )

    @staticmethod
    def _located(ip, rtt, place):
        return {"ip": ip, "lat": place[0], "lon": place[1], "rtt_ms": rtt}

    def setUp(self):
        self.gi = RttDistanceLabelTests._geo_inference()
        self.check = lambda hops, **kw: self.gi.GeoInferenceEngine.check_path_anomalies(None, hops, **kw)

    def test_non_public_addresses_are_classified_as_ineligible(self):
        for ip in self.NON_PUBLIC:
            self.assertTrue(self.gi.hop_ip_is_non_public({"ip": ip}), ip)
        for ip in ("1.1.1.1", "8.8.8.8", "62.115.43.198"):
            self.assertFalse(self.gi.hop_ip_is_non_public({"ip": ip}), ip)
        self.assertFalse(self.gi.hop_ip_is_non_public({"lat": 1, "lon": 2, "rtt_ms": 3}))
        self.assertFalse(self.gi.hop_ip_is_non_public({"ip": "*"}))
        self.assertFalse(self.gi.hop_ip_is_non_public({"ip": "router.example"}))

    def test_a_private_hop_is_neither_anchor_nor_target(self):
        public_pair = [self._located("1.1.1.1", 3.94, DALLAS),
                       self._located("8.8.8.8", 13.79, CHICAGO)]
        self.assertEqual([a["anomaly"] for a in self.check(public_pair)], [self.gi.RTT_DISTANCE_MINOR])
        for ip in self.NON_PUBLIC:
            as_target = [self._located("1.1.1.1", 3.94, DALLAS),
                         self._located(ip, 13.79, CHICAGO)]
            as_anchor = [self._located(ip, 3.94, DALLAS),
                         self._located("8.8.8.8", 13.79, CHICAGO)]
            self.assertEqual(self.check(as_target), [], ip)
            self.assertEqual(self.check(as_anchor), [], ip)

    def test_a_private_hop_between_two_public_hops_is_bridged(self):
        hops = [self._located("1.1.1.1", 3.94, DALLAS),
                self._located("10.8.12.17", 8.0, BUFFALO),
                self._located("8.8.8.8", 13.79, CHICAGO)]
        found = self.check(hops)
        self.assertEqual([(a["hop"], a["from"], a["anomaly"]) for a in found],
                         [(2, 0, self.gi.RTT_DISTANCE_MINOR)])

    def test_cgnat_is_skipped_even_though_it_is_not_is_private_on_this_interpreter(self):
        hops = [self._located("1.1.1.1", 3.94, DALLAS),
                self._located("100.64.12.8", 13.79, CHICAGO)]
        self.assertEqual(self.check(hops), [])
