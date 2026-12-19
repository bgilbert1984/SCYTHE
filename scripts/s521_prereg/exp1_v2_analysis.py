#!/usr/bin/env python3
"""Experiment 1, version 2: the statistics. Identical to V1 (`exp1_analysis`) except for the class rule.

Class R: the line's load-control state is LOAD_PRESENT (even if on the 128 kHz comb). Class C: LOAD_ABSENT and not within 1 kHz of a multiple of 128 kHz.
Everything else is unclassified and dropped. Movement S, D_block, the Monte Carlo permutation (B = 100000, p = (b+1)/(B+1)), Holm, the feasibility floor,
the decision rule, the sensitivity table and the secondaries are V1's functions, imported unchanged.

usage: python exp1_v2_analysis.py TABLE.json RECORD.json --out RESULT.json   (refuses unless the record verifies and this file and the extraction code are bound)
"""
import argparse
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import exp1_analysis as v1  # noqa: E402
import prereg as pr  # noqa: E402

SCHEMA = 2
SELF = "scripts/s521_prereg/exp1_v2_analysis.py"


def classify(line):
    """'R', 'C' or None from the line's load-control state (and the comb exclusion for C)."""
    st = line.get("load_state")
    if st == "LOAD_PRESENT":
        return "R"
    if st == "LOAD_ABSENT":
        off = abs(line["freq_hz"] - v1.COMB_HZ * round(line["freq_hz"] / v1.COMB_HZ))
        return None if off <= v1.COMB_TOL_HZ else "C"
    return None


def block_result(tbl, runs, thresholds, seed, draws):
    excess = tbl["run_broadband_excess_db"]
    s_c, s_r, unclassified = [], [], 0
    for ln in tbl["lines"]:
        cls = classify(ln)
        if cls is None:
            unclassified += 1
            continue
        (s_c if cls == "C" else s_r).append(v1.line_movement(ln["levels_db"], excess, runs))
    res = {"n_C": len(s_c), "n_R": len(s_r), "n_unclassified": unclassified, "runs": list(runs)}
    if len(s_c) < thresholds["minimum_lines"] or len(s_r) < thresholds["minimum_lines"]:
        res.update(status="INCONCLUSIVE", reason="fewer than %d lines in a class" % thresholds["minimum_lines"], D=None, p=None)
        return res
    obs, p, q = v1.permutation_p(s_c, s_r, np.random.default_rng(seed), draws)
    res.update(status="TESTED", D=obs, p=p, null_interval_95=q, median_S_C=float(np.median(s_c)), median_S_R=float(np.median(s_r)))
    return res


def run(table, spec, draws=v1.B_DRAWS, seed=v1.SEED):
    th, blocks = spec["thresholds"], spec["population"]["blocks"]
    out = {"blocks": {}}
    for name, b in blocks.items():
        if name not in table["blocks"]:
            raise pr.PreregError("table lacks block " + name)
        out["blocks"][name] = block_result(table["blocks"][name], b["runs"], th, seed + sorted(blocks).index(name), draws)
    p_in = {n: (r["p"] if r["status"] == "TESTED" else 1.0) for n, r in out["blocks"].items()}
    adj = v1.holm(p_in, th["alpha"])
    for n, r in out["blocks"].items():
        r["p_holm"] = adj[n]
    levels = {str(e): v1._decide(out["blocks"], th["alpha"], e) for e in th["sensitivity_table_not_decisive"]}
    out["decision"] = levels[str(th["minimum_effect"])]
    out["decision_by_minimum_effect_dB"] = levels
    out["decision_note"] = "only minimum_effect %s controls; the other levels are a sensitivity table" % th["minimum_effect"]
    sec = {}
    b2 = blocks.get("B2_edmonds456_20261205")
    if b2 and "B2_edmonds456_20261205" in table["blocks"]:
        t2 = table["blocks"]["B2_edmonds456_20261205"]
        rack, mount2 = b2["same_length_repeat_control"]
        cs = [v1.line_movement(ln["levels_db"], t2["run_broadband_excess_db"], [rack, mount2]) for ln in t2["lines"] if classify(ln) == "C"]
        sec["B2_median_S_C_rack_vs_mount2"] = float(np.median(cs)) if cs else None
        sub = block_result(t2, [r if r != mount2 else rack for r in b2["runs"]], th, seed + 99, draws)
        sec["B2_D_with_rack_for_mount2"] = {k: sub.get(k) for k in ("status", "n_C", "n_R", "D")}
    out["secondary_reported_not_tested"] = sec
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("table"); ap.add_argument("record"); ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    try:
        record = pr.load_json(a.record)
        pr.assert_ready_to_read(record)
        for need in (SELF, "scripts/s521_prereg/exp1_analysis.py"):
            if need not in record["code_binding"]["files"]:
                raise pr.PreregError(need + " is not among the bound code files")
        if not record["spec"]["experiment_id"].endswith("-V2"):
            raise pr.PreregError("record is not a V2 record")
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
