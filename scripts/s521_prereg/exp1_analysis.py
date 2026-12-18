#!/usr/bin/env python3
"""Experiment 1 (antenna-length response of lines) — the pre-registered statistics. Reads NO capture data: its input is a block table.

Spec: records/exp1_antenna_length.sealed.json (sha256 of the spec 8533e043...c797). Every number that the spec fixes (minimum effect, minimum lines, alpha,
sensitivity levels, blocks, runs) is read from the sealed record, not repeated here; what the spec leaves to "the analysis code" (B, seed, censor level,
tolerances restated from it) is fixed below and is therefore bound by the code hash.

Input (JSON), produced by a separate extraction step that is NOT part of this file and must be bound on its own before it touches a window:
  {"sets_read": [...],
   "blocks": {BLOCK: {"run_broadband_excess_db": {run: dB},         # median excess over the load floor, each run, from excess_spectrum.py
                      "load_baseline_lines_hz": [Hz, ...],            # lines of the block's matched load-fitted baseline
                      "lines": [{"freq_hz": Hz, "levels_db": {run: dB or null}}, ...]}}}   # lines already merged across runs within 50 Hz;
                                                                       # levels measured at that frequency in EVERY run; null = not detected
Per line: level = max(level, DETECT_DB) (censored at the detection threshold); m = level - the run's broadband excess; S = max m - min m over the block's primary runs.
Class C: not within 50 Hz of a baseline line and not within 1 kHz of a multiple of 128 kHz. Class R: within 50 Hz of a baseline line. Others: unclassified, dropped.
D_block = median(S over C) - median(S over R). One-sided Monte Carlo permutation of the C/R labels: B = 100000, seed fixed, p = (b+1)/(B+1).
Holm over the three blocks (a block without enough lines counts as p = 1). Decision as in the spec.

usage: python exp1_analysis.py TABLE.json RECORD.json --out RESULT.json     (refuses unless the record verifies and the analysis code is bound to it)
"""
import argparse
import json
import os
import sys

import numpy as np

import prereg as pr

SCHEMA = 1
DETECT_DB = 10.0           # persistence_pass.DETECT_DB: a line is detected at 10 dB over the local floor; weaker levels are censored here
TOL_HZ = 50.0              # the frozen RFI-01 tolerance (spec: candidate_selection_rule)
COMB_HZ = 128_000.0
COMB_TOL_HZ = 1_000.0
B_DRAWS = 100_000
SEED = 521_001
CHUNK = 5_000
ENVIRONMENT = {"B1_edmonds8431_20261205": "edmonds", "B2_edmonds456_20261205": "edmonds", "B3_hwy99_20261202": "hwy99"}


def classify(freq_hz, baseline_hz):
    """'R' (matches the load baseline within TOL_HZ, even on the comb), 'C', or None (comb line without a baseline match: unclassified)."""
    b = np.asarray(baseline_hz, dtype=float)
    if b.size and np.min(np.abs(b - freq_hz)) <= TOL_HZ:
        return "R"
    off = abs(freq_hz - COMB_HZ * round(freq_hz / COMB_HZ))
    return None if off <= COMB_TOL_HZ else "C"


def line_movement(levels, excess, runs):
    """S for one line over `runs`: censor at DETECT_DB, subtract each run's broadband excess, take max minus min."""
    m = [max(DETECT_DB if levels.get(r) is None else float(levels[r]), DETECT_DB) - float(excess[r]) for r in runs]
    return max(m) - min(m)


def d_stat(s_c, s_r):
    return float(np.median(s_c) - np.median(s_r))


def permutation_p(s_c, s_r, rng, draws=B_DRAWS):
    """One-sided Monte Carlo permutation of the class labels. Returns (D_obs, p, null 2.5% and 97.5% quantiles of D)."""
    s = np.concatenate([s_c, s_r]).astype(float)
    n_c, n = len(s_c), len(s)
    obs = d_stat(s_c, s_r)
    b, null = 0, []
    done = 0
    while done < draws:
        k = min(CHUNK, draws - done)
        idx = np.argsort(rng.random((k, n)), axis=1)
        m = s[idx]
        d = np.median(m[:, :n_c], axis=1) - np.median(m[:, n_c:], axis=1)
        b += int(np.sum(d >= obs - 1e-12))
        null.append(d)
        done += k
    null = np.concatenate(null)
    return obs, (b + 1) / (draws + 1), [float(np.quantile(null, 0.025)), float(np.quantile(null, 0.975))]


def holm(pvals, alpha):
    """pvals: {name: p}. Returns {name: adjusted p} (step-down, monotone)."""
    order = sorted(pvals, key=lambda k: (pvals[k], k))
    m, out, run = len(order), {}, 0.0
    for i, k in enumerate(order):
        run = max(run, min(1.0, (m - i) * pvals[k]))
        out[k] = run
    return out


