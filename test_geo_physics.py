import unittest

from geo_physics import (BOUNDARY, C_KM_PER_RTT_MS, STATUS_CONTRADICTED, STATUS_NOT_CHECKED,
                         STATUS_NOT_REFUTED, check_hops, haversine_km)

BUFFALO = (42.8864, -78.8784)
CHICAGO = (41.8781, -87.6298)
DALLAS = (32.7767, -96.7970)
TORONTO = (43.6532, -79.3832)
MONTREAL = (45.5017, -73.5673)
WATTRELOS = (50.7000, 3.2167)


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


if __name__ == "__main__":
    unittest.main()
