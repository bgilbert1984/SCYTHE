#!/usr/bin/env python3
"""Tests for the RFI-01 unblinding guard and its contrast rules. Run: python test_unblind.py"""
import hashlib
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import retune as rt  # noqa: E402
import unblind as ub  # noqa: E402

C = [406_882_286.0, 406_782_286.0, 407_082_286.0, 406_832_286.0]


def load_group(rf_list):
    return (C, [{"cls": "RF_FIXED", "rf_hz": f} for f in rf_list])


class Contrast(unittest.TestCase):
    F = {"cls": "RF_FIXED", "rf_hz": C[0] + 300_000.0}

    def test_receiver_side_when_in_most_load_groups(self):
        ref = {8: [load_group([self.F["rf_hz"] + 5.0]) for _ in range(4)] + [load_group([])]}
        self.assertEqual(ub.contrast(self.F, 8, ref)[0], "RF_FIXED_RECEIVER_SIDE")

    def test_antenna_dependent_when_absent_everywhere(self):
        ref = {8: [load_group([]) for _ in range(5)]}
        self.assertEqual(ub.contrast(self.F, 8, ref), ("RF_FIXED_ANTENNA_DEPENDENT", 5, 0))

    def test_ambiguous_and_unobserved(self):
        ref = {8: [load_group([self.F["rf_hz"]])] + [load_group([]) for _ in range(4)]}
        self.assertEqual(ub.contrast(self.F, 8, ref)[0], "RF_FIXED_LOAD_AMBIGUOUS")
        self.assertEqual(ub.contrast(self.F, 8, {8: [load_group([])] * 2})[0], "RF_FIXED_LOAD_UNOBSERVED")
        far = {"cls": "RF_FIXED", "rf_hz": C[0] + 5_000_000.0}                       # outside every capture's band
        self.assertEqual(ub.contrast(far, 8, {8: [load_group([])] * 6})[0], "RF_FIXED_LOAD_UNOBSERVED")

    def test_baseband_fixed_needs_no_load(self):
        self.assertEqual(ub.contrast({"cls": "BASEBAND_FIXED", "bb_hz": 255999.9}, 8, {})[0], "BASEBAND_FIXED")


class Stats(unittest.TestCase):
    def test_sign_flip(self):
        self.assertAlmostEqual(ub.sign_flip_p([1.0] * 8), 2 / 256)
        self.assertGreater(ub.sign_flip_p([1.0, -1.0] * 4), 0.9)


class Guard(unittest.TestCase):
    def make(self, tmp, **over):
        cal = os.path.join(tmp, "cal.json")
        json.dump({"groups": []}, open(cal, "w"))
        fz = {"status": "FROZEN", "params_digest": rt.params_digest(), "calibration_requirement_met": True,
              "calibration_results_sha256": rt.sha256_file(cal),
              "code_sha256": {n: rt.sha256_file(os.path.join(ub.HERE, n)) for n in ("retune.py", "calibrate.py", "unblind.py")}}
        fz.update(over)
        p = os.path.join(tmp, "freeze.json")
        json.dump(fz, open(p, "w"))
        return p, cal, hashlib.sha256(open(p, "rb").read()).hexdigest()

    def test_valid_freeze_passes(self):
        with tempfile.TemporaryDirectory() as t:
            p, cal, h = self.make(t)
            self.assertEqual(ub.verify_freeze(p, cal, h)["status"], "FROZEN")

    def test_refuses_each_kind_of_drift(self):
        with tempfile.TemporaryDirectory() as t:
            for over, why in (({"status": "DRAFT"}, "not FROZEN"), ({"params_digest": "0" * 64}, "parameters changed"),
                              ({"calibration_requirement_met": False}, "did not meet"), ({"calibration_results_sha256": "0" * 64}, "differ"),
                              ({"code_sha256": {"retune.py": "0" * 64, "calibrate.py": "0" * 64, "unblind.py": "0" * 64}}, "code changed")):
                p, cal, h = self.make(t, **over)
                with self.assertRaises(SystemExit) as cm:
                    ub.verify_freeze(p, cal, h)
                self.assertIn(why, str(cm.exception))
            p, cal, h = self.make(t)
            with self.assertRaises(SystemExit):
                ub.verify_freeze(p, cal, "0" * 64)                                    # wrong confirmation


if __name__ == "__main__":
    unittest.main(verbosity=2)
