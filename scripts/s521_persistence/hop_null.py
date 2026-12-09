#!/usr/bin/env python3
"""§5.21 hopping detection, null model (observation only): how many windows would show a strict sequential-dwell chain by chance?

For every verified window the same narrowband events that `line_dynamics.py scan` extracts are kept with their frequencies and durations,
but each event's start time is redrawn uniformly over the settled part of the window ("independent bursty sources"), and the strict
(`exclusive_chain`) test is applied to the shuffled events, B times. The observed count of windows with a strict chain is then compared with
the number expected under the null (sum of per-window null rates). Frequency span is reported too (narrow = under 60 kHz).
No audio, no content. Uses line_dynamics.py unchanged (imported).

usage: hop_null.py --docs DIR --controls-docs DIR --mirror-root DIR --revision SHA --out FILE [--shuffles 200] [--workers 4] [--limit N]
"""
import argparse
import json
import os
import random
import sys
import zlib
from multiprocessing import Pool

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import line_dynamics as ld  # noqa: E402
import persistence_pass as pp  # noqa: E402

NARROW_SPAN_HZ = 60_000.0


def _span(chain):
    f = [e["off_hz"] for e in chain]
    return max(f) - min(f)


def null_job(job):
    rel, centre, sha, mirror_root, kind, set_id, pos, shuffles = job
    try:
        z = ld._window(job)
        snr = ld.slice_snr(z)
        onset = ld.settle_onset(snr)
        start = onset if onset is not None else 0
        ns = snr.shape[0]
        if ns - start < ld.MIN_SETTLED_SLICES:
            return {"set_id": set_id, "kind": kind, "position": pos, "status": "TOO_SHORT_SETTLED"}, None
        res, _ = ld.extract_events(snr[start:])
        if res is None:
            return {"set_id": set_id, "kind": kind, "position": pos, "status": "TOO_MANY_ACTIVE_CELLS"}, None
        events, _wide = res
        for e in events:
            e["t0"] += start
            e["t1"] += start
        n = len(events)
        obs = ld.exclusive_chain(events) if n >= ld.HOP_MIN_CHAIN else []
        row = {"set_id": set_id, "kind": kind, "position": pos, "status": "OK", "events": n, "observed_chain": bool(obs),
               "observed_narrow": bool(obs) and _span(obs) < NARROW_SPAN_HZ, "null_any": 0, "null_narrow": 0, "shuffles": shuffles}
        if n >= ld.HOP_MIN_CHAIN and n <= ld.MAX_EVENTS_EXCLUSIVE:
            rng = random.Random(zlib.crc32(rel.encode()))
            for _ in range(shuffles):
                sh = []
                for e in events:
                    d = e["t1"] - e["t0"]
                    t0 = rng.randint(start, max(start, ns - 1 - d))
                    sh.append({**e, "t0": t0, "t1": t0 + d})
                sh.sort(key=lambda e: (e["t0"], e["off_hz"]))
                ch = ld.exclusive_chain(sh)
                if ch:
                    row["null_any"] += 1
                    if _span(ch) < NARROW_SPAN_HZ:
                        row["null_narrow"] += 1
        return row, None
    except Exception as exc:
        return None, f"{rel}: {exc!r}"[:200]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--docs", required=True)
    ap.add_argument("--controls-docs", required=True)
    ap.add_argument("--mirror-root", required=True)
    ap.add_argument("--revision", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--shuffles", type=int, default=200)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--limit", type=int, default=0, help="analyse only the first N windows (test)")
    a = ap.parse_args(argv)
    pp.check_revision(a.revision)
    docs, ctl = ld._load_docs(a.docs), ld._load_docs(a.controls_docs)
    jobs = []
    for kind, dd in (("run", docs), ("control", ctl)):
        for sid, (doc, _) in dd.items():
            for v in doc["visits"]:
                if v["error"] or ld._clipped(v):
                    continue
                jobs.append((v["file"], v["centre_hz"], v["sha256"], a.mirror_root, kind, sid, v["position"], a.shuffles))
    if a.limit:
        jobs = jobs[:a.limit]
    print(len(jobs), "windows", flush=True)
    rows, errors = [], []
    with Pool(a.workers) as pool:
        for k, (out, err) in enumerate(pool.imap_unordered(null_job, jobs, chunksize=4)):
            if out:
                rows.append(out)
            if err:
                errors.append(err)
            if k % 200 == 0:
                print(f"  {k}/{len(jobs)}", flush=True)
    rows.sort(key=lambda r: (r["kind"], r["set_id"], r["position"]))
    summary = {}
    for kind in ("run", "control"):
        ok = [r for r in rows if r["kind"] == kind and r["status"] == "OK"]
        if not ok:
            continue
        exp_any = sum(r["null_any"] / r["shuffles"] for r in ok)
        exp_nar = sum(r["null_narrow"] / r["shuffles"] for r in ok)
        var_any = sum((r["null_any"] / r["shuffles"]) * (1 - r["null_any"] / r["shuffles"]) for r in ok)
        var_nar = sum((r["null_narrow"] / r["shuffles"]) * (1 - r["null_narrow"] / r["shuffles"]) for r in ok)
        summary[kind] = {"windows_analysed": len(ok), "windows_with_3plus_events": sum(r["events"] >= 3 for r in ok),
                         "observed_strict": sum(r["observed_chain"] for r in ok), "expected_strict_null": round(exp_any, 2), "null_sd": round(var_any ** 0.5, 2),
                         "observed_strict_narrow": sum(r["observed_narrow"] for r in ok), "expected_narrow_null": round(exp_nar, 2), "null_sd_narrow": round(var_nar ** 0.5, 2)}
    json.dump({"provenance": {"dataset_revision": a.revision, "shuffles": a.shuffles, "narrow_span_hz": NARROW_SPAN_HZ,
                              "line_dynamics_sha256": pp.file_sha256(ld.__file__.replace(".pyc", ".py")),
                              "persistence_pass_sha256": pp.file_sha256(pp.__file__.replace(".pyc", ".py"))},
               "errors": errors, "summary": summary, "windows": [r for r in rows if r["status"] != "OK" or r["events"] >= ld.HOP_MIN_CHAIN]},
              open(a.out, "w"))
    print(json.dumps(summary, indent=1), flush=True)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
