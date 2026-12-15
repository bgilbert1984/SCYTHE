#!/usr/bin/env python3
"""Writes freeze_rfi01.json: binds the analysis code, the parameters, the calibration result and the antenna-on file list before any
antenna-on capture is read. Run once, after calibration; unblind.py refuses to run if any of these changed."""
import datetime
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import retune as rt  # noqa: E402

sha = lambda n: hashlib.sha256(open(os.path.join(HERE, n), "rb").read()).hexdigest()
cal = json.load(open(os.path.join(HERE, "calibration_results.json")))
assert cal["params_digest"] == rt.params_digest() and cal["requirement_met"] is True
assert cal["code_sha256"]["retune.py"] == sha("retune.py") and cal["code_sha256"]["calibrate.py"] == sha("calibrate.py")
fz = {
    "experiment": "RFI-01 retune invariance",
    "status": "FROZEN",
    "frozen_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    "dataset": "bgilbert1984/scythe-uhf-rtl-sdr-evidence",
    "dataset_revision": "3a51b04bda3661c0af3ae4c13a8d8146dc915cb8",
    "params": rt.PARAMS,
    "params_digest": rt.params_digest(),
    "code_sha256": {n: sha(n) for n in ("retune.py", "calibrate.py", "unblind.py")},
    "calibration_results_sha256": sha("calibration_results.json"),
    "calibration_requirement_met": True,
    "calibration_files_sha256": sha("calibration_files.csv"),
    "antenna_files_sha256": sha("antenna_files.csv"),
    "calibration_iterations": [
        {"run": 1, "tol_hz": 400, "result": "not met: false features 3.9% (partial) and 2.0% (decoy) at >= 12 dB; scoring then found to count features already present in the unmodified captures as false"},
        {"run": 2, "tol_hz": 400, "scoring": "corrected (existing features excluded; new features split into injected-only and mixed)", "result": "not met: false_mixed up to 3.9%, all from groups with dense real peaks (a chance coincidence completes a feature)"},
        {"run": 3, "tol_hz": 400, "result": "measured spreads: injected correct features max 0.46 Hz; real features up to 400 Hz (the cap)"},
        {"run": "4-6", "tol_hz": [100, 50, 20], "result": "met at 100 and 50 Hz; at 20 Hz real RF-fixed features fall from 411 to 118 (real lines spread 20 to 50 Hz) so 20 Hz is too tight for drift"},
        {"run": 7, "tol_hz": 50, "result": "final, default parameters: requirement met"},
    ],
    "selection_note": "tol_rf_hz = tol_bb_hz = 50 Hz: the smallest tested value that keeps most real features (411 of 436 at 100 Hz) and meets the requirement, chosen from load-fitted captures and injections only; no antenna-on capture was read.",
    "requirement": cal["require"],
    "unblinding": "python unblind.py --root DIR --files antenna_files.csv --calibration calibration_results.json --freeze freeze_rfi01.json --confirm-freeze <sha256 of this file> --out unblind_results.json",
}
json.dump(fz, open(os.path.join(HERE, "freeze_rfi01.json"), "w"), indent=1)
print("freeze sha256", hashlib.sha256(open(os.path.join(HERE, "freeze_rfi01.json"), "rb").read()).hexdigest())
