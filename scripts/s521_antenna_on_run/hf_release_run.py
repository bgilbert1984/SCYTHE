"""Build (and, with --push, commit) the Hugging Face release of one 192-visit antenna-on observation run as a data/runs/<set>/ directory.

  python hf_release_run.py --selftest                       rebuilds the published rows and MANIFEST of run_20261214_hwy99_538mm from the local run directory and compares
  python hf_release_run.py RUN_DIR --set SET --run-id ID --site-key K --address A --launch-dir DIR --stage STAGE [--push]

Rows come from the run's acquisition journal (`visit_gated` entries): gate result, canary excess, clipping, candidate count, visit position, the spooled window's sha256.
Columns the run does not measure (capture_start_utc, sample_std_lsb, floor_db, floor_rise_db) stay empty, as for the published runs. Default is a dry run.
"""
import argparse
import hashlib
import json
import os
import shutil
import sys

import numpy as np
import pandas as pd
from huggingface_hub import CommitOperationAdd, HfApi, hf_hub_download

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hf_release_loadfit_passes import RID, sha_file  # noqa: E402


def visit_rows(journal_path, meta):
    rows = []
    for line in open(journal_path):
        e = json.loads(line)
        if e.get("type") != "visit_gated":
            continue
        ex = e["gate"]["canary_excess_db"]; neg, pos = ex.get("-255996"), ex.get("+255996")
        rows.append({"file": "data/runs/%s/%s" % (meta["set_id"], e["spool_path"]), "set_id": meta["set_id"], "kind": "observation_run_visit", "condition": "antenna_on",
                     "site_key": meta["site_key"], "site_address": meta["site_address"], "site_label_basis": "stated", "capture_start_utc": None, "gain_db": 29.0,
                     "centre_hz": float(e["lo_hz"]), "tuning_index": float(e["tuning_index"]), "retune_delta_hz": float(e["retune_delta_hz"]), "sample_rate_hz": 2048000,
                     "bytes": e["window_bytes"], "sha256": e["window_sha256"], "gate_passed": bool(e["gate"]["passed"]), "gate_reasons": ";".join(e["gate"]["reasons"]),
                     "canary_excess_neg_db": neg, "canary_excess_pos_db": pos, "canary_weaker_side_db": (min(neg, pos) if neg is not None and pos is not None else None),
                     "sample_std_lsb": float("nan"), "clipping_pct": e["gate"]["clipped_pct"], "n_candidates": float(e["n_candidates"]), "visit_position": float(e["position"]),
                     "run_id": meta["run_id"], "floor_db": float("nan"), "floor_rise_db": float("nan"), "gate_recomputed_uniform": False})
    return rows


def manifest(run_dir):
    out = []
    for r, _, fs in os.walk(run_dir):
        for f in fs:
            p = os.path.join(r, f); rel = os.path.relpath(p, run_dir)
            if rel != "MANIFEST.sha256":
                out.append("%s  %s" % (sha_file(p), rel))
    return "\n".join(sorted(out, key=lambda l: l.split("  ", 1)[1])) + "\n"


def selftest():
    REV = "d80c72fa6defffb9ff547fcd8fd5d70188f3bbc5"
    sid, rid = "run_20261214_hwy99_538mm", "521-ANTENNA-ON-538MM-13601-Highway-99-20261214"
    D = os.path.expanduser("~/s521_runs/antenna_on_538MM-13601-Highway-99-20261214")
    cap = pd.read_parquet(hf_hub_download(RID, "metadata/captures.parquet", repo_type="dataset", revision=REV)); pub = cap[cap.set_id == sid]
    meta = {"set_id": sid, "site_key": "hwy99", "site_address": pub.site_address.iloc[0], "run_id": rid}
    mine = pd.DataFrame(visit_rows(D + "/acquisition_journal.jsonl", meta)); bad = 0
    a_idx, b_idx = mine.set_index("file"), pub.set_index("file").reindex(mine.set_index("file").index)
    for col in [c for c in pub.columns if c != "file"]:
        a, b = a_idx[col], b_idx[col]
        if a.dtype.kind == "f" or b.dtype.kind == "f":
            ok = np.allclose(a.astype(float), b.astype(float), equal_nan=True, rtol=0, atol=1e-9)
        else:
            ok = bool((a.fillna("").astype(str) == b.fillna("").astype(str)).all())
        if not ok:
            bad += 1; print("MISMATCH column", col)
    pm = open(hf_hub_download(RID, "data/runs/%s/MANIFEST.sha256" % sid, repo_type="dataset", revision=REV)).read()
    if manifest(D) != pm:
        bad += 1; print("MISMATCH MANIFEST.sha256 (local dir has %d lines, published %d)" % (manifest(D).count("\n"), pm.count("\n")))
    print("selftest:", "OK, published rows and MANIFEST of %s reproduced (%d rows)" % (sid, len(mine)) if not bad else "FAILED (%d)" % bad)
    return 1 if bad else 0


