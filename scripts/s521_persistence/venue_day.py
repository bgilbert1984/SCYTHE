"""Venue-day persistence (analysis only; reads the detection documents, changes none).

The persistence pass counts every antenna-on run as one observation of a frequency. Runs taken at one venue on one day (an antenna-length
test, a repeat) are not independent, so here each (site_key, date) is merged into ONE pseudo-run whose visits are the visits of all its runs,
and the pass's own classifier and control rule are applied to those pseudo-runs. The run-level result is reported next to it.

usage: venue_day.py RUNS_DIR CONTROLS_DIR --results RUNLEVEL_RESULTS.json --captures captures.parquet --out OUT.json
"""
import argparse
import json
import os
import re
import sys
from collections import Counter, defaultdict
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import persistence_pass as pp  # noqa: E402

SCHEMA = 1
DAY_RE = re.compile(r"^run_(\d{8})_")


def venue_day_key(doc):
    m = DAY_RE.match(doc["set_id"])
    if not m:
        raise ValueError(f"cannot read the date from the run id {doc['set_id']!r}")
    return f"venueday_{doc['site_key']}_{m.group(1)}"


def merge_by_venue_day(docs):
    """{set_id: doc} -> {venue-day id: merged pseudo-run doc}; visits are concatenated, the member runs are listed."""
    groups = defaultdict(list)
    for sid, d in docs.items():
        groups[venue_day_key(d)].append(d)
    out = {}
    for key, ds in groups.items():
        ds = sorted(ds, key=lambda d: d["set_id"])
        out[key] = {"set_id": key, "site_key": ds[0]["site_key"], "members": [d["set_id"] for d in ds],
                    "visits": [dict(v, member_run=d["set_id"]) for d in ds for v in d["visits"]]}
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("runs_dir"); ap.add_argument("controls_dir")
    ap.add_argument("--results", required=True); ap.add_argument("--captures", required=True); ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    docs, rows_by_set, revision, captures_sha = pp.open_and_load(SimpleNamespace(out=a.runs_dir, sets=None, captures=a.captures))
    df, _ = pp.load_captures(a.captures, revision)
    cdocs = pp.load_docs(a.controls_dir, pp.manifest_rows(df, controls=True), revision, captures_sha, None, "controls")
    base = json.load(open(a.results))
    assert base["provenance"]["source_dataset_revision"] == revision
    merged = merge_by_venue_day(docs)
    classified, runs = pp.classify_docs(merged)
    index = pp.control_index(cdocs)
    for x in classified:
        x["load_control"] = pp.control_state(index, x["freq_min_hz"], x["freq_max_hz"])
    counts = Counter(x["class"] for x in classified)
    per = lambda cl: {x["freq_hz"]: x for x in cl if x["class"] != "SINGLE_RUN"}
    pb, pv = per(base["classified"]), per(classified)
    near = lambda f, d: [g for g in d if abs(g - f) <= pp.GROUP_MAX_DIAMETER_HZ]
    lost = sorted(f for f in pb if not near(f, pv)); gained = sorted(f for f in pv if not near(f, pb))
    doc = {"schema": SCHEMA, "source_dataset_revision": revision, "venue_days": {k: v["members"] for k, v in sorted(merged.items())},
           "run_level": {"class_counts": base["class_counts"], "persistent": len(pb)},
           "venue_day": {"class_counts": dict(counts), "persistent": len(pv), "distinct_rf_fixed_frequencies": len(classified),
                         "by_control_state": dict(Counter(x["load_control"]["state"] for x in pv.values()))},
           "persistent_at_run_level_not_at_venue_day": [{"freq_hz": f, "run_level_class": pb[f]["class"], "runs_detecting": pb[f]["runs_detecting"], "sites_detecting": pb[f]["sites_detecting"]} for f in lost],
           "persistent_at_venue_day_not_at_run_level": [{"freq_hz": f, "class": pv[f]["class"], "units_detecting": pv[f]["runs_detecting"], "sites_detecting": pv[f]["sites_detecting"], "load_state": pv[f]["load_control"]["state"]} for f in gained],
           "classified": classified}
    json.dump(doc, open(a.out, "w"))
    print("venue-days", len(merged), "of", len(docs), "runs;", "run-level persistent", len(pb), "-> venue-day persistent", len(pv))
    print(" venue-day classes", dict(counts)); print(" control states", doc["venue_day"]["by_control_state"])
    print(" persistent at run level but not at venue-day:", len(lost), "| only at venue-day:", len(gained))
    return 0


if __name__ == "__main__":
    sys.exit(main())
