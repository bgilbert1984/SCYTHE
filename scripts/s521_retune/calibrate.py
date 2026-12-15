#!/usr/bin/env python3
"""RFI-01 calibration: how reliably does the retune classifier separate RF-fixed from baseband-fixed features, as a function of how far
over the floor they are? Uses ONLY the 8 uniform load-fitted canary sets (64 groups of 4 retunes, 256 captures): no antenna-on capture is
read. Known features are injected analytically (`retune.add_cw_to_ffts`) into the real captures' spectra, so the noise, the receiver's own
lines and the canary spurs are the real ones and the truth is known:

  rf          a CW at one absolute RF frequency in all four captures (so it moves through baseband with the retune)
  bb          a CW at one baseband frequency in all four captures (so it follows the receiver)
  rf_partial2 an RF-fixed CW in only two of the four captures (below `min_detect`: must not classify)
  decoy       a different CW frequency in each capture (no common coordinate: must not classify)

Run: python calibrate.py --root <dataset dir> --files calibration_files.csv --out calibration_results.json [--procs 3]
"""
import argparse
import hashlib
import json
import os
import sys
import time
from multiprocessing import Pool

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import retune as rt  # noqa: E402

SNRS = [3.0, 6.0, 9.0, 10.0, 11.0, 12.0, 15.0, 20.0]
KINDS = ["rf", "bb", "rf_partial2", "decoy"]
REPS = 4
REQUIRE_FROM_DB = 12.0
REQUIRE = {"correct_min": 0.95, "wrong_max": 0.02, "false_feature_max": 0.02}


def _wilson(k, n, z=1.96):
    if n == 0:
        return [float("nan"), float("nan")]
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(float(c - h), 4), round(float(c + h), 4)]


def prepare(path, sha):
    raw = open(path, "rb").read()
    if hashlib.sha256(raw).hexdigest() != sha or len(raw) != 8388608:
        raise ValueError("input hash or size mismatch: " + path)
    z = rt.load_iq(raw)
    X, ws = rt.segment_ffts(z)
    psd = rt.psd_from_ffts(X, ws)
    p_db, fl = rt.excess_db(psd)
    peaks = rt.merge_peaks(rt.peaks_in_range(p_db, fl, 0, len(p_db)))
    return {"X": X, "ws": ws, "p_db": p_db, "fl": fl, "peaks": peaks}


