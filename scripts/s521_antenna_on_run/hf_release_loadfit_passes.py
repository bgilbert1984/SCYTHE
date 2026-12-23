"""Build (and, with --push, commit) the Hugging Face release of a multi-pass load-fitted capture as one load-fitted set per pass.

  python hf_release_loadfit_passes.py --selftest            rebuilds the published rows of hwy99_load_20261202 from its published gate results and capture log and compares
  python hf_release_loadfit_passes.py RUN_DIR --stage DIR   dry run: builds every changed file under DIR and prints the plan; writes nothing to the hub
  python hf_release_loadfit_passes.py RUN_DIR --stage DIR --push   the commit (parent pinned to the head the build was made against)

Layout rule (owner, 2026-12-18): one set per pass (`<prefix>_p1..p3`), one site_key per address, each in the existing 88-file load-fitted layout, so no schema changes.
The venue, set prefix, dates and the owner's quotes are arguments (`--site-key --address --set-prefix --date --quotes`); the README anchors are relative to the current head, so releases chain
(`--parent SHA` must be the head the build is made against; `--stage-out` is the stage a following build can start from with `--base-stage`).
The per-set statistics (floor rise, gate passes, weaker-side excess, sample std) are taken over the 32 standard-tuning captures, as for the published load-fitted sets.
"""
import argparse
import datetime
import hashlib
import json
import os
import shutil
import sys

import numpy as np
import pandas as pd
from huggingface_hub import CommitOperationAdd, HfApi, hf_hub_download

RID = "bgilbert1984/scythe-uhf-rtl-sdr-evidence"
HEAD_EXPECTED = "3a51b04bda3661c0af3ae4c13a8d8146dc915cb8"
STD = [8 * i for i in range(8)]
SITE_KEY, SITE_ADDR = "muk621", "621 Front St, Mukilteo, WA 98275"
SET_FMT = "mukilteo621_load_20261218_p%d"
DATE, QUOTES = "2026-12-18", ["Load-On at 621 Front St, Mukilteo, WA 98275 for 5.21 Baseline", "Capture the Load Fitted Baseline at current venue"]
PREFIX_PARA_END = None
SAME_SITE_TEXT = "a new address"   # --same-site: an address already in the dataset
CAP_S = 1.5 + 8 * 0.256


def sha_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for ch in iter(lambda: f.read(1 << 20), b""):
            h.update(ch)
    return h.hexdigest()


def capture_rows(meta, caps, gate, sha_by_file, ref):
    """meta: set-level dict; caps: capture_log captures; gate: gate_results rows keyed by bare file name."""
    rows = []
    g = {r["file"]: r for r in gate}
    for c in caps:
        r = g[c["file"]]
        weaker = min(r["neg"], r["pos"]) if r["neg"] is not None and r["pos"] is not None else None
        std_t = int(c["tuning_index"]) in ref
        rows.append({"file": "data/canary_sets/%s/%s" % (meta["set_id"], c["file"]), "set_id": meta["set_id"], "kind": "canary_set", "condition": "load_fitted_50ohm",
                     "site_key": meta["site_key"], "site_address": meta["site_address"], "site_label_basis": meta["site_label_basis"], "capture_start_utc": meta["capture_start_utc"],
                     "gain_db": 29.0, "centre_hz": float(c["centre_hz"]), "tuning_index": float(c["tuning_index"]), "retune_delta_hz": float(c["delta_hz"]),
                     "sample_rate_hz": 2048000, "bytes": 8388608, "sha256": sha_by_file[c["file"]], "gate_passed": bool(r["passed"]), "gate_reasons": ";".join(r["reasons"]) if r["reasons"] else "",
                     "canary_excess_neg_db": r["neg"], "canary_excess_pos_db": r["pos"], "canary_weaker_side_db": weaker, "sample_std_lsb": r["std"], "clipping_pct": r["clip_pct"],
                     "n_candidates": float(r["n_cands"]), "visit_position": float("nan"), "run_id": None, "floor_db": r["floor_db"],
                     "floor_rise_db": (r["floor_db"] - ref[int(c["tuning_index"])]) if std_t else float("nan"), "gate_recomputed_uniform": False})
    return rows


