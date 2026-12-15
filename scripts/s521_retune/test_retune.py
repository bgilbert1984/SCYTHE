#!/usr/bin/env python3
"""Tests for the RFI-01 retune classifier on synthetic noise with known CWs. Run: python test_retune.py"""
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import retune as rt  # noqa: E402

SEG = 4096
P = dict(rt.PARAMS, seg=SEG, floor_win_bins=257, floor_stride=64, tol_rf_hz=1500.0, tol_bb_hz=1500.0, merge_hz=1000.0)
N = SEG * 8


def noise(seed, n=N, sigma=1.0):
    rs = np.random.RandomState(seed)
    return ((rs.randn(n) + 1j * rs.randn(n)) * sigma / np.sqrt(2)).astype(np.complex64)


def cw(f_bb, amp, n=N, phase=0.3):
    return (amp * np.exp(1j * (2 * np.pi * f_bb / rt.FS * np.arange(n) + phase))).astype(np.complex64)


def peaks_of(z):
    return rt.merge_peaks(rt.detect_peaks(rt.welch_psd(z, SEG), P), P)


CENTRES = [406_882_286.0, 406_782_286.0, 407_082_286.0, 406_832_286.0]


def group(kind, db=25.0, seed=1):
    amp = rt.cw_amplitude(db, 1.0, SEG)
    f_abs = CENTRES[0] + 301_234.0
    zs = []
    for i, c in enumerate(CENTRES):
        z = noise(seed + i)
        if kind == "rf":
            z = z + cw(f_abs - c, amp)
        elif kind == "bb":
            z = z + cw(301_234.0, amp)
        elif kind == "partial":
            z = z + (cw(f_abs - c, amp) if i < 2 else 0)
        elif kind == "decoy":
            z = z + cw(100_000.0 + 70_000.0 * i, amp)
        zs.append(z)
    return [peaks_of(z) for z in zs]


class Kernel(unittest.TestCase):
    def test_analytic_cw_matches_brute_force(self):
        z = noise(0, SEG * 5)
        X, _ = rt.segment_ffts(z, SEG)
        f, A, ph = 123_456.7, 3.0, 0.7
        bins, mod = rt.add_cw_to_ffts(X, f, A, ph, SEG)
        X2, _ = rt.segment_ffts(z + cw(f, A, SEG * 5, ph), SEG)
        self.assertLess(np.abs(X2[:, bins] - mod).max() / np.abs(X2[:, bins]).max(), 1e-5)

    def test_psd_calibration(self):
        z = noise(1, SEG * 64, sigma=2.0)
        psd = rt.welch_psd(z, SEG)
        self.assertAlmostEqual(float(np.median(psd)) / 4.0, 1.0, delta=0.05)          # 127-segment average: median and mean agree
        self.assertAlmostEqual(float(np.mean(psd)), 4.0, delta=0.15)
        f = 50 * rt.FS / SEG                                                          # on a bin centre
        amp = 3.0
        psd = rt.welch_psd(cw(f, amp, SEG * 8), SEG)
        self.assertAlmostEqual(float(psd.max()), amp ** 2 * SEG * 2 / 3, delta=0.01 * amp ** 2 * SEG)

    def test_cw_amplitude_gives_requested_excess(self):
        rs = [rt.cw_amplitude(d, 1.0, SEG) for d in (10.0, 20.0)]
        self.assertAlmostEqual(20 * np.log10(rs[1] / rs[0]), 10.0, places=6)


class Detect(unittest.TestCase):
    def test_finds_cw_and_frequency(self):
        f = 0.25 * rt.FS + 123.0
        z = noise(2) + cw(f, rt.cw_amplitude(25.0, 1.0, SEG))
        pk = peaks_of(z)
        self.assertEqual(len(pk), 1)
        self.assertAlmostEqual(pk[0][0], f, delta=rt.FS / SEG / 4)
        self.assertGreater(pk[0][1], 20.0)

    def test_noise_alone_gives_no_peaks(self):
        self.assertEqual(sum(len(peaks_of(noise(s))) for s in range(6)), 0)

    def test_dc_guard_and_edge(self):
        z = noise(3) + cw(2_000.0, rt.cw_amplitude(30.0, 1.0, SEG)) + cw(0.49 * rt.FS, rt.cw_amplitude(30.0, 1.0, SEG))
        self.assertEqual(peaks_of(z), [])


class Classify(unittest.TestCase):
    def test_rf_fixed(self):
        feats = rt.classify_group(CENTRES, group("rf"), P)
        rf = [f for f in feats if f["cls"] == "RF_FIXED"]
        self.assertEqual(len(rf), 1)
        self.assertEqual(rf[0]["n_detected"], 4)
        self.assertAlmostEqual(rf[0]["beta"], -1.0, places=1)
        self.assertAlmostEqual(rf[0]["rf_hz"], CENTRES[0] + 301_234.0, delta=500.0)
        self.assertEqual([f for f in feats if f["cls"] == "BASEBAND_FIXED"], [])

    def test_baseband_fixed(self):
        feats = rt.classify_group(CENTRES, group("bb"), P)
        bb = [f for f in feats if f["cls"] == "BASEBAND_FIXED"]
        self.assertEqual(len(bb), 1)
        self.assertAlmostEqual(bb[0]["beta"], 0.0, places=1)
        self.assertAlmostEqual(bb[0]["bb_hz"], 301_234.0, delta=500.0)
        self.assertEqual([f for f in feats if f["cls"] == "RF_FIXED"], [])

    def test_partial_and_decoy_do_not_classify(self):
        self.assertEqual(rt.classify_group(CENTRES, group("partial"), P), [])
        self.assertEqual(rt.classify_group(CENTRES, group("decoy"), P), [])

    def test_feature_leaving_the_band_still_counts_when_observed_in_the_rest(self):
        # 850 kHz in capture 0 becomes 950 kHz at the -100 kHz retune (outside the 920 kHz edge): 3 observable captures, all 3 detect it
        f_abs = CENTRES[0] + 850_000.0
        amp = rt.cw_amplitude(25.0, 1.0, SEG)
        pk = [peaks_of(noise(10 + i) + (cw(f_abs - c, amp) if abs(f_abs - c) < rt.PARAMS["edge_hz"] else 0)) for i, c in enumerate(CENTRES)]
        feats = rt.classify_group(CENTRES, pk, P)
        self.assertEqual([(f["cls"], f["n_detected"], f["n_observable"]) for f in feats], [("RF_FIXED", 3, 3)])

    def test_a_clock_like_rf_line_is_rf_fixed_not_external(self):
        # the classifier only says where a line sits: a line present at one absolute frequency is RF_FIXED whatever makes it
        feats = rt.classify_group(CENTRES, group("rf", 18.0, seed=40), P)
        self.assertEqual([f["cls"] for f in feats], ["RF_FIXED"])


class Params(unittest.TestCase):
    def test_digest_changes_with_params(self):
        a = rt.params_digest(rt.PARAMS)
        b = rt.params_digest(dict(rt.PARAMS, thresh_db=11.0))
        self.assertNotEqual(a, b)
        self.assertEqual(a, rt.params_digest(dict(rt.PARAMS)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
