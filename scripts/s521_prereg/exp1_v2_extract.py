#!/usr/bin/env python3
"""Experiment 1, version 2: the block table with load-control states. Derived documents only; no IQ window is opened.

V2 differs from V1 in one thing (spec: exp1_v2_antenna_length.spec.draft.json, `changes_from_v1`): each pooled run line is classified by the existing frozen
load-control rule `persistence_pass.control_state` (LOAD_PRESENT / LOAD_ABSENT / LOAD_AMBIGUOUS / LOAD_UNOBSERVED) applied to the block's matched load-fitted
detection document. Line pooling, 50 Hz merge, levels, drops and broadband excess are V1's (`exp1_extract.build_table`), reused unchanged.
The load-fitted document must carry per-visit `snr_db` arrays (kind "controls").

usage: python exp1_v2_extract.py RECORD.json --run-docs DIR --load-docs DIR --excess-dir DIR --out TABLE.json
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import exp1_extract as v1  # noqa: E402
import prereg as pr  # noqa: E402

pp = v1.pp
SCHEMA = 2
SELF = "scripts/s521_prereg/exp1_v2_extract.py"


def add_load_states(table, spec, load_docs):
    for name, b in spec["population"]["blocks"].items():
        doc = load_docs[b["load_baseline"]]
        if not all("snr_db" in v for v in doc["visits"] if not v.get("window_excluded")):
            raise pr.PreregError("load document %s lacks per-visit snr_db arrays" % b["load_baseline"])
        index = pp.control_index({b["load_baseline"]: doc})
        counts = {}
        for ln in table["blocks"][name]["lines"]:
            st = pp.control_state(index, ln["freq_hz"], ln["freq_hz"])
            ln["load_state"] = st["state"]
            ln["load_observing_captures"] = st["observing_captures"]
            counts[st["state"]] = counts.get(st["state"], 0) + 1
        table["diagnostics"][name]["load_state_counts"] = counts
        table["blocks"][name].pop("load_baseline_lines_hz", None)
    table["schema"] = SCHEMA
    return table


def build_table(spec, run_docs, load_docs, excess_docs):
    return add_load_states(v1.build_table(spec, run_docs, load_docs, excess_docs), spec, load_docs)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("record"); ap.add_argument("--run-docs", required=True); ap.add_argument("--load-docs", required=True)
    ap.add_argument("--excess-dir", required=True); ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    try:
        record = pr.load_json(a.record)
        pr.assert_ready_to_read(record)
        for need in (SELF, "scripts/s521_prereg/exp1_v2_analysis.py", "scripts/s521_prereg/exp1_extract.py"):
            if need not in record["code_binding"]["files"]:
                raise pr.PreregError(need + " is not among the bound code files")
        spec = record["spec"]
        if not spec["experiment_id"].endswith("-V2"):
            raise pr.PreregError("record is not a V2 record")
        blocks = spec["population"]["blocks"].values()
        runs = sorted({r for b in blocks for r in b["runs"] + b.get("same_length_repeat_control", [])[:1]})
        loads = sorted({b["load_baseline"] for b in blocks})
        table = build_table(spec, v1._load_dir(a.run_docs, runs), v1._load_dir(a.load_docs, loads), v1._load_dir(a.excess_dir, runs))
        pr.check_result({"spec_sha256": record["spec_sha256"], "sets_read": table["sets_read"]}, record)
    except pr.PreregError as e:
        print("REFUSED:", e, file=sys.stderr)
        return 2
    json.dump(table, open(a.out, "w"), indent=1, sort_keys=True)
    print("table written:", {k: len(v["lines"]) for k, v in table["blocks"].items()})
    return 0


if __name__ == "__main__":
    sys.exit(main())
