#!/usr/bin/env python3
"""§5.21 slice 3A: tier-1 features from a channel (modulation class, deviation, SNR, speech-present fraction). numpy only.

The voice detector here is a dependency-free baseline (squelch, pitch autocorrelation, syllabic envelope). Its thresholds were set on
synthetic signals and are not tuned to any data. A pinned external detector (plan section 4, step 5) replaces it only after the
validation of slice 3B. The result says "voice-like", never "voice", and nothing in it identifies a transmitter or its origin.
"""
import numpy as np

import dsp

FRAME = 512                        # 32 ms at 16 kHz
HOP = 320                          # 20 ms
SQUELCH_MARGIN_DB = 6.0            # a frame is open this far over the 10th-percentile frame level
PITCH_LAGS = (40, 200)             # 400 Hz down to 80 Hz at 16 kHz
PITCH_MIN = 0.4                    # normalised autocorrelation peak that marks a voiced frame
GAP_FRAMES = 10                    # speech frames closer than 200 ms are one segment
MIN_SEG_FRAMES = 25                # segments under 0.5 s do not count (plan section 4)
SYLL_BAND_HZ = (1.5, 8.0)
SYLL_MIN_SHARE = 0.3               # share of envelope variance at syllable rates
SYLL_MIN_CV = 0.4                  # envelope coefficient of variation
SPEECH_MIN_FRACTION = 0.2
SNR_MIN_DB = 6.0
CARRIER_MAX_DEV_HZ = 100.0         # noise-corrected rms deviation below this: unmodulated
CARRIER_MAX_AM = 0.05
DIGITAL_MAX_KURT = 2.0             # Gaussian 3, a sine 1.5, two-level FSK about 1
TONE_SHARE = 0.3                   # one audio bin holding this share of audio power: a steady tone
WIDE_BW = 120_000.0
WIDE_FS = 128_000.0
NOISE_EDGE = (30_000.0, 58_000.0)  # noise density is read from here in the wide channel


