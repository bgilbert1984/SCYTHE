#!/usr/bin/env python3
"""Experiment 1: build the block table that `exp1_analysis.py` consumes, from DERIVED documents only (no IQ window is opened here).

Inputs (all already produced by the frozen tools; this file only reads and reshapes them):
  run detection documents  scripts/s521_persistence/persistence_pass.py detect --settled   one {set_id}.json per run (visits with lines)
  load detection documents  same tool, kind "load"                                          one {set_id}.json per load-fitted baseline
  excess documents          scripts/s521_persistence/excess_spectrum.py                      one {run}.json per run (per-visit median excess over the load)
Spec (sealed record) supplies the blocks, runs, baselines and dataset revision.

Steps, per block:
  1. Run lines: each primary run's persistent RF-fixed lines (`persistence_pass.lines_of(aggregate_run(doc), require_rf_fixed=True)`), pooled across the primary runs.
     Lines of different runs are the same line if within TOL_HZ of the first line of their group. The detection tool bins at 1 kHz, so 50 Hz means the same bin;
     `diagnostics.near_miss_pairs` counts lines of different runs 1 kHz apart that were therefore NOT merged (a known limit, reported, not corrected).
  2. Level of a line in a run: the mean over the run's visits that can observe the line's bin of (SNR if detected there, else the detection threshold DETECT_DB).
     A bin that fewer than MIN_COVER visits observe is unobservable in that run, and a line unobservable in any run of the block is dropped (counted in diagnostics).
  3. Baseline lines: bins of the load document detected in at least LOAD_MIN_PERSIST of at least LOAD_MIN_COVER observing visits, on the same 1 kHz grid.
  4. Broadband excess of a run: the median over its excess-document visits that passed the gate, are unclipped and have enough settled slices.
Choices not fixed by the spec and fixed here (so bound by this file's hash): LOAD_MIN_COVER, LOAD_MIN_PERSIST, the censored mean in step 2, the visit filter in step 4.

usage: python exp1_extract.py RECORD.json --run-docs DIR --load-docs DIR --excess-dir DIR --out TABLE.json   (refuses unless the record verifies and this file is bound)
"""
import argparse
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "s521_persistence"))
import exp1_analysis as ea  # noqa: E402
import persistence_pass as pp  # noqa: E402
import prereg as pr  # noqa: E402

SCHEMA = 1
TOL_HZ = ea.TOL_HZ
DETECT_DB = ea.DETECT_DB
LOAD_MIN_COVER = 2
LOAD_MIN_PERSIST = 0.5
SELF = "scripts/s521_prereg/exp1_extract.py"


def bin_of(freq_hz):
    return int((freq_hz - pp.F_LO) / 1000 + 0.5)


def censored_levels(agg):
    """Per 1 kHz bin: (mean over observing visits of SNR-or-DETECT_DB, observing visits)."""
    cover = agg["cover"].astype(float)
    with np.errstate(invalid="ignore", divide="ignore"):
        lvl = (agg["snr_sum"] + (cover - agg["det"]) * DETECT_DB) / cover
    return lvl, agg["cover"]


def run_lines(doc):
    agg = pp.aggregate_run(doc)
    return agg, [ln["freq_hz"] for ln in pp.lines_of(agg, require_rf_fixed=True)]


def baseline_lines(doc):
    """Frequencies (1 kHz grid) at which a load-fitted document shows a line often enough."""
    nb = int((pp.F_HI - pp.F_LO) / 1000)
    cover, det = np.zeros(nb, dtype=int), np.zeros(nb, dtype=int)
    for v in doc["visits"]:
        if v.get("error") or v.get("window_excluded"):
            continue
        c = v["centre_hz"]
        lo, hi = max(int((c - pp.EDGE_HZ - pp.F_LO) / 1000), 0), min(int((c + pp.EDGE_HZ - pp.F_LO) / 1000) + 1, nb)
        if lo >= hi:
            continue
        ks = np.arange(lo, hi)
        cover[ks[pp.eligible_offsets(pp.F_LO + ks * 1000.0 - c)]] += 1
        lines = v["lines"] if "lines" in v else pp.lines_from_snr(np.asarray(v["snr_db"], dtype=float))
        seen = set()
        for off, _ in lines:
            k = int((c + off - pp.F_LO) / 1000 + 0.5)
            if 0 <= k < nb and k not in seen and bool(pp.eligible_offsets(pp.F_LO + k * 1000.0 - c)):
                seen.add(k)
                det[k] += 1
    return [float(pp.F_LO + k * 1000.0) for k in range(nb) if cover[k] >= LOAD_MIN_COVER and det[k] / cover[k] >= LOAD_MIN_PERSIST]


def merge(freqs):
    """Group sorted frequencies: a group spans at most TOL_HZ from its first member. Returns the group means."""
    groups = []
    for f in sorted(freqs):
        if groups and f - groups[-1][0] <= TOL_HZ:
            groups[-1].append(f)
        else:
            groups.append([f])
    return [float(np.mean(g)) for g in groups]


