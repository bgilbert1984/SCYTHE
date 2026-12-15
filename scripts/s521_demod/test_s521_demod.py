#!/usr/bin/env python3
"""Tests for the §5.21 slice 3A channelizer, demodulators and baseline detector, on synthetic IQ only. Run: python test_s521_demod.py"""
import ast
import os
import sys
import unittest

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import dsp  # noqa: E402
import features as ft  # noqa: E402
import synth  # noqa: E402

FS_T = 256_000.0     # reduced rate for most tests (channelizer takes fs); two tests below use the dataset rate 2.048 MS/s
OFF = 21_300.0       # carrier offset used in the tests
FS_W = 1_024_000.0    # rate for the 200 kHz broadcast tests (its wide noise channel needs 512 kS/s)
SNR = 28.0           # dB in a 25 kHz channel


def sig(kind, dur=4.0, fs=FS_T, off=OFF, snr=SNR, seed=1):
    if kind == "nbfm_voice":
        z = synth.fm(synth.voice_like(dur, seed=seed), 16_000, 2_500.0, dur, fs, off)
    elif kind == "nbfm_tone":
        z = synth.fm(synth.tone_audio(dur), 16_000, 2_500.0, dur, fs, off)
    elif kind == "am_voice":
        z = synth.am(synth.voice_like(dur, seed=seed), 16_000, 0.8, dur, fs, off)
    elif kind == "carrier":
        z = synth.carrier(dur, fs, off)
    elif kind == "fsk2":
        z = synth.fm(synth.fsk_audio(dur, 2), 48_000, 2_400.0, dur, fs, off)
    elif kind == "fsk4":
        z = synth.fm(synth.fsk_audio(dur, 4), 48_000, 2_400.0, dur, fs, off)
    elif kind == "noise":
        z = synth.carrier(dur, fs, off) * 0.0 + 1e-3
    else:
        raise ValueError(kind)
    return synth.add_noise(z, snr, 25_000.0, fs, seed=seed + 100) if kind != "noise" else synth.add_noise(np.ones(int(dur * fs), complex), -60, 25_000.0, fs)


class Channelizer(unittest.TestCase):
    def test_amplitude_and_centre(self):
        z = synth.carrier(1.0, FS_T, OFF)
        c, centre = dsp.channelize(z, OFF, 25_000.0, 32_000.0, FS_T)
        self.assertAlmostEqual(abs(centre - OFF), 0, delta=FS_T / len(z))
        self.assertAlmostEqual(float(np.mean(np.abs(c))), 1.0, places=3)

    def test_adjacent_channel_rejection(self):
        # a tone 30 dB stronger than the wanted carrier, 60 kHz away (outside the 12.5 kHz half-width plus skirt)
        wanted = synth.carrier(1.0, FS_T, OFF)
        strong = 31.6 * synth.carrier(1.0, FS_T, OFF + 60_000.0)
        c, _ = dsp.channelize(wanted + strong, OFF, 25_000.0, 32_000.0, FS_T)
        self.assertAlmostEqual(float(np.mean(np.abs(c))), 1.0, delta=0.01)
        self.assertLess(float(np.std(np.abs(c))), 0.01)

    def test_rate_must_divide(self):
        with self.assertRaises(ValueError):
            dsp.channelize(np.zeros(100000, complex), 0.0, 25_000.0, 33_000.0, FS_T)

    def test_deterministic(self):
        z = sig("nbfm_voice", 2.0)
        a, _ = dsp.channelize(z, OFF, 25_000.0, 32_000.0, FS_T)
        b, _ = dsp.channelize(z, OFF, 25_000.0, 32_000.0, FS_T)
        self.assertEqual(a.tobytes(), b.tobytes())