def _frames(x):
    n = 1 + max(0, (len(x) - FRAME) // HOP)
    idx = np.arange(FRAME)[None, :] + HOP * np.arange(n)[:, None]
    return x[idx] if len(x) >= FRAME else np.zeros((0, FRAME))


def vad_baseline(audio):
    """Speech-present fraction of a 16 kHz audio array. Returns tier-1 numbers only."""
    fr = _frames(np.asarray(audio, dtype=np.float64))
    out = {"frames": int(len(fr)), "speech_fraction": 0.0, "segments": 0, "speech_s": 0.0, "cv": 0.0, "syllabic_share": 0.0,
           "speech_present": False}
    if len(fr) < 10:
        return out
    rms = np.sqrt(np.mean(fr ** 2, axis=1)) + 1e-12
    db = 20 * np.log10(rms)
    open_ = db > np.percentile(db, 10) + SQUELCH_MARGIN_DB
    w = np.hanning(FRAME)
    F = np.fft.rfft(fr * w, n=2 * FRAME, axis=1)
    ac = np.fft.irfft(np.abs(F) ** 2, axis=1)[:, :PITCH_LAGS[1] + 1]
    ac = ac / (ac[:, :1] + 1e-12)
    voiced = ac[:, PITCH_LAGS[0]:PITCH_LAGS[1] + 1].max(axis=1) > PITCH_MIN
    s = open_ & voiced
    # merge short gaps, drop short segments
    keep = np.zeros(len(s), dtype=bool)
    i, segs = 0, []
    idx = np.flatnonzero(s)
    if len(idx):
        start = prev = idx[0]
        for j in idx[1:]:
            if j - prev > GAP_FRAMES:
                segs.append((start, prev))
                start = j
            prev = j
        segs.append((start, prev))
    kept = [(a, b) for a, b in segs if b - a + 1 >= MIN_SEG_FRAMES]
    for a, b in kept:
        keep[a:b + 1] = True
    cv = float(np.std(rms) / np.mean(rms))
    d = rms - np.mean(rms)
    P = np.abs(np.fft.rfft(d)) ** 2
    fr_hz = np.fft.rfftfreq(len(d), HOP / dsp.AUDIO_FS)
    tot = float(np.sum(P[1:])) + 1e-30
    syl = float(np.sum(P[(fr_hz >= SYLL_BAND_HZ[0]) & (fr_hz <= SYLL_BAND_HZ[1])])) / tot
    frac = float(np.mean(keep))
    out.update({"speech_fraction": round(frac, 4), "segments": len(kept), "speech_s": round(float(np.sum(keep)) * HOP / dsp.AUDIO_FS, 3),
                "cv": round(cv, 3), "syllabic_share": round(syl, 3),
                "speech_present": bool(frac >= SPEECH_MIN_FRACTION and cv >= SYLL_MIN_CV and syl >= SYLL_MIN_SHARE)})
    return out


def _psd_noise(cw, fs_w):
    """Mean power in the wide channel, power spectrum (sum = mean |x|^2) and its frequency axis."""
    nfft = 4096
    w = np.hanning(nfft)
    starts = range(0, len(cw) - nfft + 1, nfft // 2)
    P = np.zeros(nfft)
    k = 0
    for s in starts:
        P += np.abs(np.fft.fft(cw[s:s + nfft] * w)) ** 2 / (nfft * np.sum(w ** 2))
        k += 1
    f = np.fft.fftfreq(nfft, 1.0 / fs_w)
    return np.fft.fftshift(f), np.fft.fftshift(P / max(k, 1)), nfft


def measure_snr(z, f_hz, bw_hz, fs=dsp.FS):
    """In-channel SNR (dB) and the noise density N0 (power per Hz) from the noise edges of a 120 kHz channel around f_hz.

    Assumes the edges hold noise: a neighbouring signal there raises N0 and lowers the SNR, which is the cautious direction.
    """
    cw, _ = dsp.channelize(z, f_hz, WIDE_BW, WIDE_FS, fs)
    f, P, nfft = _psd_noise(cw, WIDE_FS)
    edge = (np.abs(f) >= NOISE_EDGE[0]) & (np.abs(f) <= NOISE_EDGE[1])
    pn = float(np.median(P[edge]))
    binw = WIDE_FS / nfft
    inband = np.abs(f) <= bw_hz / 2
    p_in = float(np.sum(P[inband]))
    p_noise_in = pn * int(np.sum(inband))
    ps = max(p_in - p_noise_in, 1e-30 * max(p_in, 1e-30))
    return 10 * np.log10(ps / max(p_noise_in, 1e-30)), pn / binw, ps


def _kurtosis(x):
    x = x - np.mean(x)
    v = np.mean(x ** 2)
    return float(np.mean(x ** 4) / (v ** 2 + 1e-30))


def _tone_share(audio):
    P = np.abs(np.fft.rfft(audio * np.hanning(len(audio)))) ** 2
    P = P[1:]
    k = int(np.argmax(P))
    return float(np.sum(P[max(0, k - 2):k + 3]) / (np.sum(P) + 1e-30))


def analyze(z, f_hz, channel="nb25", fs=dsp.FS):
    """Tier-1 features for the signal at f_hz. Returns numbers and labels only; the audio never leaves this function."""
    bw, out_fs = dsp.CHANNELS[channel]
    snr_db, n0, ps = measure_snr(z, f_hz, bw, fs)
    c, centre = dsp.channelize(z, f_hz, bw, out_fs, fs)
    res = {"channel": channel, "centre_hz": centre, "snr_db": round(float(snr_db), 2), "audio_retained": False}
    if snr_db < SNR_MIN_DB:
        res.update({"class": "no_signal", "modulation": None})
        return res
    fd = dsp.fm_discriminate(c, out_fs)
    carrier_off = float(np.median(fd))
    dev_series = dsp.audio_condition(fd, out_fs, deemph=False)
    exp_noise_dev = float(np.sqrt(max(n0 / ps, 0.0) * (dsp.BAND_HZ[1] ** 3 - dsp.BAND_HZ[0] ** 3) / 3.0))
    rms_dev = float(np.sqrt(np.mean(dev_series ** 2)))
    exc_dev = float(np.sqrt(max(rms_dev ** 2 - exp_noise_dev ** 2, 0.0)))
    peak_dev = float(0.5 * (np.percentile(dev_series, 99.5) - np.percentile(dev_series, 0.5)))
    kurt = _kurtosis(fd - np.mean(fd))
    env = dsp.am_envelope(c)
    depth = float(np.std(env) / (np.mean(env) + 1e-30))
    noise_depth = float(np.sqrt(n0 * dsp.enbw_hz(bw, out_fs) / (2 * ps)))
    exc_depth = float(np.sqrt(max(depth ** 2 - noise_depth ** 2, 0.0)))
    fm_audio = dsp.audio_condition(fd, out_fs, deemph=True)
    am_audio = dsp.audio_condition(env, out_fs, deemph=False)
    v_fm, v_am = vad_baseline(fm_audio), vad_baseline(am_audio)
    res.update({"carrier_offset_hz": round(carrier_off, 1),
                "fm": {"rms_dev_hz": round(rms_dev, 1), "excess_rms_dev_hz": round(exc_dev, 1), "peak_dev_hz": round(peak_dev, 1),
                       "kurtosis": round(kurt, 3), "expected_noise_dev_hz": round(exp_noise_dev, 1)},
                "am": {"depth": round(depth, 4), "excess_depth": round(exc_depth, 4)},
                "vad_fm": v_fm, "vad_am": v_am})
    if v_fm["speech_present"] and v_fm["speech_fraction"] >= v_am["speech_fraction"]:
        res.update({"class": "analog_voice_like", "modulation": "fm"})
    elif v_am["speech_present"]:
        res.update({"class": "analog_voice_like", "modulation": "am"})
    elif exc_dev < CARRIER_MAX_DEV_HZ and exc_depth < CARRIER_MAX_AM:
        res.update({"class": "unmodulated_carrier", "modulation": None})
    else:
        tone = max(_tone_share(fm_audio), _tone_share(am_audio))
        res["tone_share"] = round(float(tone), 3)
        if tone >= TONE_SHARE:
            res.update({"class": "steady_tone_modulated", "modulation": "fm" if exc_dev >= CARRIER_MAX_DEV_HZ else "am"})
        elif kurt < DIGITAL_MAX_KURT and exc_dev >= 500.0:
            res.update({"class": "digital_like_not_decoded", "modulation": "fm"})
        else:
            res.update({"class": "modulated_unclassified", "modulation": None})
    return res
