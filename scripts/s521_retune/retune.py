#!/usr/bin/env python3
"""§5.21 experiment RFI-01: retune invariance. Does a narrowband feature stay fixed in absolute RF (it moves through baseband when the
receiver is retuned) or fixed in baseband (it follows the receiver)? numpy only, Python 3.9 compatible.

A capture is 4,194,304 complex samples at 2.048 MS/s (uint8 I/Q). The canary sets hold each of 8 tunings at four retune offsets
(0, -100, +200, -50 kHz), so the same nominal tuning is seen at four centres. For centres Fc_i and a feature at RF frequency F:
    baseband b_i = F - Fc_i        (RF-fixed: b_i moves by -(Fc_i - Fc_0); slope against the retune is -1)
    baseband b_i = const           (baseband-fixed, e.g. the receiver's +-255,996 Hz canary spurs; slope 0)
Nothing here names a source. RF-fixed also includes receiver or host clock harmonics (403.200 MHz is present with the load fitted), so
"RF-fixed" is not "external": that needs the load-fitted contrast (`contrast.py`, run only after the freeze).
"""
import hashlib
import json

import numpy as np

FS = 2_048_000.0
N_SAMPLES = 4_194_304
PARAMS = {
    "seg": 1048576,               # Welch segment (1.95 Hz bins), Hann, 50% overlap: a CW gains 3 dB per doubling (canary 6.6 dB at 65,536, 17.8 at 1,048,576)
    "floor_win_bins": 32001,      # running-median floor window (62.5 kHz), evaluated every `floor_stride` bins and interpolated
    "floor_stride": 4000,
    "thresh_db": 10.0,            # a peak is a local maximum at least this many dB over the floor
    "dc_guard_hz": 5_000.0,       # |baseband| below this is not observed (DC)
    "edge_hz": 920_000.0,         # |baseband| above this is not observed (filter roll-off)
    "tol_rf_hz": 50.0,            # members of an RF-fixed feature agree in absolute frequency within this (cluster diameter); chosen in the tolerance sweep, see calibration
    "tol_bb_hz": 50.0,            # members of a baseband-fixed feature agree in baseband within this
    "min_detect": 3,              # captures (of 4) that must show the feature
    "min_frac": 0.75,             # and detected / observable at least this
    "merge_hz": 100.0,            # peaks closer than this inside one capture are one
}


def hann(seg):
    """Periodic Hann window (exactly the kernel `cw_kernel` assumes)."""
    return 0.5 - 0.5 * np.cos(2 * np.pi * np.arange(seg) / seg)


def load_iq(path_or_bytes):
    if isinstance(path_or_bytes, (bytes, bytearray)):
        raw = np.frombuffer(path_or_bytes, dtype=np.uint8)
    else:
        raw = np.fromfile(path_or_bytes, dtype=np.uint8)
    iq = raw.astype(np.float32).reshape(-1, 2) - 127.5
    return iq[:, 0] + 1j * iq[:, 1]


def welch_psd(z, seg=PARAMS["seg"]):
    """Mean |FFT(hann*x)|^2 / sum(hann^2), fftshifted (index k <-> baseband (k - seg/2) * FS / seg). A white noise of variance s2
    reads s2 in every bin; a CW of amplitude A on a bin centre reads A^2 * seg * 2/3."""
    w = hann(seg)
    hop = seg // 2
    nseg = 1 + (len(z) - seg) // hop
    acc = np.zeros(seg)
    for s in range(0, nseg, 8):
        idx = range(s, min(s + 8, nseg))
        blk = np.stack([z[i * hop:i * hop + seg] for i in idx]) * w
        acc += np.sum(np.abs(np.fft.fft(blk, axis=1)) ** 2, axis=0)
    return np.fft.fftshift(acc / nseg / np.sum(w ** 2))


