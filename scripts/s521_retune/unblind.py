#!/usr/bin/env python3
"""RFI-01 unblinding: classify the antenna-on canary captures with the FROZEN classifier and contrast them with the load-fitted captures.

Refuses to run unless `freeze_rfi01.json` is valid: its recorded sha256 of retune.py, calibrate.py and this file, its parameter digest and the
sha256 of the calibration results must all match what is on disk, and the caller must pass the freeze file's own sha256 (`--confirm-freeze`).
Nothing here changes a parameter. Classes (all observation only; none names a source):

  BASEBAND_FIXED                 follows the receiver through retunes (e.g. the +-255,996 Hz canary spurs)
  RF_FIXED_RECEIVER_SIDE         fixed in absolute RF and present in at least half of the load-fitted groups at that tuning that could see it
  RF_FIXED_ANTENNA_DEPENDENT     fixed in absolute RF and absent from all of >= 3 observing load-fitted groups
  RF_FIXED_LOAD_AMBIGUOUS        in between
  RF_FIXED_LOAD_UNOBSERVED       fewer than 3 load-fitted groups could observe it

Load-fitted does not mean immune from external coupling; it means the antenna path was removed. A feature absent with the load is not thereby
shown to be a transmitter.
Run: python unblind.py --root DIR --files antenna_files.csv --calibration calibration_results.json --freeze freeze_rfi01.json
                       --confirm-freeze <sha256 of freeze_rfi01.json> --out unblind_results.json
"""
import argparse
import hashlib
import itertools
import json
import os
import sys
import time
from multiprocessing import Pool

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import retune as rt  # noqa: E402
import calibrate as cal  # noqa: E402

MIN_LOAD_GROUPS = 3
RECEIVER_SIDE_FRAC = 0.5


def verify_freeze(freeze_path, calibration_path, confirm):
    fz = json.load(open(freeze_path))
    problems = []
    if hashlib.sha256(open(freeze_path, "rb").read()).hexdigest() != confirm:
        problems.append("the confirmed freeze sha256 does not match the freeze file")
    if fz.get("status") != "FROZEN":
        problems.append("freeze status is not FROZEN")
    for name, want in fz.get("code_sha256", {}).items():
        if rt.sha256_file(os.path.join(HERE, name)) != want:
            problems.append("code changed since the freeze: " + name)
    for name in ("retune.py", "calibrate.py", "unblind.py"):
        if name not in fz.get("code_sha256", {}):
            problems.append("freeze does not cover " + name)
    if rt.params_digest() != fz.get("params_digest"):
        problems.append("parameters changed since the freeze")
    if rt.sha256_file(calibration_path) != fz.get("calibration_results_sha256"):
        problems.append("calibration results differ from the frozen ones")
    if not fz.get("calibration_requirement_met"):
        problems.append("the frozen calibration did not meet its pre-stated requirement")
    if problems:
        raise SystemExit("REFUSED: " + "; ".join(problems))
    return fz


def load_reference(calibration_path):
    """Per tuning index: list of (centres, baseline features) of the load-fitted groups."""
    ref = {}
    for g in json.load(open(calibration_path))["groups"]:
        ref.setdefault(g["tuning_index"], []).append((g["centres"], g["baseline"]))
    return ref


def contrast(feat, tuning, ref, P=rt.PARAMS):
    """(class, n_load_groups_observing, n_load_groups_with_feature) for a classified feature at a tuning index."""
    if feat["cls"] == "BASEBAND_FIXED":
        return "BASEBAND_FIXED", None, None
    obs = pres = 0
    for centres, base in ref.get(tuning, []):
        n_obs = sum(1 for c in centres if P["dc_guard_hz"] <= abs(feat["rf_hz"] - c) <= P["edge_hz"])
        if n_obs < P["min_detect"]:
            continue
        obs += 1
        if any(b["cls"] == "RF_FIXED" and abs(b["rf_hz"] - feat["rf_hz"]) <= 2 * P["tol_rf_hz"] for b in base):
            pres += 1
    if obs < MIN_LOAD_GROUPS:
        return "RF_FIXED_LOAD_UNOBSERVED", obs, pres
    if pres / obs >= RECEIVER_SIDE_FRAC:
        return "RF_FIXED_RECEIVER_SIDE", obs, pres
    if pres == 0:
        return "RF_FIXED_ANTENNA_DEPENDENT", obs, pres
    return "RF_FIXED_LOAD_AMBIGUOUS", obs, pres


