"""Tests for venue_day and edmonds_lines on small synthetic detection documents."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import venue_day as vd  # noqa: E402
import edmonds_lines as el  # noqa: E402


def doc(set_id, site, n=3):
    return {"set_id": set_id, "site_key": site, "visits": [{"position": i, "centre_hz": 430e6 + i * 1e5, "lines": [], "error": None, "clipping_pct": 0.0} for i in range(n)]}


class VenueDay(unittest.TestCase):
    def test_runs_of_one_venue_and_day_become_one_pseudo_run(self):
        docs = {d["set_id"]: d for d in (doc("run_20261205_edmonds_173mm", "ed"), doc("run_20261205_edmonds_538mm", "ed"), doc("run_20261206_edmonds", "ed"), doc("run_20261205_other", "ot"))}
        m = vd.merge_by_venue_day(docs)
        self.assertEqual(sorted(m), ["venueday_ed_20261205", "venueday_ed_20261206", "venueday_ot_20261205"])
        self.assertEqual(len(m["venueday_ed_20261205"]["visits"]), 6)
        self.assertEqual(m["venueday_ed_20261205"]["members"], ["run_20261205_edmonds_173mm", "run_20261205_edmonds_538mm"])
        self.assertEqual({v["member_run"] for v in m["venueday_ed_20261205"]["visits"]}, {"run_20261205_edmonds_173mm", "run_20261205_edmonds_538mm"})

    def test_a_run_id_without_a_date_is_refused(self):
        with self.assertRaises(ValueError):
            vd.venue_day_key({"set_id": "mukilteo_antoff", "site_key": "x"})

    def test_merging_does_not_change_the_inputs(self):
        d = doc("run_20261205_a", "s"); docs = {d["set_id"]: d}
        vd.merge_by_venue_day(docs)
        self.assertNotIn("member_run", d["visits"][0])


class LengthLines(unittest.TestCase):
    def ln(self, f, snr):
        return {"freq_hz": f, "persistence": 0.9, "mean_snr_db": snr, "covering_visits": 3}

    def test_lines_are_grouped_by_which_lengths_see_them(self):
        cl = el.compare({"173": [self.ln(430.000e6, 20), self.ln(440.000e6, 15)], "345": [self.ln(430.001e6, 18)], "538": [self.ln(430.0005e6, 19), self.ln(450e6, 12)]})
        pat = {tuple(c["labels"]): round(c["freq_hz"] / 1e6) for c in cl}
        self.assertEqual(pat[("173", "345", "538")], 430)
        self.assertEqual(pat[("173",)], 440)
        self.assertEqual(pat[("538",)], 450)

    def test_the_strongest_reading_per_length_is_kept(self):
        cl = el.compare({"a": [self.ln(430e6, 10), self.ln(430.002e6, 14)]})
        self.assertEqual(cl[0]["by_label"]["a"]["mean_snr_db"], 14)


if __name__ == "__main__":
    unittest.main()