def block_result(name, tbl, runs, thresholds, seed, draws, rack_sub=None):
    excess = tbl["run_broadband_excess_db"]
    s_c, s_r, unclassified = [], [], 0
    for ln in tbl["lines"]:
        cls = classify(ln["freq_hz"], tbl["load_baseline_lines_hz"])
        if cls is None:
            unclassified += 1
            continue
        s = line_movement(ln["levels_db"], excess, runs)
        (s_c if cls == "C" else s_r).append(s)
    res = {"n_C": len(s_c), "n_R": len(s_r), "n_unclassified": unclassified, "runs": list(runs)}
    if len(s_c) < thresholds["minimum_lines"] or len(s_r) < thresholds["minimum_lines"]:
        res.update(status="INCONCLUSIVE", reason="fewer than %d lines in a class" % thresholds["minimum_lines"], D=None, p=None)
        return res
    obs, p, null_q = permutation_p(s_c, s_r, np.random.default_rng(seed), draws)
    res.update(status="TESTED", D=obs, p=p, null_interval_95=null_q, median_S_C=float(np.median(s_c)), median_S_R=float(np.median(s_r)))
    return res


def run(table, spec, draws=B_DRAWS, seed=SEED):
    th, blocks = spec["thresholds"], spec["population"]["blocks"]
    out = {"blocks": {}}
    for name, b in blocks.items():
        if name not in table["blocks"]:
            raise pr.PreregError("table lacks block " + name)
        out["blocks"][name] = block_result(name, table["blocks"][name], b["runs"], th, seed + sorted(blocks).index(name), draws)
    p_in = {n: (r["p"] if r["status"] == "TESTED" else 1.0) for n, r in out["blocks"].items()}
    adj = holm(p_in, th["alpha"])
    for n, r in out["blocks"].items():
        r["p_holm"] = adj[n]
    levels = {}
    for eff in th["sensitivity_table_not_decisive"]:
        levels[str(eff)] = _decide(out["blocks"], th["alpha"], eff)
    out["decision"] = levels[str(th["minimum_effect"])]
    out["decision_by_minimum_effect_dB"] = levels
    out["decision_note"] = "only minimum_effect %s controls; the other levels are a sensitivity table" % th["minimum_effect"]
    # prespecified secondaries (reported, not tested)
    sec = {}
    b2 = blocks.get("B2_edmonds456_20261205")
    if b2 and "B2_edmonds456_20261205" in table["blocks"]:
        t2 = table["blocks"]["B2_edmonds456_20261205"]
        rack, mount2 = b2["same_length_repeat_control"]
        cs = [line_movement(ln["levels_db"], t2["run_broadband_excess_db"], [rack, mount2]) for ln in t2["lines"] if classify(ln["freq_hz"], t2["load_baseline_lines_hz"]) == "C"]
        sec["B2_median_S_C_rack_vs_mount2"] = float(np.median(cs)) if cs else None
        runs_sub = [r if r != mount2 else rack for r in b2["runs"]]
        sub = block_result("B2_rack_substituted", t2, runs_sub, th, SEED + 99, draws)
        sec["B2_D_with_rack_for_mount2"] = {k: sub.get(k) for k in ("status", "n_C", "n_R", "D")}
    out["secondary_reported_not_tested"] = sec
    return out


def _decide(blocks, alpha, min_effect):
    def passes(r):
        return r["status"] == "TESTED" and r["p_holm"] <= alpha and r["D"] >= min_effect
    envs = {}
    for n, r in blocks.items():
        envs.setdefault(ENVIRONMENT[n], []).append(passes(r))
    if envs and all(any(v) for v in envs.values()) and len(envs) == 2:
        return "SUPPORTED"
    conclusive = [r for r in blocks.values() if r["status"] == "TESTED"]
    if conclusive and not any(passes(r) for r in conclusive):
        return "NOT SUPPORTED"
    return "INCONCLUSIVE"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("table"); ap.add_argument("record"); ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    try:
        record = pr.load_json(a.record)
        pr.assert_ready_to_read(record)
        if "scripts/s521_prereg/exp1_analysis.py" not in record["code_binding"]["files"]:
            raise pr.PreregError("exp1_analysis.py is not among the bound code files")
        table = pr.load_json(a.table)
        result = {"schema": SCHEMA, "spec_sha256": record["spec_sha256"], "sets_read": table["sets_read"]}
        pr.check_result(result, record)
        result.update(run(table, record["spec"]))
    except pr.PreregError as e:
        print("REFUSED:", e, file=sys.stderr)
        return 2
    json.dump(result, open(a.out, "w"), indent=1, sort_keys=True)
    print("decision:", result["decision"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
