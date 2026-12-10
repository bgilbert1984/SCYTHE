# §5.21 persistence on 25 runs, with 3000 184th St SW #840, Lynnwood (2026-12-09)

Evidence record and results. It changes no frozen file, test or behaviour: persistence code (`persistence_pass.py` hash `072920aa...`) and the analysis scripts of `docs/521_VENUE_DAY_PERSISTENCE_AND_EDMONDS_LINES_EVIDENCE.md` and `docs/521_EXCESS_SPECTRUM_AND_MATCHED_CONTROLS_EVIDENCE.md` are unchanged. The evidence class stays observation-only; no catalogue entry, classification or origin claim.

Dataset revision `5c3966253780a5a067b773463c17c124a22da797` (mirror on dedirock verified: 6,187 files, 0 mismatches, 0 missing). New in this revision: the run `run_20261208_lynnwood840_538mm` and the load-fitted set `lynnwood840_load_20261208` (`docs/521_ANTENNA_ON_LYNNWOOD840_538MM_AND_BASELINE_20261208_EVIDENCE.md`). The pass was run on request; new data are otherwise only added to the dataset.

## 1. Persistence pass, settled windows, 25 runs and 22 load-fitted sets
`detect --settled` recomputed at this revision: 25 antenna-on runs (4,800 windows, all processed) and 22 load-fitted sets. Results: `results_settled_20261209_rev5c396625.json`, compared with `results_settled_20261208_rev5b88a673.json` (24 runs).

| | 24 runs | 25 runs |
|---|---|---|
| distinct RF-fixed frequencies | 457 | 464 |
| persistent (more than one run) | 129 | 129 |
| persistent, load absent / present / ambiguous / unobserved | 111 / 13 / 4 / 1 | 111 / 13 / 4 / 1 |
| site-local persistent / multi-site partial / unclear / internal mixing | 48 / 62 / 18 / 1 | 45 / 65 / 18 / 1 |

- **The Lynnwood run**: 183 of 192 visits used (9 excluded by the settled-window rule), 17 persistent lines within the run, all RF-fixed. 10 of them are also seen by other runs (9 multi-site partial, 403.2 MHz internal mixing); **7 are seen only here** (405.422, 420.058, 430.059, 433.928, 434.431, 435.060 and 468.007 MHz), all single-run. Those 7 are the whole of the increase in distinct frequencies.
- **No persistent line was gained or lost, and no load-control state of an existing line changed.** The totals are equal because the run adds no new multi-run line; three site-local lines became multi-site: 405.002 MHz and 408.0055 MHz (Highway 99, now also Lynnwood #840) and 450.0613 MHz (Mukilteo 12502, now also Lynnwood #840).
- **Five frequencies are re-keyed, not new or lost**: adding Lynnwood members moves the group centre by 0.8 kHz or less (404.993 to 404.9933, 404.9975 to 404.9983, 408.005 to 408.0055, 422.3995 to 422.3996, 450.061 to 450.0613 MHz). Comparisons by exact frequency show these five as lost and gained; by group they are the same lines.
- **Load control at Lynnwood #840**: the load-fitted set `lynnwood840_load_20261208` observed only three of the run's 17 lines: **403.2 MHz** (load present, as in every earlier set), **422.3996 MHz** (load present, 27 of 27 captures pooled) and **450.0613 MHz** (load absent: 11 of 11 antenna-on visits at 23.4 dB mean SNR, load absent at the matched venue). The other 14 are `LOAD_UNOBSERVED` at this venue (the 88-capture baseline does not tune to them).

## 2. The venue-day rule
25 runs are **19 venue-days** (Lynnwood #840 on 2026-12-08 is one). Results: `venue_day_20261209_rev5c396625.json`.
- Run-level persistent lines are still 129; venue-day persistent lines are **75 (were 73)**. The two added are 404.998 MHz (Alderwood 19401, Highway 99 and Lynnwood #840) and 451.2 MHz (Mukilteo 12502 and Lynnwood #840, load present).
- Lines at the venue-day level only: still 4, unchanged. Run-level persistent lines that are not persistent at the venue-day level: 58 (60 in the 24-run results); this record does not break the change down.

## 3. Venue-matched controls
Results: `venue_controls_20261209_rev5c396625.json`. Of 129 persistent lines: 6 present at a matched venue, 32 absent at every matched venue, 13 absent where matched and untested elsewhere, 78 with no usable matched control, **identical to the 24-run counts**. Lynnwood #840 now has a matched control (`lynnwood840_load_20261208`); the four venues still without one are Alderwood 18606, Harbour Pointe, Lynnwood 4323 and Sea 6th Ave. Nine lines still differ between the pooled and the matched control states (unchanged).

## What this means
- A quiet venue adds almost nothing to the persistent-line list: 7 single-run lines and a wider set of venues for lines already known. Lines previously site-local at Highway 99 and Mukilteo 12502 are now seen at a second venue (405.002, 408.0055, 450.0613 MHz).
- 450.0613 MHz is the useful one: seen at two venues, present in all 11 visits at Lynnwood #840 and absent from the load there, so at this venue it is not the receiver on its own. That is not a statement about what it is.
- The 7 Lynnwood-only lines (405.422 to 468.007 MHz) were not examined. Several end in about .06 MHz (420.058, 430.059, 435.060, 450.0613); this record does not say whether that means anything.

## Limits
- The run is one antenna length (538 mm) at one venue; nothing was varied, so these results say nothing about length.
- The load-fitted set covers 88 captures at the standard tunings; most of the run's lines were not tuned to in it, which limits the control, not the lines.
- The venue-day rule treats runs of one venue and day as one observation whatever the antenna; run-level numbers are shown next to it and replace nothing.
- No catalogue entry, classification or origin claim.
