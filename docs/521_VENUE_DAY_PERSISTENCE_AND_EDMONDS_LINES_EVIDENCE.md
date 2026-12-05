# §5.21 persistence on 20 runs, the venue-day rule, and which lines each antenna length sees at Edmonds (2026-12-05)

Evidence record and results. It changes no frozen file, test or behaviour: the persistence code is unchanged (`persistence_pass.py` hash `072920aa...`) and two new analysis scripts read its detection documents. The evidence class stays observation-only; no catalogue entry, classification or origin claim.
Dataset revision `079427d763d3582985ca361c08801d461f3e88a7` (mirror on dedirock verified: 5,066 files, 0 mismatches, 0 missing). The 456 Admiral Way run of the same day was taken after this revision and is not included.

## 1. Persistence pass, settled windows, 20 runs and 20 load-fitted sets
Detection documents recomputed at this revision (`detect --settled`): 20 antenna-on runs (3,840 windows) and 20 load-fitted sets (942 captures). The new runs are the three 8431 244th St SW (Edmonds) runs of 2026-12-05 (173, 538 and 345 mm) and the new control set is `edmonds8431_load_20261205`. Results: `results_settled_20261205_rev079427d7.json`, compared with the 17-run results of `docs/521_PERSISTENCE_17RUNS_AND_CROSS_VENUE_EXCESS_EVIDENCE.md`.

| | 17 runs | 20 runs |
|---|---|---|
| distinct RF-fixed frequencies | 404 | 451 |
| persistent (more than one run) | 85 | 122 |
| persistent, load absent / present / ambiguous | 74 / 9 / 2 | 109 / 10 / 3 |

- **No persistent line was lost; 37 are new, and 28 of the 37 are detected only by the Edmonds runs** (each by at least two of the three). That is the three same-venue same-day runs counting as three observations; 9 of the 37 also involve an older run. 35 of the 37 are load absent.
- **Load-present persistent lines are ten:** the nine of the 17-run result (403.200, 417.600, 422.3995, 436.096, 444.2885, 446.400, 452.608, 464.896 and 468.992 MHz) plus **451.200 MHz**.

## 2. The venue-day rule (`venue_day.py`)
Each (venue, date) is merged into one pseudo-run whose visits are the visits of all its runs, and the pass's own classifier and control rule are applied. 20 runs become 17 venue-days: Edmonds on 2026-12-05 (three runs) and Highway 99 on 2026-12-02 (two). Results: `venue_day_20261205_rev079427d7.json`.
- **Persistent lines fall from 122 to 72.** 53 run-level persistent lines are not persistent at the venue-day level: 47 of them had exactly two detecting runs, and in 28 the only detecting site is Edmonds and in 15 Highway 99; they were persistent only because a same-day pair or trio counted as several runs. **430.074 MHz** (persistent at Highway 99 in the 538 mm and 173 mm runs of 2026-12-02) is one of them and is not persistent at the venue-day level.
- **Three lines appear only at the venue-day level:** 432.000 and 460.800 MHz (both reference-harmonic candidates, load present, seen at Edmonds) and 445.2285 MHz (Highway 99, load absent). The first two are the frequencies the three-visit minimum had hidden in earlier results: pooling the visits of a venue-day lets them qualify.
- At the venue-day level 59 persistent lines are load absent, 11 load present and 2 ambiguous. The earlier persistent receiver-side lines remain: 444.2885, 452.608 and 464.896 MHz stay multi-site and load present, and 403.200 MHz stays consistent with internal mixing (17 venue-days).
- The venue-day rule is stricter than the run-level one and not necessarily better: lines that are present in only one of two same-day runs (for example because of a different antenna) can fall below the 60% persistence of the merged visits. It is reported next to the run-level result and replaces nothing.
- Venue-matched controls recomputed with the new baselines (`venue_controls_20261205_rev079427d7.json`): of 122 persistent lines, 4 present and 32 absent at every matched venue, 12 absent where a matched control exists, 74 with no usable matched control.

## 3. Which lines does each antenna length see at Edmonds? (`edmonds_lines.py`)
For the three runs (same address, seed and schedule; 173 mm at 08:39, 538 mm at 09:01, 345 mm at 12:11 PST), each run's qualified lines (observed, persistent in the run, RF-fixed) were grouped across the runs. Results: `edmonds_lines_20261205_rev079427d7.json`.

| lengths that see the line | clusters |
|---|---|
| all three | 8 |
| 173 mm and 538 mm only | 29 |
| 173 mm only / 538 mm only / 345 mm only | 17 / 5 / 8 |
| 173 mm and 345 mm only | 1 |

Qualified lines per run: 56 (173 mm), 18 (345 mm), 42 (538 mm). The 8 lines seen at every length include 403.200 MHz (the instrument line, 31.7, 36.6 and 31.7 dB) and 454.056, 445.058, 449.993 and 442.493 MHz.
- **The 173 mm and 538 mm runs agree closely and the 345 mm run does not.** The two share 37 of their lines (29 + 8), at the same SNR (13.5 and 13.6 dB median over the floor on the 29 they share alone), although the antenna is three times longer; the 345 mm run shares only 9 of them and sees few lines of its own. The 345 mm run was taken three hours after the other two (12:11 against 08:39 and 09:01), so the difference between it and the other two is as consistent with a change at the venue over the morning (transmitters that were on at 08:39 and 09:01 and off at 12:11) as with the length. **This does not support a simple effect of antenna length on which lines are seen**; separating time from length needs a repeat of 538 mm (or 173 mm) after the 345 mm run, not yet taken.
- It also adds to the earlier reading of the excess spectrum: the 173 mm run's higher floor (+2.8 dB) is not matched by higher line SNR relative to 538 mm.

## Limits
- The venue-day rule treats runs of one venue and day as one observation, whether or not the antenna differed between them.
- The three Edmonds runs and the two Highway 99 runs are not independent of each other; the run-level counts above still count them separately and are reported for comparison.
- The comparison of lengths rests on one venue, one morning, and three runs 3 hours apart in the case of 345 mm. The mount at 8431 244th St SW was recorded (steel junction box; plug-in LED unit and LED lights lit) and was the same for the three runs.
- No catalogue entry, classification or origin claim.
