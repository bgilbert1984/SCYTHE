"""Venue-matched load-fitted controls for the lines of ONE antenna-on run (analysis only; reads the detection documents, changes none).

venue_controls.py pairs each run only with the load-fitted sets of its own venue (same site_key), but it skips SINGLE_RUN lines. When the
whole input is one run every line is SINGLE_RUN, so this wrapper applies the same `matched_states` function and the pass's own
`control_state` rule to those lines too. Nothing about the rule changes.

usage: venue_controls_single_run.py RUNS_DIR CONTROLS_DIR --results RESULTS.json --captures captures.parquet --out OUT.json
"""
import argparse
import json
import os
import sys
from collections import Counter
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import persistence_pass as pp  # noqa: E402
import venue_controls as vc  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("runs_dir"); ap.add_argument("controls_dir")
    ap.add_argument("--results", required=True); ap.add_argument("--captures", required=True); ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    res = json.load(open(a.results))
    ns = SimpleNamespace(out=a.runs_dir, sets=",".join(res["runs"]), captures=a.captures)
    docs, rows_by_set, revision, captures_sha = pp.open_and_load(ns)
    df, _ = pp.load_captures(a.captures, revision)
    rows_c = pp.manifest_rows(df, controls=True)
    cdocs = pp.load_docs(a.controls_dir, rows_c, revision, captures_sha, None, "controls")
    assert res["provenance"]["source_dataset_revision"] == revision, "results and detection documents come from different revisions"
    run_site = {sid: d["site_key"] for sid, d in docs.items()}
    ctl_site = {sid: d["site_key"] for sid, d in cdocs.items()}
    cl = [dict(x, **{"class": "SINGLE_RUN_INCLUDED" if x["class"] == "SINGLE_RUN" else x["class"]}) for x in res["classified"]]
    out = vc.matched_states(cl, run_site, ctl_site, pp.control_index(cdocs))
    for o in out:
        if o["class"] == "SINGLE_RUN_INCLUDED":
            o["class"] = "SINGLE_RUN"
    summary = Counter(o["matched_verdict"] for o in out)
    moved = [(o["freq_hz"], o["pooled_state"], o["matched_verdict"]) for o in out if (o["pooled_state"] == "LOAD_PRESENT") != (o["matched_verdict"] == "PRESENT_AT_A_MATCHED_VENUE")]
    doc = {"schema": 1, "source_dataset_revision": revision, "runs": sorted(docs), "controls": sorted(cdocs), "matched_sets": sorted(s for s, k in ctl_site.items() if k in set(run_site.values())),
           "venues_without_matched_control": sorted(set(run_site.values()) - set(ctl_site.values())), "summary": dict(summary), "pooled_vs_matched_differ": moved, "frequencies": out}
    json.dump(doc, open(a.out, "w"), indent=1)
    print(dict(summary)); print("matched sets:", doc["matched_sets"])
    for f, p, m in moved:
        print(f"  {f/1e6:10.4f} MHz  pooled {p:16s} matched {m}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
