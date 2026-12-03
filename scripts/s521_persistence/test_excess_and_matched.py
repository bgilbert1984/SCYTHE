"""Tests for excess_spectrum and venue_controls on synthetic spectra whose truth is known."""
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import persistence_pass as pp  # noqa: E402
import excess_spectrum as ex  # noqa: E402
import venue_controls as vc  # noqa: E402

N = pp.NFFT


class ExcessSpectrum(unittest.TestCase):
    def test_a_uniform_rise_reads_as_that_rise_on_the_common_axis(self):
        load = np.full(N, -10.0)
        off, e = ex.excess_on_axis(load + 6.0, 430e6, load, 430e6)
        m = ex.visit_metrics(e, off)
        self.assertAlmostEqual(m["median_db"], 6.0, places=1)
        self.assertEqual(m["narrow_lines"], 0)

    def test_the_axis_is_absolute_not_relative_to_the_centre(self):
        load = np.full(N, -10.0); load[N // 2 + 400] = 5.0                         # a load line 200 kHz above the load centre
        ant = np.full(N, -10.0); ant[N // 2 + 400 - 200] = 5.0                     # the same RF line, antenna-on centre 100 kHz higher
        off, e = ex.excess_on_axis(ant, 430e6 + 100e3, load, 430e6)
        self.assertLess(abs(float(np.nanmax(e))), 1.0)                              # no excess: the line is at the same absolute frequency

    def test_outside_the_overlap_is_not_counted(self):
        load = np.full(N, -10.0)
        off, e = ex.excess_on_axis(load, 430e6 + 500e3, load, 430e6)
        self.assertTrue(np.isnan(e).any())
        self.assertAlmostEqual(ex.visit_metrics(e, off)["median_db"], 0.0, places=1)

    def test_a_narrow_line_is_counted_and_a_broad_bump_is_not(self):
        off = (np.arange(N) - N // 2) * pp.BIN_HZ
        e = np.zeros(N); e[N // 2 + 700] = 15.0
        e[N // 2 - 800: N // 2 - 700] = 12.0                                         # 100 bins (50 kHz) wide
        m = ex.visit_metrics(e, off)
        self.assertEqual(m["narrow_lines"], 1)

    def test_no_line_in_the_dc_guard_or_at_the_canary(self):
        off = (np.arange(N) - N // 2) * pp.BIN_HZ
        e = np.zeros(N); e[N // 2 + 2] = 20.0; e[int(round(pp.CANARY_HZ / pp.BIN_HZ)) + N // 2] = 20.0
        self.assertEqual(ex.visit_metrics(e, off)["narrow_lines"], 0)


class VenueMatched(unittest.TestCase):
    def index(self):
        def snr(line):
            s = np.zeros(N)
            if line:
                s[N // 2 + 400] = 20.0                                              # +200 kHz from centre
            return s
        idx = []
        for sid, line in (("loadX", True), ("loadY", False)):
            for i in range(3):
                idx.append((sid, 430e6 + i * 1000.0, snr(line)))
        return idx

    def classified(self):
        f = 430e6 + 200e3
        return [{"freq_hz": f, "freq_min_hz": f, "freq_max_hz": f, "class": "MULTI_SITE_PARTIAL", "load_control": {"state": "LOAD_PRESENT"},
                 "per_run": {"runX": {"state": "DETECTING"}, "runY": {"state": "DETECTING"}, "runZ": {"state": "DETECTING"}, "runQ": {"state": "QUIET"}}},
                {"freq_hz": f, "freq_min_hz": f, "freq_max_hz": f, "class": "SINGLE_RUN", "load_control": {"state": "LOAD_ABSENT"}, "per_run": {"runX": {"state": "DETECTING"}}}]

    def test_each_run_is_judged_only_by_its_own_venues_controls(self):
        run_site = {"runX": "X", "runY": "Y", "runZ": "Z", "runQ": "X"}
        out = vc.matched_states(self.classified(), run_site, {"loadX": "X", "loadY": "Y"}, self.index())
        self.assertEqual(len(out), 1)                                              # single-run lines are not included
        m = out[0]["matched"]
        self.assertEqual(m["runX"]["state"], "LOAD_PRESENT")
        self.assertEqual(m["runY"]["state"], "LOAD_ABSENT")
        self.assertEqual(m["runZ"]["state"], "NO_MATCHED_CONTROL")
        self.assertNotIn("runQ", m)                                                # only detecting runs are paired
        self.assertEqual(out[0]["matched_verdict"], "PRESENT_AT_A_MATCHED_VENUE")

    def test_absent_everywhere_it_is_matched_but_untested_elsewhere(self):
        run_site = {"runX": "Y", "runY": "Y", "runZ": "Z", "runQ": "Y"}
        out = vc.matched_states(self.classified(), run_site, {"loadX": "X", "loadY": "Y"}, self.index())
        self.assertEqual(out[0]["matched_verdict"], "ABSENT_WHERE_MATCHED_ELSE_UNTESTED")
        run_site["runZ"] = "Y"
        out = vc.matched_states(self.classified(), run_site, {"loadX": "X", "loadY": "Y"}, self.index())
        self.assertEqual(out[0]["matched_verdict"], "ABSENT_AT_ALL_MATCHED_VENUES")

    def test_too_few_matched_captures_is_not_a_verdict(self):
        run_site = {"runX": "X", "runY": "X", "runZ": "X", "runQ": "X"}
        thin = [i for i in self.index() if i[0] != "loadX"] + [i for i in self.index() if i[0] == "loadX"][:2]
        out = vc.matched_states(self.classified(), run_site, {"loadX": "X", "loadY": "Y"}, thin)
        self.assertEqual(out[0]["matched_verdict"], "NO_USABLE_MATCHED_CONTROL")


if __name__ == "__main__":
    unittest.main()
