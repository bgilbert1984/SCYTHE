# §5.21 persistence pass on the settled part of each window (2026-12-01)

Evidence record and results. The detector, thresholds, classes and control rule are unchanged; a new opt-in `detect --settled` mode measures each window only after its start-up transient (see the window start transient, `docs/521_LINE_DYNAMICS_EVIDENCE.md`). A control state is recorded next to a class and never changes it or confirms an origin. The evidence class stays observation-only.

## What was done
- `persistence_pass.py detect --settled`: per window, `line_dynamics.settle_onset` finds the slice at which the strong lines (at least 12 dB over the floor late in the window) reach half their late power and hold it for 5 slices; samples before it are dropped and the unchanged detector runs on the rest. A window with no strong lines to judge by is measured whole. A window with fewer than 30 settled 20 ms slices is **excluded** (recorded as `window_excluded`, not counted as covering or as a non-detection). Each visit records `onset_slice`; documents carry `window_mode` and classification refuses mixed modes. Default behaviour is unchanged. Three tests added (91 pass).
- Rerun on dedirock from the verified mirror at dataset revision `f1e18ed253fb78662504ee9462690b0837098e97`: the 13 antenna-on runs (2,496 windows) and the 16 load-fitted sets (592 captures), both in settled mode. Results: `scripts/s521_persistence/results_settled_20261201_revf1e18ed2.json` (script hash `072920aa...`). Compared with `results_with_load_controls_20261130_revf1e18ed2.json` (whole windows, same revision).

## Windows
Antenna-on: onset found in 1,134 of 2,496 windows (median slice 37, 0.74 s; 90th percentile 68; maximum 96); the rest have no strong lines to judge by and are measured whole. 71 windows are excluded as too short once settled; the largest shares are 29 in `run_20261128_lynn4323` and 15 in `run_20261130_alderwood18606` (the rest are 0 to 6 per run). Separately, the per-run "visits excluded" in the results JSON counts every skipped window, not only these: `run_20261126_sea6thave_r2` (41) and `run_20261128_lynn4323` (40) are low mainly because of clipping (38 and 11 clipped windows, already excluded in the whole-window pass) plus 3 and 29 settled-short windows. Load-fitted: onset found in 54 of 592 captures (median slice 4), none excluded.

## Results
| | whole window | settled |
|---|---|---|
| distinct RF-fixed frequencies | 187 | 332 |
| persistent (more than one run) | 38 | 52 |
| persistent, load absent | 35 | 44 |
| persistent, load present | 3 | 4 |
| persistent, not observable with the load | 0 | 4 |

- Load present: 403.200, 417.600, 422.400 and now **446.400 MHz** (4 of 4 load captures), all multiples of 9.6 or 14.4 MHz.
- Four old persistent lines (400.9065, 419.9915, 439.0775, 445.0665 MHz) fall back to a single run (still seen once, load absent).
- 18 frequencies become persistent, all load absent, load unobserved or 446.400 MHz; most are seen in only 2 to 4 runs and sit in the bands that were already dense (about 445 and 450 MHz). That more lines clear the persistence rule once the start-up part is removed is not evidence that they are new signals.
- 464.906 MHz stays persistent and load absent (0 of 4), now covered by 9 runs instead of 12. Single-run lines present with the load: 444.289 (35 of 42), 451.200 (4 of 4), 452.608 (3 of 3) and 464.896 MHz (4 of 4).
- Per-run RF-fixed persistent lines rise in every run (for example 12426 Mukilteo Speedway 89 to 145), as the transient no longer dilutes the averages.

## Limits
- The onset rule judges settling by strong lines only; windows without them are measured whole, so the two modes are not identical in how they treat quiet windows. The cause of the transient is still untested (tuner/PLL settling versus rtl_tcp/USB buffering).
- The load-fitted captures settle in a few slices, so controls are barely affected.
- The leakage caveat near 445 MHz from the 13-run record still applies.
- No catalogue entry, classification or origin claim.
