#!/usr/bin/env python3
"""§5.21 slice 3A: channelizer and demodulators (numpy only). Synthetic-IQ stage: nothing here has been run on dataset windows.

Everything is an in-memory array. No function in this module or in `features.py` writes audio anywhere, and neither imports an
audio-file, speech-recognition or machine-learning library; `test_s521_demod.py` enforces that by reading the source. What leaves
`features.analyze` is a dictionary of tier-1 numbers (plan section 3): modulation class, deviation, SNR, speech-present fraction.
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "s521_persistence"))
import line_dynamics as ld  # noqa: E402  (to_complex and FS are reused, not copied)

FS = float(ld.FS)                  # 2.048 MS/s, the dataset sample rate
AUDIO_FS = 16_000                  # audio rate after conditioning
BAND_HZ = (300.0, 3000.0)          # voice band
DEEMPH_TAU = 750e-6                # land-mobile style de-emphasis (assumption; a measured value would need a source with known audio)

# name -> (channel bandwidth, output rate). 12.5 and 25 kHz are land-mobile style channels; 200 kHz is broadcast FM.
CHANNELS = {
    "nb12_5": (12_500.0, 32_000.0),
    "nb25": (25_000.0, 32_000.0),
    "wb200": (200_000.0, 256_000.0),
}

to_complex = ld.to_complex


def channelize(z, f_hz, bw_hz, out_fs, fs=FS, transition=0.25):
    """Shift f_hz to baseband, keep +-bw/2 (flat) with a raised-cosine skirt of `transition * bw`, and decimate to `out_fs`.

    Frequency-domain extraction, so the stopband is exact apart from the leakage of a rectangular record. Returns
    (complex baseband at out_fs, exact centre in Hz). The centre is f_hz rounded to an FFT bin; a residual offset stays in the
    signal and is removed (and reported) by the demodulator.
    """
    z = np.asarray(z)
    n = len(z)
    decim = int(round(fs / out_fs))
    if decim < 1 or abs(fs / decim - out_fs) > 1e-6:
        raise ValueError("fs / out_fs must be an integer")
    m = n // decim
    if m < 64:
        raise ValueError("record too short")
    Z = np.fft.fft(z.astype(np.complex128))
    k = np.arange(-(m // 2), m - (m // 2))
    k0 = int(round(f_hz * n / fs))
    f = k * fs / n
    fc = bw_hz / 2.0
    tw = min(transition * bw_hz, out_fs / 2.0 - fc)
    if tw <= 0:
        raise ValueError("channel does not fit the output rate")
    a = np.abs(f)
    H = np.where(a <= fc, 1.0, np.where(a >= fc + tw, 0.0, 0.5 * (1.0 + np.cos(np.pi * (a - fc) / tw))))
    c = np.fft.ifft(np.fft.ifftshift(Z[(k0 + k) % n] * H)) * (m / n)
    return c, k0 * fs / n


def enbw_hz(bw_hz, out_fs, transition=0.25):
    """Equivalent noise bandwidth of the channelizer response (flat part plus the power under the two skirts)."""
    tw = min(transition * bw_hz, out_fs / 2.0 - bw_hz / 2.0)
    return bw_hz + tw


def fm_discriminate(c, fs_ch):
    """Instantaneous frequency in Hz (length n-1) from the phase step between samples."""
    return np.angle(c[1:] * np.conj(c[:-1])) * fs_ch / (2.0 * np.pi)


def am_envelope(c):
    return np.abs(c)


def audio_condition(x, fs_ch, deemph=True, band=BAND_HZ, audio_fs=AUDIO_FS):
    """Remove the mean, band-pass to the voice band, optionally de-emphasise, and decimate to `audio_fs`. In memory only."""
    x = np.asarray(x, dtype=np.float64)
    decim = int(round(fs_ch / audio_fs))
    if decim < 1 or abs(fs_ch / decim - audio_fs) > 1e-6:
        raise ValueError("fs_ch / audio_fs must be an integer")
    x = x - np.mean(x)
    X = np.fft.rfft(x)
    fr = np.fft.rfftfreq(len(x), 1.0 / fs_ch)
    lo, hi = band
    edge = 100.0
    up = np.clip((fr - (lo - edge)) / (2 * edge), 0.0, 1.0)
    dn = np.clip(((hi + edge) - fr) / (2 * edge), 0.0, 1.0)
    H = 0.5 * (1 - np.cos(np.pi * up)) * 0.5 * (1 - np.cos(np.pi * dn))
    if deemph:
        H = H / np.sqrt(1.0 + (2 * np.pi * fr * DEEMPH_TAU) ** 2)
    y = np.fft.irfft(X * H, n=len(x))
    return y[::decim]
