# RFI-01 unblinding result and matched null (2026-12-15)

Frozen analysis (PR #593, freeze sha256 `bd063b0a042931227ee7abb4f323888b30c3fb94c7aad8d8e969f2cebcc137f1`) run on the 480 uniform antenna-on captures (15 sets, 120 groups), dataset revision `3a51b04bda3661c0af3ae4c13a8d8146dc915cb8`, on dedirock, 129 s. Code and parameters unchanged (`unblind.py` verified the freeze; `unblind_fetch.py` only downloads each group from the pinned revision and deletes it, hashes verified per file). Raw output `scripts/s521_retune/unblind_results.json.gz` (gunzip sha256 `df7c7e7e251d16bb623f82aad2e54ec5eeaaff523058fe13087acef70dd35e7a`). The matched null below is **post-hoc and exploratory**, outside the freeze.

## Frozen result
19,712 features: RF_FIXED_ANTENNA_DEPENDENT 18,137; RF_FIXED_RECEIVER_SIDE 348; RF_FIXED_LOAD_AMBIGUOUS 180; BASEBAND_FIXED 1,047. Fixed-RF features per tuning: load-fitted mean 2.4-16, antenna-on 69-399 (paired sign-flip p = 0.0078, the minimum for 8 tunings). Baseband-fixed counts do not differ (p = 0.30).

Control A (canary pair +-255,996 Hz, tolerance 60 Hz) recovered on both sides in 104 of 120 groups, one side in 6, neither in 10 (mostly `hwy99_repeat_20261115`, `hwy99_repeat4_20261117`, `hwy99_repeat5_20261117`). The classifier is less sensitive in dense antenna-on spectra, so absence there is weaker evidence.

## Matched null (exploratory)
Each capture's peaks keep their density and excess values but get an independent random baseband shift (wrapped inside +-920 kHz); the frozen classifier runs on the shifted peaks, 20 draws per group (`null_exploratory.py`, dense = median peaks per capture >= 100, stated before running; `null_results.json`).

| subset | groups | RF_FIXED observed | null mean | BASEBAND_FIXED observed | null mean |
|---|---|---|---|---|---|
| all | 120 | 18,665 | 495 | 1,047 | 563 |
| dense | 47 | 16,681 | 495 | 861 | 563 |
| sparse | 73 | 1,984 | 0.1 | 186 | 0.1 |

Features seen in all 4 captures: observed 10,340 vs null 11. In no group does the observed RF_FIXED count reach the null maximum (0 of 120). Chance coincidence therefore explains about 3% of RF_FIXED features overall and does not explain the contrast; it matters mostly in the two `muk12426` sets (observed 8,128 and 3,978 vs null 322 and 151). For BASEBAND_FIXED in dense groups the observed count is only 1.5 times the null: baseband-fixed counts in dense spectra carry little information.

## What this does and does not show
- Fixed-RF line structure in antenna-on captures is far above chance and is largely absent with the load fitted at the same tuning. That is consistent with external narrowband signals (or antenna-path-dependent structure).
- It does not identify sources: one wideband emitter can produce many lines, and "antenna-dependent" means only absent from the load-fitted groups (at least 3 observing) at that tuning. Nothing is classed as an emitter.
- The null shift removes both RF and baseband coherence, so it tests chance coincidence, not other artefacts (e.g. an antenna-path-dependent receiver response).
- The load-fitted reference is the calibration set; antenna-on sets from one venue and day are not independent; tunings are the test units.
- Not done: Experiment 1B (recurrence across the 192-visit runs) and the Safari/#123 delivery experiment.

Reproduce: `unblind_fetch.py` then `null_exploratory.py` (arguments in their headers), numpy + huggingface_hub, Python 3.9.
