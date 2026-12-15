#!/usr/bin/env python3
"""POST-HOC, EXPLORATORY (not part of the frozen RFI-01 analysis; changes no frozen parameter and is not covered by freeze_rfi01.json).

Matched null for the antenna-on groups: for each group the peaks of each capture are kept (same density, same excess values) but every capture's
baseband coordinate is shifted by an independent random offset (wrapped inside +-edge_hz), which destroys coincidences between captures while keeping
the within-capture peak structure. The frozen classifier is then run on the shifted peaks, K times. Observed feature counts are compared with the null.
Stated before running: dense group = median peaks per capture >= 100; K = 20; seed per group = crc32 of set_id and tuning index.
Captures are fetched from the pinned HF revision one group at a time and deleted afterwards (hashes verified in calibrate.prepare).
Run: python null_exploratory.py --files antenna_files.csv --out null_results.json --procs 3
"""
import argparse
import json
import os
import shutil
import sys
import tempfile
import time
import zlib
from multiprocessing import Pool

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import calibrate as cal  # noqa: E402
import retune as rt  # noqa: E402

REPO, REV = "bgilbert1984/scythe-uhf-rtl-sdr-evidence", "3a51b04bda3661c0af3ae4c13a8d8146dc915cb8"
K = 20
DENSE_MEDIAN_PEAKS = 100


def tally(feats):
    out = {}
    for f in feats:
        k = f["cls"] + ("_det4" if f["n_detected"] == 4 else "_det3")
        out[k] = out.get(k, 0) + 1
        if f["max_excess_db"] >= 15.0:
            out[f["cls"] + "_ge15dB"] = out.get(f["cls"] + "_ge15dB", 0) + 1
    out["RF_FIXED"] = sum(1 for f in feats if f["cls"] == "RF_FIXED")
    out["BASEBAND_FIXED"] = sum(1 for f in feats if f["cls"] == "BASEBAND_FIXED")
    return out


def shift(peaks, s, edge):
    return [(((b + s + edge) % (2 * edge)) - edge, e, w) for b, e, w in peaks]


def run_group(g):
    from huggingface_hub import hf_hub_download
    tmp = tempfile.mkdtemp(prefix="null_", dir=os.path.expanduser("~/rfi01"))
    try:
        for f in g["file"]:
            hf_hub_download(REPO, f, repo_type="dataset", revision=REV, local_dir=tmp)
        caps = [cal.prepare(os.path.join(tmp, f), s) for f, s in zip(g["file"], g["sha256"])]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    centres = [float(c) for c in g["centre_hz"]]
    peaks = [c["peaks"] for c in caps]
    edge = rt.PARAMS["edge_hz"]
    obs = tally(rt.classify_group(centres, peaks))
    rs = np.random.RandomState(zlib.crc32(("%s|%d" % (g["set_id"], g["tuning_index"])).encode()))
    nulls = []
    for _ in range(K):
        sh = [shift(p, float(rs.uniform(-edge, edge)), edge) for p in peaks]
        nulls.append(tally(rt.classify_group(centres, sh)))
    keys = sorted(set(k for t in [obs] + nulls for k in t))
    summ = {k: {"obs": obs.get(k, 0), "null_mean": round(float(np.mean([t.get(k, 0) for t in nulls])), 2),
                "null_max": int(max(t.get(k, 0) for t in nulls))} for k in keys}
    n_peaks = [len(p) for p in peaks]
    return {"set_id": g["set_id"], "tuning_index": g["tuning_index"], "n_peaks": n_peaks,
            "dense": bool(np.median(n_peaks) >= DENSE_MEDIAN_PEAKS), "summary": summ}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--files", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--procs", type=int, default=3)
    a = ap.parse_args()
    import pandas as pd
    df = pd.read_csv(a.files)
    assert len(df) == 480
    jobs = []
    for (sid, ti), g in df.groupby(["set_id", "tuning_index"]):
        g = g.sort_values("retune_delta_hz")
        jobs.append({"set_id": sid, "tuning_index": int(ti), "centre_hz": list(g.centre_hz), "file": list(g.file), "sha256": list(g.sha256)})
    t0 = time.time()
    res = []
    with Pool(a.procs) as pool:
        for i, r in enumerate(pool.imap_unordered(run_group, jobs)):
            res.append(r)
            if i % 10 == 0:
                print(i + 1, "of", len(jobs), round(time.time() - t0), "s", flush=True)
    res.sort(key=lambda r: (r["set_id"], r["tuning_index"]))
    json.dump({"exploratory": True, "K": K, "dense_median_peaks": DENSE_MEDIAN_PEAKS, "params_digest": rt.params_digest(), "groups": res}, open(a.out, "w"), indent=1)
    print("done", round(time.time() - t0), "s", flush=True)


if __name__ == "__main__":
    main()
