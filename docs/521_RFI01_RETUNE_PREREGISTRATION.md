# RFI-01 retune invariance: pre-registration and calibration (antenna-on captures NOT yet read)

Status: FROZEN calibration, unblinding not run. Freeze record `scripts/s521_retune/freeze_rfi01.json`; dataset `bgilbert1984/scythe-uhf-rtl-sdr-evidence` revision `3a51b04bda3661c0af3ae4c13a8d8146dc915cb8`.

## Question
For each narrowband feature in the uniform canary captures (8 tunings x 4 retunes 0 / -100 / +200 / -50 kHz, 2.048 MS/s): does it stay fixed in **absolute RF** (RF_FIXED, beta about -1 when baseband is regressed on the retune) or fixed in **baseband** (BASEBAND_FIXED, beta about 0)? Then: which RF_FIXED features are also present with the 50 ohm load fitted?

## Method (code: `scripts/s521_retune/`)
Welch PSD, 2^20-point periodic Hann segments (1.95 Hz bins; a CW gains about 3 dB per FFT doubling, so shorter FFTs miss the canary), running-median floor, peaks >= 10 dB over floor, DC guard 5 kHz, edge 920 kHz. Peaks cluster by RF coordinate or by baseband within `tol` Hz; a feature needs >= 3 detections and >= 75% of the captures that could observe it. Labels are never used for extraction.

## Calibration, load-fitted data only (256 captures, 64 groups, 8 sets)
Controls: injected CW (analytic, exact to 3e-8 against brute force) in copies of load-fitted segment FFTs, kinds rf / bb / rf_partial2 (present in only 2 captures) / decoy (different frequency in each capture), SNR 3-20 dB, 4 repetitions per group.
Requirement stated before the runs: at >= 12 dB correct >= 95% and wrong class <= 2% for rf and bb; false feature <= 2% for partial2 and decoy.

Final (tol 50 Hz, 256 trials per cell), at 12 dB: rf 100% (95% CI 98.5-100), bb 99.6% (97.8-99.9), wrong class 0, partial2 false 0.8% (0.2-2.8), decoy false 0% (0-1.5). At 11 dB: rf 87.5%, bb 90.2%; at 10 dB: 37.5% / 29.7%; below 9 dB essentially nothing. **Detection floor is about 11-12 dB over the local floor.** 2 trials had no free injection frequency and were skipped. Both canary lines appear as BASEBAND_FIXED in 64/64 groups; +-512 kHz in 64/64.

### Iterations (the requirement was not changed; the tolerance and the scoring were)
1. tol 400 Hz: not met (false features 3.9% partial, 2.0% decoy). The scoring counted features already present in the unmodified captures as false: corrected (existing features excluded; new features split injected-only / mixed).
2. tol 400, corrected scoring: false-mixed up to 3.9%, all from groups with dense real peaks, where a chance coincidence completes a feature. Injected correct features agree within 0.46 Hz; real features spread up to the 400 Hz cap.
3. Sweep 100 / 50 / 20 Hz: met at all three; at 20 Hz real RF-fixed features drop 411 -> 118 (real lines spread 20-50 Hz), so 20 Hz would reject genuine drifting lines. **50 Hz chosen** (smallest value keeping most real features). Everything above used load-fitted captures and injections only.

## Findings to carry forward
- **RF_FIXED is not "external".** Load-fitted groups contain a median of 4 RF_FIXED features (2-30): receiver/host lines at fixed absolute RF (e.g. 400.960, 401.216, 406.800, 407.168 MHz...). So the unblinding contrasts against load-fitted data per tuning; it never reads RF_FIXED alone as an antenna effect.
- A load-fitted absence does not prove a transmitter; the antenna path is removed, not the environment. No class names a source.
- Calibration and the dev check use the same 8 load-fitted sets that become the contrast reference; the reference is the calibration output, not a held-out set.
- Groups of one set share venue and day: the paired test over the 8 tunings treats tunings as units and is not independent across sets.

## Unblinding (a later step, owner decision; not run)
`unblind.py` refuses unless code hashes, parameter digest, calibration-results hash, the antenna file list hash and the confirmed freeze sha256 all match `freeze_rfi01.json`. Output classes: BASEBAND_FIXED, RF_FIXED_RECEIVER_SIDE (in >= half of >= 3 observing load groups), RF_FIXED_ANTENNA_DEPENDENT (absent from all of >= 3), RF_FIXED_LOAD_AMBIGUOUS, RF_FIXED_LOAD_UNOBSERVED, plus an exact sign-flip test of per-tuning feature counts, antenna-on vs load-fitted. Experiment 1B (recurrence across the 192-visit runs) and the Safari delivery experiment (PR #123) are not started.

## Reproduce
Inputs: `calibration_files.csv` (256 rows) and `antenna_files.csv` (480 rows), both from `captures.parquet` at the pinned revision with `gate_recomputed_uniform`. `python calibrate.py --root <dataset dir> --files calibration_files.csv --out calibration_results.json` (about 150 s, 3 processes, numpy only, Python 3.9). Tests: `test_retune.py`, `test_unblind.py`.
