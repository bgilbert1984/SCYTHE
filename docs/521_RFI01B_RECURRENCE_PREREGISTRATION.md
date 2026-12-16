# RFI-01 Experiment 1B: recurrence across the 192-visit runs, pre-registration (recurrence NOT yet computed)

Status: FROZEN input and analysis; results not computed. Freeze record `scripts/s521_retune/freeze_rfi01b.json` (hash recorded in the PR). Builds on the merged 1A freeze (`bd063b0a…37f1`); the frozen `retune.py` is unchanged.

## Question
For fixed-RF lines found within each 192-visit observation run: do they recur at the same site on other days, at other sites, or only once? Which of them coincide with the receiver-side lines already seen with the load fitted?

## Input (extraction step, already done, no recurrence looked at)
`extract_runs.py` ran the frozen peak detector on the 3,274 gate-passed windows of 25 runs (802 s on dedirock), each fetched from the pinned HF revision, hash-verified and deleted. Output: `peaks_runs/*.json.gz` (4.1 MB, per window the peaks `[baseband_hz, excess_db, width_hz]`). 850 tuning groups have exactly 3 passed visits (of 1,600); these are the units. `sea6thave_r2` has no passed window.

## Method (`recurrence.py`, constants frozen)
1. Run lines: frozen `classify_group` on the 3 visits of each group; RF_FIXED features merged within 50 Hz across a run's tunings.
2. A run *observes* a frequency if some group has all three visits covering it (5 kHz to 920 kHz from the centre); it *has* the line if a run line is within 50 Hz. Runs that do not observe a frequency are never counted as absent.
3. For each line: over the other runs, counts at the same site and at other sites; over the load-fitted groups (calibration data, any tuning) that observe it, how many have a line within 100 Hz.
4. Classes, first match wins: RECEIVER_SIDE_KNOWN (>= 50% of >= 3 observing load groups); RECURRENT_MULTI_SITE (>= 3 observing other-site runs, >= 50% have it); RECURRENT_SAME_SITE (>= 2 observing same-site runs, >= 50% have it, and other-site < 3 observing or < 20% have it); SINGLE_RUN (>= 3 observing other runs, none has it); INSUFFICIENT otherwise.
5. Matched null: the same counts with the frequency shifted by +-500 to 20,000 Hz, 20 draws per line. Reported: observed vs null recurrence rates (same site, other site) over non-receiver lines.
Classes describe where a line sits; none names a source.

## Why 50 Hz across days
From the load-fitted data only: 40 receiver-side lines recurring in >= 6 of the 8 load-fitted sets (different days) have a median spread of 0.1 Hz and a maximum of 15.4 Hz, so the receiver reference is stable across days.

## Known limits (stated before running)
The frozen classifier was calibrated on 4-capture groups (3 of 4); for 3-visit groups it needs all 3 detections and its sensitivity there is uncalibrated, so "not detected" is weaker than in 1A. Only 850 of 1,600 groups qualify and heavily gated runs add little. Visits of a group are minutes apart. Runs differ in antenna length and mount, so same-site runs are not replicates. The Hewitt run and the catalogue runs are not in this input.

## Not yet done
Computing the results (needs the owner's go with the freeze hash), the Safari/#123 delivery experiment.
