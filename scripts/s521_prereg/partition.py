#!/usr/bin/env python3
"""Deterministic development / validation / confirmation partition of the §5.21 corpus, by SITE GROUP, from metadata only.

Why by site: a window-level split leaks the site's RF environment across the boundary. Every antenna run and every canary set (antenna-on or
load-fitted) of a site group stays on one side. Rules, fixed here before any analysis that uses the partition:

1. A site group is a site_key, except the merges in MERGE (two addresses in the same town measured on the same day share an environment).
2. CONFIRMATION = the groups that hold a within-day antenna-length contrast: some day with two or more antenna-on runs of different stated lengths.
   (Decision by the owner, 2026-12-18: the length-contrast blocks go to confirmation, all of them.)
3. Every other group is assigned by SHA-256(SALT + group): ordered by that hash, the first ceil(2/3) go to DEVELOPMENT, the rest to VALIDATION.
4. A set with no site key goes to DEVELOPMENT (there is no site to leak).
Stated antenna lengths are operator statements, not verified. They come from the run name, or from STATED_LENGTH_MM where the name has none.

usage: python partition.py [--check]      (writes partition_v1.json; --check compares with the committed file and exits 1 on a difference)
"""
import hashlib
import json
import math
import os
import re
import sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
SALT = "521-PARTITION-V1"
MERGE = {"edmonds8431": "edmonds", "edmonds456": "edmonds"}
# the run name carries a length except here; source: docs/521_EXCESS_SPECTRUM_HWY99_LENGTH_EVIDENCE.md ("run_20261202_hwy99 (538 mm ...)")
STATED_LENGTH_MM = {"run_20261202_hwy99": 538}
# runs taken after the mirror's dataset revision: not in the 25-run corpus, listed so that nobody mistakes them for unseen data of a new group
POST_MIRROR_RUNS = {
    "run_20261212_hewitt538mm": {"note": "docs/521_ANTENNA_ON_HEWITT538MM_20261212_EVIDENCE.md; a new site (group 'hewitt'), assigned by rule 3 if it joins the corpus"},
    "run_20261214_hwy99_538mm": {"note": "docs/521_ANTENNA_ON_HWY99_538MM_20261214_EVIDENCE.md; group 'hwy99', so confirmation, but a different day from the Dec 2 pair"},
}


def run_date(set_id):
    m = re.match(r"run_(\d{8})_", set_id)
    return m.group(1) if m else None


def stated_length(set_id):
    if set_id in STATED_LENGTH_MM:
        return STATED_LENGTH_MM[set_id]
    m = re.search(r"(\d{3})mm", set_id)
    return int(m.group(1)) if m else None


def group_of(site_key):
    return None if not site_key else MERGE.get(site_key, site_key)


def contrast_groups(rows):
    """Groups with a day on which two or more antenna-on runs of different stated lengths exist."""
    by = defaultdict(lambda: defaultdict(set))
    for r in rows:
        if r["kind"] != "observation_run" or r["condition"] != "antenna_on":
            continue
        length, day, g = stated_length(r["set_id"]), run_date(r["set_id"]), group_of(r["site_key"])
        if length and day and g:
            by[g][day].add(length)
    return sorted(g for g, days in by.items() if any(len(v) >= 2 for v in days.values()))


def assign_groups(groups, confirmation):
    rest = sorted((g for g in groups if g not in confirmation), key=lambda g: hashlib.sha256((SALT + g).encode()).hexdigest())
    n_dev = math.ceil(len(rest) * 2 / 3)
    out = {g: "confirmation" for g in confirmation}
    out.update({g: ("development" if i < n_dev else "validation") for i, g in enumerate(rest)})
    return out


def build(rows, sets_json_sha256):
    groups = sorted({group_of(r["site_key"]) for r in rows if r["site_key"]})
    conf = contrast_groups(rows)
    stage_of_group = assign_groups(groups, conf)
    sets = []
    for r in sorted(rows, key=lambda r: r["set_id"]):
        g = group_of(r["site_key"])
        sets.append({"set_id": r["set_id"], "kind": r["kind"], "condition": r["condition"], "site_key": r["site_key"], "group": g,
                     "stage": stage_of_group[g] if g else "development", "stated_length_mm": stated_length(r["set_id"]) if r["kind"] == "observation_run" else None})
    counts = defaultdict(lambda: defaultdict(int))
    for s in sets:
        counts[s["stage"]][s["kind"] + "/" + s["condition"]] += 1
    return {
        "version": "partition_v1", "salt": SALT, "sets_json_sha256": sets_json_sha256, "merge": MERGE, "stated_length_mm_exceptions": STATED_LENGTH_MM,
        "rules": __doc__.split("Rules, fixed here before any analysis that uses the partition:")[1].split("usage:")[0].strip(),
        "groups": {stage: sorted(g for g, s in stage_of_group.items() if s == stage) for stage in ("development", "validation", "confirmation")},
        "confirmation_reason": "within-day antenna-length contrast: " + ", ".join(conf),
        "counts": {k: dict(v) for k, v in sorted(counts.items())},
        "post_mirror_runs": POST_MIRROR_RUNS,
        "sets_input_sha256_note": "sets_input.json is sets.json of the dataset mirror (revision 5c396625) with the free-text purpose field removed",
        "sets": sets}


def main(argv):
    rows = json.load(open(os.path.join(HERE, "sets_input.json")))
    sha = json.load(open(os.path.join(HERE, "sets_input.meta.json")))["sets_json_sha256"]
    part = build(rows, sha)
    text = json.dumps(part, indent=1, sort_keys=True) + "\n"
    path = os.path.join(HERE, "partition_v1.json")
    if "--check" in argv:
        same = os.path.exists(path) and open(path).read() == text
        print("partition matches the committed file" if same else "PARTITION DIFFERS from the committed file")
        return 0 if same else 1
    open(path, "w").write(text)
    print(json.dumps({"groups": part["groups"], "counts": part["counts"]}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
