# §5.21 persistence on 24 runs: the four Admiral Way runs, the venue-day rule and the lines per run (2026-12-06)

Evidence record and results. It changes no frozen file, test or behaviour: the persistence code (`persistence_pass.py`, hash `072920aa...`) and the analysis scripts (`venue_day.py`, `venue_controls.py`, `edmonds_lines.py`, `excess_spectrum.py`, merged in #535 and #544) are unchanged and identical on dedirock and in the repository. The evidence class stays observation-only; no catalogue entry, classification or origin claim.
Dataset revision `5b88a6737fcec1bb7195ec3f4907ac804dd2d900` (mirror on dedirock verified: 5,894 files, 0 mismatches, 0 missing).

## 1. Persistence pass, settled windows, 24 runs and 21 load-fitted sets
Detection documents recomputed at this revision (`detect --settled`): 24 antenna-on runs and 21 load-fitted sets at 29.0 dB (965 captures). The new runs are the four at 456 Admiral Way of 2026-12-05 (327 mm on a wire rack, 327 mm on a steel plate, 173 mm and 538 mm; `docs/521_ANTENNA_ON_ADMIRAL327MM_20261205_EVIDENCE.md` and the two records after it) and the new control set is the incomplete baseline `edmonds456_load_20261205` (23 captures, 401 to 417 MHz only; `docs/521_LOAD_BASELINE_ADMIRAL_PARTIAL_20261205_EVIDENCE.md`). Results: `results_settled_20261206_rev5b88a673.json`, compared with the 20-run results of `docs/521_VENUE_DAY_PERSISTENCE_AND_EDMONDS_LINES_EVIDENCE.md`.

| | 20 runs | 24 runs |
|---|---|---|
| distinct RF-fixed frequencies | 451 | 457 |
| persistent (more than one run) | 122 | 129 |
| persistent, load present / absent / ambiguous / unobserved | 10 / 109 / 3 / 0 | 13 / 111 / 4 / 1 |

- **No persistent line was lost; 7 are new**, and only 2 of them are detected solely by the Admiral runs (407.991 MHz by three of them, 418.009 MHz by two; both site-local). The other 5 also involve an older run (415.488, 419.712, 427.904 and 444.416 MHz with 11817 Harbour Pointe Blvd, 445.495 MHz with 8431 244th St SW).
- **Three load-present lines move from single-run to multi-site:** 415.488, 427.904 and 444.416 MHz, seen at Admiral Way and at 11817 Harbour Pointe Blvd. A line present with the load fitted that shows at a second venue supports it being a receiver-side line. The load-present persistent lines are now 403.200, 415.488, 417.600, 422.3995, 427.904, 436.096, 444.2883, 444.416, 446.400, 451.200, 452.608, 464.896 and 468.992 MHz.
- **No earlier line changed its control state.** The new baseline covers 401 to 417 MHz only, so it cannot observe most lines; the venue energy it shows at about 404 to 406 MHz with the load fitted (`docs/521_LOAD_BASELINE_ADMIRAL_PARTIAL_20261205_EVIDENCE.md`) is a caution for lines in that range.
- Windows used per Admiral run: 189 (173 mm), 188 (327 mm rack), 189 (327 mm plate) and 191 (538 mm) of 192.

## 2. The venue-day rule (`venue_day.py`)
24 runs become 18 venue-days: Admiral Way on 2026-12-05 (four runs), 8431 244th St SW on 2026-12-05 (three) and Highway 99 on 2026-12-02 (two). Results: `venue_day_20261206_rev5b88a673.json`.
- **Persistent lines fall from 129 to 73** (60 run-level persistent lines are not persistent at the venue-day level: 28 are seen only at 8431 244th St SW, 15 only at Highway 99, 4 at both, 4 at Admiral Way and 11817 Harbour Pointe Blvd, 2 only at Admiral Way, and 7 elsewhere), because they were persistent only through same-day runs counting separately.
- **Four lines appear only at the venue-day level:** 432.000 and 460.800 MHz (reference-harmonic candidates, load present, seen at both Edmonds venues), 431.995 MHz (both Edmonds venues, load absent) and 445.2285 MHz (Highway 99, load absent).
- At the venue-day level 60 persistent lines are load absent, 11 load present and 2 ambiguous. As before, the rule is stricter than the run-level one and replaces nothing.
- Venue-matched controls recomputed (`venue_controls_20261206_rev5b88a673.json`): of 129 persistent lines, 6 are present at a matched venue, 32 absent at every matched venue, 13 absent where a matched control exists, and 78 have no usable matched control.

## 3. Which lines does each Admiral Way run see? (`edmonds_lines.py`)
Results: `admiral_lines_20261206_rev5b88a673.json`. Qualified lines (observed, persistent in the run, RF-fixed) per run: **12 (327 mm rack), 16 (327 mm plate), 13 (173 mm) and 9 (538 mm)**, far fewer than at 8431 244th St SW (56, 18 and 42).
- **Four lines are seen in all four runs:** 403.200 MHz (the instrument line; 29.7 to 33.3 dB over the floor), 446.400 and 468.992 MHz (both load present; 14 to 16.5 and 10.6 to 14.9 dB) and 454.050 MHz (15 to 23 dB, load absent). The three instrument or load-present lines barely change with length or mount.
- Median SNR of the lines shared by all four: 19.6 dB (173 mm), 16.4 (538 mm), 15.0 (327 mm rack) and 14.9 (327 mm plate). The pairs seen by only some runs are few (1 to 5 lines each).
- **The 538 mm run has the lowest floor and the fewest qualified lines**, and the 327 mm plate run the most lines at a higher floor. A lower floor does not reveal more lines here; the cause is not identified.

## 4. Excess spectrum of the four runs over the partial baseline (`excess_spectrum.py`)
Results: `excess_spectrum_{admiral327mm,admiral327mm_mount2,admiral173mm,admiral538mm}_20261206_rev5b88a673.json`. Only visits at tunings 0 to 16 have a baseline counterpart (51 per run), so this covers 401 to 417 MHz only. Median excess over the load-fitted level of the same tuning: **+6.5 dB (327 mm rack), +5.6 dB (327 mm plate), +5.7 dB (173 mm), +4.1 dB (538 mm)**; the 90th percentile is +7.9, +6.8, +7.1 and +5.5 dB; the median number of narrow lines per visit is 0 in all four. The gate-passed visits sit at +5.1, +5.6, +5.5 and +4.1 dB and the failed ones at +7.1, +6.0, +5.8 and +5.1 dB.

## What this does not show
- Nothing here separates length from time: the four Admiral runs, and the three at 8431 244th St SW, are in time order and their floor and line counts follow that order as well as the length. A second 173 mm run after the 538 mm one has not been taken.
- The baseline at Admiral Way is incomplete and covers 401 to 417 MHz; the excess above 417 MHz is not measured there.
- The four Admiral runs are one venue on one day and are not independent; the run-level counts still count them separately and are reported next to the venue-day result.
- No catalogue entry, classification or origin claim.