def build(a):
    api = HfApi(); head = a.parent or api.dataset_info(RID).sha
    if not a.base_stage:
        assert api.dataset_info(RID).sha == head, "dataset head moved"
    BASE = {"README.md": "README.md", "SHA256SUMS": "SHA256SUMS", ".gitattributes": "gitattributes"}
    dl = (lambda f: os.path.join(a.base_stage, BASE.get(f, f))) if a.base_stage else (lambda f: hf_hub_download(RID, f, repo_type="dataset", revision=head, force_download=True))
    shutil.rmtree(a.stage, ignore_errors=True); os.makedirs(a.stage + "/metadata"); rd = a.stage + "/rundir"; os.makedirs(rd)
    for f in ("acquisition_journal.jsonl", "antenna_on_observation.json", "declaration.json", "schedule.json"):
        shutil.copy(os.path.join(a.run_dir, f), rd)
    shutil.copy(os.path.join(a.launch_dir, "launch_authorization.json"), rd + "/launch_authorization.json")
    shutil.copy(os.path.join(a.launch_dir, "run_declaration_final.json"), rd + "/run_declaration.json")
    shutil.copy(os.path.join(a.launch_dir, "run.log"), rd + "/run.log")
    os.makedirs(rd + "/spool")
    for f in sorted(os.listdir(a.run_dir + "/spool")):
        os.symlink(os.path.abspath(os.path.join(a.run_dir, "spool", f)), rd + "/spool/" + f)
    open(rd + "/MANIFEST.sha256", "w").write(manifest(rd))
    meta = {"set_id": a.set, "site_key": a.site_key, "site_address": a.address, "run_id": a.run_id}
    rows = visit_rows(rd + "/acquisition_journal.jsonl", meta); assert len(rows) == 192
    cap = pd.read_parquet(dl("metadata/captures.parquet")); cap2 = pd.concat([cap, pd.DataFrame(rows)[list(cap.columns)].astype(cap.dtypes.to_dict(), errors="ignore")], ignore_index=True)
    st = pd.read_parquet(dl("metadata/sets.parquet")); new_set = {"set_id": a.set, "kind": "observation_run", "condition": "antenna_on", "site_key": a.site_key, "site_address": a.address,
        "site_label_basis": "stated", "capture_start_utc": None, "capture_end_utc": None, "n_captures": 192, "purpose_as_captured": a.run_id, "has_gate_results": True}
    st2 = pd.concat([st, pd.DataFrame([new_set])[list(st.columns)]], ignore_index=True)
    sj = json.load(open(dl("metadata/sets.json"))) + [new_set]
    cap2.to_parquet(a.stage + "/metadata/captures.parquet", index=False); st2.to_parquet(a.stage + "/metadata/sets.parquet", index=False)
    json.dump(sj, open(a.stage + "/metadata/sets.json", "w"), indent=1)
    ga = open(dl(".gitattributes")).read(); ga += ("" if ga.endswith("\n") else "\n") + "".join("data/runs/%s/spool/%s filter=lfs diff=lfs merge=lfs -text\n" % (a.set, f) for f in sorted(os.listdir(rd + "/spool")))
    open(a.stage + "/gitattributes", "w").write(ga)
    readme = open(dl("README.md")).read(); open(a.stage + "/README.head.md", "w").write(readme)
    ops = []
    for r, _, fs in os.walk(rd):
        for f in fs:
            p = os.path.join(r, f); ops.append((p, "data/runs/%s/%s" % (a.set, os.path.relpath(p, rd))))
    ops.sort(key=lambda x: x[1])
    json.dump({"head": head, "rows": len(cap2), "sets": len(st2), "ops": ops}, open(a.stage + "/plan_partial.json", "w"), indent=1)
    print("head", head[:8], "rows", len(cap), "->", len(cap2), "sets", len(st), "->", len(st2), "run-dir files", len(ops), "data GB", round(192 * 8388608 / 1e9, 2))
    finish(a, head, rd, rows, cap, cap2, st2, ops)
    return head


