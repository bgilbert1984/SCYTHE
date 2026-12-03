"""Where does the antenna-on power at a venue sit? Antenna-on spectrum minus the load-fitted spectrum of the same tuning, per tuning (analysis only).

For a run whose venue also has a load-fitted set covering the same tunings, every antenna-on window is reduced to its settled part (the same
rule as `persistence_pass.py detect --settled`), its 4096-bin power spectrum (dB, file's own u8 scale, gain 29.0 dB in both) is placed on the
absolute frequency axis and the load-fitted capture of the same tuning (the one with the nearest centre) is subtracted on the common axis.
Reported per visit and per tuning: median excess over the eligible bins (the broadband level), the 90th percentile, the share of bins more
than 6 dB over the load, and the number of narrow lines (>= 10 dB over the load, <= 6 kHz wide) -- plus a coarse excess profile (256 bins).

usage: excess_spectrum.py --mirror-root DIR --captures PARQUET --run RUN_SET --load LOAD_SET --out OUT.json [--workers 4]
"""
import argparse
import json
import os
import sys
from multiprocessing import Pool

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import persistence_pass as pp  # noqa: E402
import line_dynamics as ld  # noqa: E402

SCHEMA = 1
BROAD_DB = 6.0
LINE_DB = 10.0
PROFILE_BINS = 256


def settled_psd(raw):
    """(psd_db over 4096 bins, onset slice or None, excluded?) of the settled part of a window."""
    onset = ld.settle_onset(ld.slice_snr(ld.to_complex(raw)))
    if onset:
        raw = raw[2 * onset * ld.SLICE_SAMPLES:]
    return pp.psd_db(raw), onset, len(raw) // (2 * ld.SLICE_SAMPLES) < pp.SETTLED_MIN_SLICES


def excess_on_axis(ant_db, c_ant, load_db, c_load):
    """Antenna-on minus load PSD on the common absolute axis; returns (offsets_hz relative to the antenna-on centre, excess_db)."""
    off = (np.arange(pp.NFFT) - pp.NFFT // 2) * pp.BIN_HZ
    f_abs = c_ant + off
    load_at = np.interp(f_abs, c_load + off, load_db, left=np.nan, right=np.nan)
    return off, ant_db - load_at


def narrow_lines(ex, ok):
    n = 0; i = 1
    while i < len(ex) - 1:
        if ok[i] and ex[i] >= LINE_DB and ex[i] >= ex[i - 1] and ex[i] >= ex[i + 1]:
            lo = i
            while lo > 0 and ex[lo - 1] >= LINE_DB - 6 and i - lo < pp.MAX_WIDTH_BINS: lo -= 1
            hi = i
            while hi < len(ex) - 1 and ex[hi + 1] >= LINE_DB - 6 and hi - i < pp.MAX_WIDTH_BINS: hi += 1
            if hi - lo + 1 <= pp.MAX_WIDTH_BINS: n += 1
            i = hi + 1
        else:
            i += 1
    return n


def visit_metrics(ex, off):
    ok = pp.eligible_offsets(off) & np.isfinite(ex)
    v = ex[ok]
    prof = [float(np.nanmedian(ex[k * (pp.NFFT // PROFILE_BINS):(k + 1) * (pp.NFFT // PROFILE_BINS)])) if np.isfinite(ex[k * (pp.NFFT // PROFILE_BINS):(k + 1) * (pp.NFFT // PROFILE_BINS)]).any() else None
            for k in range(PROFILE_BINS)]
    return {"bins": int(ok.sum()), "median_db": round(float(np.median(v)), 2), "p90_db": round(float(np.percentile(v, 90)), 2),
            "share_over_6db": round(float((v > BROAD_DB).mean()), 3), "narrow_lines": narrow_lines(np.where(ok, ex, -99.0), ok),
            "profile_db": [None if p is None else round(p, 1) for p in prof]}


def _job(job):
    rel, c_ant, rel_load, c_load, mirror = job
    ant, onset, short = settled_psd(pp.read_window(None, rel, None, None, mirror))
    load = pp.psd_db(pp.read_window(None, rel_load, None, None, mirror))
    off, ex = excess_on_axis(ant, c_ant, load, c_load)
    return {"onset_slice": onset, "settled_too_short": bool(short), **visit_metrics(ex, off)}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--mirror-root", required=True); ap.add_argument("--captures", required=True)
    ap.add_argument("--run", required=True); ap.add_argument("--load", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args(argv)
    import pandas as pd
    c = pd.read_parquet(a.captures)
    runs = c[c.set_id == a.run].sort_values("visit_position"); loads = c[c.set_id == a.load]
    assert len(runs) and len(loads), "run or load set not in the manifest"
    jobs, meta = [], []
    for _, r in runs.iterrows():
        cand = loads[loads.tuning_index == r.tuning_index]
        if cand.empty:
            continue
        ld_row = cand.iloc[(cand.centre_hz - r.centre_hz).abs().argsort().iloc[0]]
        jobs.append((r.file, float(r.centre_hz), ld_row.file, float(ld_row.centre_hz), a.mirror_root))
        meta.append({"position": int(r.visit_position), "tuning_index": int(r.tuning_index), "centre_hz": float(r.centre_hz), "retune_delta_hz": float(r.retune_delta_hz),
                     "gate_passed": bool(r.gate_passed), "clipping_pct": float(r.clipping_pct), "load_file": ld_row.file, "load_centre_hz": float(ld_row.centre_hz)})
    with Pool(a.workers) as p:
        res = p.map(_job, jobs, chunksize=4)
    visits = [{**m, **r} for m, r in zip(meta, res)]
    by_t = {}
    for v in visits:
        by_t.setdefault(v["tuning_index"], []).append(v)
    tunings = [{"tuning_index": t, "centre_hz": float(np.mean([x["centre_hz"] for x in vs])), "visits": len(vs), "visits_passed_gate": sum(x["gate_passed"] for x in vs),
                "median_db": round(float(np.median([x["median_db"] for x in vs])), 2), "p90_db": round(float(np.median([x["p90_db"] for x in vs])), 2),
                "share_over_6db": round(float(np.mean([x["share_over_6db"] for x in vs])), 3), "narrow_lines": int(np.median([x["narrow_lines"] for x in vs]))}
               for t, vs in sorted(by_t.items())]
    json.dump({"schema": SCHEMA, "run": a.run, "load": a.load, "tunings": tunings, "visits": visits}, open(a.out, "w"))
    lo = [x for x in visits if x["centre_hz"] < 440e6]; up = [x for x in visits if x["centre_hz"] >= 440e6]
    for name, g in (("lower", lo), ("upper", up)):
        if g:
            print(f"{name}: {len(g)} visits, median excess {np.median([x['median_db'] for x in g]):+.2f} dB, p90 {np.median([x['p90_db'] for x in g]):+.2f} dB, narrow lines median {np.median([x['narrow_lines'] for x in g]):.0f}")
    ok = [x for x in visits if x["gate_passed"]]; bad = [x for x in visits if not x["gate_passed"]]
    if ok and bad:
        print(f"gate passed: median excess {np.median([x['median_db'] for x in ok]):+.2f} dB; failed {np.median([x['median_db'] for x in bad]):+.2f} dB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
