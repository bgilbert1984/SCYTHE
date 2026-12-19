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
    api = HfApi(); head = api.dataset_info(RID).sha
    dl = lambda f: hf_hub_download(RID, f, repo_type="dataset", revision=head, force_download=True)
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
    return {"passed": sm["visits_passed_gate"], "scored": sm["tunings_scored"], "refused": sm["visits_refused"], "clipped_n": len(clipped), "clipped_max": max(clipped) if clipped else 0.0,
            "low_n": low, "nd_n": nd, "weak_med": float(np.median(weak)), "weak_lo": float(min(weak)), "weak_hi": float(max(weak)), "t0": pst(mt[0]), "t1": pst(mt[-1]),
            "std_med": float(np.median(stds)), "std_over2": int(sum(v > 2 for v in stds)), "rd_digest": obs["run_declaration_sha256"], "frozen": obs["frozen_declaration_sha256"]}


def finish(a, head, rd, rows, cap, cap2, st2, ops):
    import re
    S = run_stats(rd, rows); json.dump(S, open(a.stage + "/run_stats.json", "w"), indent=1)
    t = open(a.stage + "/README.head.md").read()
    def rep(t, x, y):
        assert t.count(x) == 1, (x[:70], t.count(x)); return t.replace(x, y)
    t = rep(t, "taken between 2026-11-14 and 2026-12-14 at seventeen addresses", "taken between 2026-11-14 and 2026-12-18 at eighteen addresses")
    t = rep(t, "(%s rows): set, condition" % format(len(cap), ","), "(%s rows): set, condition" % format(len(cap2), ","))
    t = rep(t, "one row per capture set or run (69 rows)", "one row per capture set or run (%d rows)" % len(st2))
    t = rep(t, "| 27 full 192-visit antenna-on observation runs", "| 28 full 192-visit antenna-on observation runs")
    m = re.search(r"Total about ([0-9.]+) GB", t); t = t.replace(m.group(0), "Total about %.1f GB" % (float(m.group(1)) + 192 * 8388608 / 1e9))
    t = rep(t, "same seed and schedule in all twenty-seven", "same seed and schedule in all twenty-eight")
    t = rep(t, "`521-ANTENNA-ON-538MM-3000-184th-St-SW-#840-20261208`.", "`521-ANTENNA-ON-538MM-3000-184th-St-SW-#840-20261208` and `521-ANTENNA-ON-538MM-621-Front-St-20261218`.")
    bullet = ("- 621 Front St run with a 538 mm antenna (2026-12-18, `%s`, set `%s`): run at 621 Front St, Mukilteo, WA 98275 (the declaration's site; a new address, `site_key` `%s`), taken after the load-fitted baseline "
              "`mukilteo621_load_20261218_p1` to `_p3` at the same venue the same evening. The operator stated a 538 mm antenna, the antenna connected and the load off in the run confirmation; these are the owner's statements and were not verified, "
              "and the declaration's antenna note says length and placement were not stated. Run declaration digest `%s`, frozen declaration `%s`. Spooled %s to %s PST. 192 visits acquired and none refused; **%d of 192 passed the gate and %d of 64 tunings were scored** "
              "(%d visits above the clipping limit, at most %.4f%% of samples; %d with the canary below the minimum excess; %d with a canary side not detected); the weaker canary side is %.1f dB median (%.1f to %.1f) and the sample std of the windows is %.2f LSB median "
              "(%d of the 192 windows exceed 2 LSB; not examined). Launches: the first stopped before any device command because the XTR had dropped off USB; the second stopped at the run tool's pre-contact check (AOR_SCHEDULE_DIGEST_MISMATCH: the draft declaration "
              "carried a seed that does not regenerate the frozen schedule; that declaration, digest `dd4ccc644953cccaa2029e5a5957c5e29c12b81179b31e2b7a78b1f5a224de5e`, was superseded); the third was interrupted at visit 160 when the XTR dropped off USB again (159 visits "
              "journaled, not in this set); the fourth launch is the run in this set. The launch authorization file in this set is the last window's. Evidence class `ANTENNA_ON_OBSERVATION_ONLY`: no catalogue entries, classifications or promotions, and no processing of this run has been done."
              % (a.run_id, a.set, a.site_key, S["rd_digest"], S["frozen"], S["t0"], S["t1"], S["passed"], S["scored"], S["clipped_n"], S["clipped_max"], S["low_n"], S["nd_n"], S["weak_med"], S["weak_lo"], S["weak_hi"], S["std_med"], S["std_over2"]))
    L = t.split("\n"); i = [k for k, l in enumerate(L) if l.startswith("- 13601 Highway 99 run with a 538 mm antenna")]; assert len(i) == 1
    L.insert(i[0] + 1, bullet); t = "\n".join(L)
    t = rep(t, "Twenty-seven runs at fifteen addresses give no rate", "%d/192 (%d/64 tunings scored, 0 visits refused) at 621 Front St (Mukilteo) with a 538 mm antenna on 2026-12-18, after a load-fitted baseline at the same venue (`mukilteo621_load_20261218_p1` to `_p3`). Twenty-eight runs at sixteen addresses give no rate" % (S["passed"], S["scored"]))
    open(a.stage + "/README.md", "w").write(t)
    sums = open(hf_hub_download(RID, "SHA256SUMS", repo_type="dataset", revision=head, force_download=True)).read().splitlines()
    chg = {"README.md": a.stage + "/README.md", "metadata/captures.parquet": a.stage + "/metadata/captures.parquet", "metadata/sets.parquet": a.stage + "/metadata/sets.parquet", "metadata/sets.json": a.stage + "/metadata/sets.json"}
    drop = set(chg) | {d for _, d in ops}
    rows_s = [l for l in sums if l.strip() and l.split("  ", 1)[1][2:] not in drop]
    rows_s += ["%s  ./%s" % (sha_file(os.path.realpath(s)), d) for s, d in ops] + ["%s  ./%s" % (sha_file(s), d) for d, s in chg.items()]
    rows_s.sort(key=lambda l: l.split("  ", 1)[1]); open(a.stage + "/SHA256SUMS", "w").write("\n".join(rows_s) + "\n")
    files = [(s, d) for s, d in ops] + [(a.stage + "/README.md", "README.md"), (a.stage + "/SHA256SUMS", "SHA256SUMS"), (a.stage + "/gitattributes", ".gitattributes")] + [(s, d) for d, s in chg.items() if d != "README.md"]
    json.dump({"head": head, "files": files}, open(a.stage + "/plan.json", "w"), indent=1)
    print("stats", {k: (round(v, 4) if isinstance(v, float) else v) for k, v in S.items()}); print("commit files", len(files))
    if a.push:
        info = HfApi().create_commit(repo_id=RID, repo_type="dataset", parent_commit=head, operations=[CommitOperationAdd(path_in_repo=d, path_or_fileobj=os.path.realpath(s)) for s, d in files],
                                     commit_message="Add the antenna-on run %s (621 Front St, Mukilteo, 538 mm, 2026-12-18, gate %d/192)" % (a.set, S["passed"]),
                                     commit_description="Observation-only 192-visit antenna-on run; venue, antenna length and antenna/load state are the operator's statements.")
        print("COMMIT", info.commit_url, info.oid)
    else:
        print("DRY RUN: nothing written to the hub")


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("run_dir", nargs="?"); ap.add_argument("--set"); ap.add_argument("--run-id"); ap.add_argument("--site-key"); ap.add_argument("--address")
    ap.add_argument("--launch-dir"); ap.add_argument("--stage"); ap.add_argument("--push", action="store_true"); ap.add_argument("--selftest", action="store_true"); a = ap.parse_args()
    if a.selftest:
        return selftest()
    a.run_dir, a.stage, a.launch_dir = [os.path.abspath(x) for x in (a.run_dir, a.stage, a.launch_dir)]
    build(a)


if __name__ == "__main__":
    sys.exit(main())