def broadband_excess(doc):
    v = [x["median_db"] for x in doc["visits"] if x.get("gate_passed") and x.get("clipping_pct", 0.0) <= pp.CLIP_MAX_PCT and not x.get("settled_too_short")]
    if not v:
        raise pr.PreregError("excess document of %s has no usable visit" % doc.get("run"))
    return float(np.median(v))


def check_docs(spec, run_docs, load_docs, excess_docs):
    rev = spec["preprocessing"]["dataset_revision"]
    for sid, d in run_docs.items():
        if d.get("set_id") != sid:
            raise pr.PreregError("run document %s carries set_id %r" % (sid, d.get("set_id")))
        if d.get("window_mode") != "settled":
            raise pr.PreregError("run document %s is not a settled-part document (window_mode %r)" % (sid, d.get("window_mode")))
        if (d.get("provenance") or {}).get("source_dataset_revision") != rev:
            raise pr.PreregError("run document %s is from another dataset revision" % sid)
    for sid, d in load_docs.items():
        if d.get("set_id") != sid or (d.get("provenance") or {}).get("source_dataset_revision") != rev:
            raise pr.PreregError("load document %s does not match set_id/revision" % sid)
    for run, d in excess_docs.items():
        if d.get("run") != run:
            raise pr.PreregError("excess document for %s names run %r" % (run, d.get("run")))


def build_table(spec, run_docs, load_docs, excess_docs):
    check_docs(spec, run_docs, load_docs, excess_docs)
    out = {"blocks": {}, "diagnostics": {}}
    sets_read = set()
    for name, b in spec["population"]["blocks"].items():
        primary = list(b["runs"])
        runs = primary + [r for r in b.get("same_length_repeat_control", [])[:1] if r not in primary]   # [rack, mount2]: the rack run is the secondary-only point
        for r in runs:
            if r not in run_docs or r not in excess_docs:
                raise pr.PreregError("block %s: missing run or excess document for %s" % (name, r))
            if excess_docs[r].get("load") != b["load_baseline"]:
                raise pr.PreregError("excess document of %s was made against %r, not the block baseline %r" % (r, excess_docs[r].get("load"), b["load_baseline"]))
        if b["load_baseline"] not in load_docs:
            raise pr.PreregError("block %s: missing load document" % name)
        aggs, seeds = {}, []
        for r in runs:
            aggs[r], lines = run_lines(run_docs[r])
            if r in primary:
                seeds += [(f, r) for f in lines]
        near = sum(1 for (f1, r1) in seeds for (f2, r2) in seeds if r1 < r2 and TOL_HZ < abs(f1 - f2) <= 1000.0)
        merged = merge([f for f, _ in seeds])
        levels = {r: censored_levels(aggs[r]) for r in runs}
        lines, dropped = [], 0
        for f in merged:
            k = bin_of(f)
            if any(levels[r][1][k] < pp.MIN_COVER for r in runs):
                dropped += 1
                continue
            lines.append({"freq_hz": f, "levels_db": {r: float(levels[r][0][k]) for r in runs}})
        out["blocks"][name] = {"run_broadband_excess_db": {r: broadband_excess(excess_docs[r]) for r in runs},
                               "load_baseline_lines_hz": baseline_lines(load_docs[b["load_baseline"]]), "lines": lines}
        out["diagnostics"][name] = {"seed_lines": len(seeds), "merged_lines": len(merged), "dropped_unobservable": dropped, "near_miss_pairs": near,
                                    "baseline_lines": len(out["blocks"][name]["load_baseline_lines_hz"]), "runs": runs}
        sets_read.update(runs + [b["load_baseline"]])
    out["sets_read"] = sorted(sets_read)
    out["schema"] = SCHEMA
    return out


def _load_dir(d, names, key="set_id"):
    out = {}
    for n in names:
        p = os.path.join(d, n + ".json")
        if not os.path.exists(p):
            raise pr.PreregError("missing document " + p)
        out[n] = pr.load_json(p)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("record"); ap.add_argument("--run-docs", required=True); ap.add_argument("--load-docs", required=True)
    ap.add_argument("--excess-dir", required=True); ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    try:
        record = pr.load_json(a.record)
        pr.assert_ready_to_read(record)
        for need in (SELF, "scripts/s521_prereg/exp1_analysis.py"):
            if need not in record["code_binding"]["files"]:
                raise pr.PreregError(need + " is not among the bound code files")
        spec = record["spec"]
        blocks = spec["population"]["blocks"].values()
        runs = sorted({r for b in blocks for r in b["runs"] + b.get("same_length_repeat_control", [])[:1]})
        loads = sorted({b["load_baseline"] for b in blocks})
        table = build_table(spec, _load_dir(a.run_docs, runs), _load_dir(a.load_docs, loads), _load_dir(a.excess_dir, runs))
        pr.check_result({"spec_sha256": record["spec_sha256"], "sets_read": table["sets_read"]}, record)
    except pr.PreregError as e:
        print("REFUSED:", e, file=sys.stderr)
        return 2
    json.dump(table, open(a.out, "w"), indent=1, sort_keys=True)
    print("table written:", {k: len(v["lines"]) for k, v in table["blocks"].items()})
    return 0


if __name__ == "__main__":
    sys.exit(main())
