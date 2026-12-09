# §5.21 persistence on 24 runs, the venue-day rule, and the four Admiral Way runs (2026-12-08)

Evidence record and results. It changes no frozen file, test or behaviour: persistence code (`persistence_pass.py` hash `072920aa...`) and the analysis scripts of `docs/521_VENUE_DAY_PERSISTENCE_AND_EDMONDS_LINES_EVIDENCE.md` and `docs/521_EXCESS_SPECTRUM_AND_MATCHED_CONTROLS_EVIDENCE.md` are unchanged. The evidence class stays observation-only; no catalogue entry, classification or origin claim.
Dataset revision `5b88a6737fcec1bb7195ec3f4907ac804dd2d900` (mirror on dedirock verified: 5,894 files, 0 mismatches, 0 missing). New in this revision: the four runs at 456 Admiral Way, Edmonds (`run_20261205_admiral327mm` on the wire rack, `..._mount2` on the steel plate, `..._admiral173mm`, `..._admiral538mm`) and the incomplete load-fitted set `edmonds456_load_20261205` (23 of 88 captures, 401 to 417 MHz only; `docs/521_LOAD_BASELINE_ADMIRAL_PARTIAL_20261205_EVIDENCE.md`).

## 1. Persistence pass, settled windows, 24 runs and 21 load-fitted sets
`detect --settled` recomputed at this revision: 24 antenna-on runs (4,608 windows) and 21 load-fitted sets (965 captures). Results: `results_settled_20261208_rev5b88a673.json`, compared with the 20-run results (`results_settled_20261205_rev079427d7.json`).

| | 20 runs | 24 runs |
|---|---|---|
| distinct RF-fixed frequencies | 451 | 457 |
| persistent (more than one run) | 122 | 129 |
| persistent, load absent / present / ambiguous / unobserved | 109 / 10 / 3 / 0 | 111 / 13 / 4 / 1 |

- **No persistent line was lost; 7 are new, and only 2 of the 7 are seen by the Admiral Way runs alone** (407.991 MHz by three of the four runs; 418.009 MHz by two). The other 5 pair an Admiral Way run with an older venue (all with 11817 Harbour Pointe Blvd, or with the Edmonds 8431 runs for 445.495 MHz).
- **Three new load-present lines, all multi-site:** **415.488 MHz** (61 of 78 load captures; seen at 11817 and Admiral Way), **444.416 MHz** (76 of 79) and **427.904 MHz** (4 of 4, with the load sets of other venues); 415.488 and 444.416 MHz were single-run load-present lines before. Load-present persistent lines are now 13: 403.200, 415.488, 417.600, 422.3995, 427.904, 436.096, 444.2883, 444.416, 446.400, 451.200, 452.608, 464.896 and 468.992 MHz.
- The other new lines: 419.712 MHz is load ambiguous (5 of 11), 407.991 and 445.495 MHz are load absent (0 of 23 and 0 of 20), and 418.009 MHz has too few observing captures (load unobserved; the partial baseline covers 401 to 417 MHz only). No control state of an existing line changed.

## 2. The venue-day rule (`venue_day.py`)
24 runs become **18 venue-days**: Admiral Way on 2026-12-05 (four runs), Edmonds 8431 244th St SW on 2026-12-05 (three) and Highway 99 on 2026-12-02 (two). Results: `venue_day_20261208_rev5b88a673.json`.
- Persistent lines fall from **129 to 73**: 60 run-level persistent lines are not persistent at the venue-day level (28 seen only at Edmonds 8431, 15 only at Highway 99, 4 at both, 4 at Admiral Way and 11817, and 9 others); they were persistent because a same-day trio, pair or quartet counted as several runs. At the venue-day level 60 are load absent, 11 load present and 2 ambiguous.
- **Four lines appear only at the venue-day level:** **432.000 and 460.800 MHz** (reference-harmonic candidates, load present, seen at both Edmonds addresses), 431.995 MHz (multi-site, load absent, both Edmonds addresses) and 445.2285 MHz (Highway 99, load absent). Pooling a venue-day's visits lets the 432.000 and 460.800 MHz lines qualify, which the three-visit minimum had hidden in the run-level results.
- Venue-matched controls recomputed (`venue_controls_20261208_rev5b88a673.json`): of 129 persistent lines, 6 present at a matched venue, 32 absent at every matched venue, 13 absent where matched and untested elsewhere, 78 with no usable matched control.

## 3. The four Admiral Way runs
**Lines per run** (`edmonds_lines_admiral_runs_20261208_rev5b88a673.json`, the per-length comparison of `edmonds_lines.py` applied to these runs): qualified lines (observed, persistent in the run, RF-fixed) per run are 12 (327 mm, rack), 16 (327 mm, steel plate), 13 (173 mm) and 9 (538 mm). Only **4 lines are seen in all four runs** (403.200, 446.400, 454.05 and 468.992 MHz); the two 327 mm runs share 8 of their lines. **The 538 mm run, which passes 185 of 192 visits against 81 to 114 for the others, sees the fewest lines (9)**: a higher pass rate does not mean more persistent lines. On the four shared lines the median SNR over the floor is 15.0 and 14.9 dB (327 mm), 19.6 dB (173 mm) and 16.4 dB (538 mm).

**Excess spectrum against the partial baseline** (`excess_spectrum_<run>_20261208_rev5b88a673.json`; only the 51 visits per run at tunings 0 to 16 have a load-fitted counterpart):

| run | median excess over the baseline | range | visits with a narrow line | visits passed (of 51) |
|---|---|---|---|---|
| 327 mm, wire rack | +6.53 dB | +4.18 to +9.08 | 2 | 16 |
| 327 mm, steel plate | +5.60 dB | +4.62 to +6.72 | 3 | 39 |
| 173 mm | +5.70 dB | +4.63 to +7.17 | 2 | 25 |
| 538 mm | **+4.07 dB** | +2.30 to +5.12 | 8 | 49 |

Paired by visit (51 visits): the 173 mm window is above the 538 mm window in 98% (median +1.82 dB), the steel-plate 327 mm window above it in 100% (+1.43 dB), the 327 mm steel-plate and 173 mm windows are within 0.2 dB of each other (the plate is higher in 41%), and the plate is below the rack in 78% (median -0.94 dB). The excess is a flat raise of the floor with few narrow lines.

## What this means
- **Persistence:** the Admiral Way runs add little that a venue-day does not already count: 129 run-level persistent lines become 73 at the venue-day level, and the lines they add are mostly the multi-site ones that pair them with 11817 (415.488, 444.416, 427.904 MHz), which strengthen the earlier receiver-side candidates.
- **Admiral Way:** the 538 mm run reads about 1.4 to 2.4 dB less excess than the other three, but sees no more lines; the lines are not the cause of the difference in pass rate. The four runs are in time order (327 mm rack, 327 mm plate, 173 mm, 538 mm) and their excess falls in that order, so length and time are still not separated; a second 173 mm run after the 538 mm one would separate them. The partial baseline covers 401 to 417 MHz only.

## Limits
- The venue-day rule treats runs of one venue and day as one observation whatever the antenna; the run-level numbers are shown next to it and replace nothing.
- The baseline at Admiral Way is incomplete (23 captures, 401 to 417 MHz), so the excess is over 51 visits per run, and venue leakage near 404 to 406 MHz is part of the baseline.
- No catalogue entry, classification or origin claim.
