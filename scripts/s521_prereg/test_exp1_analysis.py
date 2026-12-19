"""Synthetic-data tests for the experiment 1 statistics. No capture data. Run from this directory: python test_exp1_analysis.py"""
import copy
import json
import os
import shutil
import tempfile
import unittest

import numpy as np

import exp1_analysis as ea
import prereg as pr

HERE = os.path.dirname(os.path.abspath(__file__))
REC = pr.load_json(os.path.join(HERE, "records", "exp1_antenna_length.sealed.json"))
SPEC = REC["spec"]
BLOCKS = SPEC["population"]["blocks"]
DRAWS = 4000


def make_block(runs, rng, n_c=15, n_r=15, move_c=0.0, move_r=0.0, base=(1_000_037.0, 2_000_017.0), excess=None, extra_lines=()):
    """Lines: R lines sit on the load baseline; C lines elsewhere. Level = 20 dB + noise + a per-run offset of size move."""
    excess = excess or {r: 5.0 for r in runs}
    lines, baseline = [], []
    for i in range(n_r):
        f = 3_000_000.0 + 10_000.0 * i + 7.0
        baseline.append(f + 20.0)           # 20 Hz away: matched within 50 Hz
        lines.append({"freq_hz": f, "levels_db": {r: 20.0 + rng.normal(0, 0.3) + move_r * rng.normal() + excess[r] for r in runs}})
    for i in range(n_c):
        f = 4_000_500.0 + 10_000.0 * i
        lines.append({"freq_hz": f, "levels_db": {r: 20.0 + rng.normal(0, 0.3) + move_c * rng.normal() + excess[r] for r in runs}})
    lines += list(extra_lines)
    return {"run_broadband_excess_db": excess, "load_baseline_lines_hz": baseline, "lines": lines}


def make_table(seed, move_c, move_r, only=None):
    rng = np.random.default_rng(seed)
    t = {"blocks": {}}
    for name, b in BLOCKS.items():
        runs = list(b["runs"]) + (b.get("same_length_repeat_control", [])[:1])
        t["blocks"][name] = make_block(runs, rng, move_c=move_c, move_r=move_r)
        if only and name not in only:
            t["blocks"][name]["lines"] = t["blocks"][name]["lines"][:4]
    t["sets_read"] = sorted({r for b in BLOCKS.values() for r in b["runs"] + [b["load_baseline"]]})
    return t


class Classify(unittest.TestCase):
    def test_baseline_match_is_R_even_on_the_comb_and_comb_without_match_is_unclassified(self):
        base = [128_000.0 * 5 + 30.0]
        self.assertEqual(ea.classify(128_000.0 * 5 + 20.0, base), "R")        # on the comb AND matches the baseline within 50 Hz
        self.assertIsNone(ea.classify(128_000.0 * 7 + 600.0, base))           # within 1 kHz of a multiple, no baseline match
        self.assertEqual(ea.classify(128_000.0 * 7 + 1_500.0, base), "C")
        self.assertEqual(ea.classify(3_000_000.0, [3_000_049.0]), "R")
        self.assertEqual(ea.classify(3_000_000.0, [3_000_051.0]), "C")
        self.assertEqual(ea.classify(3_000_000.0, []), "C")


class Movement(unittest.TestCase):
    def test_a_flat_shift_of_a_whole_run_is_not_line_movement(self):
        runs = ["a", "b", "c"]
        excess = {"a": 5.0, "b": 8.0, "c": 6.5}
        levels = {r: 20.0 + excess[r] for r in runs}        # every run's level rises with its broadband excess
        self.assertAlmostEqual(ea.line_movement(levels, excess, runs), 0.0)

    def test_undetected_or_weak_levels_are_censored_at_the_detection_threshold(self):
        excess = {"a": 0.0, "b": 0.0}
        self.assertAlmostEqual(ea.line_movement({"a": None, "b": 25.0}, excess, ["a", "b"]), 15.0)
        self.assertAlmostEqual(ea.line_movement({"a": 3.0, "b": 12.0}, excess, ["a", "b"]), 2.0)


