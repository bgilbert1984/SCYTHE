"""Venue-matched load-fitted controls for the persistence pass (analysis only; reads the detection documents, changes none).

The persistence pass pools every load-fitted capture when it assigns LOAD_PRESENT / LOAD_ABSENT to a frequency. Here each antenna-on run that
detects a persistent frequency is paired only with the load-fitted sets taken at the same venue (same site_key), using the pass's own
control_state rule, so a line seen with the load at one venue cannot vouch for a different venue.

usage: venue_controls.py RUNS_DIR CONTROLS_DIR --results RESULTS.json --captures captures.parquet --out OUT.json
"""
import argparse
import json
import os
import sys
from collections import Counter
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import persistence_pass as pp  # noqa: E402

SCHEMA = 1


def matched_states(classified, run_site, ctl_site, index):
    """For every persistent frequency, the venue-matched control state of each run that detects it."""
    out = []
    for x in classified:
        if x["class"] == "SINGLE_RUN":
            continue
        per = {}
        for run, p in x["per_run"].items():
            if p["state"] != "DETECTING":
                continue
            site = run_site[run]
            sub = [i for i in index if ctl_site[i[0]] == site]
            per[run] = {"site": site, **pp.control_state(sub, x["freq_min_hz"], x["freq_max_hz"])} if sub else {"site": site, "state": "NO_MATCHED_CONTROL"}
        states = Counter(v["state"] for v in per.values())
        if states.get("LOAD_PRESENT"):
            verdict = "PRESENT_AT_A_MATCHED_VENUE"
        elif states.get("LOAD_AMBIGUOUS"):
            verdict = "AMBIGUOUS_AT_A_MATCHED_VENUE"
        elif states.get("LOAD_ABSENT"):
            verdict = "ABSENT_AT_ALL_MATCHED_VENUES" if not states.get("LOAD_UNOBSERVED") and not states.get("NO_MATCHED_CONTROL") else "ABSENT_WHERE_MATCHED_ELSE_UNTESTED"
        else:
            verdict = "NO_USABLE_MATCHED_CONTROL"
        out.append({"freq_hz": x["freq_hz"], "class": x["class"], "pooled_state": x["load_control"]["state"], "matched_verdict": verdict, "matched": per})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("runs_dir"); ap.add_argument("controls_dir")
    ap.add_argument("--results", required=True); ap.add_argument("--captures", required=True); ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    ns = SimpleNamespace(out=a.runs_dir, sets=None, captures=a.captures)
    docs, rows_by_set, revision, captures_sha = pp.open_and_load(ns)
    df, _ = pp.load_captures(a.captures, revision)
    rows_c = pp.manifest_rows(df, controls=True)
    cdocs = pp.load_docs(a.controls_dir, rows_c, revision, captures_sha, None, "controls")
    res = json.load(open(a.results))
    assert res["provenance"]["source_dataset_revision"] == revision, "results and detection documents come from different revisions"
    run_site = {sid: d["site_key"] for sid, d in docs.items()}
    ctl_site = {sid: d["site_key"] for sid, d in cdocs.items()}
    out = matched_states(res["classified"], run_site, ctl_site, pp.control_index(cdocs))
    summary = Counter(o["matched_verdict"] for o in out)
    moved = [(o["freq_hz"], o["pooled_state"], o["matched_verdict"]) for o in out
             if (o["pooled_state"] == "LOAD_PRESENT") != (o["matched_verdict"] == "PRESENT_AT_A_MATCHED_VENUE")]
    doc = {"schema": SCHEMA, "source_dataset_revision": revision, "runs": sorted(docs), "controls": sorted(cdocs), "venues_without_matched_control": sorted(set(run_site.values()) - set(ctl_site.values())),
           "summary": dict(summary), "pooled_vs_matched_differ": moved, "frequencies": out}
    json.dump(doc, open(a.out, "w"), indent=1)
    print(dict(summary)); print("venues without a matched control:", doc["venues_without_matched_control"])
    for f, p, m in moved:
        print(f"  {f/1e6:10.4f} MHz  pooled {p:16s} matched {m}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
