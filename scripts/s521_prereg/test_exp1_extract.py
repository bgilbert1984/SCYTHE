"""Synthetic tests for the experiment 1 extraction step (no capture data, no IQ). Run from this directory with numpy: python test_exp1_extract.py"""
import copy
import json
import os
import shutil
import tempfile
import unittest

import exp1_analysis as ea
import exp1_extract as ex
import prereg as pr

HERE = os.path.dirname(os.path.abspath(__file__))
REC = pr.load_json(os.path.join(HERE, "records", "exp1_antenna_length.sealed.json"))
SPEC = REC["spec"]
REV = SPEC["preprocessing"]["dataset_revision"]
CENTRES = [429_000_000.0 + 100_000.0 * i for i in range(30)]


def det_doc(set_id, lines_abs, mode="settled", kind="runs", visits_per=3, snr_key="lines"):
    """lines_abs: {absolute Hz: snr dB} detected at every visit that observes it."""
    visits = []
    for c in CENTRES:
        for _ in range(visits_per):
            ls = [(f - c, s) for f, s in lines_abs.items() if abs(f - c) < pp_edge() and abs(f - c) > 20_000.0 and abs(abs(f - c) - 255_996.0) > 2_000.0]
            visits.append({"centre_hz": c, "error": None, "clipping_pct": 0.0, "lines": ls})
    return {"set_id": set_id, "kind": kind, "window_mode": mode, "provenance": {"source_dataset_revision": REV}, "visits": visits}


def pp_edge():
    return ex.pp.EDGE_HZ