class Stats(unittest.TestCase):
    def test_holm_is_monotone_and_matches_a_hand_case(self):
        adj = ea.holm({"x": 0.01, "y": 0.04, "z": 0.03}, 0.05)
        self.assertAlmostEqual(adj["x"], 0.03); self.assertAlmostEqual(adj["z"], 0.06); self.assertAlmostEqual(adj["y"], 0.06)

    def test_p_value_uses_b_plus_one_over_B_plus_one_and_is_deterministic(self):
        s_c, s_r = np.array([10.0] * 12), np.array([0.0] * 12)
        o1 = ea.permutation_p(s_c, s_r, np.random.default_rng(1), 1000)
        o2 = ea.permutation_p(s_c, s_r, np.random.default_rng(1), 1000)
        self.assertEqual(o1, o2)
        self.assertGreaterEqual(o1[1], 1 / 1001)                         # never exactly zero
        self.assertAlmostEqual(o1[0], 10.0)
        same = ea.permutation_p(np.ones(12), np.ones(12), np.random.default_rng(1), 1000)
        self.assertEqual(same[1], 1.0)                                    # ties: every relabeling is >= observed

    def test_null_data_rarely_gives_small_p(self):
        ps = []
        for seed in range(30):
            rng = np.random.default_rng(seed)
            ps.append(ea.permutation_p(np.abs(rng.normal(0, 1, 15)), np.abs(rng.normal(0, 1, 15)), np.random.default_rng(seed), 500)[1])
        self.assertLess(np.mean(np.array(ps) < 0.05), 0.2)


class Decision(unittest.TestCase):
    def test_spec_values_come_from_the_sealed_record(self):
        self.assertEqual(SPEC["thresholds"]["minimum_lines"], 10)
        self.assertEqual(sorted(ea.ENVIRONMENT), sorted(BLOCKS))

    def test_lines_that_move_with_length_in_both_environments_are_SUPPORTED(self):
        res = ea.run(make_table(1, move_c=4.0, move_r=0.2), SPEC, draws=DRAWS)
        self.assertEqual(res["decision"], "SUPPORTED", res["blocks"])
        for r in res["blocks"].values():
            self.assertGreaterEqual(r["D"], 1.0)

    def test_no_difference_is_NOT_SUPPORTED(self):
        res = ea.run(make_table(2, move_c=0.3, move_r=0.3), SPEC, draws=DRAWS)
        self.assertEqual(res["decision"], "NOT SUPPORTED", res["blocks"])

    def test_an_effect_in_one_environment_only_is_not_supported_overall(self):
        t = make_table(3, move_c=0.3, move_r=0.3)
        rng = np.random.default_rng(9)
        for name in ("B1_edmonds8431_20261205", "B2_edmonds456_20261205"):
            runs = list(BLOCKS[name]["runs"]) + BLOCKS[name].get("same_length_repeat_control", [])[:1]
            t["blocks"][name] = make_block(runs, rng, move_c=4.0, move_r=0.2)
        res = ea.run(t, SPEC, draws=DRAWS)
        self.assertEqual(res["blocks"]["B3_hwy99_20261202"]["status"], "TESTED")
        self.assertNotEqual(res["decision"], "SUPPORTED")

    def test_too_few_lines_in_a_block_is_INCONCLUSIVE_for_the_block_and_counts_p_one_in_holm(self):
        t = make_table(4, move_c=4.0, move_r=0.2)
        t["blocks"]["B3_hwy99_20261202"]["lines"] = t["blocks"]["B3_hwy99_20261202"]["lines"][:8]
        res = ea.run(t, SPEC, draws=DRAWS)
        b3 = res["blocks"]["B3_hwy99_20261202"]
        self.assertEqual(b3["status"], "INCONCLUSIVE"); self.assertEqual(b3["p_holm"], 1.0)
        self.assertEqual(res["decision"], "INCONCLUSIVE")

    def test_all_blocks_inconclusive_is_INCONCLUSIVE(self):
        t = make_table(5, move_c=4.0, move_r=0.2)
        for b in t["blocks"].values():
            b["lines"] = b["lines"][:5]
        self.assertEqual(ea.run(t, SPEC, draws=200)["decision"], "INCONCLUSIVE")

    def test_the_sensitivity_table_is_reported_but_only_the_minimum_effect_controls(self):
        res = ea.run(make_table(1, move_c=1.4, move_r=0.2), SPEC, draws=DRAWS)
        self.assertEqual(sorted(res["decision_by_minimum_effect_dB"]), ["0.5", "1.0", "2.0"])
        self.assertEqual(res["decision"], res["decision_by_minimum_effect_dB"]["1.0"])

    def test_unclassified_comb_lines_change_nothing(self):
        t = make_table(6, move_c=4.0, move_r=0.2)
        extra = [{"freq_hz": 128_000.0 * 9 + 200.0 + i, "levels_db": {r: 50.0 + 30 * i for r in ("run_20261202_hwy99", "run_20261202_hwy99_173mm")}} for i in range(5)]
        t2 = copy.deepcopy(t)
        t2["blocks"]["B3_hwy99_20261202"]["lines"] += extra
        a, b = ea.run(t, SPEC, draws=500), ea.run(t2, SPEC, draws=500)
        self.assertEqual(b["blocks"]["B3_hwy99_20261202"]["n_unclassified"], 5)
        self.assertEqual(a["blocks"]["B3_hwy99_20261202"]["D"], b["blocks"]["B3_hwy99_20261202"]["D"])

    def test_the_rack_run_is_not_a_primary_point_but_feeds_the_secondaries(self):
        res = ea.run(make_table(7, move_c=4.0, move_r=0.2), SPEC, draws=500)
        self.assertNotIn("run_20261205_admiral327mm", res["blocks"]["B2_edmonds456_20261205"]["runs"])
        self.assertIn("B2_median_S_C_rack_vs_mount2", res["secondary_reported_not_tested"])
        self.assertIsNotNone(res["secondary_reported_not_tested"]["B2_D_with_rack_for_mount2"]["D"])