def run_group(job):
    g, root = job
    centres = [float(c) for c in g["centre_hz"]]
    caps = [cal.prepare(os.path.join(root, f), s) for f, s in zip(g["file"], g["sha256"])]
    feats = rt.classify_group(centres, [c["peaks"] for c in caps])
    return {"set_id": g["set_id"], "tuning_index": int(g["tuning_index"]), "centres": centres,
            "n_peaks": [len(c["peaks"]) for c in caps], "features": feats}


def sign_flip_p(diffs):
    """Exact two-sided sign-flip permutation test of mean(diffs) = 0."""
    d = np.asarray(diffs, dtype=float)
    obs = abs(d.mean())
    flips = [abs((d * np.array(s)).mean()) for s in itertools.product((-1, 1), repeat=len(d))]
    return float(np.mean([f >= obs - 1e-12 for f in flips]))


def per_tuning_counts(groups):
    out = {}
    for g in groups:
        e = out.setdefault(g["tuning_index"], {"rf": [], "bb": []})
        e["rf"].append(sum(1 for f in g["features"] if f["cls"] == "RF_FIXED"))
        e["bb"].append(sum(1 for f in g["features"] if f["cls"] == "BASEBAND_FIXED"))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--files", required=True)
    ap.add_argument("--calibration", required=True)
    ap.add_argument("--freeze", required=True)
    ap.add_argument("--confirm-freeze", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--procs", type=int, default=3)
    a = ap.parse_args()
    fz = verify_freeze(a.freeze, a.calibration, a.confirm_freeze)
    import pandas as pd
    df = pd.read_csv(a.files)
    if hashlib.sha256(open(a.files, "rb").read()).hexdigest() != fz["antenna_files_sha256"]:
        raise SystemExit("REFUSED: the antenna file list differs from the frozen one")
    assert set(df.condition) == {"antenna_on"} and len(df) == 480
    jobs = []
    for (sid, ti), g in df.groupby(["set_id", "tuning_index"]):
        g = g.sort_values("retune_delta_hz")
        assert len(g) == 4
        jobs.append(({"set_id": sid, "tuning_index": int(ti), "centre_hz": list(g.centre_hz), "file": list(g.file), "sha256": list(g.sha256)}, a.root))
    t0 = time.time()
    with Pool(a.procs) as pool:
        groups = []
        for i, r in enumerate(pool.imap_unordered(run_group, jobs)):
            groups.append(r)
            if i % 10 == 0:
                print(i + 1, "of", len(jobs), round(time.time() - t0), "s", flush=True)
    groups.sort(key=lambda r: (r["set_id"], r["tuning_index"]))
    ref = load_reference(a.calibration)
    tally = {}
    for g in groups:
        for f in g["features"]:
            f["contrast"], f["load_groups_observing"], f["load_groups_with_feature"] = contrast(f, g["tuning_index"], ref)
            tally[f["contrast"]] = tally.get(f["contrast"], 0) + 1
    antenna = per_tuning_counts(groups)
    load = per_tuning_counts([{"tuning_index": t, "features": b} for t, v in ref.items() for _, b in v])
    paired = {}
    for key in ("rf", "bb"):
        d = [float(np.mean(antenna[t][key]) - np.mean(load[t][key])) for t in sorted(antenna)]
        paired[key] = {"tunings": sorted(antenna), "antenna_mean": [round(float(np.mean(antenna[t][key])), 3) for t in sorted(antenna)],
                       "load_mean": [round(float(np.mean(load[t][key])), 3) for t in sorted(antenna)],
                       "mean_difference": round(float(np.mean(d)), 3), "p_sign_flip_two_sided": round(sign_flip_p(d), 4)}
    out = {"experiment": "RFI-01 unblinded", "freeze_sha256": a.confirm_freeze, "params_digest": rt.params_digest(), "groups": len(groups),
           "contrast_tally": tally, "paired_antenna_vs_load": paired,
           "note": "paired over the 8 tunings: per-tuning mean feature count over antenna-on groups minus over load-fitted groups; groups of one set share a venue and day, so they are not independent",
           "groups_detail": groups}
    json.dump(out, open(a.out, "w"), indent=1)
    print("done", round(time.time() - t0), "s", tally)
    print(json.dumps(paired))


if __name__ == "__main__":
    main()