class Demodulators(unittest.TestCase):
    def test_fm_deviation_recovered(self):
        z = sig("nbfm_tone", 3.0, snr=35.0)
        r = ft.analyze(z, OFF, "nb25", FS_T)
        self.assertEqual(r["class"], "steady_tone_modulated")
        self.assertAlmostEqual(r["fm"]["peak_dev_hz"], 2500.0, delta=0.15 * 2500.0)
        self.assertAlmostEqual(r["fm"]["rms_dev_hz"], 2500.0 / np.sqrt(2), delta=0.15 * 2500.0 / np.sqrt(2))

    def test_snr_estimate(self):
        z = sig("carrier", 2.0, snr=20.0)
        r = ft.analyze(z, OFF, "nb25", FS_T)
        self.assertAlmostEqual(r["snr_db"], 20.0, delta=1.5)

    def test_carrier_offset_reported(self):
        z = synth.add_noise(synth.carrier(2.0, FS_T, OFF + 400.0), 30.0, 25_000.0, FS_T)
        r = ft.analyze(z, OFF, "nb25", FS_T)
        self.assertAlmostEqual(r["carrier_offset_hz"], 400.0, delta=60.0)


class Classes(unittest.TestCase):
    def cls(self, kind, **kw):
        return ft.analyze(sig(kind, **kw), OFF, "nb25", FS_T)

    def test_unmodulated_carrier(self):
        for seed in (1, 2, 3):
            self.assertEqual(self.cls("carrier", seed=seed)["class"], "unmodulated_carrier")

    def test_fm_voice_like(self):
        for seed in (1, 2, 3):
            r = self.cls("nbfm_voice", seed=seed)
            self.assertEqual((r["class"], r["modulation"]), ("analog_voice_like", "fm"), r)
            self.assertGreaterEqual(r["vad_fm"]["speech_fraction"], 0.2)

    def test_am_voice_like(self):
        for seed in (1, 2, 3):
            r = self.cls("am_voice", seed=seed)
            self.assertEqual((r["class"], r["modulation"]), ("analog_voice_like", "am"), r)

    def test_noise_is_no_signal(self):
        r = ft.analyze(sig("noise"), OFF, "nb25", FS_T)
        self.assertEqual(r["class"], "no_signal")

    def test_steady_tone_is_not_speech(self):
        r = self.cls("nbfm_tone")
        self.assertFalse(r["vad_fm"]["speech_present"])
        self.assertNotEqual(r["class"], "analog_voice_like")

    def test_fsk_is_digital_like_not_voice(self):
        for kind in ("fsk2", "fsk4"):
            r = self.cls(kind)
            self.assertEqual(r["class"], "digital_like_not_decoded", (kind, r))
            self.assertFalse(r["vad_fm"]["speech_present"])

    def test_voice_needs_snr(self):
        r = ft.analyze(sig("nbfm_voice", snr=-3.0), OFF, "nb25", FS_T)
        self.assertNotEqual(r["class"], "analog_voice_like")

    def test_broadcast_channel_runs(self):
        z = synth.add_noise(synth.fm(synth.voice_like(3.0), 16_000, 20_000.0, 3.0, FS_W, 10_000.0), 30.0, 200_000.0, FS_W)
        r = ft.analyze(z, 10_000.0, "wb200", FS_W)
        self.assertIn(r["class"], ("analog_voice_like", "modulated_unclassified"))


