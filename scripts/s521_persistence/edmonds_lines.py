"""Which lines does each antenna length see? (analysis only; reads the detection documents)

For runs of one venue and day that differ only in antenna length, take each run's qualified lines (observed, persistent in the run, RF-fixed:
the persistence pass's own rule, `lines_of(..., require_rf_fixed=True)`), group them within the pass's cluster diameter across the runs, and
report which lengths see each line and its mean SNR over the floor at each. Lines seen at every length did not need that antenna length to
appear; lines seen at only some do depend on it (or on time).

usage: edmonds_lines.py RUNS_DIR --runs RUN_A,RUN_B,... --labels 173,345,538 --captures captures.parquet --out OUT.json
"""
import argparse
import json
import os
import sys
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import persistence_pass as pp  # noqa: E402

SCHEMA = 1


def run_lines(doc):
    ag = pp.aggregate_run(doc)
    return [{"freq_hz": ln["freq_hz"], "persistence": ln["persistence"], "mean_snr_db": ln["mean_snr_db"], "covering_visits": ln["covering_visits"]}
            for ln in pp.lines_of(ag, require_rf_fixed=True)]


def compare(lines_by_label):
    """lines_by_label: {label: [line dicts]} -> clusters (bounded diameter) with the labels that see each."""
    seeds = sorted(((ln["freq_hz"], lab, ln) for lab, ls in lines_by_label.items() for ln in ls), key=lambda x: (x[0], x[1]))
    clusters = pp.cluster_seeds(seeds)
    out = []
    for g in clusters:
        by = {}
        for f, lab, ln in g:
            if lab not in by or ln["mean_snr_db"] > by[lab]["mean_snr_db"]:
                by[lab] = {"freq_hz": f, "mean_snr_db": ln["mean_snr_db"], "persistence": ln["persistence"]}
        out.append({"freq_hz": round(float(np.mean([x[0] for x in g])), 1), "labels": sorted(by), "by_label": by})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("runs_dir"); ap.add_argument("--runs", required=True); ap.add_argument("--labels", required=True)
    ap.add_argument("--captures", required=True); ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    runs, labels = a.runs.split(","), a.labels.split(",")
    assert len(runs) == len(labels)
    docs, _, revision, _ = pp.open_and_load(SimpleNamespace(out=a.runs_dir, sets=None, captures=a.captures))
    lines = {lab: run_lines(docs[r]) for r, lab in zip(runs, labels)}
    cl = compare(lines)
    from collections import Counter
    pat = Counter(tuple(c["labels"]) for c in cl)
    doc = {"schema": SCHEMA, "source_dataset_revision": revision, "runs": dict(zip(labels, runs)), "lines_per_run": {k: len(v) for k, v in lines.items()},
           "pattern_counts": {"+".join(k): v for k, v in sorted(pat.items(), key=lambda kv: (-len(kv[0]), kv[0]))}, "clusters": cl}
    json.dump(doc, open(a.out, "w"))
    print("qualified lines per run:", doc["lines_per_run"]); print("clusters by which lengths see them:", doc["pattern_counts"])
    allk = [c for c in cl if len(c["labels"]) == len(labels)]
    if allk:
        for lab in labels:
            print(f"  lines at every length, {lab}: median SNR {np.median([c['by_label'][lab]['mean_snr_db'] for c in allk]):.1f} dB over {len(allk)} lines")
    return 0


if __name__ == "__main__":
    sys.exit(main())