def exc_doc(run, load, median_db, n=12):
    vs = [{"gate_passed": True, "clipping_pct": 0.0, "settled_too_short": False, "median_db": median_db + 0.1 * (i - n // 2)} for i in range(n)]
    vs += [{"gate_passed": False, "clipping_pct": 0.0, "settled_too_short": False, "median_db": 99.0}, {"gate_passed": True, "clipping_pct": 0.5, "settled_too_short": False, "median_db": 99.0},
           {"gate_passed": True, "clipping_pct": 0.0, "settled_too_short": True, "median_db": 99.0}]
    return {"run": run, "load": load, "visits": vs}


def world(c_lines, r_lines, extra_per_run=None):
    """c_lines / r_lines: {abs Hz: snr}; r lines also sit in the load baseline. Returns run, load and excess docs for the spec's blocks."""
    runs, loads, exs = {}, {}, {}
    for name, b in SPEC["population"]["blocks"].items():
        rr = list(b["runs"]) + b.get("same_length_repeat_control", [])[:1]
        for r in rr:
            lines = dict(c_lines); lines.update(r_lines)
            lines.update((extra_per_run or {}).get(r, {}))
            runs[r] = det_doc(r, lines)
            exs[r] = exc_doc(r, b["load_baseline"], 5.0)
        loads[b["load_baseline"]] = det_doc(b["load_baseline"], r_lines, mode="whole", kind="load")
    return runs, loads, exs


C = {430_001_000.0 + 10_000.0 * i: 25.0 for i in range(3)}
R = {431_005_000.0 + 10_000.0 * i: 22.0 for i in range(3)}


class Build(unittest.TestCase):
    def test_lines_classes_levels_and_excess_are_assembled(self):
        t = ex.build_table(SPEC, *world(C, R))
        b = t["blocks"]["B1_edmonds8431_20261205"]
        freqs = [ln["freq_hz"] for ln in b["lines"]]
        for f in list(C) + list(R):
            self.assertIn(f, freqs)
        self.assertEqual(len(b["lines"]), 6)
        for ln in b["lines"]:
            self.assertEqual(sorted(ln["levels_db"]), sorted(b["run_broadband_excess_db"]))
        self.assertAlmostEqual(b["lines"][0]["levels_db"][SPEC["population"]["blocks"]["B1_edmonds8431_20261205"]["runs"][0]], 25.0)
        self.assertEqual(sorted(b["load_baseline_lines_hz"]), sorted(R))
        self.assertAlmostEqual(list(b["run_broadband_excess_db"].values())[0], 5.0, places=1)      # the bad visits (99 dB) are filtered out
        self.assertEqual(ea.classify(430_001_000.0, b["load_baseline_lines_hz"]), "C")
        self.assertEqual(ea.classify(431_005_000.0, b["load_baseline_lines_hz"]), "R")

    def test_the_rack_run_is_measured_but_contributes_no_lines(self):
        runs, loads, exs = world(C, R, extra_per_run={"run_20261205_admiral327mm": {432_007_000.0: 30.0}})
        t = ex.build_table(SPEC, runs, loads, exs)
        b2 = t["blocks"]["B2_edmonds456_20261205"]
        self.assertIn("run_20261205_admiral327mm", b2["run_broadband_excess_db"])
        self.assertNotIn(432_007_000.0, [ln["freq_hz"] for ln in b2["lines"]])
        self.assertNotIn("run_20261205_admiral327mm", t["blocks"]["B1_edmonds8431_20261205"]["run_broadband_excess_db"])

    def test_a_line_in_one_run_is_measured_in_the_others_with_censoring(self):
        b = SPEC["population"]["blocks"]["B3_hwy99_20261202"]
        runs, loads, exs = world(C, R, extra_per_run={b["runs"][0]: {430_503_000.0: 28.0}})
        t = ex.build_table(SPEC, runs, loads, exs)
        ln = next(x for x in t["blocks"]["B3_hwy99_20261202"]["lines"] if x["freq_hz"] == 430_503_000.0)
        self.assertAlmostEqual(ln["levels_db"][b["runs"][0]], 28.0)
        self.assertAlmostEqual(ln["levels_db"][b["runs"][1]], ea.DETECT_DB)        # not detected there: censored at the threshold

    def test_a_line_unobservable_in_a_run_is_dropped_and_counted(self):
        b = SPEC["population"]["blocks"]["B3_hwy99_20261202"]
        runs, loads, exs = world(C, R, extra_per_run={b["runs"][0]: {430_503_000.0: 28.0}})
        runs[b["runs"][1]]["visits"] = [v for v in runs[b["runs"][1]]["visits"] if abs(v["centre_hz"] - 430_503_000.0) > 2_000_000.0]
        t = ex.build_table(SPEC, runs, loads, exs)
        self.assertNotIn(430_503_000.0, [x["freq_hz"] for x in t["blocks"]["B3_hwy99_20261202"]["lines"]])
        self.assertGreaterEqual(t["diagnostics"]["B3_hwy99_20261202"]["dropped_unobservable"], 1)

    def test_merge_is_bounded_by_the_tolerance_and_near_misses_are_counted(self):
        self.assertEqual(len(ex.merge([1000.0, 1030.0, 1049.0, 1051.0, 5000.0])), 3)
        b = SPEC["population"]["blocks"]["B3_hwy99_20261202"]
        runs, loads, exs = world({}, R, extra_per_run={b["runs"][0]: {430_703_000.0: 28.0}, b["runs"][1]: {430_704_000.0: 28.0}})
        t = ex.build_table(SPEC, runs, loads, exs)
        self.assertEqual(t["diagnostics"]["B3_hwy99_20261202"]["near_miss_pairs"], 1)

    def test_whole_window_run_documents_and_other_revisions_are_refused(self):
        runs, loads, exs = world(C, R)
        first = next(iter(runs)); bad = copy.deepcopy(runs); bad[first]["window_mode"] = "whole"
        with self.assertRaisesRegex(pr.PreregError, "settled"):
            ex.build_table(SPEC, bad, loads, exs)
        bad = copy.deepcopy(runs); bad[first]["provenance"]["source_dataset_revision"] = "0" * 40
        with self.assertRaisesRegex(pr.PreregError, "revision"):
            ex.build_table(SPEC, bad, loads, exs)

    def test_an_excess_document_made_against_another_baseline_is_refused(self):
        runs, loads, exs = world(C, R)
        first = next(iter(exs)); exs[first]["load"] = "some_other_load"
        with self.assertRaisesRegex(pr.PreregError, "baseline"):
            ex.build_table(SPEC, runs, loads, exs)

    def test_the_table_feeds_the_analysis_and_stays_inside_the_population(self):
        t = ex.build_table(SPEC, *world(C, R))
        pr.check_result({"spec_sha256": REC["spec_sha256"], "sets_read": t["sets_read"]}, REC)
        res = ea.run(t, SPEC, draws=200)            # 3 lines per class: every block is below the feasibility floor
        self.assertEqual(res["decision"], "INCONCLUSIVE")

    def test_snr_arrays_of_load_documents_are_accepted(self):
        import numpy as np
        snr = np.zeros(ex.pp.NFFT); snr[ex.pp.NFFT // 2 + 600] = 20.0
        d = {"visits": [{"centre_hz": 430_000_000.0, "error": None, "clipping_pct": 0.0, "snr_db": snr.tolist()} for _ in range(3)]}
        self.assertEqual(ex.baseline_lines(d), [430_000_000.0 + 300_000.0])


class Cli(unittest.TestCase):
    def test_refuses_a_record_that_does_not_bind_this_file(self):
        tmp = tempfile.mkdtemp()
        try:
            rc = ex.main([os.path.join(HERE, "records", "exp1_antenna_length.sealed.json"), "--run-docs", tmp, "--load-docs", tmp, "--excess-dir", tmp, "--out", os.path.join(tmp, "t.json")])
            self.assertEqual(rc, 2)
        finally:
            shutil.rmtree(tmp)


if __name__ == "__main__":
    unittest.main(verbosity=1)
