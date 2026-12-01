"""Tests for line_dynamics on synthetic IQ: every tag and the scan are checked on signals whose truth is known, and on noise."""
import os
import sys

import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import line_dynamics as ld  # noqa: E402

FS = ld.FS
N = ld.N_WINDOW
T = np.arange(N) / FS


def noise(seed=1, sigma=1.0):
    rng = np.random.default_rng(seed)
    return sigma * (rng.standard_normal(N) + 1j * rng.standard_normal(N)).astype(np.complex64)


def amp_for_bin_snr(db):
    """Carrier amplitude giving `db` over the floor in a 500 Hz Hann bin (unit-variance components)."""
    bin_noise = 2.0 * np.sum(np.hanning(4096) ** 2)
    return float(np.sqrt(10 ** (db / 10) * bin_noise) / np.sum(np.hanning(4096)))


def features(z, f_hz):
    return ld.line_features(ld.channel_spectrum(z), f_hz)


def tone_burst(f, t0, t1, db=22):
    g = ((T >= t0) & (T < t1)).astype(np.float32)
    return amp_for_bin_snr(db) * g * np.exp(2j * np.pi * f * T)


class LineDynamics(unittest.TestCase):
    def test_channelizer_recovers_tone_offset_with_a_wrong_hint(self):
        f = 123_456.0
        z = noise() + amp_for_bin_snr(20) * np.exp(2j * np.pi * f * T)
        ft = features(z, f + 700.0)                      # hint off by 700 Hz, search window is +-1 kHz
        assert abs(ft["abs_offset_hz"] - f) < 10.0

    def test_plain_carrier_is_unmodulated_carrier_like(self):
        z = noise(2) + amp_for_bin_snr(18) * np.exp(2j * np.pi * 200_000.0 * T)
        ft = features(z, 200_000.0)
        assert ft["tag"] == "UNMODULATED_CARRIER_LIKE", ft
        assert ft["w10_hz"] <= 40 and ft["duty"] >= 0.95

    def test_keyed_carrier_is_keyed(self):
        gate = (np.floor(T * 10) % 2 == 0).astype(np.float32)      # 5 Hz keying at 50% duty
        z = noise(3) + amp_for_bin_snr(24) * gate * np.exp(2j * np.pi * 150_000.0 * T)
        ft = features(z, 150_000.0)
        assert ft["tag"] == "KEYED_OR_PULSED", ft
        assert 0.35 <= ft["duty"] <= 0.65 and ft["transitions"] >= 8

    def test_fm_with_a_tone_is_multi_line_or_modulated(self):
        beta = 2500.0 / 1000.0
        z = noise(4) + amp_for_bin_snr(30) * np.exp(1j * (2 * np.pi * 250_000.0 * T + beta * np.sin(2 * np.pi * 1000.0 * T)))
        ft = features(z, 250_000.0)
        assert ft["tag"] == "MULTI_LINE_OR_MODULATED", ft
        assert ft["peak_power_fraction"] < 0.5

    def test_voice_like_fm_is_narrowband_modulated(self):
        rng = np.random.default_rng(5)
        a = rng.standard_normal(N // 64)                           # audio at 32 kS/s, low-passed to ~3 kHz
        A = np.fft.rfft(a)
        A[int(3000 / 32000 * len(a)):] = 0
        audio = np.fft.irfft(A, len(a))
        audio = np.repeat(audio / np.max(np.abs(audio)), 64)       # hold to 2.048 MS/s
        phase = 2 * np.pi * 2500.0 * np.cumsum(audio) / FS
        z = noise(6) + 0.6 * np.exp(1j * (2 * np.pi * 100_000.0 * T + phase))
        ft = features(z, 100_000.0)
        assert ft["tag"] == "NARROWBAND_MODULATED_LIKE", ft

    def test_slowly_drifting_carrier_is_not_called_a_stable_carrier(self):
        f = 300_000.0 + 150.0 * T / T[-1]                          # 150 Hz of drift across the window
        z = noise(7) + amp_for_bin_snr(24) * np.exp(2j * np.pi * np.cumsum(f) / FS)
        ft = features(z, 300_000.0)
        assert ft["tag"] == "NARROW_DRIFT_OR_SLOW_MODULATION_LIKE", ft

    def test_noise_is_indeterminate(self):
        ft = features(noise(8), 180_000.0)
        assert ft["tag"] == "INDETERMINATE_LOW_SNR", ft

    def test_tag_is_deterministic(self):
        z = noise(9) + amp_for_bin_snr(18) * np.exp(2j * np.pi * 200_000.0 * T)
        assert features(z, 200_000.0) == features(z, 200_000.0)

    def test_scan_finds_a_four_step_hopper_as_one_chain(self):
        z = noise(10)
        freqs = [-300_000.0, 120_000.0, -50_000.0, 400_000.0]
        for i, f in enumerate(freqs):
            z = z + tone_burst(f, 0.3 + 0.12 * i, 0.3 + 0.12 * (i + 1))
        r = ld.scan_window(z)
        assert r["status"] == "OK" and len(r["chain"]) == 4 and len(r["exclusive_chain"]) == 4, r
        got = sorted(e["off_hz"] for e in r["chain"])
        assert all(abs(g - w) < 1500 for g, w in zip(got, sorted(freqs)))

    def test_scan_does_not_chain_a_keyed_single_frequency(self):
        z = noise(11)
        for i in range(6):
            z = z + tone_burst(200_000.0, 0.2 + 0.2 * i, 0.3 + 0.2 * i)
        r = ld.scan_window(z)
        assert r["status"] == "OK" and r["chain"] == [] and r["events"] >= 4, r

    def test_scan_ignores_a_continuous_carrier_and_finds_nothing_in_noise(self):
        z = noise(12) + amp_for_bin_snr(25) * np.exp(2j * np.pi * 220_000.0 * T)
        r = ld.scan_window(z)
        assert r["events"] == 0 and r["chain"] == []
        r2 = ld.scan_window(noise(13))
        assert r2["events"] == 0 and r2["chain"] == []

    def test_scan_counts_a_wide_burst_as_wide_not_narrowband(self):
        f = 0.0
        g = ((T >= 0.5) & (T < 0.7)).astype(np.float32)
        rng = np.random.default_rng(14)
        wideband = (rng.standard_normal(N) + 1j * rng.standard_normal(N)).astype(np.complex64) * 4.0 * g   # white burst: all bins
        r = ld.scan_window(noise(15) + wideband)
        assert r["chain"] == [] and (r["events"] == 0 or r["status"] != "OK" or r["wide"] >= 1)

    def test_settle_onset_finds_a_late_start_and_zero_for_an_early_one(self):
        g = (T >= 0.8).astype(np.float32)
        late = noise(20) + amp_for_bin_snr(25) * g * np.exp(2j * np.pi * 200_000.0 * T) + amp_for_bin_snr(22) * g * np.exp(2j * np.pi * -350_000.0 * T)
        o = ld.settle_onset(ld.slice_snr(late))
        assert o is not None and 38 <= o <= 42, o                     # 0.8 s / 20 ms = 40
        early = noise(21) + amp_for_bin_snr(25) * np.exp(2j * np.pi * 200_000.0 * T)
        assert ld.settle_onset(ld.slice_snr(early)) == 0
        assert ld.settle_onset(ld.slice_snr(noise(22))) is None

    def test_a_carrier_that_starts_late_is_not_called_keyed_once_trimmed(self):
        g = (T >= 0.8).astype(np.float32)
        z = noise(23) + amp_for_bin_snr(24) * g * np.exp(2j * np.pi * 180_000.0 * T)
        raw_ft = features(z, 180_000.0)
        assert raw_ft["tag"] == "KEYED_OR_PULSED", raw_ft                # the untrimmed window looks keyed
        o = ld.settle_onset(ld.slice_snr(z))
        ft = features(z[o * ld.SLICE_SAMPLES:], 180_000.0)
        assert ft["tag"] == "UNMODULATED_CARRIER_LIKE", ft

    def test_scan_does_not_chain_the_start_up_transient(self):
        # strong stable lines begin at 0.8 s; before that a sequence of short bursts at different frequencies (what an unsettled tuner leaves)
        z = noise(24) + (T >= 0.8) * amp_for_bin_snr(25) * np.exp(2j * np.pi * 150_000.0 * T) + (T >= 0.8) * amp_for_bin_snr(22) * np.exp(2j * np.pi * -250_000.0 * T)
        for i, f in enumerate([-300_000.0, 100_000.0, -80_000.0, 350_000.0]):
            z = z + tone_burst(f, 0.1 + 0.15 * i, 0.1 + 0.15 * (i + 1))
        r = ld.scan_window(z.astype(np.complex64))
        assert r["onset_slice"] is not None and r["onset_slice"] >= 36, r
        assert r["chain"] == [], r

    def test_flickering_lines_chain_loosely_but_not_exclusively(self):
        # two marginal lines that alternate while a third flickers concurrently: sequential events exist, but they are neither isolated nor distinct
        z = noise(30)
        for i in range(8):
            z = z + tone_burst(-200_000.0 if i % 2 else 120_000.0, 0.2 + 0.1 * i, 0.27 + 0.1 * i)
            z = z + tone_burst(300_000.0, 0.22 + 0.1 * i, 0.3 + 0.1 * i)
        r = ld.scan_window(z)
        assert len(r["chain"]) >= 3, r
        assert r["exclusive_chain"] == [], r


if __name__ == "__main__":
    unittest.main()
