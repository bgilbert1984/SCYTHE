# §5.21 antenna-on observation with a 538 mm antenna: 3717 Harbour Pointe Blvd SW, Mukilteo (2026-12-22)

Evidence record of one antenna-on run, the second at this address on the same day (the first, with a 127 mm antenna, is `docs/521_ANTENNA_ON_MUK3717_127MM_20261222_EVIDENCE.md`). It changes no frozen file, test or behaviour of the run path. Everything about the venue, the antenna and the 50 ohm load is the owner's statement and was not verified here.

## What ran
- Run `521-ANTENNA-ON-538mm-3717-Harbour-Pointe-Blvd-SW-20261222` by `rf_antenna_on_run.py` (run-path files unchanged), 2026-12-22, started **18:23:25 PST** (launcher clock), finished 18:30:57 PST (windows spooled 18:23:28 to 18:30:57), at 3717 Harbour Pointe Blvd SW, Mukilteo, antenna connected, 538 mm as the owner stated. The address is exactly as the owner gave it.
- Antenna and load: the owner's confirmation read "5.21 Run Authorized > Antenna-On at 538 mm", followed by the run digest. It did not mention the load; an antenna-on run has the 50 ohm load off by definition. The declaration's antenna note says only that the antenna is connected and that length and placement were not stated. **No load-fitted baseline was taken at this address on this day.**
- Authorization chain: frozen declaration sha256 `94b86ebe99f88c4963d62553516d02af92703f2c4e33af36a56d9dfb032d795c`; run declaration digest `f323cbf5be69dcc4b0fcdb2be2798c96240b89e4b8f65df20cb4f72a704b8bca` (the owner rewrote `run_declaration_r5.json` at 18:17 PST for this run; the digest was recomputed independently, then the declaration was copied unchanged, apart from the authorization reference, to `run_declaration_r26.json` so the 127 mm run's `r5` files stay intact); launch authorization `launch_authorization_r26.json` (sha256 `a6b7d86696ff3e53ef7fdc62b8c6e34be27b1e1655bd054e2593627602bbbbc1`), no time window (none is required, owner 2026-11-17). Gain 29.0 dB, mode `OBSERVATION_ONLY`, same seed and 192-visit schedule as every earlier run.
- **Two launches.** Before the first, the preflight found the previous run's `rtl_tcp` (pid 61935) still running (it had not exited on a stop signal), and the launcher refuses to kill an existing `rtl_tcp`. The owner then explicitly authorized a SIGKILL of pid 61935 and the run. After the kill, the first launch (18:19 PST) started a fresh `rtl_tcp`, which logged `rtlsdr_demod_write_reg failed with -4` on opening the device; the run died at **visit 20 of 192** with `ConnectionResetError`, and the kernel log shows the XTR disconnecting from the USB bus (`vhci_hcd: disconnect device`). That is a stop condition of the authorization ("the device drops off the host ... re-attach and start a new run"), and the run was not retried until the XTR had been re-attached from Windows. The cause was not established; the SIGKILL of the previous `rtl_tcp` is the most likely trigger, since the registers failed on the first open after it. The 20 visits of that attempt are **not** part of this record or of the dataset set; the directory is kept locally as `ANTENNA-ON-538mm-3717-Harbour-Pointe-Blvd-SW-20261222_failed_attempt1`, with the failed launch's logs. The second launch (the one recorded here) ran to the end with 0 visits refused.
- At the end the launcher's stop signal did **not** make the `rtl_tcp` it started (pid 65459) exit within 10 seconds, as after the 127 mm run; the launcher did not force it and was still running it afterwards. It does not affect the run, which had finished. A SIGKILL is the step that preceded the failed first launch, so it was not repeated.
- Evidence class `ANTENNA_ON_OBSERVATION_ONLY`: no catalogue entries, classifications or promotions.

## Result
| measure | 538 mm, 3717 Harbour Pointe Blvd SW |
|---|---|
| visits acquired / refused | 192 / 0 |
| visits passing the frozen visit gate | **187 / 192** |
| tunings scored | **59 / 64** |
| gate failures | 4 canary below the minimum excess (positions 79, 125, 131, 186), 1 canary not detected (position 80) |
| clipping | none |
| weaker-side canary excess, median (min to max), 191 visits with both sides detected | 13.5 dB (10.3 to 21.0) |
| sample std, median over the 192 windows | 1.10 LSB; 13 windows exceed 2 LSB (maximum 3.26 over the first 2,000,000 samples of any window) |
| candidates per visit, median | 622.0 (first 96) / 607.0 (last 96) |
| lower band / upper band passed | 96 of 100 / 91 of 92 |
| first half / second half pass rate | 94 of 96 (0.98) / 93 of 96 (0.97) |

Same address, same day, same receiver, gain, seed and schedule, about 25 minutes apart:

| | 127 mm (set `run_20261222_muk3717_127mm`) | 538 mm (this run) |
|---|---|---|
| visits passed / tunings scored | 61 / 192, 5 / 64 | 187 / 192, 59 / 64 |
| weaker-side canary excess, median | 10.9 dB (143 visits) | 13.5 dB (191 visits) |
| sample std, median | 1.53 LSB (29 windows above 2) | 1.10 LSB (13 windows above 2) |

For other addresses: 538 mm at 1116 Hewitt Ave passed 187 / 192, at 456 Admiral Way 185 / 192; 127 mm at 12811 4th Ave W passed 9 / 192.

## What this means
- **One pair of runs at one address.** What the owner changed between the two runs, as stated, is the antenna length (127 mm, then 538 mm). Placement and mounting were not stated for either, and the time differs by about 25 minutes, so the table does not by itself show that length is the cause. It does show that at this address the frozen canary gate passes about 3 times as many visits and scores 12 times as many tunings with the 538 mm antenna than with the 127 mm one, in two runs.
- It also shows the receiver and the launcher worked normally on a fresh `rtl_tcp` after the device was re-attached; the first attempt's failure was a device-level event, not a result about the venue.
- The receiver's own state at this address was **not measured**. The persistence pass, the line dynamics and the excess spectrum have not been run on this run, and by the standing rule (owner, 2026-12-08) new runs are published and recorded but not analysed on dedirock until the owner says so.
- The pass rate before and after visit 181 (0.98 and 0.91, the analysis script's largest drop) rests on the last 11 visits; with 5 failures in total it is not evidence of a change during the run.

## Evidence
- Published in the dataset `bgilbert1984/scythe-uhf-rtl-sdr-evidence` as `data/runs/run_20261222_muk3717_538mm/` (commit `fe7500f8e0ba4c15631432d749e7044e47580f2d`): 192 spool windows (each 8,388,608 bytes), journal, observation document, schedule, declaration, run declaration, launch authorization, run log and manifest (200 files in the run directory). The remote holds 200 files in the run directory; the LFS sha256 of all 192 windows equals the local manifest, and 15 files (all 7 documents and 8 windows) were re-downloaded at that revision and matched. The dataset README, `metadata/captures.parquet` (7,779 to 7,971 rows), `metadata/sets.parquet` (75 to 76) and `SHA256SUMS` were updated in the same commit; the 127 mm set's 192 rows are unchanged.
- Local directory: `~/s521_runs/ANTENNA-ON-538mm-3717-Harbour-Pointe-Blvd-SW-20261222` (1.6 GB). No `tar | zstd` archive and no off-host copy other than the dataset has been made. The failed first attempt (20 visits) is kept beside it and is not published.
- In this repo (`scripts/s521_antenna_on_run/`): `observation_run_20261222_muk3717_538mm_visits.json` (per-visit gate results, same shape as the other runs' files). `hf_release_run.py` gained two options used for this release: `--same-site` (the run is at an address already in the dataset, so the address counts in the README are not incremented and the entry does not say "a new address") and `--load-note` (replaces the sentence about what the confirmation said of the load). Both default to the previous behaviour; the tool's `--selftest` still reproduces the published `run_20261214_hwy99_538mm` rows and manifest.