class Broadcast(unittest.TestCase):
    """Slice 3B corrections: wideband SNR, broadcast de-emphasis, multiplex measured before voice-band filtering."""

    def bcast(self, snr, dev=75_000.0, audio=None, dur=3.0, **kw):
        a = synth.voice_like(dur) if audio is None else audio
        z = synth.fm(synth.mpx(a, 16_000, dur, FS_W, **kw), FS_W, dev, dur, FS_W, 10_000.0)
        return synth.add_noise(z, snr, 200_000.0, FS_W)

    def test_wideband_snr_with_full_deviation(self):
        # Before the correction a 75 kHz-deviation station read about 20 dB whatever the true SNR (40 dB read 19.96).
        for snr in (40.0, 25.0, 15.0):
            r = ft.analyze(self.bcast(snr), 10_000.0, "wb200", FS_W)
            self.assertAlmostEqual(r["snr_db"], snr, delta=2.0, msg=snr)

    def test_deemphasis_is_per_channel_and_configurable(self):
        z = self.bcast(30.0)
        self.assertEqual(ft.analyze(z, 10_000.0, "wb200", FS_W)["deemph_tau_s"], 75e-6)
        self.assertEqual(ft.analyze(z, 10_000.0, "wb200", FS_W, deemph_tau=50e-6)["deemph_tau_s"], 50e-6)
        self.assertEqual(ft.analyze(sig("carrier", 2.0), OFF, "nb25", FS_T)["deemph_tau_s"], dsp.DEEMPH_TAU)

    def test_pilot_and_rds_measured_before_filtering(self):
        r = ft.analyze(self.bcast(35.0), 10_000.0, "wb200", FS_W)["broadcast"]
        self.assertAlmostEqual(r["pilot_dev_hz"], 0.09 * 75_000.0, delta=0.12 * 0.09 * 75_000.0)
        self.assertGreater(r["pilot_db"], 25.0)
        self.assertGreater(r["rds_db"], 10.0)
        none = ft.analyze(self.bcast(35.0, pilot=0.0, rds=0.0), 10_000.0, "wb200", FS_W)["broadcast"]
        self.assertLess(none["pilot_db"], 6.0)
        self.assertLess(none["rds_db"], 3.0)

    def test_total_and_voice_band_deviation_differ(self):
        # a 7 kHz programme tone is outside the 300-3000 Hz voice band: full multiplex deviation, almost none in the voice band
        r = ft.analyze(self.bcast(35.0, audio=synth.tone_audio(3.0, 7_000.0)), 10_000.0, "wb200", FS_W)
        self.assertAlmostEqual(r["broadcast"]["total_peak_dev_hz"], 75_000.0, delta=0.12 * 75_000.0)
        self.assertTrue(r["fm"]["voice_band"])
        self.assertLess(r["fm"]["peak_dev_hz"], 0.2 * r["broadcast"]["total_peak_dev_hz"])


class VadLimits(unittest.TestCase):
    """Behaviour of the baseline detector on content that is not clean intermittent speech, recorded so a change is visible.
    These are properties of synthetic stand-ins, not validation: slice 3B on real sources is what tests the detector."""

    def run_fm(self, audio, dur=4.0):
        z = synth.add_noise(synth.fm(audio, 16_000, 2_500.0, dur, FS_T, OFF), 28.0, 25_000.0, FS_T)
        return ft.analyze(z, OFF, "nb25", FS_T)

    def test_continuous_narration_is_detected(self):
        r = self.run_fm(synth.voice_like(4.0, continuous=True))
        self.assertEqual(r["class"], "analog_voice_like", r["vad_fm"])

    def test_flat_narration_is_a_known_miss(self):
        # envelope modulation under the coefficient-of-variation gate (0.4) reads as not speech: a recorded limit of the baseline
        r = self.run_fm(synth.voice_like(4.0, continuous=True, depth=0.25))
        self.assertFalse(r["vad_fm"]["speech_present"])
        self.assertLess(r["vad_fm"]["cv"], ft.SYLL_MIN_CV)

    def test_sustained_music_is_not_speech(self):
        r = self.run_fm(synth.music_like(4.0))
        self.assertNotEqual(r["class"], "analog_voice_like", r["vad_fm"])

    def test_noise_floor_independent_of_clip_content(self):
        # the same noise gives the same verdict whatever the clip contains
        for audio in (synth.voice_like(4.0, continuous=True), synth.voice_like(4.0, seed=2)):
            z = synth.add_noise(synth.fm(audio, 16_000, 2_500.0, 4.0, FS_T, OFF), 28.0, 25_000.0, FS_T)
            self.assertAlmostEqual(ft.analyze(z, OFF, "nb25", FS_T)["snr_db"], 28.0, delta=1.5)


