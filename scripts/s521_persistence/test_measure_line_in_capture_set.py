"""The measurement finds a tone at the same absolute frequency from different centres and skips captures that cannot observe it."""
import json
import os
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import measure_line_in_capture_set as m  # noqa: E402
import persistence_pass as pp  # noqa: E402

F = 403_200_000.0


def window(abs_tone_hz, centre_hz, seed):
    rng = np.random.default_rng(seed)
    n = pp.EXPECTED_BYTES // 2
    t = np.arange(n) / pp.FS
    z = 2.0 * (rng.standard_normal(n) + 1j * rng.standard_normal(n))
    if abs_tone_hz is not None:
        z = z + 14.0 * np.exp(2j * np.pi * (abs_tone_hz - centre_hz) * t)
    iq = np.empty(2 * n, dtype=np.uint8)
    iq[0::2] = np.clip(np.round(127.5 + z.real), 0, 255)
    iq[1::2] = np.clip(np.round(127.5 + z.imag), 0, 255)
    return iq.tobytes()


class MeasureLine(unittest.TestCase):
    def make_set(self, d, centres, tone=F):
        caps = []
        for i, c in enumerate(centres):
            name = f"t{i:03d}.u8"
            with open(os.path.join(d, name), "wb") as fh:
                fh.write(window(tone, c, i))
            caps.append({"file": name, "centre_hz": c, "tuning_index": i, "delta_hz": 0.0, "live": True})
        with open(os.path.join(d, "capture_log.json"), "w") as fh:
            json.dump({"captures": caps}, fh)

    def test_a_line_at_one_absolute_frequency_is_found_from_every_centre_that_can_see_it(self):
        with tempfile.TemporaryDirectory() as d:
            self.make_set(d, [F - 700_000.0, F + 300_000.0, F + 650_000.0])
            rows = m.measure(d, F)
        self.assertEqual(len(rows), 3)
        for r in rows:
            self.assertGreater(r["peak_snr_db"], 20.0)
            self.assertLess(abs(r["peak_freq_hz"] - F), pp.BIN_HZ)

    def test_captures_that_cannot_observe_the_frequency_are_skipped(self):
        with tempfile.TemporaryDirectory() as d:
            # centres 5 MHz away, 5 kHz away (inside the DC guard) and exactly the canary offset away
            self.make_set(d, [F - 5_000_000.0, F - 5_000.0, F - pp.CANARY_HZ])
            self.assertEqual(m.measure(d, F), [])

    def test_a_set_without_the_line_reports_a_low_peak(self):
        with tempfile.TemporaryDirectory() as d:
            self.make_set(d, [F - 700_000.0], tone=None)
            rows = m.measure(d, F)
        self.assertEqual(len(rows), 1)
        self.assertLess(rows[0]["peak_snr_db"], 10.0)


if __name__ == "__main__":
    unittest.main()