def floor_row(meta, caps, gate, ref):
    g = {r["file"]: r for r in gate}
    std = [(c, g[c["file"]]) for c in caps if int(c["tuning_index"]) in ref]
    assert len(std) == 32, len(std)
    start = datetime.datetime.strptime(meta["capture_start_utc"], "%Y-%m-%dT%H:%M:%SZ") - datetime.timedelta(hours=8)
    per_t = {t: float(np.median([r["floor_db"] for c, r in std if int(c["tuning_index"]) == t])) - ref[t] for t in STD}
    row = {"set_id": meta["set_id"], "site_key": meta["site_key"], "condition": "load_fitted_50ohm", "start_local_pst": start.strftime("%m-%d %H:%M"),
           "gate_passed": int(sum(bool(r["passed"]) for _, r in std)),
           "lower_band_passed_of_20": int(sum(bool(r["passed"]) for c, r in std if c["tuning_index"] <= 32)),
           "upper_band_passed_of_12": int(sum(bool(r["passed"]) for c, r in std if c["tuning_index"] > 32)),
           "weaker_side_excess_median_db": float(np.median([min(r["neg"], r["pos"]) for _, r in std])), "sample_std_median_lsb": float(np.median([r["std"] for _, r in std])),
           "lower_band_floor_rise_db": float(np.mean([per_t[t] for t in STD if t <= 32])), "upper_band_floor_rise_db": float(np.mean([per_t[t] for t in STD if t > 32]))}
    for t in STD:
        row["floor_rise_tuning_%d_db" % t] = per_t[t]
    return row


def selftest():
    REV = HEAD_EXPECTED
    ref = {int(k): v for k, v in json.load(open(hf_hub_download(RID, "metadata/floor_reference.json", repo_type="dataset", revision=REV)))["reference_load_floor_db"].items()}
    sid = "hwy99_load_20261202"
    gate = json.load(open(hf_hub_download(RID, "data/canary_sets/%s/gate_results.json" % sid, repo_type="dataset", revision=REV)))
    log = json.load(open(hf_hub_download(RID, "data/canary_sets/%s/capture_log.json" % sid, repo_type="dataset", revision=REV)))
    cap = pd.read_parquet(hf_hub_download(RID, "metadata/captures.parquet", repo_type="dataset", revision=REV))
    pub = cap[cap.set_id == sid].copy()
    fl = pd.read_parquet(hf_hub_download(RID, "metadata/floor_rise_by_set.parquet", repo_type="dataset", revision=REV))
    fpub = fl[fl.set_id == sid].iloc[0]
    meta = {"set_id": sid, "site_key": "hwy99", "site_address": pub.site_address.iloc[0], "site_label_basis": pub.site_label_basis.iloc[0], "capture_start_utc": pub.capture_start_utc.iloc[0]}
    sha = {os.path.basename(f): s for f, s in zip(pub.file, pub.sha256)}
    mine = pd.DataFrame(capture_rows(meta, log["captures"], gate, sha, ref))
    bad = 0
    for col in [c for c in pub.columns if c != "file"]:
        a, b = mine.set_index("file")[col], pub.set_index("file")[col].reindex(mine.set_index("file").index)
        if a.dtype.kind == "f" or b.dtype.kind == "f":
            ok = np.allclose(a.astype(float), b.astype(float), equal_nan=True, rtol=0, atol=1e-9)
        else:
            ok = bool((a.fillna("").astype(str) == b.fillna("").astype(str)).all())
        if not ok:
            bad += 1; print("MISMATCH column", col)
    row = floor_row(meta, log["captures"], gate, ref)
    for k, v in row.items():
        pv = fpub[k]
        ok = (v == pv) if isinstance(v, str) else bool(np.isclose(v, pv, rtol=0, atol=1e-9))
        if not ok:
            bad += 1; print("MISMATCH floor_rise", k, v, pv)
    print("selftest:", "OK, published rows of %s reproduced (%d capture rows)" % (sid, len(mine)) if not bad else "FAILED (%d mismatches)" % bad)
    return 1 if bad else 0


