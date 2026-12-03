# §5.21 antenna-on observation with a 173 mm antenna: 13601 Highway 99, Everett (2026-12-02)

Evidence record of the first run of an antenna-length comparison. It changes no frozen file, test or behaviour. Everything about the venue, the antenna and the 50 ohm load is the owner's statement and was not verified.

## What ran
- Run `521-ANTENNA-ON-173MM-HWY99-20261202` by `rf_antenna_on_run.py` (run-path files unchanged), 2026-12-02 from 21:49:36 to 21:57:08 PST, at 13601 Highway 99, Everett, WA 98204 (`site_key` `hwy99`), antenna connected, gain 29.0 dB, receiver SN 71874552 (E4000), rtl_tcp on 127.0.0.1:1234 at 2,048,000 S/s, started fresh by the launch script (the leftover `rtl_tcp` of the baseline capture was stopped by PID first). It is the same address, seed and 192-visit schedule as `521-ANTENNA-ON-HWY99-20261202` (538 mm, 20:54 to 21:02 PST, `docs/521_ANTENNA_ON_HWY99_20261202_EVIDENCE.md`), taken about 47 minutes after that run ended.
- Antenna: the owner states 173 mm (a quarter-wave at about 433 MHz); the 50 ohm load was off (not fitted). Both are owner statements recorded in the launch authorization's `operator_statements`. The confirmed declaration's antenna note says length and placement not stated, and **the placement (on a ground plane, hand-held or clamped) is not recorded for this run or for the 538 mm run**.
- Authorization chain: frozen declaration sha256 `94b86ebe...2d795c`; run declaration digest `bf6c342526513ebd27e9c7cd25dc8153b122952fe1a5231a3f5f37709e81a016`, which matches the canonical digest of the owner-edited declaration and was verified by `verify_launch_authorization` before launch; launch authorization sha256 `20d41366...7c60bee` (`20d413662d4c3365e13081bd7ed6236b123365cff53cfcaacc1b7ddad7c60bee`), status AUTHORIZED on the owner's own confirmation naming that digest and stating the antenna length and the load state (recorded verbatim). The confirmation did not restate the venue; the venue is the declaration's site. The declaration was an owner edit of an earlier one (new run id and output directory; same site, seed and schedule) and was copied unchanged to a new file before the run. First attempt succeeded.
- Evidence class `ANTENNA_ON_OBSERVATION_ONLY`: no catalogue entries, classifications or promotions. No load-fitted baseline was taken after this run; `hwy99_load_20261202` (21:08 to 21:12 PST, between the two runs, floor -0.09/-0.11 dB from the pooled reference) is the only baseline for both.

## Result
| measure | 173 mm | 538 mm (same address, same day) |
|---|---|---|
| visits acquired / refused | 192 / 0 | 192 / 0 |
| visits passing the frozen visit gate | **19 / 192** | 97 / 192 |
| tunings scored | **0 / 64** | 21 / 64 |
| clipping above the limit | 91 visits (at most 0.0091%; median of those 0.0039%) | 78 visits (at most 0.0045%; median 0.0019%) |
| `CANARY_BELOW_MIN_EXCESS` / `CANARY_NOT_DETECTED` | 75 / 74 | 36 / 11 |
| visits with both canary sides detected | 118; weaker side 10.0 / 10.8 / 12.9 dB | 181; 10.1 / 11.7 / 14.1 dB |
| sample std, median over all 192 windows (first 4 MiB) | 1.96 LSB | 1.52 LSB |
| candidates per visit (median) | 660 | 430 |
| lower band / upper band passed | 17 of 111 / 2 of 81 | 83 of 111 / 14 of 81 |

Paired by visit position (the schedules are identical, so each visit has the same LO in both runs): 17 visits passed in both, **80 only at 538 mm**, 2 only at 173 mm, 93 in neither. The window sample std is higher at 173 mm in 98% of the visits (median ratio 1.26; lower band 1.29 against 1.60 LSB, upper band 1.79 against 2.25), and the weaker canary side is lower at 173 mm in 85% of 112 paired visits (median -1.0 dB). 69 visits are above the clipping limit in both runs. Tunings by visits passed (3 / 2 / 1 / 0): 0 / 3 / 13 / 48. No step in time (8 passed in the first 96 visits, 11 in the last 96).

## What this means
- The shorter antenna did **not** reduce the power at this address; it raised it in nearly every visit, and the gate result is much worse. That is the opposite of the expectation that a shorter antenna picks up less. The receiver was in its normal state at the baseline taken 38 to 41 minutes earlier, but no baseline was taken after this run.
- Length is not the only thing that changed between the two runs. The placement was not recorded, the runs are 47 minutes apart (late evening), and nothing else was controlled; so one pair of runs cannot attribute the difference to the antenna length. It is one comparison, not a finding.
- The persistence pass and the excess-spectrum comparison against the load-fitted set have not been run on this run.

## Evidence
- Published in the dataset `bgilbert1984/scythe-uhf-rtl-sdr-evidence` as `data/runs/run_20261202_hwy99_173mm/` (commit `47d84a864a64cc68e3cc0dc064214eb34f97fe8b`; remote `SHA256SUMS` equal to the local one, 15 files re-downloaded and matched): 192 spool windows, journal, observation document, schedule, declaration, run declaration, launch authorization, run log and manifest.
- Local directory: `~/s521_runs/antenna_on_173mm_hwy99_20261202` (1.6 GB). No `tar | zstd` archive and no off-host copy has been made.
- In this repo (`scripts/s521_antenna_on_run/`): `observation_run_20261202_hwy99_173mm_visits.json` (per-visit gate results, same shape as the other runs' files).
