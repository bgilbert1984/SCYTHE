#!/usr/bin/env python3
"""Writes freeze_rfi01b.json (Experiment 1B): binds code, parameters, calibration reference, the extracted peak files and the analysis constants
before any recurrence is computed."""
import datetime
import glob
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import recurrence as rc  # noqa: E402
import retune as rt  # noqa: E402

fz = {
    "experiment": "RFI-01 Experiment 1B recurrence across the 192-visit runs",
    "status": "FROZEN",
    "frozen_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    "dataset": "bgilbert1984/scythe-uhf-rtl-sdr-evidence",
    "dataset_revision": "3a51b04bda3661c0af3ae4c13a8d8146dc915cb8",
    "freeze_1a_sha256": "bd063b0a042931227ee7abb4f323888b30c3fb94c7aad8d8e969f2cebcc137f1",
    "params_digest": rt.params_digest(),
    "code_sha256": {n: rt.sha256_file(os.path.join(HERE, n)) for n in ("retune.py", "recurrence.py", "extract_runs.py", "calibrate.py")},
    "calibration_results_sha256": rt.sha256_file(os.path.join(HERE, "calibration_results.json")),
    "captures_runs_csv_sha256": rt.sha256_file(os.path.join(HERE, "captures_runs.csv")),
    "peaks_sha256": {os.path.basename(p): rt.sha256_file(p) for p in sorted(glob.glob(os.path.join(HERE, "peaks_runs", "*.json.gz")))},
    "constants": {k: (list(getattr(rc, k)) if isinstance(getattr(rc, k), tuple) else getattr(rc, k)) for k in rc.CONSTANTS},
    "tolerance_basis": "TOL_HZ = 50 equals the frozen 1A tolerance. Check from load-fitted data only: receiver-side RF_FIXED lines that recur in >= 6 of the 8 load-fitted sets (days apart) have a median spread of 0.1 Hz and a maximum of 15.4 Hz (40 lines).",
    "known_limits": [
        "the frozen classifier was calibrated on 4-capture groups (3 of 4); with exactly 3 visits it needs all 3 detections, a stricter rule whose sensitivity was not calibrated",
        "only gate-passed windows and groups with exactly 3 passed visits are used (850 of the 1,600 possible tuning groups); heavily gated runs contribute little",
        "visits of one group are minutes apart, unlike the canary sets (seconds)",
        "runs differ in antenna length and mount; same-site runs are not replicates",
        "the Hewitt run and the catalogue runs are not in this input",
    ],
    "run": "python recurrence.py --confirm-freeze <sha256 of this file> --out recurrence_results.json",
}
json.dump(fz, open(os.path.join(HERE, "freeze_rfi01b.json"), "w"), indent=1)
print(hashlib.sha256(open(os.path.join(HERE, "freeze_rfi01b.json"), "rb").read()).hexdigest())