def build(run_dir, stage, parent=None, base_stage=None):
    api = HfApi()
    head = parent or api.dataset_info(RID).sha
    if not base_stage:
        assert api.dataset_info(RID).sha == head, "dataset head moved: %s" % api.dataset_info(RID).sha
    BASE = {"README.md": "README.md", "SHA256SUMS": "SHA256SUMS", ".gitattributes": "gitattributes"}
    dl = (lambda f: os.path.join(base_stage, BASE.get(f, f))) if base_stage else (lambda f: hf_hub_download(RID, f, repo_type="dataset", revision=head, force_download=True))
    ref = {int(k): v for k, v in json.load(open(dl("metadata/floor_reference.json")))["reference_load_floor_db"].items()}
    shutil.rmtree(stage, ignore_errors=True); os.makedirs(stage + "/metadata")
    log = json.load(open(run_dir + "/capture_log.json")); gate_all = json.load(open(run_dir + "/gate_results.json"))
    decl = json.load(open(run_dir + "/loadfit_declaration_draft.json"))
    ops, new_rows, new_floor, new_sets, attr, sums_new = [], [], [], [], [], {}
    sums_new = {}
    for p in log["passes"]:
        n = p["pass"]; sid = SET_FMT % n; caps = p["captures"]
        t0 = caps[0]["t_unix"] - CAP_S
        start = datetime.datetime.fromtimestamp(t0, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        end = datetime.datetime.fromtimestamp(caps[-1]["t_unix"], datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        meta = {"set_id": sid, "site_key": SITE_KEY, "site_address": SITE_ADDR, "site_label_basis": "stated", "capture_start_utc": start}
        purpose = ("FEASIBILITY ONLY, ANTENNA-OFF 50 ohm LOAD FITTED (owner-stated %s, %s), LOAD-FITTED BASELINE at %s (owner-stated), pass %d of %d of one run "
                   "(%s; the 88 jobs of each pass in a random order from a recorded seed, about %d s between passes, a 1.5 s post-retune discard instead of the sequencer's 0.3 s, "
                   "8 windows of 256 ms per capture); the 8 standard tunings with the 4 standard retune offsets, plus one capture at retune offset 0 for each of the other 56 schedule tunings; "
                   "not a catalogue run" % (" and ".join("'%s'" % q for q in QUOTES), DATE, SITE_ADDR, n, len(log["passes"]), decl["run_id"], decl["recipe"]["pause_between_passes_s"]))
        gate = [{k: v for k, v in r.items() if k != "pass_number"} | {"file": os.path.basename(r["file"])} for r in gate_all if r["pass_number"] == n]
        pcaps = [{"file": os.path.basename(c["file"]), "centre_hz": c["centre_hz"], "tuning_index": c["tuning_index"], "delta_hz": c["delta_hz"], "live": c["live"], "t_unix": c["t_unix"]} for c in caps]
        sha = {}
        for c in caps:
            sha[os.path.basename(c["file"])] = sha_file(os.path.join(run_dir, c["file"]))
        new_rows += capture_rows(meta, pcaps, gate, sha, ref)
        new_floor.append(floor_row(meta, pcaps, gate, ref))
        new_sets.append({"set_id": sid, "kind": "canary_set", "condition": "load_fitted_50ohm", "site_key": SITE_KEY, "site_address": SITE_ADDR, "site_label_basis": "stated",
                         "capture_start_utc": start, "capture_end_utc": end, "n_captures": len(caps), "purpose_as_captured": purpose, "has_gate_results": True})
        sdir = "%s/sets/%s" % (stage, sid); os.makedirs(sdir)
        plog = {"purpose": purpose, "gain_db": 29.0, "tuner": "E4000", "standard_tunings": STD, "deltas_hz": [0.0, -100000.0, 200000.0, -50000.0], "pass": n, "passes_in_run": len(log["passes"]),
                "run_id": decl["run_id"], "declaration_sha256": log["declaration_sha256"], "seed": log["seed"], "settle_s": log["settle_s"], "windows_per_capture": 8,
                "order": p["order"], "captures": pcaps, "start_unix": t0, "end_unix": caps[-1]["t_unix"]}
        json.dump(plog, open(sdir + "/capture_log.json", "w"), indent=1)
        json.dump(gate, open(sdir + "/gate_results.json", "w"), indent=1)
        shutil.copy(run_dir + "/capture_loadfit.py", sdir + "/capture.py")
        shutil.copy(run_dir + "/capture_loadfit.out", sdir + "/capture.out") if os.path.exists(run_dir + "/capture_loadfit.out") else None
        shutil.copy(os.path.join(os.path.dirname(os.path.abspath(__file__)), "loadfitted_gate_eval_passes.py"), sdir + "/gate_eval.py")
        for fn in sorted(os.listdir(sdir)):
            ops.append((sdir + "/" + fn, "data/canary_sets/%s/%s" % (sid, fn)))
        for c in caps:
            ops.append((os.path.join(run_dir, c["file"]), "data/canary_sets/%s/%s" % (sid, os.path.basename(c["file"]))))
            attr.append("data/canary_sets/%s/%s filter=lfs diff=lfs merge=lfs -text" % (sid, os.path.basename(c["file"])))
    # metadata
    cap = pd.read_parquet(dl("metadata/captures.parquet")); cap2 = pd.concat([cap, pd.DataFrame(new_rows)[list(cap.columns)].astype(cap.dtypes.to_dict(), errors="ignore")], ignore_index=True)
    fl = pd.read_parquet(dl("metadata/floor_rise_by_set.parquet")); fl2 = pd.concat([fl, pd.DataFrame(new_floor)[list(fl.columns)]], ignore_index=True)
    st = pd.read_parquet(dl("metadata/sets.parquet")); st2 = pd.concat([st, pd.DataFrame(new_sets)[list(st.columns)]], ignore_index=True)
    sj = json.load(open(dl("metadata/sets.json"))) + new_sets
    cap2.to_parquet(stage + "/metadata/captures.parquet", index=False); fl2.to_parquet(stage + "/metadata/floor_rise_by_set.parquet", index=False)
    st2.to_parquet(stage + "/metadata/sets.parquet", index=False); json.dump(sj, open(stage + "/metadata/sets.json", "w"), indent=1)
    # .gitattributes, README, SHA256SUMS
    ga = open(dl(".gitattributes")).read(); ga = ga + ("" if ga.endswith("\n") else "\n") + "\n".join(attr) + "\n"; open(stage + "/gitattributes", "w").write(ga)
    readme = open(dl("README.md")).read()
    def rep(t, a, b):
        assert t.count(a) == 1, (a[:80], t.count(a)); return t.replace(a, b)
    n_new = len(new_rows); total_new = n_new * 8388608 / 1e9
    import re
    def num(pat, f):
        nonlocal readme
        m = list(re.finditer(pat, readme)); assert len(m) == 1, (pat, len(m)); readme = readme[:m[0].start(1)] + str(f(int(m[0].group(1).replace(",", "")))) + readme[m[0].end(1):]
    readme = rep(readme, "(%s rows): set, condition" % format(len(cap), ","), "(%s rows): set, condition" % format(len(cap2), ","))
    num(r"one row per canary set \((\d+) sets\)", lambda v: len(fl2)); num(r"one row per capture set or run \((\d+) rows\)", lambda v: len(st2))
    num(r"\| (\d+) capture sets of 32 to 88 files each", lambda v: v + len(new_sets))
    m = re.search(r"Total about ([0-9.]+) GB", readme); readme = readme.replace(m.group(0), "Total about %.1f GB" % (float(m.group(1)) + total_new))
    fr = {r["set_id"]: r for r in new_floor}
    pref = SET_FMT.replace("_p%d", "")
    p1, p2, p3 = (SET_FMT % k for k in (1, 2, 3))
    para = (" `%s`, `_p2` and `_p3` are the three passes of one load-fitted run at %s on %s (venue and load state stated by the operator, "
            "who stated %s; `site_key` `%s`, %s; `site_label_basis` `stated`). Each pass is one set in the 88-capture layout, "
            "with the 88 jobs in a random order drawn from one recorded seed (the order is in each set's `capture_log.json`), about 3 minutes between passes, and a 1.5 s discard after each retune instead of the "
            "sequencer's 0.3 s (the file format is unchanged: 8 windows of 256 ms, 8,388,608 bytes). The start of a set is the completion time of its first capture minus the settle and window time. They were evaluated with "
            "the same gate and floor method (`gate_recomputed_uniform` false, not in the pooled reference) by `gate_eval.py` in each set, and passed %s each."
            % (p1, SITE_ADDR, DATE, " and ".join('"%s"' % q for q in QUOTES), SITE_KEY, SAME_SITE_TEXT, "88/88"))
    assert all(r["passed"] for r in gate_all) and all(sum(1 for r in gate_all if r["pass_number"] == k) == 88 for k in (1, 2, 3)), "the README says 88/88 each; the gate results differ"
    # the new paragraph goes after the newest load-fitted paragraph, i.e. right before the observation-runs bullet that follows the load-fitted ones
    anchor = "and passed 88/88 each.\n- Observation runs"
    if readme.count(anchor) != 1:
        anchor = "and Suricata was running on the Windows host during it.\n- Observation runs"   # before any baseline paragraph existed
    assert readme.count(anchor) == 1, "cannot find the end of the load-fitted paragraphs"
    readme = readme.replace(anchor, anchor.replace("\n- Observation runs", "") + para + "\n- Observation runs")
    # the sentence that lists which sets passed, then the one that lists which sets have a floor-rise row: each ends with the previous release's entry
    prev = "passed 88/88 each.\nAll 23 sets with the 8-tuning" if "passed 88/88 each.\nAll 23 sets with the 8-tuning" in readme else "and `lynnwood840_load_20261208` passed 88/88.\nAll 23 sets with the 8-tuning"
    readme = rep(readme, prev, prev.replace(".\nAll 23 sets", " and `%s`, `_p2` and `_p3` passed 88/88 each.\nAll 23 sets" % p1))
    prev2 = [m.group(0) for m in re.finditer(r"of (?:each pass of )?`[a-z0-9_]+` \(not `edmonds456_load_20261205`", readme)]
    assert len(prev2) == 1, "cannot find the floor-rise list"
    readme = rep(readme, prev2[0], prev2[0].replace(" (not", " and of each pass of `%s` (not" % pref))
    fl_txt = "; ".join("`%s` is at %+.2f dB (lower band) and %+.2f dB (upper), with a sample std of %.2f LSB" % (sid, r["lower_band_floor_rise_db"], r["upper_band_floor_rise_db"], r["sample_std_median_lsb"]) for sid, r in fr.items())
    k = readme.rfind("_p3` is at"); k = k if k > 0 else readme.rfind("`lynnwood840_load_20261208` is at")
    j = readme.find(" LSB.", k); assert k > 0 and j > 0
    readme = readme[:j + 4] + "; " + fl_txt + "." + readme[j + 5:]
    open(stage + "/README.md", "w").write(readme)
    sums = open(dl("SHA256SUMS")).read().splitlines()
    changed = {"README.md": stage + "/README.md", "metadata/captures.parquet": stage + "/metadata/captures.parquet", "metadata/floor_rise_by_set.parquet": stage + "/metadata/floor_rise_by_set.parquet",
               "metadata/sets.parquet": stage + "/metadata/sets.parquet", "metadata/sets.json": stage + "/metadata/sets.json"}
    drop = set(changed) | {dest for _, dest in ops}
    rows = [l for l in sums if l.strip() and l.split("  ", 1)[1][2:] not in drop]
    for src, dest in ops:
        rows.append("%s  ./%s" % (sha_by_src(src, new_rows, run_dir), dest))
    for dest, src in changed.items():
        rows.append("%s  ./%s" % (sha_file(src), dest))
    rows.sort(key=lambda l: l.split("  ", 1)[1]); open(stage + "/SHA256SUMS", "w").write("\n".join(rows) + "\n")
    commit_ops = [(src, dest) for src, dest in ops] + [(stage + "/README.md", "README.md"), (stage + "/SHA256SUMS", "SHA256SUMS"), (stage + "/gitattributes", ".gitattributes")] + [(v, k) for k, v in changed.items() if k != "README.md"]
    json.dump({"head": head, "files": commit_ops}, open(stage + "/plan.json", "w"), indent=1)
    print("head", head); print("new sets", [s["set_id"] for s in new_sets]); print("new capture rows", n_new, "files in commit", len(commit_ops), "data GB", round(total_new, 2))
    print("floor rows:", {k: (round(v["lower_band_floor_rise_db"], 3), round(v["upper_band_floor_rise_db"], 3), v["gate_passed"]) for k, v in fr.items()})
    return head, commit_ops


def sha_by_src(src, rows, run_dir):
    return sha_file(src)


MSG = "Add the load-fitted baseline mukilteo621_load_20261218_p1..p3 (621 Front St, Mukilteo, 2026-12-18, three passes, gate 88/88 each)"


def push(head, commit_ops, stage):
    api = HfApi()
    ops = [CommitOperationAdd(path_in_repo=dest, path_or_fileobj=src) for src, dest in commit_ops]
    info = api.create_commit(repo_id=RID, repo_type="dataset", operations=ops, parent_commit=head,
                             commit_message=MSG,
                             commit_description="Observation-only load-fitted baseline (50 ohm load, antenna off, operator-stated) in three passes of one run, each in the 88-capture layout. Venue and load state are the operator's statements.")
    print("COMMIT", info.commit_url, info.oid)
    return info.oid


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("run_dir", nargs="?"); ap.add_argument("--stage"); ap.add_argument("--push", action="store_true"); ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--site-key"); ap.add_argument("--address"); ap.add_argument("--set-prefix", help="e.g. everett4thave_load_20261219"); ap.add_argument("--date"); ap.add_argument("--quotes", nargs="+")
    ap.add_argument("--parent"); ap.add_argument("--base-stage"); ap.add_argument("--same-site", action="store_true", help="the address is already in the dataset: do not say it is new")
    a = ap.parse_args()
    global SITE_KEY, SITE_ADDR, SET_FMT, DATE, QUOTES, MSG, SAME_SITE_TEXT
    if a.same_site:
        SAME_SITE_TEXT = "an address already in this dataset"
    if a.site_key:
        SITE_KEY, SITE_ADDR, SET_FMT, DATE, QUOTES = a.site_key, a.address, a.set_prefix + "_p%d", a.date, a.quotes
        MSG = "Add the load-fitted baseline %s_p1..p3 (%s, %s, three passes, gate 88/88 each)" % (a.set_prefix, SITE_ADDR, DATE)
    if a.selftest:
        return selftest()
    head, ops = build(os.path.abspath(a.run_dir), os.path.abspath(a.stage), a.parent, os.path.abspath(a.base_stage) if a.base_stage else None)
    if a.push:
        push(head, ops, a.stage)
    else:
        print("DRY RUN: nothing written to the hub; plan in %s/plan.json" % a.stage)
    return 0


if __name__ == "__main__":
    sys.exit(main())
