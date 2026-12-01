# §5.21 persistence pass with load-fitted controls: the 13-run rerun (2026-11-30)

Evidence record and results. It changes no frozen file, test or behaviour. The class names and the classifier's wording are unchanged; a control state is recorded next to a class and never changes it or confirms an origin.

## What was done
Rerun on dedirock from the verified mirror, pinned to dataset revision `f1e18ed253fb78662504ee9462690b0837098e97` (3,294 files, 0 mismatches, 0 missing against `SHA256SUMS`), with `persistence_pass.py` unchanged from `main` (the script hash matched on both hosts).
13 antenna-on runs (2,496 windows, each checked against its manifest) and 16 load-fitted sets at 29.0 dB (592 captures). The two new runs are 304 Lincoln Ave (192/192 windows, 97 line detections) and 18606 Alderwood Mall Pkwy (192/192, 718 detections); the new control set is `muk304_load_20261129` (32 captures, 0 line detections).
Results: `scripts/s521_persistence/results_with_load_controls_20261130_revf1e18ed2.json`.

## Results
187 distinct RF-fixed frequencies (178 in 11 runs); 149 appear in one run only. **38 are persistent** (31 before): the class counts are multi-site partial 18, site-local persistent 16, multi-run single-site others unclear 3, consistent with internal mixing 1.

| class | load present | load absent |
|---|---|---|
| consistent with internal mixing | 1 | 0 |
| multi-site partial | 2 | 16 |
| site-local persistent | 0 | 16 |
| multi-run single-site, others unclear | 0 | 3 |
| single run | 3 | 129 (plus 2 ambiguous, 15 unobserved) |

- **All 38 persistent lines now have a load-fitted observation: 3 present (403.200, 417.600, 422.400 MHz, unchanged), 35 absent (antenna-dependent), none ambiguous or unobserved.**
- **Seven new persistent lines, all `LOAD_ABSENT`:** 420.0175 (12502 Mukilteo Speedway and 304 Lincoln Ave), 437.4965 (Alderwood and 12426 Mukilteo Speedway), 444.896, 445.031, 445.0985 and 445.166 (Alderwood and 12426), and 445.0665 MHz (Alderwood and Highway 99). Alderwood contributed 14 persistent lines in all, 304 Lincoln Ave 6.
  Five sit in the dense group of antenna-borne lines around 445 MHz.
- **One class change:** 404.992 MHz moved from site-local persistent to multi-run single-site, others unclear (still `LOAD_ABSENT`), because a second run now observes it.
- **New receiver-side candidate: 464.896 MHz.** Present in 4 of 4 load-fitted captures (median 11.9 dB, one set, `lynn18900_load_20261129c`) and seen once with the antenna (304 Lincoln Ave, 10.8 dB, single run). It is a separate line from the strong antenna-borne 464.906 MHz, 10 kHz away, which is `LOAD_ABSENT` (0 of 4).
  Weaker evidence than the three grid lines: one control set, four captures. Single-run lines present with the load are now 444.289 (34 of 42), 446.400 (4 of 4) and 464.896 MHz (4 of 4).

## Limit found: strong local sources can reach the receiver with the load fitted
Near 445 MHz, four captures of `hwy99_antoff_20261115` (tuning 40) read 12.8-13.8 dB at 444.997 MHz and 10.9-12.0 dB at 445.132 MHz, and four captures of `hwy99_load_20261118` read about 7 dB at 445.031 MHz. These are Highway 99 captures, where strong lines near 445 MHz exist.
With 4 of roughly 56 observing captures affected, the 80% rule still gives `LOAD_ABSENT`, but `LOAD_ABSENT` means "not generally present with the load", not "cannot leak into the unshielded dongle where local signals are strong". A line's control state is therefore evidence about the receiver, not proof that a line is antenna-borne at every venue.

## Not done
- No catalogue entry, classification or origin claim; the evidence class stays observation-only.
- The three-visit minimum still hides 432.000 and 460.800 MHz (strong lines two visits per run can observe); a pooled rule remains an open option.
- 464.896 MHz has one control set; a second load-fitted capture at another venue would test it.