class Binding(unittest.TestCase):
    def test_the_committed_record_binds_the_current_analysis_code(self):
        files = REC["code_binding"]["files"]
        self.assertIn("scripts/s521_prereg/exp1_analysis.py", files)
        self.assertIn("scripts/s521_prereg/prereg.py", files)
        self.assertIn("scripts/s521_prereg/exp1_extract.py", files)
        self.assertIn("scripts/s521_persistence/persistence_pass.py", files)
        self.assertTrue(pr.assert_ready_to_read(REC))


class Cli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.table = os.path.join(self.tmp, "t.json")
        json.dump(make_table(1, 4.0, 0.2), open(self.table, "w"))

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_refuses_an_unbound_record(self):
        out = os.path.join(self.tmp, "r.json")
        unbound = {k: v for k, v in REC.items() if k != "code_binding"}
        up = os.path.join(self.tmp, "unbound.json"); json.dump(unbound, open(up, "w"))
        self.assertEqual(ea.main([self.table, up, "--out", out]), 2)
        self.assertFalse(os.path.exists(out))

    def test_refuses_sets_outside_the_population_and_runs_when_bound(self):
        rec = pr.bind_code({k: v for k, v in REC.items() if k != "code_binding"}, ["scripts/s521_prereg/exp1_analysis.py"])
        recpath = os.path.join(self.tmp, "rec.json")
        json.dump(rec, open(recpath, "w"))
        # the sealed record pins the partition etc. by path inside the repo, so verify() works from the temp copy
        bad = json.load(open(self.table)); bad["sets_read"] = bad["sets_read"] + ["muk304_any"]
        badp = os.path.join(self.tmp, "bad.json"); json.dump(bad, open(badp, "w"))
        self.assertEqual(ea.main([badp, recpath, "--out", os.path.join(self.tmp, "x.json")]), 2)


if __name__ == "__main__":
    unittest.main(verbosity=1)