def floor_db(psd_db, win, stride):
    """Running-median floor, evaluated on a coarse grid and interpolated (a full-resolution median is far slower for no gain)."""
    n = len(psd_db)
    half = win // 2
    centres = np.arange(0, n + stride, stride)
    centres[-1] = n - 1
    meds = np.array([np.median(psd_db[max(0, c - half):min(n, c + half + 1)]) for c in centres])
    return np.interp(np.arange(n), centres, meds)


def baseband_axis(seg):
    return (np.arange(seg) - seg // 2) * FS / seg


def excess_db(psd, params=PARAMS):
    p_db = 10 * np.log10(psd + 1e-30)
    fl = floor_db(p_db, params["floor_win_bins"], params["floor_stride"])
    return p_db, fl


def peaks_in_range(p_db, fl, lo, hi, params=PARAMS):
    """Peaks (baseband_hz, excess_db, width_hz) with index in [lo, hi): local maxima at least `thresh_db` over the floor `fl`, in the observed band."""
    seg = len(p_db)
    ex = p_db - fl
    f = baseband_axis(seg)
    ok = (np.abs(f) >= params["dc_guard_hz"]) & (np.abs(f) <= params["edge_hz"])
    lo, hi = max(lo, 4), min(hi, seg - 4)
    cand = lo + np.flatnonzero((ex[lo:hi] >= params["thresh_db"]) & ok[lo:hi])
    peaks = []
    for k in cand:
        if ex[k] < ex[k - 3:k + 4].max():
            continue
        a, b, c = p_db[k - 1], p_db[k], p_db[k + 1]
        den = a - 2 * b + c
        d = 0.5 * (a - c) / den if den < 0 else 0.0
        l = k
        while l > 0 and ex[l] > ex[k] - 3.0:
            l -= 1
        r = k
        while r < seg - 1 and ex[r] > ex[k] - 3.0:
            r += 1
        peaks.append((float(f[k] + d * FS / seg), float(ex[k]), float((r - l) * FS / seg)))
    return peaks


def merge_peaks(peaks, params=PARAMS):
    peaks = sorted(peaks)
    merged = []
    for p in peaks:                               # peaks closer than merge_hz are one (keep the stronger)
        if merged and p[0] - merged[-1][0] < params["merge_hz"]:
            if p[1] > merged[-1][1]:
                merged[-1] = p
        else:
            merged.append(p)
    return merged


def detect_peaks(psd, params=PARAMS):
    p_db, fl = excess_db(psd, params)
    return merge_peaks(peaks_in_range(p_db, fl, 0, len(p_db), params), params)


def segment_ffts(z, seg=PARAMS["seg"]):
    """Unshifted FFTs of the Hann-windowed 50%-overlap segments (complex64), kept so a CW can be added analytically."""
    w = hann(seg)
    hop = seg // 2
    nseg = 1 + (len(z) - seg) // hop
    return np.stack([np.fft.fft(z[i * hop:i * hop + seg] * w).astype(np.complex64) for i in range(nseg)]), float(np.sum(w ** 2))


def psd_from_ffts(X, wsum2):
    return np.fft.fftshift(np.mean(np.abs(X) ** 2, axis=0) / wsum2)


def cw_kernel(f_bb_hz, seg, half=60):
    """Bins (unshifted FFT index, array) and complex kernel of a unit-amplitude CW at baseband f under a periodic Hann window, at segment start
    (the phase advance per segment is applied by the caller). Exact up to the +-half bins kept (sidelobes fall as 1/k^3)."""
    x0 = f_bb_hz * seg / FS
    k0 = int(np.round(x0))
    ks = np.arange(k0 - half, k0 + half + 1)
    x = ks - x0

    def dirichlet(u):
        u = np.where(np.abs(u) < 1e-12, 1e-12, u)
        return np.exp(-1j * np.pi * u * (seg - 1) / seg) * np.sin(np.pi * u) / np.sin(np.pi * u / seg)
    kern = 0.5 * dirichlet(x) - 0.25 * dirichlet(x - 1) - 0.25 * dirichlet(x + 1)
    return ks % seg, kern


def add_cw_to_ffts(X, f_bb_hz, amp, phase, seg=PARAMS["seg"]):
    """Return (bins, modified X[:, bins]) for a CW added to the time signal; X itself is not changed."""
    hop = seg // 2
    bins, kern = cw_kernel(f_bb_hz, seg)
    out = X[:, bins].astype(np.complex128).copy()
    for s in range(X.shape[0]):
        out[s] += amp * np.exp(1j * (phase + 2 * np.pi * f_bb_hz * s * hop / FS)) * kern
    return bins, out


def _clusters(points, tol):
    """points: list of (coord, capture_index, excess). Greedy clusters of diameter <= tol, one point per capture (the strongest)."""
    pts = sorted(points)
    out, cur = [], []
    for p in pts:
        if cur and p[0] - cur[0][0] > tol:
            out.append(cur)
            cur = []
        cur.append(p)
    if cur:
        out.append(cur)
    res = []
    for cl in out:
        best = {}
        for c, i, e in cl:
            if i not in best or e > best[i][2]:
                best[i] = (c, i, e)
        res.append(sorted(best.values(), key=lambda t: t[1]))
    return res


def _observable(pred_bb, params):
    return params["dc_guard_hz"] <= abs(pred_bb) <= params["edge_hz"]


def classify_group(centres, peaks_per_capture, params=PARAMS):
    """centres: absolute centre frequencies (Hz) of the captures; peaks_per_capture: one list of (baseband_hz, excess_db, width_hz) each.
    Returns features: {cls, rf_hz | bb_hz, n_detected, n_observable, beta, max_excess_db, captures}. cls is RF_FIXED or BASEBAND_FIXED."""
    deltas = np.asarray(centres, dtype=float) - float(centres[0])
    feats = []
    for hyp in ("RF_FIXED", "BASEBAND_FIXED"):
        pts = []
        for i, pk in enumerate(peaks_per_capture):
            for b, e, w in pk:
                pts.append(((centres[i] + b) if hyp == "RF_FIXED" else b, i, e))
        tol = params["tol_rf_hz"] if hyp == "RF_FIXED" else params["tol_bb_hz"]
        for cl in _clusters(pts, tol):
            coord = float(np.median([c for c, _, _ in cl]))
            nobs = sum(1 for i in range(len(centres)) if _observable((coord - centres[i]) if hyp == "RF_FIXED" else coord, params))
            nd = len(cl)
            if nd < params["min_detect"] or nobs == 0 or nd / nobs < params["min_frac"]:
                continue
            bb = np.array([(c - centres[i]) if hyp == "RF_FIXED" else c for c, i, _ in cl])
            dd = np.array([deltas[i] for _, i, _ in cl])
            beta = float(np.polyfit(dd, bb, 1)[0]) if len(set(dd)) > 1 else float("nan")
            feats.append({"cls": hyp, "rf_hz" if hyp == "RF_FIXED" else "bb_hz": coord, "n_detected": nd, "n_observable": nobs,
                          "beta": beta, "spread_hz": float(max(c for c, _, _ in cl) - min(c for c, _, _ in cl)), "max_excess_db": float(max(e for _, _, e in cl)), "captures": [i for _, i, _ in cl]})
    return feats


def inject_cw(z, f_bb_hz, amp, phase=0.0):
    n = np.arange(len(z))
    return z + (amp * np.exp(1j * (2 * np.pi * f_bb_hz / FS * n + phase))).astype(np.complex64)


def cw_amplitude(target_excess_db, floor_psd_lin, seg):
    """Amplitude giving `target_excess_db` over a floor of `floor_psd_lin` (psd units) at a bin centre: A^2 * seg * 2/3 = r * floor."""
    r = 10 ** (target_excess_db / 10.0)
    return float(np.sqrt(r * floor_psd_lin / (seg * 2.0 / 3.0)))


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def params_digest(params=PARAMS):
    return hashlib.sha256(json.dumps(params, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
