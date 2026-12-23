# §5.21 antenna-on observation with a 127 mm antenna: 3717 Harbour Pointe Blvd SW, Mukilteo (2026-12-22)

Evidence record of one antenna-on run at a new address. It changes no frozen file, test or behaviour. Everything about the venue, the antenna and the 50 ohm load is the owner's statement and was not verified here.

## What ran
- Run `521-ANTENNA-ON-127mm-3717-Harbour-Pointe-Blvd-SW-20261222` by `rf_antenna_on_run.py` (run-path files unchanged), 2026-12-22, started **17:58:07 PST** (launcher clock), windows spooled 17:58:10 to 18:05:38 PST, at 3717 Harbour Pointe Blvd SW, Mukilteo, antenna connected, 127 mm as the owner stated. The address is exactly as the owner gave it (no ZIP was supplied and none was added).
- Antenna and load: the owner's confirmation read "5.21 Run Authorized > Load-Off > Antenna-On at 127 mm", followed by the run digest. The declaration's own antenna note says only that the antenna is connected and that length and placement were not stated; the 127 mm is the owner's statement. The run is an antenna-on run, so the 50 ohm load was off by definition. **No load-fitted baseline was taken at this address.**
- Authorization chain: frozen declaration sha256 `94b86ebe99f88c4963d62553516d02af92703f2c4e33af36a56d9dfb032d795c`; run declaration digest `3fa221ad48fb0a8feee79fa024aaa763e428c5e45b09536ea52e153b46e8bc8f` (computed by the owner's own command over `run_declaration_r4b.json` with `run_id`, `site` and `output_dir` changed and `launch_authorization` removed; recomputed independently before the run); launch authorization `launch_authorization_r5.json` (sha256 `bfaa3151c90e801de9620f7ffca2d853c3fe7347eeaa8e635f8893353021982c`), no time window (none is required, owner 2026-11-17). Gain 29.0 dB, mode `OBSERVATION_ONLY`, same seed and 192-visit schedule as every earlier run.
- **One launch.** The preflight (`run_antenna_on_127mm_r5.sh --check`) passed first; the run was started once and was not repeated. The launcher is new in this run: it checks the authorization with the run's own verification code before touching anything, refuses to kill an existing `rtl_tcp`, requires an empty output directory, and stops only the `rtl_tcp` it started. The 26 earlier launchers were retired the same day (renamed `*.retired-20261222`), because several still carried an `AUTHORIZED` authorization with no window.
- At the end the launcher sent `rtl_tcp` (pid 61935, the one it started) a stop signal and it did **not exit within 10 seconds**; the launcher did not force it, restarted the orchestrator, and exited 0. That `rtl_tcp` was still running afterwards. It does not affect the run, which had finished.
- Evidence class `ANTENNA_ON_OBSERVATION_ONLY`: no catalogue entries, classifications or promotions.

## Result
| measure | 127 mm, 3717 Harbour Pointe Blvd SW |
|---|---|
| visits acquired / refused | 192 / 0 |
| visits passing the frozen visit gate | **61 / 192** |
| tunings scored | **5 / 64** |
| gate failures (a visit can have more than one reason) | 82 canary below the minimum excess, 49 canary not detected on at least one side, 4 above the clipping limit |
| clipping | 4 visits above the limit, maximum 0.0033 % |
| weaker-side canary excess, median (min to max), 143 visits with both sides detected | 10.9 dB (10.0 to 19.7) |
| sample std, median over the 192 windows | 1.53 LSB; 29 windows exceed 2 LSB (maximum 9.25 over the first 2,000,000 samples of any window) |
| candidates per visit, median | 591.5 (first 96) / 577.0 (last 96) |
| lower band / upper band passed | 27 of 100 / 34 of 92 |
| first half / second half pass rate | 25 of 96 (0.26) / 36 of 96 (0.38) |

For comparison, the same antenna length at 12811 4th Ave W, Everett (2026-12-19): 9 / 192 passed, 0 / 64 tunings scored, 157 visits with the canary not detected on at least one side. The 538 mm runs at other addresses passed 185 to 192 of 192 (for example 187 / 192 at 1116 Hewitt Ave). Different antenna lengths and different addresses differ in more than one way; this table does not separate them.

## What this means
- **It is one run at one new address.** It shows the receiver, the launcher and the frozen gate worked normally on a fresh `rtl_tcp` with 0 visits refused. It does not by itself support a statement about the receiver or the venue: a low pass count means the canary lines were weak or undetected at this antenna length and address, not that the data are invalid.
- The receiver's own state at this address was **not measured**. The persistence pass, the line dynamics and the excess spectrum have not been run on this run, and by the standing rule (owner, 2026-12-08) new runs are published and recorded but not analysed on dedirock until the owner says so.
- The first-half and second-half pass rates differ (0.26 and 0.38) and the analysis script's changepoint search finds nothing of note (0.32 before and after visit 167); with 192 visits that difference was not tested.

## Evidence
- Published in the dataset `bgilbert1984/scythe-uhf-rtl-sdr-evidence` as `data/runs/run_20261222_muk3717_127mm/` (commit `1da416ff5cbe5b9df8d21d303ca71ffc4d50ff74`): 192 spool windows (each 8,388,608 bytes), journal, observation document, schedule, declaration, run declaration, launch authorization, run log and manifest (200 files in the run directory). The remote holds 200 files in the run directory; the LFS sha256 of all 192 windows equals the local manifest, and 15 files (all 7 documents and 8 windows) were re-downloaded at that revision and matched. The dataset README, `metadata/captures.parquet` (7,587 to 7,779 rows), `metadata/sets.parquet` (74 to 75) and `SHA256SUMS` were updated in the same commit.
- Local directory: `~/s521_runs/ANTENNA-ON-127mm-3717-Harbour-Pointe-Blvd-SW-20261222` (1.6 GB). No `tar | zstd` archive and no off-host copy other than the dataset has been made.
- In this repo (`scripts/s521_antenna_on_run/`): `observation_run_20261222_muk3717_127mm_visits.json` (per-visit gate results, same shape as the other runs' files; the same projection reproduces `observation_run_20261212_hewitt538mm_visits.json` byte for byte from that run's observation document).
