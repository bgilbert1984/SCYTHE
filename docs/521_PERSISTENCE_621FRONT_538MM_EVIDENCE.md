# §5.21 persistence on the 538 mm run at 621 Front St, Mukilteo (2026-12-20)

Evidence record and results. It changes no frozen file, test or behaviour: the persistence code (`persistence_pass.py`, hash `072920aa...`) ran with the same `--settled` mode and thresholds as `docs/521_PERSISTENCE_127MM_EVERETT4THAVE_EVIDENCE.md`, and the matched-venue step uses `venue_controls_single_run.py` from that record. Evidence class stays observation-only; no catalogue entry, classification or origin claim. Run on the owner's request ("Package the 538 mm run results for HF", run chosen: 621 Front St, 2026-12-18).

Dataset revision `7ec0349fbbbf976581c2a90a8013b3a653a44594`, streamed from the hub (`--remote-only`), every window checked against the manifest sha256; nothing but the result documents was kept on dedirock.

## 1. What was run
- **Run:** `run_20261218_mukilteo621_538mm` (621 Front St, Mukilteo, `site_key` `muk621`, 538 mm antenna as the operator stated, 2026-12-18). 192 of 192 visits verified and processed; **154 visits used, 38 excluded** by the settled-window rule; observable fraction of 400-470 MHz 0.689; 104 line detections over the visits. On the canary gate 156 of 192 visits passed (36 clipped).
- **Load controls:** all 28 load-fitted sets at this revision (1,579 captures), including the same-venue baseline `mukilteo621_load_20261218_p1` to `_p3` (264 captures, gate 264/264), taken before the run the same evening. The control documents are the ones computed for the 127 mm record, at the same revision.
- **One run:** `classify` and `controls` ran with `--sets run_20261218_mukilteo621_538mm`; with one run no frequency can recur, so every line is `SINGLE_RUN` or the 403.2 MHz reference harmonic.

Results (in `scripts/s521_persistence/`): `results_settled_621front538mm_20261220_rev7ec0349f.json`, `results_with_load_controls_621front538mm_20261220_rev7ec0349f.json`, `venue_controls_single_621front538mm_20261220_rev7ec0349f.json`.

## 2. Result: 11 RF-fixed lines, one run
1 `REFERENCE_HARMONIC_CANDIDATE` (403.2 MHz) and 10 `SINGLE_RUN`. Pooled load control: 5 present (including 403.2), 6 absent. **Venue-matched** control (the three `muk621` baseline passes): 6 present, 5 absent. One line changes: **464.906 MHz** (28.5 dB, 3 of 3 visits) is absent in the pooled control (3 of 15 captures) and **present at the matched venue** (3 of 3 baseline captures there).

| MHz | peak SNR dB | visits detecting / covering | pooled load control (present of observing captures) | matched-venue load control (present of observing captures) |
|---|---|---|---|---|
| 403.2000 | 34.7 | 9 / 9 | present (45 of 46) | present (8 of 9) |
| 422.4000 | 13.0 | 8 / 9 | present (45 of 45) | present (9 of 9) |
| 428.7850 | 14.8 | 3 / 3 | absent (0 of 11) | absent (0 of 3) |
| 446.4000 | 14.6 | 5 / 5 | present (21 of 26) | present (6 of 6) |
| 451.2000 | 11.1 | 4 / 5 | present (26 of 26) | present (6 of 6) |
| 451.2620 | 16.2 | 5 / 5 | absent (0 of 26) | absent (0 of 6) |
| 451.9910 | 25.2 | 3 / 3 | absent (0 of 15) | absent (0 of 3) |
| 452.0500 | 13.5 | 3 / 3 | absent (0 of 14) | absent (0 of 3) |
| 453.5750 | 15.6 | 3 / 5 | absent (0 of 26) | absent (0 of 6) |
| 464.8960 | 11.0 | 2 / 3 | present (15 of 15) | present (3 of 3) |
| 464.9060 | 28.5 | 3 / 3 | absent (3 of 15) | present (3 of 3) |

- **Absent at the matched venue (5):** 428.785, 451.262, 451.991, 452.050 and 453.575 MHz, in the antenna-on run and in none of the 3 to 6 baseline captures that observe them. 451.991 MHz (25.2 dB) is the strongest.
- **464.906 MHz:** its 3 pooled captures with the line are exactly the 3 matched ones, so the line is a feature of this venue's baseline, not of other venues. That is a control state, not an explanation. 464.896 MHz, 10 kHz below, is present everywhere it is observed.
- **403.2 MHz** is present with the load fitted (45 of 46 pooled, 8 of 9 here), as at every earlier venue.
- Baseline captures per line are few (3 to 9 at this venue; 8 standard tunings, 3 passes).

## What this means
Five of the 11 lines depend on the antenna at this venue by the pass's own rule, 6 do not; one run on one evening, so nothing here says whether any line recurs. The run is not compared with the 25-run corpus or with the 127 mm run. 38 of 192 visits were excluded, so the observable fraction is 0.689.

## Limits
- One run, one antenna length (538 mm as stated), one venue; nothing was varied.
- Five lines have only 3 detecting visits (428.785, 451.991, 452.050, 453.575 and 464.906 MHz); the persistence rule allows that at 3 covering visits.
- The matched control was taken before the run on the same evening, not during it.
- No catalogue entry, classification or origin claim; band assignments were not looked at.
