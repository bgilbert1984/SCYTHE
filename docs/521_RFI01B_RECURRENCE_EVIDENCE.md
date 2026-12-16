# RFI-01 Experiment 1B result: recurrence of fixed-RF lines across the 192-visit runs (2026-12-16)

Frozen analysis (PR #595, freeze sha256 `387ad1074ddec2bdc1c64f4e91ecc9268337e1908864eae61484f2f9ebe3a0a0`) run unchanged on the peaks of 25 runs (3,274 gate-passed windows, 850 three-visit tuning groups), 4 min 28 s locally; the guard accepted the freeze. Output `scripts/s521_retune/recurrence_results.json.gz` (gunzip sha256 `da4548d1e3be9d6a2dbf3dc5ee67459ad334c3fbcfcda9c1c870e0c7dd8361f6`). The views marked post-hoc below are outside the freeze (`posthoc_1b.py`, `posthoc_1b.json`).

## Frozen result
15,520 fixed-RF run lines: SINGLE_RUN 9,716; INSUFFICIENT 2,929; RECURRENT_SAME_SITE 1,781; RECURRENT_MULTI_SITE 767; RECEIVER_SIDE_KNOWN 327.
Over non-receiver lines, the share of observing other runs that also have the line: same site 20.0% (6,352 of 31,790 run pairs; null 0.72%), other sites 5.6% (10,325 of 183,191; null 0.53%). Recurrence is far above the matched null (frequency shifted by 0.5-20 kHz, 20 draws per line).

## Caveats (several found by looking at the result, so post-hoc)
1. **Same-day runs inflate same-site recurrence.** `edmonds8431` supplies 1,405 of the 1,781 same-site lines; its three runs were taken the same day with 173, 345 and 538 mm antennas, so they are near-replicates in time. Counting only runs on a different day at the same site, the same-site rate falls to 14.2% (3,504 of 24,609 pairs), still about 20 times the null. Of the 5,912 non-receiver lines that have at least two other-day same-site runs observing them, 521 (8.8%) recur on another day; 5,391 do not. 9,281 lines have too few other-day same-site runs to say anything.
2. **Most multi-site recurrence looks receiver-side.** 452 of 767 RECURRENT_MULTI_SITE lines lie within 1 kHz of a multiple of 128 kHz (chance 1.6%), the spacing of the receiver comb seen in the load-fitted data. They probably missed RECEIVER_SIDE_KNOWN only because the load-fitted reference lacks coverage at their tuning. They are not evidence of external signals.
3. **SINGLE_RUN is not "transient".** It means no other run that observed the frequency had the line; the frozen 3-visit rule needs all 3 detections and its sensitivity is uncalibrated, so absence is weaker than in 1A.
4. **Density.** The two `muk12426` runs are extremely dense (about 1,800 lines) and add many single-run lines; run counts per site range from 1 to 7, so site-level statements rest on few runs.
5. **Antenna and mount differ between same-site runs;** they are not replicates. Visits of a group are minutes apart.
6. Classes describe where a line sits. No source is named and no emitter is claimed.

## Not done
Safari/#123 delivery experiment; the Hewitt run and the catalogue runs are not in this input; a calibration of the 3-visit rule.
