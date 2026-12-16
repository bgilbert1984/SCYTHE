#!/usr/bin/env python3
"""RFI-01 Experiment 1B, step 1: peak extraction for the gate-passed windows of the 192-visit observation runs. Uses only the FROZEN retune.py
(parameters unchanged) and looks at no recurrence: it writes, per run, the list of peaks (baseband_hz, excess_db, width_hz) of each window.
Each window is fetched from the pinned HF revision, verified against the sha256 in captures.parquet, processed and deleted.
Run: python extract_runs.py --meta captures_runs.csv --outdir peaks_runs --procs 3
"""
import argparse
import gzip
import json
import os
import shutil
import sys
import tempfile
import time
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import calibrate as cal  # noqa: E402
import retune as rt  # noqa: E402

REPO, REV = "bgilbert1984/scythe-uhf-rtl-sdr-evidence", "3a51b04bda3661c0af3ae4c13a8d8146dc915cb8"


def one(job):
    from huggingface_hub import hf_hub_download
    tmp = tempfile.mkdtemp(prefix="x1b_", dir=os.path.expanduser("~/rfi01"))
    try:
        hf_hub_download(REPO, job["file"], repo_type="dataset", revision=REV, local_dir=tmp)
        cap = cal.prepare(os.path.join(tmp, job["file"]), job["sha256"])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    pk = [[round(float(b), 2), round(float(e), 2), round(float(w), 2)] for b, e, w in cap["peaks"]]
    return dict(job, peaks=pk)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--meta", required=True)
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--procs", type=int, default=3)
    a = ap.parse_args()
    import pandas as pd
    df = pd.read_csv(a.meta)
    os.makedirs(a.outdir, exist_ok=True)
    t0 = time.time()
    for sid, g in df.groupby("set_id"):
        out = os.path.join(a.outdir, sid + ".json.gz")
        if os.path.exists(out):
            continue
        jobs = [{k: (v.item() if hasattr(v, "item") else v) for k, v in r.items()} for r in g.to_dict("records")]
        with Pool(a.procs) as pool:
            res = pool.map(one, jobs, chunksize=4)
        with gzip.open(out + ".tmp", "wt") as f:
            json.dump({"set_id": sid, "params_digest": rt.params_digest(), "revision": REV, "windows": res}, f)
        os.replace(out + ".tmp", out)
        print(sid, len(res), round(time.time() - t0), "s", flush=True)
    print("done", round(time.time() - t0), "s", flush=True)


if __name__ == "__main__":
    main()
