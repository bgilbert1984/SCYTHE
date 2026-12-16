#!/usr/bin/env python3
"""RFI-01 Experiment 1B: recurrence of fixed-RF lines across the 192-visit observation runs. Uses the FROZEN retune.py unchanged.

Inputs (all fixed before any recurrence was computed): peaks_runs/*.json.gz (extract_runs.py), calibration_results.json (load-fitted reference).
Refuses to run unless freeze_rfi01b.json matches the code, the inputs and the confirmed freeze sha256.

Procedure
 1. Groups: the gate-passed visits of one tuning in one run; only groups with exactly 3 visits are used (the frozen classifier needs 3 detections).
 2. Within a run: retune.classify_group on the 3 visits; keep RF_FIXED features; merge features of different tunings within TOL_HZ into one run line.
 3. A run OBSERVES frequency f if at least one of its groups has all 3 visits covering f (dc_guard <= |f - centre| <= edge). A run HAS a line at f
    if one of its run lines is within TOL_HZ of f.
 4. For each run line (run A, frequency f): over the OTHER runs that observe f, count how many have a line at f, separately for runs at the same
    site (site_key) and at other sites. Also: the load-fitted groups (calibration_results.json, any tuning) that observe f and how many have an
    RF_FIXED feature within 2*TOL_HZ.
 5. Classes (first match wins):
    RECEIVER_SIDE_KNOWN   present in >= 50% of >= 3 observing load-fitted groups
    RECURRENT_MULTI_SITE  >= 3 observing other-site runs and >= 50% of them have the line
    RECURRENT_SAME_SITE   >= 2 observing same-site runs, >= 50% of them have the line, and (other-site observing < 3 or < 20% have it)
    SINGLE_RUN            >= 3 observing other runs and none has the line
    INSUFFICIENT          otherwise (too few observing runs) or in between
 6. Matched null: the same counts with the tested frequency f replaced by f + o, o uniform in +-[500, 20000] Hz, K draws, seeded per line.
Classes name where a line sits; none names a source.
"""
import argparse
import glob
import gzip
import hashlib
import json
import os
import sys
import zlib

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import retune as rt  # noqa: E402

P = rt.PARAMS
TOL_HZ = 50.0
K_NULL = 20
NULL_OFFSET = (500.0, 20000.0)
LOAD_GROUPS_MIN, LOAD_FRAC = 3, 0.5
MULTI_MIN, MULTI_FRAC = 3, 0.5
SAME_MIN, SAME_FRAC, OTHER_MAX_FRAC = 2, 0.5, 0.2
SINGLE_MIN = 3


def load_runs(peaks_dir):
    runs = {}
    for p in sorted(glob.glob(os.path.join(peaks_dir, "*.json.gz"))):
        d = json.load(gzip.open(p, "rt"))
        groups = {}
        for w in d["windows"]:
            groups.setdefault(w["tuning_index"], []).append(w)
        runs[d["set_id"]] = {"site": d["windows"][0]["site_key"], "groups": [sorted(g, key=lambda w: w["visit_position"]) for g in groups.values() if len(g) == 3]}
    return runs


def run_lines(run):
    """Merged RF_FIXED lines of one run: list of rf_hz (sorted)."""
    freqs = []
    for g in run["groups"]:
        centres = [float(w["centre_hz"]) for w in g]
        for f in rt.classify_group(centres, [[tuple(p) for p in w["peaks"]] for w in g], P):
            if f["cls"] == "RF_FIXED":
                freqs.append(f["rf_hz"])
    freqs.sort()
    out = []
    for f in freqs:
        if out and f - out[-1][-1] <= TOL_HZ:
            out[-1].append(f)
        else:
            out.append([f])
    return np.array([float(np.median(c)) for c in out])


def centres_matrix(run):
    return np.array([[float(w["centre_hz"]) for w in g] for g in run["groups"]]) if run["groups"] else np.zeros((0, 3))


def observes(cm, f):
    if len(cm) == 0:
        return False
    d = np.abs(f - cm)
    return bool(np.any(np.all((d >= P["dc_guard_hz"]) & (d <= P["edge_hz"]), axis=1)))


def has_line(lines, f):
    if len(lines) == 0:
        return False
    i = int(np.searchsorted(lines, f))
    return any(0 <= j < len(lines) and abs(lines[j] - f) <= TOL_HZ for j in (i - 1, i))


def load_reference(calibration_path):
    cal = json.load(open(calibration_path))
    return [(np.array(g["centres"], dtype=float), np.sort(np.array([b["rf_hz"] for b in g["baseline"] if b["cls"] == "RF_FIXED"], dtype=float)))
            for g in cal["groups"]]


def load_counts(ref, f):
    obs = pres = 0
    for centres, lines in ref:
        d = np.abs(f - centres)
        if int(np.sum((d >= P["dc_guard_hz"]) & (d <= P["edge_hz"]))) < P["min_detect"]:
            continue
        obs += 1
        if len(lines) and np.min(np.abs(lines - f)) <= 2 * TOL_HZ:
            pres += 1
    return obs, pres


def counts_for(f, name, runs, cms, lines_of, site):
    so = sp = oo = op = 0
    for other in runs:
        if other == name or not observes(cms[other], f):
            continue
        hit = has_line(lines_of[other], f)
        if runs[other]["site"] == site:
            so += 1
            sp += hit
        else:
            oo += 1
            op += hit
    return so, sp, oo, op