def run_stats(rd, rows):
    import datetime
    obs = json.load(open(rd + "/antenna_on_observation.json")); sm = obs["summary"]
    jr = [json.loads(l) for l in open(rd + "/acquisition_journal.jsonl") if json.loads(l).get("type") == "visit_gated"]
    clipped = [e["gate"]["clipped_pct"] for e in jr if e["gate"]["clipped_pct"] > 0.001]
    low = sum(1 for e in jr if any("BELOW_MIN" in r for r in e["gate"]["reasons"])); nd = sum(1 for e in jr if any("NOT_DETECTED" in r for r in e["gate"]["reasons"]))
    weak = [r["canary_weaker_side_db"] for r in rows if r["canary_weaker_side_db"] is not None]
    mt = sorted(os.path.getmtime(os.path.realpath(rd + "/spool/" + f)) for f in os.listdir(rd + "/spool"))
    pst = lambda t: datetime.datetime.fromtimestamp(t, datetime.timezone(datetime.timedelta(hours=-8))).strftime("%H:%M:%S")
    stds = []
    for f in sorted(os.listdir(rd + "/spool")):
        x = np.fromfile(os.path.realpath(rd + "/spool/" + f), dtype=np.uint8)
        stds.append(float(x.astype(np.float32).std()))
    return {"weak_n": len(weak), "passed": sm["visits_passed_gate"], "scored": sm["tunings_scored"], "refused": sm["visits_refused"], "clipped_n": len(clipped), "clipped_max": max(clipped) if clipped else 0.0,
            "low_n": low, "nd_n": nd, "weak_med": float(np.median(weak)), "weak_lo": float(min(weak)), "weak_hi": float(max(weak)), "t0": pst(mt[0]), "t1": pst(mt[-1]),
            "std_med": float(np.median(stds)), "std_over2": int(sum(v > 2 for v in stds)), "rd_digest": obs["run_declaration_sha256"], "frozen": obs["frozen_declaration_sha256"]}


