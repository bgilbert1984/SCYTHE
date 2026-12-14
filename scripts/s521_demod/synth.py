#!/usr/bin/env python3
"""Deterministic synthetic IQ for the §5.21 demodulator tests (test support only; never run on, or written from, real windows)."""
import numpy as np


def voice_like(dur_s, fs=16_000, seed=1, f0=120.0):
    """Harmonic source shaped by three formants, gated in syllables of 0.12-0.25 s with 0.05-0.15 s gaps and an occasional 0.6 s pause."""
    rs = np.random.RandomState(seed)
    n = int(dur_s * fs)
    t = np.arange(n) / fs
    pitch = f0 * (1 + 0.08 * np.sin(2 * np.pi * 0.7 * t))
    ph = 2 * np.pi * np.cumsum(pitch) / fs
    x = np.zeros(n)
    for h in range(1, 25):
        fh = h * f0
        if fh > 3000:
            break
        g = sum(np.exp(-0.5 * ((fh - fc) / bw) ** 2) for fc, bw in ((500, 150), (1500, 250), (2500, 300)))
        x += g * np.sin(h * ph)
    env = np.zeros(n)
    i = 0
    while i < n:
        d = int(rs.uniform(0.12, 0.25) * fs)
        env[i:i + d] = np.hanning(min(d, n - i) + 2)[1:-1][:min(d, n - i)]
        i += d + int(rs.uniform(0.05, 0.15) * fs)
        if rs.rand() < 0.15:
            i += int(0.6 * fs)
    x = x * env
    return x / (np.max(np.abs(x)) + 1e-12)


def _upsample(a, fa, fs, n):
    return np.interp(np.arange(n) / fs, np.arange(len(a)) / fa, a)


def fm(audio, fa, dev_hz, dur_s, fs, f_off=0.0, amp=1.0):
    n = int(dur_s * fs)
    a = _upsample(audio, fa, fs, n)
    ph = 2 * np.pi * np.cumsum(f_off + dev_hz * a) / fs
    return amp * np.exp(1j * ph)


def am(audio, fa, depth, dur_s, fs, f_off=0.0, amp=1.0):
    n = int(dur_s * fs)
    a = _upsample(audio, fa, fs, n)
    return amp * (1 + depth * a) * np.exp(2j * np.pi * f_off * np.arange(n) / fs)


def carrier(dur_s, fs, f_off=0.0, amp=1.0):
    n = int(dur_s * fs)
    return amp * np.exp(2j * np.pi * f_off * np.arange(n) / fs)


def tone_audio(dur_s, freq=1000.0, fa=16_000):
    return np.sin(2 * np.pi * freq * np.arange(int(dur_s * fa)) / fa)


def fsk_audio(dur_s, levels=2, rate=4800, fa=48_000, seed=3):
    """Rectangular-pulse FSK baseband in [-1, 1]: 2 or 4 levels, then lightly smoothed."""
    rs = np.random.RandomState(seed)
    ns = int(dur_s * rate)
    lv = np.linspace(-1, 1, levels)
    sym = lv[rs.randint(0, levels, ns)]
    x = np.repeat(sym, fa // rate)
    k = np.ones(5) / 5
    return np.convolve(x, k, mode="same")


def add_noise(z, snr_db, bw_hz, fs, seed=7):
    """White complex noise so that signal power (|z|^2 mean) over noise power in `bw_hz` equals snr_db."""
    rs = np.random.RandomState(seed)
    ps = float(np.mean(np.abs(z) ** 2))
    var = ps * (fs / bw_hz) / 10 ** (snr_db / 10.0)
    return z + np.sqrt(var / 2) * (rs.randn(len(z)) + 1j * rs.randn(len(z)))


def to_uint8(z, rms_lsb):
    """Quantise as an RTL-SDR does: offset 127.5, clip to 0..255. rms_lsb is the standard deviation of each of I and Q."""
    s = rms_lsb / (np.std(z.real) + 1e-30)
    iq = np.empty(2 * len(z), dtype=np.float64)
    iq[0::2] = np.round(z.real * s + 127.5 - 0.5)
    iq[1::2] = np.round(z.imag * s + 127.5 - 0.5)
    return np.clip(iq, 0, 255).astype(np.uint8).tobytes()
