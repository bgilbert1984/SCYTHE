#!/usr/bin/env python3
"""§5.21 slice 3A (observation only): what do the persistent lines look like in time and bandwidth, and are there sequential narrowband dwells?

Two analyses on the verified 2.05 s windows already in the dataset (numpy only, no demodulated audio is produced or kept):

  lines  per persistent line and visit: channelize to +-16 kHz, then measure width, carrier-like stability, on/off keying and
         frequency drift, and give a *descriptive* tag. Never "voice", never an origin. Load-fitted captures at the same frequency
         are measured the same way as a negative control.
  scan   whole spectrum, 20 ms slices: narrowband transients (not continuous) and chains of them at different frequencies one
         after another (a sequential-dwell / hopping signature). The same scan on load-fitted captures is the negative control.

Limits that apply to every number: a window is 2.048 s long, a visit is one window, and the journal has no per-visit time (only the
schedule position), so "across visits" means across schedule positions and "within a window" means within 2 s.
"""
import argparse
import json
import os
import sys
from multiprocessing import Pool

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import persistence_pass as pp  # noqa: E402

ANALYSIS_SCHEMA = 1
FS = pp.FS
N_WINDOW = 4_194_304
DECIM = 64                         # 2.048 MS/s -> 32 kS/s channel (+-16 kHz)
CH_FS = FS / DECIM
WELCH_SEG = 8192                   # 3.9 Hz bins
MIN_PEAK_EXCESS_DB = 12.0          # Welch peak over channel floor needed before any tag (a 10 dB line in a 500 Hz bin is ~19 dB here)
SEARCH_HZ = 1_000.0                # peak search either side of the detected offset
W_CARRIER_HZ = 40.0                # 10%-of-peak width at or below this: carrier-like
W_NARROW_HZ = 500.0                # up to this: narrow drift or slow modulation
CONC_BAND_HZ = 8_000.0             # power concentration is judged within +-8 kHz of the peak
CONC_MIN = 0.8                     # a narrow line holds at least this share of the signal power there; less means several lines or modulation
W_MOD_HZ = 12_000.0                # up to this: narrowband modulated-like (a 12.5/25 kHz channel); above: wide or noise-like
DUTY_CONTINUOUS = 0.9
ENV_BLOCK = 640                    # 20 ms at 32 kS/s
ENV_MIN_SNR_DB = 6.0               # envelope band SNR needed for an on/off decision
SLICE_FRAMES = 10                  # 10 x 2 ms frames = 20 ms slices
SLICE_DETECT_DB = pp.DETECT_DB
CONT_DUTY = 0.9
MIN_EVENT_SLICES = 2
MAX_EVENT_BINS = pp.MAX_WIDTH_BINS
HOP_MIN_DF_HZ = 4_000.0
HOP_MAX_GAP_SLICES = 3
HOP_MIN_CHAIN = 3
SETTLE_REF_SLICES = 30             # the last 30 slices (0.6 s) are the reference for "settled"
SETTLE_LINE_DB = 12.0              # lines used to judge settling: at least this over the floor in the reference slices
SETTLE_FRACTION = 0.5              # settled once the strong lines reach this share of their reference power ...
SETTLE_HOLD = 5                    # ... and stay there for this many slices
MIN_SETTLED_SLICES = 30            # fewer settled slices than this (0.6 s): the window is not analysed
SLICE_SAMPLES = pp.NFFT * 10
MAX_CELLS = 200_000
MAX_EVENTS_FOR_CHAINS = 3_000
MAX_EVENTS_EXCLUSIVE = 400
HOP_REPEAT_HZ = 2_000.0            # two chain events closer than this are the same frequency


def to_complex(raw):
    iq = np.frombuffer(raw, dtype=np.uint8).astype(np.float32).reshape(-1, 2)
    return (iq[:, 0] - 127.5) + 1j * (iq[:, 1] - 127.5)


# ---- channelizer ----------------------------------------------------------------------------------------------------

def channel_spectrum(z):
    return np.fft.fft(z.astype(np.complex64))