def inject(cap, b_hz, snr_db, rs):
    """Peaks of a capture with a CW of nominal `snr_db` over the local floor at baseband b_hz; returns (peaks, achieved_excess_db)."""
    seg = rt.PARAMS["seg"]
    k_shift = int(round(b_hz * seg / rt.FS)) + seg // 2
    floor_lin = 10 ** (cap["fl"][k_shift] / 10.0)
    amp = rt.cw_amplitude(snr_db, floor_lin, seg)
    bins, mod = rt.add_cw_to_ffts(cap["X"], b_hz, amp, float(rs.uniform(0, 2 * np.pi)), seg)
    p_db = cap["p_db"].copy()
    idx = (bins + seg // 2) % seg
    p_db[idx] = 10 * np.log10(np.mean(np.abs(mod) ** 2, axis=0) / cap["ws"] + 1e-30)
    lo, hi = int(idx.min()) - 5, int(idx.max()) + 6
    f = rt.baseband_axis(seg)
    keep = [p for p in cap["peaks"] if not (f[max(lo, 0)] - 1 <= p[0] <= f[min(hi, seg - 1)] + 1)]
    new = rt.merge_peaks(keep + rt.peaks_in_range(p_db, cap["fl"], lo, hi))
    ach = float(np.max(p_db[k_shift - 2:k_shift + 3] - cap["fl"][k_shift - 2:k_shift + 3]))
    return new, ach


def _free(b_hz, peaks, margin=3000.0):
    return all(abs(b_hz - p[0]) > margin for p in peaks)


def choose(kind, centres, caps, rs, P=rt.PARAMS):
    """Pick the injection: returns ({capture_index: baseband_hz}, rf_hz or None). Resamples until every injected frequency is
    observable and at least 3 kHz from a real peak of its capture."""
    lo, hi = P["dc_guard_hz"] + 3000.0, P["edge_hz"] - 3000.0
    for _ in range(5000):
        if kind in ("rf", "rf_partial2"):
            f_abs = centres[0] + float(rs.uniform(-hi, hi))
            members = [0, 1, 2, 3] if kind == "rf" else sorted(rs.choice(4, 2, replace=False).tolist())
            inj = {i: f_abs - centres[i] for i in members}
        elif kind == "bb":
            b = float(rs.uniform(-hi, hi))
            f_abs, inj = None, {i: b for i in range(4)}
        else:
            f_abs, inj = None, {i: float(rs.uniform(-hi, hi)) for i in range(4)}
        if all(lo <= abs(b) <= hi and _free(b, caps[i]["peaks"]) for i, b in inj.items()):
            return inj, f_abs
    raise RuntimeError("no free injection frequency")


def contains(feat, inj, centres, tol):
    n = 0
    for i, b in inj.items():
        if feat["cls"] == "RF_FIXED" and abs((centres[i] + b) - feat["rf_hz"]) <= 2 * tol:
            n += 1
        if feat["cls"] == "BASEBAND_FIXED" and abs(b - feat["bb_hz"]) <= 2 * tol:
            n += 1
    return n


def _in_baseline(f, base, tol):
    key = "rf_hz" if f["cls"] == "RF_FIXED" else "bb_hz"
    return any(b["cls"] == f["cls"] and abs(b[key] - f[key]) <= 2 * tol for b in base)


def score(kind, feats, inj, centres, base=(), P=rt.PARAMS):
    """kind rf / bb: correct, wrong (the other class), missed. kind rf_partial2 / decoy: none; baseline_feature (a feature that was already
    in the unmodified captures, not created by the injection); false_injected (a NEW feature whose members are injected CWs only);
    false_mixed (a NEW feature made of injected and real peaks, e.g. the injection completes a real line seen in two captures)."""
    tol = max(P["tol_rf_hz"], P["tol_bb_hz"])
    hits = [(f, contains(f, inj, centres, tol)) for f in feats]
    hits = [(f, n) for f, n in hits if n >= 1]
    if kind == "rf":
        if any(f["cls"] == "RF_FIXED" and n >= P["min_detect"] for f, n in hits):
            score.last_spread = min(f["spread_hz"] for f, n in hits if f["cls"] == "RF_FIXED" and n >= P["min_detect"])
            return "correct"
        return "wrong" if any(f["cls"] == "BASEBAND_FIXED" for f, n in hits) else "missed"
    if kind == "bb":
        if any(f["cls"] == "BASEBAND_FIXED" and n >= P["min_detect"] for f, n in hits):
            score.last_spread = min(f["spread_hz"] for f, n in hits if f["cls"] == "BASEBAND_FIXED" and n >= P["min_detect"])
            return "correct"
        return "wrong" if any(f["cls"] == "RF_FIXED" for f, n in hits) else "missed"
    new = [(f, n) for f, n in hits if not _in_baseline(f, base, tol)]
    if not hits:
        return "none"
    if not new:
        return "baseline_feature"
    return "false_injected" if any(n >= f["n_detected"] for f, n in new) else "false_mixed"


def run_group(job):
    g, root = job
    centres = [float(c) for c in g["centre_hz"]]
    caps = [prepare(os.path.join(root, f), s) for f, s in zip(g["file"], g["sha256"])]
    rs = np.random.RandomState(int(hashlib.sha256(("%s/%d" % (g["set_id"], g["tuning_index"])).encode()).hexdigest()[:8], 16))
    base = rt.classify_group(centres, [c["peaks"] for c in caps])
    rows, skipped = [], []
    for kind in KINDS:
        for snr in SNRS:
            for rep in range(REPS):
                try:
                    inj, f_abs = choose(kind, centres, caps, rs)
                except RuntimeError:
                    skipped.append({"kind": kind, "snr": snr})
                    continue
                peaks, ach = [], []
                for i in range(4):
                    if i in inj:
                        p, a = inject(caps[i], inj[i], snr, rs)
                        peaks.append(p)
                        ach.append(a)
                    else:
                        peaks.append(caps[i]["peaks"])
                feats = rt.classify_group(centres, peaks)
                rows.append({"kind": kind, "snr": snr, "achieved_db": round(float(np.mean(ach)), 2), "outcome": score(kind, feats, inj, centres, base), "spread_hz": round(float(getattr(score, "last_spread", float("nan"))), 2)})
                score.last_spread = float("nan")
    return {"set_id": g["set_id"], "tuning_index": int(g["tuning_index"]), "centres": centres, "baseline": base,
            "n_peaks": [len(c["peaks"]) for c in caps], "skipped_no_free_frequency": len(skipped), "rows": rows}


def summarize(results):
    table = []
    for kind in KINDS:
        for snr in SNRS:
            rows = [r for res in results for r in res["rows"] if r["kind"] == kind and r["snr"] == snr]
            n = len(rows)
            cnt = {}
            for r in rows:
                cnt[r["outcome"]] = cnt.get(r["outcome"], 0) + 1
            entry = {"kind": kind, "nominal_db": snr, "n": n, "achieved_db_median": round(float(np.median([r["achieved_db"] for r in rows])), 2), "counts": cnt}
            if kind in ("rf", "bb"):
                entry["correct"] = round(cnt.get("correct", 0) / n, 4)
                entry["correct_ci95"] = _wilson(cnt.get("correct", 0), n)
                entry["wrong"] = round(cnt.get("wrong", 0) / n, 4)
            else:
                nf = cnt.get("false_injected", 0) + cnt.get("false_mixed", 0)
                entry["false_feature"] = round(nf / n, 4)
                entry["false_feature_ci95"] = _wilson(nf, n)
                entry["false_injected"] = round(cnt.get("false_injected", 0) / n, 4)
                entry["false_mixed"] = round(cnt.get("false_mixed", 0) / n, 4)
            table.append(entry)
    ok = True
    for e in table:
        if e["kind"] in ("rf", "bb") and e["nominal_db"] >= REQUIRE_FROM_DB:
            ok &= e["correct"] >= REQUIRE["correct_min"] and e["wrong"] <= REQUIRE["wrong_max"]
        if e["kind"] in ("rf_partial2", "decoy"):
            ok &= e["false_feature"] <= REQUIRE["false_feature_max"]
    return table, bool(ok)


def controls(results, P=rt.PARAMS):
    """Real features in the unmodified load-fitted captures."""
    can = sum(1 for r in results if sum(1 for f in r["baseline"] if f["cls"] == "BASEBAND_FIXED" and abs(abs(f["bb_hz"]) - 255996.0) < 50.0) == 2)
    b512 = sum(1 for r in results if any(f["cls"] == "BASEBAND_FIXED" and abs(abs(f["bb_hz"]) - 512000.0) < 50.0 for f in r["baseline"]))
    rf = {}
    for r in results:
        for f in r["baseline"]:
            if f["cls"] == "RF_FIXED":
                rf.setdefault(round(f["rf_hz"] / 1000.0) * 1000, []).append(r["set_id"])
    top = sorted(((k, len(v), len(set(v))) for k, v in rf.items()), key=lambda t: -t[1])[:30]
    cover = [r for r in results if any(abs(403_200_000.0 - c) <= P["edge_hz"] - 5000 for c in r["centres"])]
    hit = [r for r in cover if any(f["cls"] == "RF_FIXED" and abs(f["rf_hz"] - 403_200_000.0) < 1000.0 for f in r["baseline"])]
    sp = [r["spread_hz"] for res in results for r in res["rows"] if r["outcome"] == "correct" and r["snr"] >= 12.0 and r["spread_hz"] == r["spread_hz"]]
    real = [f["spread_hz"] for r in results for f in r["baseline"]]
    pct = lambda a, q: round(float(np.percentile(a, q)), 2) if len(a) else None
    return {"injected_correct_spread_hz_p50_p99_p999_max": [pct(sp, 50), pct(sp, 99), pct(sp, 99.9), pct(sp, 100)], "n_injected_correct": len(sp),
            "real_baseline_feature_spread_hz_p50_p99_max": [pct(real, 50), pct(real, 99), pct(real, 100)], "n_real_features": len(real),
            "groups": len(results), "canary_pair_baseband_fixed_groups": can, "plus_minus_512k_groups": b512,
            "rf_fixed_load_features_top30_kHz_groups_distinct_sets": top,
            "403.200_MHz": {"groups_covering": len(cover), "groups_rf_fixed": len(hit)},
            "baseband_fixed_features_total": sum(1 for r in results for f in r["baseline"] if f["cls"] == "BASEBAND_FIXED"),
            "rf_fixed_features_total": sum(1 for r in results for f in r["baseline"] if f["cls"] == "RF_FIXED")}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--files", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--procs", type=int, default=3)
    ap.add_argument("--tol", type=float, default=None, help="override tol_rf_hz and tol_bb_hz (calibration iterations)")
    a = ap.parse_args()
    if a.tol is not None:
        rt.PARAMS["tol_rf_hz"] = rt.PARAMS["tol_bb_hz"] = a.tol
    import pandas as pd
    df = pd.read_csv(a.files)
    assert set(df.columns) >= {"file", "set_id", "tuning_index", "centre_hz", "retune_delta_hz", "sha256"}
    assert len(df) == 256 and df.set_id.nunique() == 8, "the calibration corpus is the 256 uniform load-fitted captures"
    jobs = []
    for (sid, ti), g in df.groupby(["set_id", "tuning_index"]):
        g = g.sort_values("retune_delta_hz")
        assert len(g) == 4
        jobs.append(({"set_id": sid, "tuning_index": int(ti), "centre_hz": list(g.centre_hz), "file": list(g.file), "sha256": list(g.sha256)}, a.root))
    t0 = time.time()
    results = []
    with Pool(a.procs) as pool:
        for i, r in enumerate(pool.imap_unordered(run_group, jobs)):
            results.append(r)
            if i % 8 == 0:
                print(i + 1, "of", len(jobs), round(time.time() - t0), "s", flush=True)
    results.sort(key=lambda r: (r["set_id"], r["tuning_index"]))
    table, ok = summarize(results)
    here = os.path.dirname(os.path.abspath(__file__))
    out = {"experiment": "RFI-01 calibration", "params": rt.PARAMS, "params_digest": rt.params_digest(), "snrs": SNRS, "reps": REPS,
           "require": dict(REQUIRE, from_db=REQUIRE_FROM_DB), "requirement_met": ok,
           "code_sha256": {n: rt.sha256_file(os.path.join(here, n)) for n in ("retune.py", "calibrate.py")},
           "corpus_files_sha256": hashlib.sha256("\n".join(sorted(df.sha256)).encode()).hexdigest(), "corpus_files": int(len(df)),
           "table": table, "controls": controls(results), "skipped_trials_no_free_frequency": sum(r["skipped_no_free_frequency"] for r in results), "groups": results}
    json.dump(out, open(a.out, "w"), indent=1)
    print("requirement met:", ok, "elapsed", round(time.time() - t0), "s")
    for e in table:
        print(e["kind"], e["nominal_db"], "ach", e["achieved_db_median"], {k: e[k] for k in e if k in ("correct", "wrong", "false_feature", "false_injected", "false_mixed")})


if __name__ == "__main__":
    main()