class Vad(unittest.TestCase):
    def test_voice_present_noise_absent(self):
        v = ft.vad_baseline(synth.voice_like(4.0, seed=5))
        self.assertTrue(v["speech_present"], v)
        rs = np.random.RandomState(0)
        for _ in range(5):
            n = ft.vad_baseline(rs.randn(64_000))
            self.assertEqual(n["speech_fraction"], 0.0)
            self.assertFalse(n["speech_present"])

    def test_short_segments_do_not_count(self):
        a = np.zeros(48_000)
        v = synth.voice_like(1.0, seed=2)
        a[8_000:8_000 + int(0.3 * 16_000)] = v[3_000:3_000 + int(0.3 * 16_000)] * 0.9
        a += np.random.RandomState(1).randn(len(a)) * 1e-3
        self.assertEqual(ft.vad_baseline(a)["segments"], 0)


class Dataset(unittest.TestCase):
    """End to end at the dataset rate (2.048 MS/s) through uint8 quantisation, with the +-255,996 Hz canary pair present."""

    def window(self, kind, rms_lsb):
        fs, dur = dsp.FS, 2.0
        if kind == "voice":
            z = synth.fm(synth.voice_like(dur, seed=2), 16_000, 2_500.0, dur, fs, OFF)   # seed 1 has a 0.6 s pause that fills a 2 s clip
        else:
            z = synth.carrier(dur, fs, OFF)
        z = z * 0.3
        canary = 0.05 * (synth.carrier(dur, fs, 255_996.0) + synth.carrier(dur, fs, -255_996.0))
        z = synth.add_noise(z + canary, 22.0, 25_000.0, fs)
        return dsp.to_complex(synth.to_uint8(z, rms_lsb))

    def test_quantised_carrier_and_voice(self):
        self.assertEqual(ft.analyze(self.window("carrier", 6.0), OFF, "nb25")["class"], "unmodulated_carrier")
        r = ft.analyze(self.window("voice", 6.0), OFF, "nb25")
        self.assertEqual((r["class"], r["modulation"]), ("analog_voice_like", "fm"), r)

    def test_deterministic_at_dataset_rate(self):
        w = self.window("voice", 6.0)
        a = ft.analyze(w, OFF, "nb25")
        b = ft.analyze(w.copy(), OFF, "nb25")
        self.assertEqual(repr(a), repr(b))


class Rules(unittest.TestCase):
    """The no-audio-leaves rule, enforced on the source of the two production modules."""
    FORBIDDEN_IMPORTS = {"wave", "soundfile", "scipy", "torch", "torchaudio", "whisper", "faster_whisper", "webrtcvad", "pyaudio",
                         "sounddevice", "audioop", "pickle", "json", "subprocess", "socket", "requests", "urllib", "shutil"}
    FORBIDDEN_CALLS = {"open", "tofile", "save", "savez", "savez_compressed", "savetxt", "write", "write_bytes", "dump", "dumps", "system"}

    def test_no_audio_sinks(self):
        for name in ("dsp.py", "features.py"):
            with open(os.path.join(HERE, name)) as fh:
                tree = ast.parse(fh.read())
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for a in node.names:
                        self.assertNotIn(a.name.split(".")[0], self.FORBIDDEN_IMPORTS, (name, a.name))
                elif isinstance(node, ast.ImportFrom):
                    self.assertNotIn((node.module or "").split(".")[0], self.FORBIDDEN_IMPORTS, (name, node.module))
                elif isinstance(node, ast.Call):
                    fn = node.func
                    nm = fn.id if isinstance(fn, ast.Name) else fn.attr if isinstance(fn, ast.Attribute) else ""
                    self.assertNotIn(nm, self.FORBIDDEN_CALLS, (name, nm, node.lineno))

    def test_analyze_returns_no_arrays(self):
        r = ft.analyze(sig("nbfm_voice", 3.0), OFF, "nb25", FS_T)
        def walk(o):
            if isinstance(o, dict):
                for v in o.values():
                    walk(v)
            else:
                self.assertNotIsInstance(o, (np.ndarray, list, tuple, bytes))
        walk(r)
        self.assertFalse(r["audio_retained"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
