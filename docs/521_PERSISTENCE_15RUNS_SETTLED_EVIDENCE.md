# §5.21 persistence pass on the settled part of each window: the 15-run rerun (2026-12-02)

Evidence record and results. It changes no frozen file, test or behaviour. The detector, classes and control rule are those of `docs/521_PERSISTENCE_SETTLED_EVIDENCE.md`; a control state is recorded next to a class and never changes it or confirms an origin. The evidence class stays observation-only.

## What was done
Rerun on dedirock from the verified mirror, pinned to dataset revision `3f43bca11139f069715b7200b9623660652984cf` (3,880 files checked against `SHA256SUMS`, 0 mismatches, 0 missing), with `persistence_pass.py detect --settled` (script hash `072920aa...`, the version merged in #531; the script is unchanged).
15 antenna-on runs (2,880 windows) and 18 load-fitted sets at 29.0 dB (766 captures), both in settled mode. The two new runs are 19401 Alderwood Mall Pkwy (120 line detections) and 11817 Harbour Pointe Blvd (474); the two new control sets are `lynn19401_load_20261201` and `muk11817_load_20261202` (88 captures each, 0 line detections in either).
Results: `scripts/s521_persistence/results_settled_20261202_rev3f43bca1.json`. Compared with the 13-run settled results (`results_settled_20261201_revf1e18ed2.json`, same code, revision `f1e18ed2`).

Windows: onset found in 1,295 of the 2,880 antenna-on windows (median slice 36, 90th percentile 68); 81 windows excluded as too short once settled (10 of them at 19401; 0 at 11817). The 19401 run also lost its 60 clipped windows under the existing clipping rule, so 129 of its 192 windows are used. In the load-fitted sets onset was found in 99 of 768 captures (median slice 4) and 2 were excluded.

## Results
| | 13 runs (settled) | 15 runs (settled) |
|---|---|---|
| distinct RF-fixed frequencies | 332 | 375 |
| persistent (more than one run) | 52 | 63 |
| persistent, load absent | 44 | 49 |
| persistent, load present | 4 | 8 |
| persistent, load unobserved | 4 | 5 |
| persistent, load ambiguous | 0 | 1 |

- **No persistent line was lost.** All 52 persistent frequencies of the 13-run result are still persistent. 11 are new, and 4 changed class or control state because a new run or control set observes them: 404.993 MHz (site-local to multi-site), 442.486 MHz (site-local to multi-run single-site), and 447.835 and 448.6225 MHz (load unobserved to load absent).
- **Load-present persistent lines are now eight:** 403.200, 417.600, 422.400 and 446.400 MHz (unchanged) and four new ones: 411.392, 444.2885, 452.608 and **464.896 MHz**. 464.896 MHz, the earlier single-run receiver-side candidate, is now seen with the antenna at two venues (304 Lincoln Ave and 11817 Harbour Pointe Blvd) and with the load in 6 of 6 captures (median 12.1 dB); 452.608 MHz is seen at three venues and in 7 of 7 load captures; 444.2885 MHz at two venues and in 41 of 48.
  Three of the four new ones hold without the 19401 load set; **411.392 MHz does not**: it is seen with the load in 2 of 3 captures (median 6.3 dB) and becomes load unobserved without `lynn19401_load_20261201`, so it is weak evidence.
- **The two new runs differ much.** 11817 Harbour Pointe Blvd contributes 57 RF-fixed persistent lines (all 192 windows used, a healthy baseline) and is the second venue for four of the eight load-present lines; 19401 Alderwood Mall Pkwy contributes 7 (clipping, raised load-fitted floor).
- Single-run lines present with the load: 415.488, 444.416, 448.384, 448.512, 451.200 and 456.704 MHz.
- Other new persistent lines (419.989, 436.096, 439.088, 455.9885, 455.9985, 467.993, 468.992 MHz) are load absent, ambiguous or unobserved and are seen in 2 runs each.

## Limits
- The 19401 load-fitted set has a raised floor (+1.24 dB lower band, +3.16 dB upper), so it can show a line present with the load because of venue energy and not the receiver. It is the only reason 411.392 MHz counts as load present here, and the leakage caveat from `docs/521_PERSISTENCE_13RUNS_CONTROLS_EVIDENCE.md` applies to it.
- The controls rule counts all 18 sets together; a venue-matched control (only the load set taken at the same venue as the run) was not applied.
- The onset rule judges settling by strong lines only; windows without them are measured whole.
- No catalogue entry, classification or origin claim.
