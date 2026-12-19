"""Synthetic tests for the experiment 1 V2 code (no capture data). Run from this directory with numpy: python test_exp1_v2.py"""
import json
import os
import unittest

import numpy as np

import exp1_analysis as v1a
import exp1_v2_analysis as va
import exp1_v2_extract as vx
import prereg as pr
import test_exp1_extract as t1

HERE = os.path.dirname(os.path.abspath(__file__))
SPEC = pr.load_json(os.path.join(HERE, "exp1_v2_antenna_length.spec.draft.json"))
BLOCKS = SPEC["population"]["blocks"]
SENV = ["ignored"]


def load_doc_with_snr(set_id, present_hz, absent_hz_unused=None, n=6):
    """A 'controls' document: every visit at one centre has a line (SNR 20 dB) at present_hz, flat elsewhere."""
    pp = vx.pp
    visits = []
    for _ in range(n):
        c = 430_500_000.0
        snr = np.zeros(pp.NFFT)
        for f in present_hz:
            snr[int(round((f - c) / pp.BIN_HZ)) + pp.NFFT // 2] = 20.0
        visits.append({"centre_hz": c, "error": None, "clipping_pct": 0.0, "snr_db": snr.tolist()})
    return {"set_id": set_id, "kind": "controls", "window_mode": "settled", "provenance": {"source_dataset_revision": SPEC["preprocessing"]["dataset_revision"]}, "visits": visits}


def line(f, state, lv):
    return {"freq_hz": f, "load_state": state, "levels_db": lv}


class Classify(unittest.TestCase):
    def test_states_map_to_classes_and_the_comb_rule_applies_to_C_only(self):
        self.assertEqual(va.classify(line(430_000_000.0, "LOAD_PRESENT", {})), "R")
        self.assertEqual(va.classify(line(128_000.0 * 7 + 100, "LOAD_PRESENT", {})), "R")
        self.assertEqual(va.classify(line(430_000_000.0, "LOAD_ABSENT", {})), "C")
        self.assertIsNone(va.classify(line(128_000.0 * 7 + 100, "LOAD_ABSENT", {})))
        self.assertIsNone(va.classify(line(430_000_000.0, "LOAD_AMBIGUOUS", {})))
        self.assertIsNone(va.classify(line(430_000_000.0, "LOAD_UNOBSERVED", {})))
        self.assertIsNone(va.classify({"freq_hz": 1.0, "levels_db": {}}))


class Extract(unittest.TestCase):
    def test_load_states_are_added_from_the_blocks_load_document(self):
        runs, loads, exs = t1.world(t1.C, t1.R)
        for name, b in BLOCKS.items():
            loads[b["load_baseline"]] = load_doc_with_snr(b["load_baseline"], list(t1.R))
        t = vx.build_table(SPEC, runs, loads, exs)
        for name in BLOCKS:
            lines = {ln["freq_hz"]: ln["load_state"] for ln in t["blocks"][name]["lines"]}
            for f in t1.R:
                self.assertEqual(lines[f], "LOAD_PRESENT", (name, f))
            for f in t1.C:
                self.assertEqual(lines[f], "LOAD_ABSENT", (name, f))
            self.assertIn("load_state_counts", t["diagnostics"][name])
            self.assertNotIn("load_baseline_lines_hz", t["blocks"][name])

    def test_a_load_document_without_snr_arrays_is_refused(self):
        runs, loads, exs = t1.world(t1.C, t1.R)       # these load docs carry lines only
        with self.assertRaisesRegex(pr.PreregError, "snr_db"):
            vx.build_table(SPEC, runs, loads, exs)


class Analysis(unittest.TestCase):
    def table(self, move_c, move_r, n=15, seed=1):
        rng = np.random.default_rng(seed)
        t = {"blocks": {}, "sets_read": []}
        for name, b in BLOCKS.items():
            runs = list(b["runs"]) + b.get("same_length_repeat_control", [])[:1]
            ex = {r: 5.0 for r in runs}
            lines = []
            for i in range(n):
                lines.append(line(3_000_000.0 + 10_000 * i, "LOAD_PRESENT", {r: 20 + 5 + rng.normal(0, .3) + move_r * rng.normal() for r in runs}))
                lines.append(line(4_000_500.0 + 10_000 * i, "LOAD_ABSENT", {r: 20 + 5 + rng.normal(0, .3) + move_c * rng.normal() for r in runs}))
            t["blocks"][name] = {"run_broadband_excess_db": ex, "lines": lines}
        return t

    def test_the_v2_statistics_reuse_v1_functions_and_decide_the_same_way(self):
        self.assertIs(va.v1.permutation_p, v1a.permutation_p)
        sup = va.run(self.table(4.0, 0.2), SPEC, draws=3000)
        self.assertEqual(sup["decision"], "SUPPORTED", sup["blocks"])
        null = va.run(self.table(0.3, 0.3, seed=2), SPEC, draws=3000)
        self.assertEqual(null["decision"], "NOT SUPPORTED", null["blocks"])

    def test_too_few_R_lines_is_inconclusive(self):
        t = self.table(4.0, 0.2)
        for b in t["blocks"].values():
            b["lines"] = [ln for ln in b["lines"] if ln["load_state"] != "LOAD_PRESENT"] + [ln for ln in b["lines"] if ln["load_state"] == "LOAD_PRESENT"][:4]
        self.assertEqual(va.run(t, SPEC, draws=200)["decision"], "INCONCLUSIVE")

    def test_spec_v2_validates_and_is_not_blind(self):
        pr.validate_spec(SPEC)
        self.assertEqual(SPEC["claim_class"], "PRESPECIFIED_NONBLIND")
        self.assertIn("V1 result", " ".join(SPEC["prior_observations"]))


class Cli(unittest.TestCase):
    def test_both_commands_refuse_a_record_that_is_not_a_bound_v2_record(self):
        rec = os.path.join(HERE, "records", "exp1_antenna_length.sealed.json")      # the V1 record
        self.assertEqual(vx.main([rec, "--run-docs", HERE, "--load-docs", HERE, "--excess-dir", HERE, "--out", os.devnull]), 2)
        self.assertEqual(va.main([os.path.join(HERE, "records", "exp1_table.json"), rec, "--out", os.devnull]), 2)


class Binding(unittest.TestCase):
    def test_v2_record_is_sealed_and_bound_to_the_code_files_that_will_run(self):
        rec = pr.load_json(os.path.join(HERE, "records", "exp1_v2_antenna_length.sealed.json"))
        self.assertEqual(rec["spec_sha256"], "e80472a9086530adcd7bd12a6c0b0254d5c5c4aa8a92f1068091f580f0026ae5")
        files = rec["code_binding"]["files"]
        for f in ("exp1_v2_analysis.py", "exp1_v2_extract.py", "exp1_analysis.py", "exp1_extract.py", "prereg.py"):
            self.assertIn("scripts/s521_prereg/" + f, files)
        self.assertIn("scripts/s521_persistence/persistence_pass.py", files)
        self.assertTrue(pr.assert_ready_to_read(rec))


if __name__ == "__main__":
    unittest.main(verbosity=1)
