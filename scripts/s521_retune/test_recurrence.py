#!/usr/bin/env python3
"""Tests for RFI-01 Experiment 1B recurrence logic on synthetic runs. Run: python test_recurrence.py"""
import hashlib
import json
import os
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import recurrence as rc  # noqa: E402

BASE = 406_882_286.0
DELTAS = (-100_000.0, 50_000.0, 200_000.0)


def make_run(site, lines, tunings=(0, 1, 2), spurs=()):
    groups = []
    for t in tunings:
        g = []
        for v, d in enumerate(DELTAS):
            c = BASE + 5_000_000.0 * t + d
            pk = [(f - c, 15.0, 3.0) for f in lines if abs(f - c) < 900_000.0]
            pk += [(b, 15.0, 3.0) for b in spurs]
            g.append({"centre_hz": c, "peaks": [list(p) for p in pk], "visit_position": v, "tuning_index": t})
        groups.append(g)
    return {"site": site, "groups": groups}


LINE = BASE + 300_000.0


class Classes(unittest.TestCase):
    def test_classify_rules(self):
        self.assertEqual(rc.classify(5, 4, 3, 3, 5, 5), "RECEIVER_SIDE_KNOWN")
        self.assertEqual(rc.classify(5, 1, 0, 0, 4, 3), "RECURRENT_MULTI_SITE")
        self.assertEqual(rc.classify(2, 0, 3, 3, 4, 0), "RECURRENT_SAME_SITE")
        self.assertEqual(rc.classify(0, 0, 3, 3, 4, 3), "RECURRENT_MULTI_SITE")
        self.assertEqual(rc.classify(0, 0, 2, 2, 5, 2), "INSUFFICIENT")           # same-site yes but other sites 40% -> in between
        self.assertEqual(rc.classify(0, 0, 2, 0, 2, 0), "SINGLE_RUN")
        self.assertEqual(rc.classify(0, 0, 1, 0, 1, 0), "INSUFFICIENT")
        self.assertEqual(rc.classify(2, 2, 3, 3, 4, 4), "RECURRENT_MULTI_SITE")   # fewer than 3 load groups cannot make it receiver-side


class Analyse(unittest.TestCase):
    def runs(self):
        return {"a1": make_run("A", [LINE]), "a2": make_run("A", [LINE]), "a3": make_run("A", [LINE]),
                "b1": make_run("B", []), "b2": make_run("B", []), "b3": make_run("B", [])}

    def test_same_site_line(self):
        out, s = rc.analyse(self.runs(), [])
        rows = out["a1"]["lines"]
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["cls"], rows[0]["same_site"], rows[0]["other_site"]), ("RECURRENT_SAME_SITE", [2, 2], [3, 0]))
        # the three other-site runs observe the frequency and lack the line (0/3 < 20%): same-site recurrent
        self.assertAlmostEqual(rows[0]["rf_hz"], LINE, delta=60.0)

    def test_multi_site(self):
        runs = {n: make_run(s, [LINE]) for n, s in (("a1", "A"), ("a2", "A"), ("b1", "B"), ("c1", "C"), ("d1", "D"))}
        out, s = rc.analyse(runs, [])
        self.assertEqual({r["cls"] for n in out for r in out[n]["lines"]}, {"RECURRENT_MULTI_SITE"})

    def test_single_run(self):
        runs = {"a1": make_run("A", [LINE]), "a2": make_run("A", []), "b1": make_run("B", []), "c1": make_run("C", [])}
        out, s = rc.analyse(runs, [])
        self.assertEqual([r["cls"] for r in out["a1"]["lines"]], ["SINGLE_RUN"])

    def test_receiver_side_by_load(self):
        runs = {"a1": make_run("A", [LINE]), "b1": make_run("B", [])}
        ref = [(np.array([BASE, BASE - 100_000.0, BASE + 50_000.0]), np.array([LINE + 5.0])) for _ in range(4)]
        out, s = rc.analyse(runs, ref)
        self.assertEqual(out["a1"]["lines"][0]["cls"], "RECEIVER_SIDE_KNOWN")

    def test_unobserved_runs_do_not_count_as_absent(self):
        far = make_run("B", [], tunings=(30,))                                      # observes nothing near LINE
        out, s = rc.analyse({"a1": make_run("A", [LINE]), "b1": far}, [])
        self.assertEqual(out["a1"]["lines"][0]["other_site"], [0, 0])

    def test_baseband_fixed_spur_is_not_a_line(self):
        out, s = rc.analyse({"a1": make_run("A", [], spurs=[255_996.0])}, [])
        self.assertEqual(out["a1"]["lines"], [])

    def test_groups_with_two_visits_are_dropped(self):
        d = tempfile.mkdtemp()
        import gzip
        wins = [{"set_id": "r", "site_key": "A", "tuning_index": 0, "visit_position": v, "centre_hz": BASE + x, "peaks": []} for v, x in enumerate(DELTAS)]
        wins += [{"set_id": "r", "site_key": "A", "tuning_index": 1, "visit_position": v, "centre_hz": BASE + x, "peaks": []} for v, x in enumerate(DELTAS[:2])]
        with gzip.open(os.path.join(d, "r.json.gz"), "wt") as f:
            json.dump({"set_id": "r", "windows": wins}, f)
        self.assertEqual(len(rc.load_runs(d)["r"]["groups"]), 1)


class Guard(unittest.TestCase):
    def test_refuses_on_changed_constant_and_inputs(self):
        d = tempfile.mkdtemp()
        peaks = os.path.join(d, "peaks"); os.makedirs(peaks)
        cal = os.path.join(d, "cal.json"); open(cal, "w").write("{}")
        fz = {"status": "FROZEN", "code_sha256": {n: rc.rt.sha256_file(os.path.join(rc.HERE, n)) for n in ("retune.py", "recurrence.py")},
              "params_digest": rc.rt.params_digest(), "calibration_results_sha256": rc.rt.sha256_file(cal), "peaks_sha256": {},
              "constants": {k: list(getattr(rc, k)) if isinstance(getattr(rc, k), tuple) else getattr(rc, k) for k in rc.CONSTANTS}}
        p = os.path.join(d, "fz.json"); json.dump(fz, open(p, "w"))
        h = hashlib.sha256(open(p, "rb").read()).hexdigest()
        rc.verify_freeze(p, peaks, cal, h)
        fz["constants"]["TOL_HZ"] = 10.0; json.dump(fz, open(p, "w"))
        with self.assertRaises(SystemExit) as cm:
            rc.verify_freeze(p, peaks, cal, hashlib.sha256(open(p, "rb").read()).hexdigest())
        self.assertIn("constant changed", str(cm.exception))
        fz["constants"]["TOL_HZ"] = 50.0; fz["peaks_sha256"] = {"x.json.gz": "0"}; json.dump(fz, open(p, "w"))
        with self.assertRaises(SystemExit):
            rc.verify_freeze(p, peaks, cal, hashlib.sha256(open(p, "rb").read()).hexdigest())


if __name__ == "__main__":
    unittest.main(verbosity=2)