def channelize(Z, f0_hz, fs=FS):
    """Brick-wall (tapered) extraction of +-16 kHz around f0 (rounded to an FFT bin). Returns (complex channel at 32 kS/s, exact centre in Hz)."""
    n = len(Z)
    m = n // DECIM
    k0 = int(round(f0_hz * n / fs))
    idx = (k0 + np.arange(-m // 2, m // 2)) % n
    w = np.ones(m)
    edge = m // 20
    ramp = 0.5 * (1.0 - np.cos(np.pi * np.arange(edge) / edge))
    w[:edge] = ramp
    w[-edge:] = ramp[::-1]
    c = np.fft.ifft(np.fft.ifftshift(Z[idx] * w))
    return c, k0 * fs / n


def welch(c, seg=WELCH_SEG, fs=CH_FS):
    hop = seg // 2
    win = np.hanning(seg)
    starts = range(0, len(c) - seg + 1, hop)
    p = np.zeros(seg)
    k = 0
    for s in starts:
        p += np.abs(np.fft.fftshift(np.fft.fft(c[s:s + seg] * win))) ** 2
        k += 1
    f = (np.arange(seg) - seg // 2) * fs / seg
    return f, p / k


def _extent(e, ip, thr, maxgap=3):
    n = len(e)
    r = ip
    gap = 0
    j = ip + 1
    while j < n and gap <= maxgap:
        if e[j] >= thr:
            r = j
            gap = 0
        else:
            gap += 1
        j += 1
    l = ip
    gap = 0
    j = ip - 1
    while j >= 0 and gap <= maxgap:
        if e[j] >= thr:
            l = j
            gap = 0
        else:
            gap += 1
        j -= 1
    return l, r


def spectral_features(c, f_hint_rel_hz):
    """Peak, width and floor of the line nearest f_hint_rel_hz (relative to the channel centre)."""
    f, p = welch(c)
    df = CH_FS / WELCH_SEG
    floor = float(np.median(p))
    ps = np.convolve(p, np.ones(3) / 3.0, mode="same")
    sel = np.where(np.abs(f - f_hint_rel_hz) <= SEARCH_HZ)[0]
    ip = int(sel[np.argmax(ps[sel])])
    e = ps - floor
    pe = float(e[ip])
    excess_db = float(10 * np.log10(max(ps[ip], 1e-12) / floor))
    floor_thr = 1.0 * floor                          # 3 dB above the channel floor: ~4.5 sigma of the Welch noise
    out = {"peak_rel_hz": float(f[ip]), "peak_excess_db": round(excess_db, 1), "bin_hz": round(df, 2)}
    if pe <= floor_thr:
        out.update({"w_half_hz": None, "w10_hz": None})
        return out, ip, f, ps, floor
    lh, rh = _extent(e, ip, max(0.5 * pe, floor_thr))
    l10, r10 = _extent(e, ip, max(0.1 * pe, floor_thr))
    out["w_half_hz"] = round((rh - lh + 1) * df, 1)
    out["w10_hz"] = round((r10 - l10 + 1) * df, 1)
    thr = np.where(e >= floor_thr, e, 0.0)               # only bins at least 3 dB over the floor count as signal
    band = np.abs(f - f[ip]) <= CONC_BAND_HZ
    near = np.abs(f - f[ip]) <= (out["w10_hz"] / 2 + 2 * df)
    total = float(thr[band].sum())
    out["peak_power_fraction"] = round(float(thr[near].sum() / total), 3) if total > 0 else None
    return out, ip, f, ps, floor


def _bandpass_block_power(c, centre_rel_hz, half_hz, fs=CH_FS):
    """Mean power per 20 ms block of the channel narrowed to centre +- half (frequency-domain brick wall)."""
    n = len(c)
    C = np.fft.fft(c)
    f = np.fft.fftfreq(n, 1.0 / fs)
    x = np.fft.ifft(C * (np.abs(f - centre_rel_hz) <= half_hz))
    nb = n // ENV_BLOCK
    return (np.abs(x[:nb * ENV_BLOCK]) ** 2).reshape(nb, ENV_BLOCK).mean(axis=1), x


def envelope_features(c, centre_rel_hz, half_hz):
    """On/off structure of the line over the 2 s window, in 20 ms blocks, relative to the noise in equally wide neighbouring bands."""
    half = float(np.clip(half_hz, 300.0, 6000.0))
    bp, x = _bandpass_block_power(c, centre_rel_hz, half)
    refs = []
    for d in (-8000.0, -5000.0, 5000.0, 8000.0):
        rc = centre_rel_hz + d
        if abs(rc) + half < CH_FS / 2 - 500:
            refs.append(_bandpass_block_power(c, rc, half)[0].mean())
    if len(refs) < 2:
        return {"env_half_hz": half, "env_snr_db": None, "duty": None, "transitions": None, "env_cv": None, "blocks": len(bp)}, x
    noise = float(np.median(refs))
    on_level = float(np.percentile(bp, 90)) - noise
    snr = 10 * np.log10(max(np.percentile(bp, 90), 1e-12) / max(noise, 1e-12))
    out = {"env_half_hz": half, "env_snr_db": round(float(snr), 1), "blocks": len(bp)}
    if snr < ENV_MIN_SNR_DB or on_level <= 0:
        out.update({"duty": None, "transitions": None, "env_cv": None})
        return out, x
    on = (bp - noise) >= 0.5 * on_level
    out["duty"] = round(float(on.mean()), 3)
    out["transitions"] = int(np.sum(on[1:] != on[:-1]))
    out["env_cv"] = round(float(np.std(bp[on]) / max(np.mean(bp[on]), 1e-12)), 3) if on.sum() >= 3 else None
    return out, x


def track_features(x, centre_rel_hz, on_mask_blocks=None, fs=CH_FS):
    """Block-wise peak frequency (50 Hz blocks interpolated): drift and wander of a carrier over the window."""
    n = len(x)
    nb = n // ENV_BLOCK
    t = np.arange(n) / fs
    y = x[:nb * ENV_BLOCK] * np.exp(-2j * np.pi * centre_rel_hz * t[:nb * ENV_BLOCK])
    blocks = y.reshape(nb, ENV_BLOCK) * np.hanning(ENV_BLOCK)
    nfft = 4096
    S = np.abs(np.fft.fftshift(np.fft.fft(blocks, nfft, axis=1), axes=1)) ** 2
    f = (np.arange(nfft) - nfft // 2) * fs / nfft
    win = np.abs(f) <= 1500.0
    pk = np.argmax(S[:, win], axis=1)
    fp = f[win][pk]
    if on_mask_blocks is not None and on_mask_blocks.sum() >= 5:
        fp = fp[on_mask_blocks[:nb]]
    if len(fp) < 5:
        return {"track_std_hz": None, "track_span_hz": None}
    return {"track_std_hz": round(float(np.std(fp)), 1), "track_span_hz": round(float(np.percentile(fp, 95) - np.percentile(fp, 5)), 1)}


def modulation_tag(feat):
    """A descriptive tag from width, keying and drift. It describes the 2 s window only: it is not voice detection and not an origin."""
    if feat.get("peak_excess_db") is None or feat["peak_excess_db"] < MIN_PEAK_EXCESS_DB or feat.get("w10_hz") is None:
        return "INDETERMINATE_LOW_SNR"
    duty = feat.get("duty")
    w = feat["w10_hz"]
    if duty is not None and duty < DUTY_CONTINUOUS:
        return "KEYED_OR_PULSED"
    if w > W_MOD_HZ:
        return "WIDE_OR_NOISE_LIKE"
    if w > W_NARROW_HZ:
        return "NARROWBAND_MODULATED_LIKE"
    frac = feat.get("peak_power_fraction")
    if frac is not None and frac < CONC_MIN:
        return "MULTI_LINE_OR_MODULATED"          # a narrow peak with much of the signal power elsewhere in the channel
    if w <= W_CARRIER_HZ:
        return "UNMODULATED_CARRIER_LIKE"
    return "NARROW_DRIFT_OR_SLOW_MODULATION_LIKE"


def line_features(Z, f0_hz, fs=FS):
    """Features of the line at f0_hz (offset from the window centre) in a window whose FFT is Z."""
    c, fc = channelize(Z, f0_hz, fs)
    sp, ip, f, ps, floor = spectral_features(c, f0_hz - fc)
    feat = dict(sp)
    feat["abs_offset_hz"] = round(fc + sp["peak_rel_hz"], 1)
    if sp["w10_hz"] is None or sp["peak_excess_db"] < MIN_PEAK_EXCESS_DB:
        feat.setdefault("peak_power_fraction", None)
        feat.update({"duty": None, "transitions": None, "env_cv": None, "env_snr_db": None, "track_std_hz": None, "track_span_hz": None})
        feat["tag"] = modulation_tag(feat)
        return feat
    env, x = envelope_features(c, sp["peak_rel_hz"], max(sp["w10_hz"], 1.0) / 2 * 1.2)
    feat.update({k: env[k] for k in ("env_snr_db", "duty", "transitions", "env_cv")})
    on_blocks = None
    if env["duty"] is not None:
        bp, _ = _bandpass_block_power(c, sp["peak_rel_hz"], env["env_half_hz"])
        on_blocks = bp >= np.percentile(bp, 90) * 0.5
    feat.update(track_features(x, sp["peak_rel_hz"], on_blocks))
    feat["tag"] = modulation_tag(feat)
    return feat


# ---- whole-spectrum transient / sequential-dwell scan --------------------------------------------------------------------

def slice_snr(z):
    """[slices, 4096] dB over each slice's own running-median floor (500 Hz bins, 20 ms slices)."""
    nf = len(z) // pp.NFFT
    ns = nf // SLICE_FRAMES
    fr = z[: ns * SLICE_FRAMES * pp.NFFT].reshape(ns * SLICE_FRAMES, pp.NFFT) * np.hanning(pp.NFFT).astype(np.float32)
    p = (np.abs(np.fft.fftshift(np.fft.fft(fr, axis=1), axes=1)) ** 2).reshape(ns, SLICE_FRAMES, pp.NFFT).mean(axis=1)
    db = 10 * np.log10(p + 1e-12)
    return np.stack([db[i] - pp.running_median(db[i], pp.FLOOR_HALF) for i in range(ns)])


def settle_onset(snr):
    """Slice at which the strong lines of the window reach SETTLE_FRACTION of their late-window power (and hold it), or None if the window
    has no strong lines to judge by. Acquisition starts before the tuner output has settled: in the first antenna-on windows the first
    ~0.8 s carry almost none of the lines that fill the rest."""
    ns = snr.shape[0]
    if ns <= SETTLE_REF_SLICES + SETTLE_HOLD:
        return None
    off = (np.arange(pp.NFFT) - pp.NFFT // 2) * pp.BIN_HZ
    ok = pp.eligible_offsets(off)
    lin = 10.0 ** (snr / 10.0)
    ref = lin[-SETTLE_REF_SLICES:].mean(axis=0)
    m = ok & (10 * np.log10(np.maximum(ref, 1e-12)) >= SETTLE_LINE_DB)
    if not m.any():
        return None
    e = lin[:, m].sum(axis=1) / ref[m].sum()
    good = e >= SETTLE_FRACTION
    for s in range(ns - SETTLE_HOLD + 1):
        if good[s:s + SETTLE_HOLD].all():
            return int(s)
    return None


def extract_events(snr):
    """Narrowband transient events: connected active cells, with continuous bins (duty >= 0.9) and their neighbours removed."""
    ns = snr.shape[0]
    off = (np.arange(pp.NFFT) - pp.NFFT // 2) * pp.BIN_HZ
    ok = pp.eligible_offsets(off)
    act = (snr >= SLICE_DETECT_DB) & ok[None, :]
    duty = act.mean(axis=0)
    cont = duty >= CONT_DUTY
    if cont.any():
        k = np.where(cont)[0]
        for d in (-2, -1, 0, 1, 2):
            kk = np.clip(k + d, 0, pp.NFFT - 1)
            act[:, kk] = False
    ts, ks = np.nonzero(act)
    if len(ts) > MAX_CELLS:
        return None, int(len(ts))
    cells = {(int(t), int(k)): i for i, (t, k) in enumerate(zip(ts, ks))}
    parent = list(range(len(cells)))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a
    for (t, k), i in cells.items():
        for dt, dk in ((0, 1), (0, 2), (1, 0), (1, 1), (1, -1), (1, 2), (1, -2)):
            j = cells.get((t + dt, k + dk))
            if j is not None:
                a, b = find(i), find(j)
                if a != b:
                    parent[a] = b
    comps = {}
    for (t, k), i in cells.items():
        comps.setdefault(find(i), []).append((t, k))
    events = []
    wide = 0
    for members in comps.values():
        t0 = min(t for t, _ in members)
        t1 = max(t for t, _ in members)
        kmin = min(k for _, k in members)
        kmax = max(k for _, k in members)
        if t1 - t0 + 1 < MIN_EVENT_SLICES:
            continue
        if kmax - kmin + 1 > MAX_EVENT_BINS:
            wide += 1
            continue
        w = np.array([snr[t, k] for t, k in members])
        kc = float(np.sum(np.array([k for _, k in members]) * w) / np.sum(w))
        events.append({"t0": t0, "t1": t1, "off_hz": float((kc - pp.NFFT // 2) * pp.BIN_HZ), "bins": kmax - kmin + 1, "snr_db": float(w.max()), "cells": len(members)})
    events.sort(key=lambda e: (e["t0"], e["off_hz"]))
    return (events, wide), int(len(ts))


def hop_chains(events):
    """Longest chains of events at different frequencies, each starting about when the last ended (a sequential dwell signature)."""
    n = len(events)
    if n < HOP_MIN_CHAIN:
        return []
    best = [1] * n
    prev = [-1] * n
    for j in range(n):
        for i in range(j):
            a, b = events[i], events[j]
            if b["t0"] > a["t0"] and b["t0"] >= a["t1"] - 1 and b["t0"] - a["t1"] <= HOP_MAX_GAP_SLICES and abs(b["off_hz"] - a["off_hz"]) >= HOP_MIN_DF_HZ:
                if best[i] + 1 > best[j]:
                    best[j] = best[i] + 1
                    prev[j] = i
    j = int(np.argmax(best))
    if best[j] < HOP_MIN_CHAIN:
        return []
    chain = []
    while j >= 0:
        chain.append(events[j])
        j = prev[j]
    return chain[::-1]


def exclusive_chain(events):
    """Strict hop signature: only isolated events (none overlaps another event in time, so one narrowband thing at a time), at distinct
    frequencies (a flickering line that returns to the same frequency does not count), one dwelling just after the other."""
    n = len(events)
    if n < HOP_MIN_CHAIN or n > MAX_EVENTS_EXCLUSIVE:
        return []
    iso = []
    for i, a in enumerate(events):
        if not any(j != i and events[j]["t0"] <= a["t1"] and a["t0"] <= events[j]["t1"] for j in range(n)):
            iso.append(a)
    chain = hop_chains(iso)
    seen, distinct = [], []
    for e in chain:
        if all(abs(e["off_hz"] - s) >= HOP_REPEAT_HZ for s in seen):
            seen.append(e["off_hz"])
            distinct.append(e)
    return distinct if len(distinct) >= HOP_MIN_CHAIN else []


def scan_window(z):
    snr = slice_snr(z)
    onset = settle_onset(snr)
    start = onset if onset is not None else 0
    if snr.shape[0] - start < MIN_SETTLED_SLICES:
        return {"status": "TOO_SHORT_SETTLED", "onset_slice": onset, "cells": 0, "events": None, "wide": None, "chain": []}
    res, ncell = extract_events(snr[start:])
    if res is None:
        return {"status": "TOO_MANY_ACTIVE_CELLS", "onset_slice": onset, "cells": ncell, "events": None, "wide": None, "chain": []}
    events, wide = res
    for e in events:                     # slice numbers are reported in window coordinates
        e["t0"] += start
        e["t1"] += start
    chain = hop_chains(events) if len(events) <= MAX_EVENTS_FOR_CHAINS else []
    return {"status": "OK", "onset_slice": onset, "cells": ncell, "events": len(events), "wide": wide, "chain": chain,
            "exclusive_chain": exclusive_chain(events), "slice_events": events}


# ---- driver ---------------------------------------------------------------------------------------------------------------

def _window(job):
    rel, centre, sha, mirror_root = job[:4]
    raw = pp.read_window(None, rel, None, None, mirror_root)
    pp.validate_window(raw, sha)
    return to_complex(raw)


def lines_job(job):
    """job: (rel, centre, sha, mirror_root, [(cluster_index, offset_hz), ...], kind)"""
    rel, centre, sha, mirror_root, targets, kind = job
    try:
        z = _window(job)
        onset = settle_onset(slice_snr(z))
        if onset is not None and onset > 0:
            z = z[onset * SLICE_SAMPLES:]                       # measure only the settled part
        if len(z) < MIN_SETTLED_SLICES * SLICE_SAMPLES:
            return [{"cluster": ci, "rel": rel, "centre_hz": centre, "kind": kind, "tag": "TOO_SHORT_SETTLED", "onset_slice": onset} for ci, _ in targets], None
        Z = channel_spectrum(z)
        out = []
        for ci, off in targets:
            out.append({"cluster": ci, "rel": rel, "centre_hz": centre, "kind": kind, "onset_slice": onset, **line_features(Z, off)})
        return out, None
    except Exception as exc:
        return [], f"{rel}: {exc!r}"[:200]


def scan_job(job):
    rel, centre, sha, mirror_root, kind, set_id, pos = job
    try:
        z = _window(job)
        r = scan_window(z)
        events = r.pop("slice_events", None) or []
        for key in ("chain", "exclusive_chain"):
            r[key] = [{"abs_freq_hz": round(centre + e["off_hz"], 0), "t0": e["t0"], "t1": e["t1"], "snr_db": round(e["snr_db"], 1)} for e in r.get(key, [])]
        r["events_top"] = [{"abs_freq_hz": round(centre + e["off_hz"], 0), "t0": e["t0"], "t1": e["t1"], "snr_db": round(e["snr_db"], 1)}
                           for e in sorted(events, key=lambda e: -e["snr_db"])[:5]]
        return {"set_id": set_id, "kind": kind, "position": pos, "rel": rel, "centre_hz": centre, **r}, None
    except Exception as exc:
        return None, f"{rel}: {exc!r}"[:200]


def _clipped(v):
    """Over the frozen clipping limit. A load-fitted capture with no recorded clipping figure is kept (None is not over the limit)."""
    c = v.get("clipping_pct")
    return c is not None and c > pp.CLIP_MAX_PCT


def _load_docs(d):
    docs = {}
    for name in sorted(os.listdir(d)):
        if name.endswith(".json"):
            p = os.path.join(d, name)
            doc = json.load(open(p))
            docs[doc["set_id"]] = (doc, pp.file_sha256(p))
    return docs


def _provenance(revision, docs, controls):
    return {"schema": ANALYSIS_SCHEMA, "dataset_revision": revision, "code_sha256": pp.file_sha256(os.path.abspath(__file__)),
            "persistence_pass_sha256": pp.file_sha256(pp.__file__.replace(".pyc", ".py")),
            "detection_documents": {k: v[1] for k, v in sorted(docs.items())}, "control_documents": {k: v[1] for k, v in sorted(controls.items())}}


def cmd_lines(a):
    res = json.load(open(a.results))
    docs, ctl = _load_docs(a.docs), _load_docs(a.controls_docs)
    clusters = [c for c in res["classified"] if a.include_single or c["class"] != "SINGLE_RUN"]
    jobs, targets = {}, 0
    for ci, c in enumerate(clusters):
        lo, hi = c["freq_min_hz"] - 1500.0, c["freq_max_hz"] + 1500.0
        for run, st in c["per_run"].items():
            if st["state"] not in ("DETECTING", "INTERMEDIATE") or run not in docs:
                continue
            for v in docs[run][0]["visits"]:
                if v["error"] or _clipped(v):
                    continue
                for off, snr in v["lines"]:
                    if lo <= v["centre_hz"] + off <= hi:
                        jobs.setdefault((v["file"], v["centre_hz"], v["sha256"], "run", run), []).append((ci, off))
                        targets += 1
        for sid, (doc, _) in ctl.items():
            for v in doc["visits"]:
                if v["error"] or _clipped(v):
                    continue
                off = c["freq_hz"] - v["centre_hz"]
                if bool(pp.eligible_offsets(off)):
                    jobs.setdefault((v["file"], v["centre_hz"], v["sha256"], "control", sid), []).append((ci, off))
                    targets += 1
    print(f"{len(clusters)} clusters, {len(jobs)} windows, {targets} line measurements", flush=True)
    joblist = [(rel, centre, sha, a.mirror_root, tg, f"{kind}:{sid}") for (rel, centre, sha, kind, sid), tg in jobs.items()]
    feats, errors = [], []
    with Pool(a.workers) as pool:
        for k, (out, err) in enumerate(pool.imap_unordered(lines_job, joblist, chunksize=4)):
            feats.extend(out)
            if err:
                errors.append(err)
            if k % 100 == 0:
                print(f"  {k}/{len(joblist)} windows", flush=True)
    if errors:
        print("ERRORS", len(errors), errors[:3])
    doc = {"provenance": _provenance(a.revision, docs, ctl), "errors": errors, "clusters": [{"index": i, "freq_hz": c["freq_hz"], "class": c["class"], "load_state": c["load_control"]["state"],
           "runs": sorted(r for r, s in c["per_run"].items() if s["state"] in ("DETECTING", "INTERMEDIATE"))} for i, c in enumerate(clusters)], "features": feats}
    json.dump(doc, open(a.out, "w"))
    print("wrote", a.out, len(feats), "measurements", flush=True)
    return 1 if errors else 0


def cmd_scan(a):
    docs, ctl = _load_docs(a.docs), _load_docs(a.controls_docs)
    joblist = []
    for kind, dd in (("run", docs), ("control", ctl)):
        for sid, (doc, _) in dd.items():
            for v in doc["visits"]:
                if v["error"] or _clipped(v):
                    continue
                joblist.append((v["file"], v["centre_hz"], v["sha256"], a.mirror_root, kind, sid, v["position"]))
    print(len(joblist), "windows", flush=True)
    rows, errors = [], []
    with Pool(a.workers) as pool:
        for k, (out, err) in enumerate(pool.imap_unordered(scan_job, joblist, chunksize=4)):
            if out:
                rows.append(out)
            if err:
                errors.append(err)
            if k % 200 == 0:
                print(f"  {k}/{len(joblist)}", flush=True)
    if errors:
        print("ERRORS", len(errors), errors[:3])
    rows.sort(key=lambda r: (r["kind"], r["set_id"], r["position"]))
    json.dump({"provenance": _provenance(a.revision, docs, ctl), "errors": errors, "windows": rows}, open(a.out, "w"))
    print("wrote", a.out, len(rows), flush=True)
    return 1 if errors else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("lines", "scan"):
        p = sub.add_parser(name)
        p.add_argument("--docs", required=True, help="detection documents of the antenna-on runs")
        p.add_argument("--controls-docs", required=True, help="detection documents of the load-fitted sets (detect --controls)")
        p.add_argument("--mirror-root", required=True)
        p.add_argument("--revision", required=True)
        p.add_argument("--out", required=True)
        p.add_argument("--workers", type=int, default=4)
        if name == "lines":
            p.add_argument("--results", required=True, help="results_controls JSON (classified lines)")
            p.add_argument("--include-single", action="store_true")
    a = ap.parse_args(argv)
    pp.check_revision(a.revision)
    return {"lines": cmd_lines, "scan": cmd_scan}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