def classify(load_obs, load_pres, so, sp, oo, op):
    if load_obs >= LOAD_GROUPS_MIN and load_pres / load_obs >= LOAD_FRAC:
        return "RECEIVER_SIDE_KNOWN"
    if oo >= MULTI_MIN and op / oo >= MULTI_FRAC:
        return "RECURRENT_MULTI_SITE"
    if so >= SAME_MIN and sp / so >= SAME_FRAC and (oo < MULTI_MIN or op / oo < OTHER_MAX_FRAC):
        return "RECURRENT_SAME_SITE"
    if so + oo >= SINGLE_MIN and sp + op == 0:
        return "SINGLE_RUN"
    return "INSUFFICIENT"


def analyse(runs, ref):
    cms = {n: centres_matrix(r) for n, r in runs.items()}
    lines_of = {n: run_lines(r) for n, r in runs.items()}
    out, tally = {}, {}
    null_rate = {"same": [0, 0], "other": [0, 0]}
    obs_rate = {"same": [0, 0], "other": [0, 0]}
    for name, r in runs.items():
        rows = []
        for f in lines_of[name]:
            lo, lp = load_counts(ref, f)
            so, sp, oo, op = counts_for(f, name, runs, cms, lines_of, r["site"])
            cls = classify(lo, lp, so, sp, oo, op)
            rows.append({"rf_hz": round(float(f), 1), "cls": cls, "load": [lo, lp], "same_site": [so, sp], "other_site": [oo, op]})
            tally[cls] = tally.get(cls, 0) + 1
            if cls != "RECEIVER_SIDE_KNOWN":
                obs_rate["same"][0] += sp; obs_rate["same"][1] += so
                obs_rate["other"][0] += op; obs_rate["other"][1] += oo
                rs = np.random.RandomState(zlib.crc32(("%s|%.1f" % (name, f)).encode()))
                for _ in range(K_NULL):
                    o = rs.uniform(*NULL_OFFSET) * rs.choice([-1.0, 1.0])
                    nso, nsp, noo, nop = counts_for(f + o, name, runs, cms, lines_of, r["site"])
                    null_rate["same"][0] += nsp; null_rate["same"][1] += nso
                    null_rate["other"][0] += nop; null_rate["other"][1] += noo
        out[name] = {"site": r["site"], "groups": len(r["groups"]), "lines": rows}
    rate = lambda a, k=1: round(a[0] / (a[1]) if a[1] else float("nan"), 4)
    summary = {"class_tally": tally, "lines_total": sum(tally.values()),
               "recurrence_rate_non_receiver_lines": {"observed_same_site": rate(obs_rate["same"]), "null_same_site": rate(null_rate["same"]),
                                                      "observed_other_site": rate(obs_rate["other"]), "null_other_site": rate(null_rate["other"])},
               "pairs": {"observed": obs_rate, "null_total_over_K": null_rate, "K": K_NULL}}
    return out, summary


def verify_freeze(freeze_path, peaks_dir, calibration_path, confirm):
    fz = json.load(open(freeze_path))
    bad = []
    if hashlib.sha256(open(freeze_path, "rb").read()).hexdigest() != confirm:
        bad.append("confirmed freeze sha256 does not match the freeze file")
    if fz.get("status") != "FROZEN":
        bad.append("not FROZEN")
    for n, h in fz["code_sha256"].items():
        if rt.sha256_file(os.path.join(HERE, n)) != h:
            bad.append("code changed: " + n)
    if rt.params_digest() != fz["params_digest"]:
        bad.append("retune parameters changed")
    if rt.sha256_file(calibration_path) != fz["calibration_results_sha256"]:
        bad.append("calibration results changed")
    now = {os.path.basename(p): rt.sha256_file(p) for p in sorted(glob.glob(os.path.join(peaks_dir, "*.json.gz")))}
    if now != fz["peaks_sha256"]:
        bad.append("peak files differ from the frozen ones")
    for k, v in fz["constants"].items():
        if globals()[k] != (tuple(v) if isinstance(v, list) else v):
            bad.append("constant changed: " + k)
    if bad:
        raise SystemExit("REFUSED: " + "; ".join(bad))
    return fz


CONSTANTS = ["TOL_HZ", "K_NULL", "NULL_OFFSET", "LOAD_GROUPS_MIN", "LOAD_FRAC", "MULTI_MIN", "MULTI_FRAC", "SAME_MIN", "SAME_FRAC", "OTHER_MAX_FRAC", "SINGLE_MIN"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--peaks", default=os.path.join(HERE, "peaks_runs"))
    ap.add_argument("--calibration", default=os.path.join(HERE, "calibration_results.json"))
    ap.add_argument("--freeze", default=os.path.join(HERE, "freeze_rfi01b.json"))
    ap.add_argument("--confirm-freeze", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    verify_freeze(a.freeze, a.peaks, a.calibration, a.confirm_freeze)
    runs = load_runs(a.peaks)
    out, summary = analyse(runs, load_reference(a.calibration))
    json.dump({"experiment": "RFI-01 1B", "freeze_sha256": a.confirm_freeze, "summary": summary, "runs": out}, open(a.out, "w"), indent=1)
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
