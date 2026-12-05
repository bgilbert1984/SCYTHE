# §5.21 persistence pass on 17 runs, venue-matched controls, and the cross-venue excess table (2026-12-04)

Evidence record and results. It changes no frozen file, test or behaviour: the persistence code is unchanged (`persistence_pass.py` hash `072920aa...`, the version merged in #531) and `venue_controls.py` and `excess_spectrum.py` are the scripts merged in #535. The evidence class stays observation-only; no catalogue entry, classification or origin claim.
Dataset revision `47d84a864a64cc68e3cc0dc064214eb34f97fe8b` (mirror on dedirock verified: 4,373 files, 0 mismatches, 0 missing).

## 1. Persistence pass, settled windows, 17 runs and 19 load-fitted sets
Detection documents recomputed at the new revision (the old ones are pinned to `3f43bca1`): 17 antenna-on runs (3,264 windows) and 19 load-fitted sets at 29.0 dB (854 captures), both with `detect --settled`. The new runs are the two Highway 99 runs of 2026-12-02 (538 mm and 173 mm) and the new control set is `hwy99_load_20261202`. Results: `results_settled_20261204_rev47d84a86.json`. Compared with the 15-run settled results (`results_settled_20261202_rev3f43bca1.json`).

| | 15 runs | 17 runs |
|---|---|---|
| distinct RF-fixed frequencies | 375 | 404 |
| persistent (more than one run) | 63 | 85 |
| persistent, load absent | 49 | 74 |
| persistent, load present | 8 | 9 |
| persistent, load ambiguous | 1 | 2 |
| persistent, load unobserved | 5 | 0 |

- **No persistent line was lost.** 22 are new, and the control state of 6 frequencies changed because the new load set observes them.
- **The two new runs are one venue on one day, so they are not independent.** Of the 22 new persistent lines, 15 are persistent only because both the 538 mm and the 173 mm run detect them; the other 7 add one older run (11-19 or 11-26 Highway 99, or 4323 196th St SW). All 22 are load absent and all but 4 are seen at Highway 99 alone (the 4 also at 4323 196th St SW), so they say little beyond "present at Highway 99 on 2026-12-02". Counting the pair as two runs inflates the persistence of lines at that venue. A rule that counted a venue-day once would give a different picture; it was not applied.
- **Across the length change:** of the persistent lines detected in either run of the new pair, 18 are detected in both, 2 only at 538 mm and 8 only at 173 mm. The new runs have 31 (538 mm) and 29 (173 mm) RF-fixed persistent lines.
- **Windows used:** the clipping rule (limit 0.001%) excludes 78 windows of the 538 mm run and 91 of the 173 mm run, so only 114 and 101 of their 192 windows enter the pass.
- **Load-present persistent lines are nine:** 403.200, 417.600, 422.3995, 444.2885, 446.400, 452.608 and 464.896 MHz as before, plus **436.096 and 468.992 MHz**, which were load unobserved and are now observed. **411.392 MHz moved from load present to load ambiguous**: the new `hwy99_load_20261202` set observes it absent, which confirms that it was weak evidence (2 of 3 captures at 6.3 dB, resting on the raised-floor 19401 set).
- 430.074 MHz (not the earlier 430.080 MHz candidate; 6 kHz apart) is persistent at Highway 99, detected at 3 of 5 covering visits in each of the two same-day runs (21.9 dB), load absent. It is not independent evidence.

## 2. Venue-matched controls (`venue_controls.py`)
Results: `venue_controls_20261204_rev47d84a86.json`. Of 85 persistent frequencies: **3 present at a matched venue, 18 absent at every matched venue, 12 absent where a matched control exists and untested elsewhere, 52 with no usable matched control.** Highway 99 now has six runs and six load-fitted sets, which is where most of the new absences come from. No matched control exists for Harbour Pointe, 6th Ave, 4323 196th St SW and 18606 Alderwood Mall Pkwy. The pooled rule calls six lines load present that have no usable matched control: 417.600, 436.096, 446.400, 452.608, 464.896 and 468.992 MHz (this does not contradict them).

## 3. Cross-venue excess table (`excess_spectrum.py`, standard tunings)
Each antenna-on run with a same-venue load-fitted baseline, reduced to its 24 visits at the 8 standard tunings (0, 8, ... 56): median excess over the load-fitted floor, the baseline used, and the gate result of those visits. Results: `cross_venue_excess_std8_20261204_rev47d84a86.json` and the per-run files in `excess_std8_20261204_rev47d84a86/` (the four runs with a full 64-tuning baseline are taken from their earlier results).

| run (venue, date) | median excess | lower / upper band | gate passed (of 24) | baseline |
|---|---|---|---|---|
| 304 Lincoln Ave, 11-29 | +0.15 dB | +0.2 / +0.0 | 24 | `muk304_load_20261129` |
| 12502 Mukilteo Speedway, 11-18 | +0.56 | +0.5 / +0.6 | 24 | `muk12502_load_20261128` |
| Highway 99, 11-27 | +0.60 | +0.4 / +0.8 | 24 | `hwy99_load_20261127` |
| Highway 99, 11-19 | +2.36 | +2.4 / +2.3 | 24 | `hwy99_load_20261119` |
| Highway 99, 11-24 (O'Finnigans) | +4.15 | +4.1 / +4.2 | 16 | `hwy99_load_20261127` |
| Highway 99, 11-26 | +4.39 | +4.3 / +4.4 | 22 | `hwy99_load_20261127` |
| 19401 Alderwood Mall Pkwy, 12-01 | +4.46 | +4.5 / +4.5 | 12 | `lynn19401_load_20261201` (raised floor) |
| Highway 99, 12-02, 538 mm | +4.95 | +5.1 / +4.8 | 10 | `hwy99_load_20261202` |
| 12502 Mukilteo Speedway, 11-17 | +5.04 | +5.2 / +4.9 | 11 | `muk12502_load_20261128` |
| 12426 Mukilteo Speedway, 11-18 | +5.59 | +8.7 / +5.2 | 11 | `muk12426_load_20261118` |
| Highway 99, 12-02, 173 mm | +6.59 | +6.7 / +6.5 | 3 | `hwy99_load_20261202` |
| 11817 Harbour Pointe Blvd, 12-02 | +7.23 | +9.2 / +5.0 | 6 | `muk11817_load_20261202` |
| 19200 44th Ave W, 11-28 | +7.34 | +7.3 / +7.4 | 6 | `lynn19200_load_20261128` |

- **The gate follows the broadband excess across venues.** Every run under +2.4 dB passed all 24 visits; every run over +4.9 dB passed 11 or fewer; the runs in between are mixed.
- **The excess varies a lot at one venue.** Highway 99 reads +0.6, +2.4, +4.2, +4.4, +5.0 and +6.6 dB across six runs, and 12502 Mukilteo Speedway +0.6 and +5.0 dB on two consecutive days. The +1.6 dB difference between the 538 mm and 173 mm runs is small against this day-to-day spread, which supports reading that pair as one comparison and not a result about antenna length.
- Highway 99 runs use the closest-in-time baseline (the 11-24, 11-26 and 11-27 runs share one set), and the baselines at the same venue differ by up to a few tenths of a dB.

## Limits
- The two new runs are the same venue on the same day; the persistence counts for lines at Highway 99 are inflated by that and no venue-day rule was applied.
- The venue-matched control is untestable for most lines (52 of 85).
- The excess table uses the 8 standard tunings only (24 visits per run); the four runs with a full 64-tuning baseline are reduced to the same 24 visits here. 4 runs have no same-venue baseline and are not in it.
- No catalogue entry, classification or origin claim.