def finish(a, head, rd, rows, cap, cap2, st2, ops):
    import re
    S = run_stats(rd, rows); json.dump(S, open(a.stage + "/run_stats.json", "w"), indent=1)
    t = open(a.stage + "/README.head.md").read()
    W = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split()
    def word(n):
        if n <= 20: return W[n]
        ones = n % 10; return ["", "", "twenty", "thirty", "forty"][n // 10] + ("-" + W[ones] if ones else "")
    unword = {word(n): n for n in range(1, 50)}
    def rep(t, x, y):
        assert t.count(x) == 1, (x[:70], t.count(x)); return t.replace(x, y)
    def sub1(t, pat, f):
        m = list(re.finditer(pat, t)); assert len(m) == 1, (pat, len(m)); m = m[0]; return t[:m.start()] + f(m) + t[m.end():]
    t = sub1(t, r"taken between 2026-11-14 and (\S+) at (\w+) addresses", lambda m: "taken between 2026-11-14 and %s at %s addresses" % (a.date, word(unword[m.group(2)] + (0 if a.same_site else 1))))
    t = rep(t, "(%s rows): set, condition" % format(len(cap), ","), "(%s rows): set, condition" % format(len(cap2), ","))
    t = sub1(t, r"one row per capture set or run \((\d+) rows\)", lambda m: "one row per capture set or run (%d rows)" % len(st2))
    t = sub1(t, r"\| (\d+) full 192-visit antenna-on observation runs", lambda m: "| %d full 192-visit antenna-on observation runs" % (int(m.group(1)) + 1))
    m = re.search(r"Total about ([0-9.]+) GB", t); t = t.replace(m.group(0), "Total about %.1f GB" % (float(m.group(1)) + 192 * 8388608 / 1e9))
    t = sub1(t, r"same seed and schedule in all ([a-z-]+),", lambda m: "same seed and schedule in all %s," % word(unword[m.group(1)] + 1))
    L = t.split("\n"); k = [n for n, l in enumerate(L) if l.startswith("- Observation runs: 192 scheduled visits")]; assert len(k) == 1 and L[k[0]].endswith(".")
    L[k[0]] = L[k[0]][:-1] + " and `%s`." % a.run_id; t = "\n".join(L)
    bullet = ("- %s run with a %d mm antenna (%s, `%s`, set `%s`): run at %s (the declaration's site; %s, `site_key` `%s`)%s. The operator stated %s, %s; "
              "these are the owner's statements and were not verified, and the declaration's antenna note says length and placement were not stated. Run declaration digest `%s`, frozen declaration `%s`. Spooled %s to %s PST. "
              "192 visits acquired and none refused; **%d of 192 passed the gate and %d of 64 tunings were scored** (%d visit(s) above the clipping limit, at most %.4f%% of samples; %d with the canary below the minimum excess; "
              "%d with the canary not detected on at least one side); the weaker canary side is %.1f dB median (%.1f to %.1f) over the %d visits where both sides were measured, and the sample std of the windows is %.2f LSB median "
              "(%d of the 192 windows exceed 2 LSB; not examined). %s Evidence class `ANTENNA_ON_OBSERVATION_ONLY`: no catalogue entries, classifications or promotions, and no processing of this run has been done."
              % (a.address.split(",")[0], a.mm, a.date, a.run_id, a.set, a.address, ("an address already in this dataset" if a.same_site else "a new address"), a.site_key, a.lead_in, a.quotes[0], a.load_note, S["rd_digest"], S["frozen"], S["t0"], S["t1"], S["passed"], S["scored"], S["clipped_n"], S["clipped_max"],
                 S["low_n"], S["nd_n"], S["weak_med"], S["weak_lo"], S["weak_hi"], S["weak_n"], S["std_med"], S["std_over2"], a.launch_history))
    L = t.split("\n"); idx = [n for n, l in enumerate(L) if re.match(r"^- .* run with a \d+ mm antenna \(20", l)]; assert idx
    L.insert(idx[-1] + 1, bullet); t = "\n".join(L)
    t = sub1(t, r"([A-Za-z-]+) runs at ([a-z-]+) addresses give no rate", lambda m: "%d/192 (%d/64 tunings scored, 0 visits refused) at %s with a %d mm antenna on %s%s. %s runs at %s addresses give no rate"
             % (S["passed"], S["scored"], a.address.split(",")[0], a.mm, a.date, a.gate_note, word(unword[m.group(1).lower()] + 1).capitalize(), word(unword[m.group(2)] + (0 if a.same_site else 1))))
    open(a.stage + "/README.md", "w").write(t)
    sums = open(os.path.join(a.base_stage, "SHA256SUMS") if a.base_stage else hf_hub_download(RID, "SHA256SUMS", repo_type="dataset", revision=head, force_download=True)).read().splitlines()
    chg = {"README.md": a.stage + "/README.md", "metadata/captures.parquet": a.stage + "/metadata/captures.parquet", "metadata/sets.parquet": a.stage + "/metadata/sets.parquet", "metadata/sets.json": a.stage + "/metadata/sets.json"}
    drop = set(chg) | {d for _, d in ops}
    rows_s = [l for l in sums if l.strip() and l.split("  ", 1)[1][2:] not in drop]
    rows_s += ["%s  ./%s" % (sha_file(os.path.realpath(s)), d) for s, d in ops] + ["%s  ./%s" % (sha_file(s), d) for d, s in chg.items()]
    rows_s.sort(key=lambda l: l.split("  ", 1)[1]); open(a.stage + "/SHA256SUMS", "w").write("\n".join(rows_s) + "\n")
    files = [(s, d) for s, d in ops] + [(a.stage + "/README.md", "README.md"), (a.stage + "/SHA256SUMS", "SHA256SUMS"), (a.stage + "/gitattributes", ".gitattributes")] + [(s, d) for d, s in chg.items() if d != "README.md"]
    if a.base_stage:
        newd = {d for _, d in files}; files = [(s, d) for s, d in json.load(open(a.base_stage + "/plan.json"))["files"] if d not in newd] + files
    json.dump({"head": head, "files": files}, open(a.stage + "/plan.json", "w"), indent=1)
    print("stats", {k: (round(v, 4) if isinstance(v, float) else v) for k, v in S.items()}); print("commit files", len(files))
    if a.push:
        info = HfApi().create_commit(repo_id=RID, repo_type="dataset", parent_commit=head, operations=[CommitOperationAdd(path_in_repo=d, path_or_fileobj=os.path.realpath(s)) for s, d in files],
                                     commit_message=(a.commit_prefix + "; " if a.commit_prefix else "") + "Add the antenna-on run %s (%s, %d mm, %s, gate %d/192)" % (a.set, a.address, a.mm, a.date, S["passed"]),
                                     commit_description="Observation-only 192-visit antenna-on run; venue, antenna length and antenna/load state are the operator's statements.")
        print("COMMIT", info.commit_url, info.oid)
    else:
        print("DRY RUN: nothing written to the hub")


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("run_dir", nargs="?"); ap.add_argument("--set"); ap.add_argument("--run-id"); ap.add_argument("--site-key"); ap.add_argument("--address")
    ap.add_argument("--same-site", action="store_true", help="the run is at an address already in the dataset: keep the address counts"); ap.add_argument("--load-note", default="the antenna connected and the load off in the run confirmation"); ap.add_argument("--launch-dir"); ap.add_argument("--stage"); ap.add_argument("--push", action="store_true"); ap.add_argument("--parent"); ap.add_argument("--base-stage"); ap.add_argument("--date"); ap.add_argument("--quotes", nargs="+"); ap.add_argument("--launch-history"); ap.add_argument("--lead-in"); ap.add_argument("--mm", type=int); ap.add_argument("--commit-prefix"); ap.add_argument("--gate-note", default=""); ap.add_argument("--selftest", action="store_true"); a = ap.parse_args()
    if a.selftest:
        return selftest()
    a.run_dir, a.stage, a.launch_dir = [os.path.abspath(x) for x in (a.run_dir, a.stage, a.launch_dir)]
    a.base_stage = os.path.abspath(a.base_stage) if a.base_stage else None
    build(a)


if __name__ == "__main__":
    sys.exit(main())
