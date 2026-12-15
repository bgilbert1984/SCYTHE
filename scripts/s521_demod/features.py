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
PILOT_HZ = 19_000.0                # stereo pilot and RDS subcarrier of broadcast FM, measured on the discriminator output before any filter
RDS_HZ = 57_000.0


def _frames(x):
    n = 1 + max(0, (len(x) - FRAME) // HOP)
    idx = np.arange(FRAME)[None, :] + HOP * np.arange(n)[:, None]
    return x[idx] if len(x) >= FRAME else np.zeros((0, FRAME))


def vad_baseline(audio, noise_rms=None):
    """Speech-present fraction of a 16 kHz audio array. Returns tier-1 numbers only.

    `noise_rms` is the audio level the receiver noise alone would give (from the measured SNR). With it the squelch is absolute, so a
    clip with no pauses (continuous narration) is not mistaken for noise; without it the floor is the clip's own 10th-percentile level,
    which needs pauses in the clip.
    """
    fr = _frames(np.asarray(audio, dtype=np.float64))
    out = {"frames": int(len(fr)), "speech_fraction": 0.0, "segments": 0, "speech_s": 0.0, "cv": 0.0, "syllabic_share": 0.0,
           "speech_present": False}
    if len(fr) < 10:
        return out
    rms = np.sqrt(np.mean(fr ** 2, axis=1)) + 1e-12
    db = 20 * np.log10(rms)
    floor = 20 * np.log10(noise_rms) if noise_rms else np.percentile(db, 10)
    open_ = db > floor + SQUELCH_MARGIN_DB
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


def measure_snr(z, f_hz, bw_hz, fs=dsp.FS, channel="nb25"):
    """In-channel SNR (dB), noise density N0 (power per Hz) and signal power, using the channel's own wide extraction.

    The noise density is read from the edges of a wide channel (`dsp.CHANNELS[channel]`); for 200 kHz broadcast FM that is 130-240 kHz
    from the carrier, outside the signal. A neighbouring signal in the edges raises N0 and lowers the SNR, the cautious direction.
    """
    p = dsp.CHANNELS[channel]
    cw, _ = dsp.channelize(z, f_hz, p["wide_bw"], p["wide_fs"], fs)
    f, P, nfft = _psd_noise(cw, p["wide_fs"])
    lo, hi = p["noise_edge"]
    edge = (np.abs(f) >= lo) & (np.abs(f) <= hi)
    pn = float(np.median(P[edge]))
    binw = p["wide_fs"] / nfft
    inband = np.abs(f) <= bw_hz / 2
    p_in = float(np.sum(P[inband]))
    p_noise_in = pn * int(np.sum(inband))
    ps = max(p_in - p_noise_in, 1e-30 * max(p_in, 1e-30))
    return 10 * np.log10(ps / max(p_noise_in, 1e-30)), pn / binw, ps


def _band_power(fr, P, centre, half):
    return float(np.sum(P[(fr >= centre - half) & (fr <= centre + half)]))


def broadcast_features(fd, fs_ch):
    """Broadcast FM measurements on the raw discriminator output (Hz), before any voice-band filtering.

    total_peak_dev_hz is the deviation of the whole multiplex (audio, pilot, RDS); the voice-band deviation in `analyze` is a different
    number. Pilot and RDS levels are in dB over the neighbouring multiplex at the same width; pilot_dev_hz is the pilot's own peak
    deviation (9% of 75 kHz = 6.75 kHz in US stereo). Descriptive only: it says the multiplex structure is present, not what it carries.
    """
    x = fd - np.mean(fd)
    seg = 16384
    w = np.hanning(seg)
    P = np.zeros(seg // 2 + 1)
    k = 0
    for s0 in range(0, len(x) - seg + 1, seg // 2):
        P += np.abs(np.fft.rfft(x[s0:s0 + seg] * w)) ** 2 / (seg * np.sum(w ** 2))
        k += 1
    P /= max(k, 1)
    fr = np.fft.rfftfreq(seg, 1.0 / fs_ch)
    out = {"total_peak_dev_hz": round(float(0.5 * (np.percentile(x, 99.9) - np.percentile(x, 0.1))), 1)}
    if k == 0:
        return out
    pil = _band_power(fr, P, PILOT_HZ, 120.0)
    nb = np.median(P[((fr >= 17_000) & (fr <= 18_500)) | ((fr >= 19_500) & (fr <= 21_000))])
    nb_bins = int(np.sum((fr >= PILOT_HZ - 120) & (fr <= PILOT_HZ + 120)))
    out["pilot_db"] = round(float(10 * np.log10(pil / (nb * nb_bins + 1e-30) + 1e-30)), 1)
    out["pilot_dev_hz"] = round(float(2.0 * np.sqrt(pil)), 1)   # one-sided power A^2/4 -> peak A
    rds = _band_power(fr, P, RDS_HZ, 2_400.0)
    nbr = np.median(P[((fr >= 50_000) & (fr <= 53_000)) | ((fr >= 61_000) & (fr <= 64_000))])
    rds_bins = int(np.sum((fr >= RDS_HZ - 2400) & (fr <= RDS_HZ + 2400)))
    out["rds_db"] = round(float(10 * np.log10(rds / (nbr * rds_bins + 1e-30) + 1e-30)), 1)
    return out


def _kurtosis(x):
    x = x - np.mean(x)
    v = np.mean(x ** 2)
    return float(np.mean(x ** 4) / (v ** 2 + 1e-30))


def _tone_share(audio):
    P = np.abs(np.fft.rfft(audio * np.hanning(len(audio)))) ** 2
    P = P[1:]
    k = int(np.argmax(P))
    return float(np.sum(P[max(0, k - 2):k + 3]) / (np.sum(P) + 1e-30))


def _noise_audio_rms(n0, ps, tau, am=False):
    """Audio-band rms that receiver noise alone would give, from the carrier-relative noise density n0 / ps (see the derivations in the
    tests): FM phase noise gives a frequency noise density rising as f^2 (shaped by de-emphasis); AM envelope noise is flat."""
    f = np.linspace(dsp.BAND_HZ[0], dsp.BAND_HZ[1], 2000)
    if am:
        var = 2.0 * (dsp.BAND_HZ[1] - dsp.BAND_HZ[0]) * n0 / ps
    else:
        g = f ** 2 / (1.0 + (2 * np.pi * f * tau) ** 2) if tau else f ** 2
        var = (n0 / ps) * float(np.trapz(g, f)) if hasattr(np, "trapz") else (n0 / ps) * float(np.trapezoid(g, f))
    return float(np.sqrt(max(var, 1e-30)))


def analyze(z, f_hz, channel="nb25", fs=dsp.FS, deemph_tau=None):
    """Tier-1 features for the signal at f_hz. Returns numbers and labels only; the audio never leaves this function."""
    p = dsp.CHANNELS[channel]
    bw, out_fs = p["bw"], p["out_fs"]
    tau = p["tau"] if deemph_tau is None else deemph_tau
    snr_db, n0, ps = measure_snr(z, f_hz, bw, fs, channel)
    c, centre = dsp.channelize(z, f_hz, bw, out_fs, fs)
    res = {"channel": channel, "centre_hz": centre, "snr_db": round(float(snr_db), 2), "audio_retained": False, "deemph_tau_s": tau}
    if snr_db < SNR_MIN_DB:
        res.update({"class": "no_signal", "modulation": None})
        return res
    fd = dsp.fm_discriminate(c, out_fs)
    carrier_off = float(np.median(fd))
    dev_series = dsp.audio_condition(fd, out_fs, tau=None)
    exp_noise_dev = float(np.sqrt(max(n0 / ps, 0.0) * (dsp.BAND_HZ[1] ** 3 - dsp.BAND_HZ[0] ** 3) / 3.0))
    rms_dev = float(np.sqrt(np.mean(dev_series ** 2)))
    exc_dev = float(np.sqrt(max(rms_dev ** 2 - exp_noise_dev ** 2, 0.0)))
    peak_dev = float(0.5 * (np.percentile(dev_series, 99.5) - np.percentile(dev_series, 0.5)))
    kurt = _kurtosis(fd - np.mean(fd))
    env = dsp.am_envelope(c)
    depth = float(np.std(env) / (np.mean(env) + 1e-30))
    noise_depth = float(np.sqrt(n0 * dsp.enbw_hz(bw, out_fs) / (2 * ps)))
    exc_depth = float(np.sqrt(max(depth ** 2 - noise_depth ** 2, 0.0)))
    fm_audio = dsp.audio_condition(fd, out_fs, tau=tau)
    am_audio = dsp.audio_condition(env / (np.mean(env) + 1e-30), out_fs, tau=None)
    v_fm = vad_baseline(fm_audio, _noise_audio_rms(n0, ps, tau))
    v_am = vad_baseline(am_audio, _noise_audio_rms(n0, ps, None, am=True))
    res.update({"carrier_offset_hz": round(carrier_off, 1),
                "fm": {"rms_dev_hz": round(rms_dev, 1), "excess_rms_dev_hz": round(exc_dev, 1), "peak_dev_hz": round(peak_dev, 1),
                       "voice_band": True, "kurtosis": round(kurt, 3), "expected_noise_dev_hz": round(exp_noise_dev, 1)},
                "am": {"depth": round(depth, 4), "excess_depth": round(exc_depth, 4)},
                "vad_fm": v_fm, "vad_am": v_am})
    if channel == "wb200":
        res["broadcast"] = broadcast_features(fd, out_fs)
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
