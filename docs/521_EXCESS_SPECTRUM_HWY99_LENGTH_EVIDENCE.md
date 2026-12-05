# §5.21 excess spectrum at 13601 Highway 99: 538 mm against 173 mm antenna (2026-12-02)

Evidence record and results. It changes no frozen file, test or behaviour: it runs the existing `excess_spectrum.py` (merged in `docs/521_EXCESS_SPECTRUM_AND_MATCHED_CONTROLS_EVIDENCE.md`) on two more runs. The evidence class stays observation-only; no catalogue entry, classification or origin claim.
Dataset revision `47d84a864a64cc68e3cc0dc064214eb34f97fe8b` (mirror on dedirock verified: 4,373 files, 0 mismatches, 0 missing). Runs `run_20261202_hwy99` (538 mm, 20:54 to 21:02 PST) and `run_20261202_hwy99_173mm` (173 mm, 21:49 to 21:57 PST), both against the one load-fitted baseline `hwy99_load_20261202` (88/88 gate, floor -0.09/-0.11 dB from the pooled reference, taken 21:08 to 21:12 PST between them). Results: `excess_spectrum_hwy99_538mm_20261202_rev47d84a86.json` and `excess_spectrum_hwy99_173mm_20261202_rev47d84a86.json`.
Method as before: each antenna-on window reduced to its settled part, its spectrum placed on the absolute frequency axis, the load-fitted capture of the same tuning (nearest centre) subtracted. The schedules are identical, so each visit position has the same LO in both runs and the two runs are compared per visit. 2 windows of each run were too short once settled.

## Results
| | 538 mm | 173 mm |
|---|---|---|
| median excess over the load floor (192 visits) | +5.0 dB (range 3.1 to 8.6) | +6.5 dB (range 4.8 to 9.5) |
| lower band / upper band | +4.7 / +5.4 dB | +6.6 / +6.3 dB |
| profile spread within a visit (median) | 1.71 dB | 1.76 dB |
| correlation of excess with frequency | +0.45 | -0.14 |
| visits with a narrow line over the load | 81 (at most 9) | 64 (at most 7) |
| gate-passed / gate-failed visits | +4.6 / +5.4 dB | +6.1 / +6.6 dB |
| clipped / unclipped visits | +5.4 / +4.7 dB | +6.5 / +6.5 dB |

- **Paired difference (173 mm minus 538 mm), 192 visits:** +1.8 dB median (mean +1.5 dB; 10th to 90th percentile -0.2 to +2.5 dB); the 173 mm run is higher in 86% of visits, +1.9 dB in the lower band and +1.7 dB in the upper.
- **Shape:** a flat raise of the floor in both runs, not lines. The excess at 538 mm rises slightly with frequency; at 173 mm it does not (the 173 mm run is higher than the 538 mm run by 1 to 3 dB below about 450 MHz and about 0.7 dB lower at the tunings at 456 and 466 MHz).
- **Gate:** the pass rate follows the broadband level. 538 mm: 24 of 29 visits under +4 dB passed, 65 of 93 under +5 dB, 92 of 162 under +6 dB. 173 mm: no visit under +4.8 dB; 9 of 47 under +6 dB passed, 19 of 142 under +7 dB. The 173 mm run sits almost entirely in the range where most visits fail.
- Clipping is not tied to a steady raise in either run: the clipped and unclipped visits have the same median excess at 173 mm and +0.7 dB apart at 538 mm. The 90th percentile of the excess reaches +11 dB (538 mm) and +12 dB (173 mm) in single visits.

## What this does not show
- Why the 173 mm run is higher. The shorter antenna was expected to pick up less; the excess went up by a nearly uniform +1.8 dB with no frequency response of the kind a quarter-wave resonance would give. A change in the venue's ambient level between 20:55 and 21:50, or a difference in placement (not recorded for either run), fits these data as well as the length does. One pair of runs cannot separate them.
- The baseline was taken once, between the runs; the load-fitted floor was not measured after the 173 mm run.
- A run in the order 538 mm, 173 mm, 538 mm would separate a drift in the venue from the effect of the antenna; it has not been taken.
- The persistence pass has not been run on either run.
