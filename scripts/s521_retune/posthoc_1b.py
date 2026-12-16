#!/usr/bin/env python3
"""POST-HOC, EXPLORATORY descriptive views of the frozen 1B result (not covered by freeze_rfi01b.json; changes nothing in it).
 (a) per-site class tally; (b) share of RECURRENT_MULTI_SITE lines within 1 kHz of a multiple of 128 kHz (chance 1.6%);
 (c) same-site recurrence recomputed with same-day same-site runs excluded (a line must recur on a DIFFERENT day at the same site).
Run: python posthoc_1b.py --results recurrence_results.json --out posthoc_1b.json"""
import argparse
import collections
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import recurrence as rc  # noqa: E402


def day(name):
    return name.split("_")[1]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    res = json.load(open(a.results))["runs"]
    per_site = collections.defaultdict(collections.Counter)
    multi = []
    for n, d in res.items():
        for l in d["lines"]:
            per_site[d["site"]][l["cls"]] += 1
            if l["cls"] == "RECURRENT_MULTI_SITE":
                multi.append(l["rf_hz"])
    near = [min(f % 128000.0, 128000.0 - f % 128000.0) <= 1000.0 for f in multi]
    runs = rc.load_runs(os.path.join(HERE, "peaks_runs"))
    cms = {n: rc.centres_matrix(r) for n, r in runs.items()}
    lines_of = {n: np.array(sorted(l["rf_hz"] for l in res[n]["lines"])) for n in runs}
    full = [0, 0]
    diff = [0, 0]
    classes = collections.Counter()
    for n, r in runs.items():
        for l in res[n]["lines"]:
            if l["cls"] in ("RECEIVER_SIDE_KNOWN",):
                continue
            f = l["rf_hz"]
            so = sp = 0
            for o in runs:
                if o == n or runs[o]["site"] != r["site"] or day(o) == day(n):
                    continue
                if rc.observes(cms[o], f):
                    so += 1
                    sp += rc.has_line(lines_of[o], f)
            full[0] += l["same_site"][1]; full[1] += l["same_site"][0]
            diff[0] += sp; diff[1] += so
            if so >= rc.SAME_MIN:
                classes["recurs_on_other_day" if sp / so >= rc.SAME_FRAC else "no_other_day_recurrence"] += 1
            else:
                classes["too_few_other_day_same_site_runs"] += 1
    out = {"exploratory": True,
           "per_site_class_tally": {s: dict(c) for s, c in sorted(per_site.items())},
           "multi_site_lines": len(multi), "multi_site_within_1kHz_of_128kHz_multiple": int(sum(near)), "chance_fraction": round(2000.0 / 128000.0, 4),
           "same_site_recurrence_rate_all_runs": round(full[0] / full[1], 4), "same_site_pairs_all_runs": full,
           "same_site_recurrence_rate_other_day_only": round(diff[0] / diff[1], 4), "same_site_pairs_other_day_only": diff,
           "non_receiver_lines_by_other_day_same_site_status": dict(classes)}
    json.dump(out, open(a.out, "w"), indent=1)
    print(json.dumps({k: v for k, v in out.items() if k != "per_site_class_tally"}, indent=1))


if __name__ == "__main__":
    main()
