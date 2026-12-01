# §5.21 antenna-on observation: 304 Lincoln Ave, Mukilteo (2026-11-29)

Evidence record. It changes no frozen file, test or behaviour. Everything about the venue, the antenna and the 50 ohm load is the owner's statement and was not verified.

## What ran
- Run `521-ANTENNA-ON-304_Lincoln_Ave_20261129` by `rf_antenna_on_run.py` (the run-path files `rf_antenna_on_run.py`, `rf_spur_catalogue_sequencer.py`, `rf_canary_gate.py` and `rf_antenna_on_declaration.py` are unchanged since the Harbour Pointe R2 run),
  2026-11-29 from 15:16:08 to 15:23:40 PST, at 304 Lincoln Ave, Mukilteo, WA 98275 (a different address from the other Mukilteo captures), antenna connected, gain 29.0 dB, receiver SN 71874552 (E4000),
  rtl_tcp on 127.0.0.1:1234 at 2,048,000 S/s, started fresh by the launch script.
- Antenna: the owner states 582 mm. The length is not in the confirmed run declaration, whose antenna note says "length and placement not stated"; it is recorded in the launch authorization's `operator_statements` only. The antenna's placement (on a ground plane or hand-held) was not stated and is not recorded.
  The 50 ohm load was off, i.e. not fitted (owner statement).
- Authorization chain: frozen declaration sha256 `94b86ebe...2d795c`; run declaration digest `625668e7403fd2d52da60e969bce789afe1089ebfb58d551b906b3f68022fb23`, computed by the owner and verified against the declaration file before anything was recorded;
  launch authorization file sha256 `383757a399f0215e5e912c1bb0650db5ebf24285a0a9b06845fb7b4c5c59e8a3`, status AUTHORIZED on the owner's own confirmation naming that digest, the venue, the antenna length and the load state (recorded verbatim in the file).
  The declaration was an owner edit of an earlier one (new run id, site and output directory; same seed and so the same 192-visit schedule) and was copied unchanged to a new file before the run.
- Evidence class `ANTENNA_ON_OBSERVATION_ONLY`: no catalogue entries, classifications or promotions.
- The first launch attempt stopped itself before any window was acquired because the previous `rtl_tcp` had not exited within the script's wait (the wait was then lengthened); the run started on the second launch and no visit was retried.

## Result
| measure | value |
|---|---|
| visits acquired / refused | 192 / 0 (every visit on its first attempt) |
| visits passing the frozen visit gate | 192 / 192 |
| tunings scored (all 3 visits pass) | 64 / 64 |
| refusals | none |
| visits with both sides detected | 192; weaker-side excess 14.4 / 16.6 / 18.0 dB (min / median / max) |
| weakest passing visit | 14.4 dB (median of passing visits 16.6 dB) |
| clipping | none above the limit; the largest value is 0.0% |
| sample std (first 4 MiB of each window) | 0.68 / 0.75 / 1.10 LSB (min / median / max) |
| candidates per visit | median 1348.5 |

## Structure
The pass rate is 16 of 16 in every block of 16 visits, in both halves and in both bands (lower band 100/100, upper band 92/92); there is nothing to compare across time or band. The windows are not periodic (the lag-184 match is 0.39 median, which the low sample std explains: few distinct values).

## How quiet it was, and a check that the antenna was receiving
This is the quietest antenna-on run in the dataset. The weaker-side excess (16.6 dB median) and the sample std (0.75 LSB median) are at the level of the load-fitted baselines, which read 15.9-16.9 dB and 0.74-0.83 LSB (the other 192/192 runs read 14.2, 15.8 and 15.9 dB). At the 24 visits that fall on the eight standard tunings, the run's floor
(the median of the averaged 4096-point power spectrum, the method used for the load-fitted sets) is +0.32 dB from the pooled load-fitted reference (minimum -1.06, maximum +2.55). That is close to the receiver's own floor, so little external power reached the receiver.

Because that is also what a load-fitted run looks like, the run was checked for lines that only exist when an antenna is connected. 452.050 MHz (absent with the load fitted, PR #525) was detected in 2 of the 3 visits that can observe it and 464.906 MHz (also absent with the load) in 1 of 3. The receiver's own comb lines were detected as usual: 403.200 MHz in 9 of 9 observing visits and 432.000 and 460.800 MHz
in 2 of 2 each. So the antenna was connected and receiving, the owner's Load-Off statement is consistent with the data, and the site was simply quiet. The run contains 97 line detections in total, a low number (the other runs range from 40 to 1,218).

## What is not shown
- **Update (2026-11-30): a load-fitted baseline was taken at this venue about 40 minutes after the run** (`muk304_load_20261129`, gate 32/32, floor -0.07/-0.09 dB from the pooled reference, sample std 0.75 LSB, as in this run); see `docs/521_ANTENNA_ON_ALDERWOOD18606_20261130_EVIDENCE.md`. It confirms the receiver was healthy and this run was within about 0.4 dB of the receiver's own floor.
- The antenna's placement is not recorded, and the 582 mm length is the owner's statement. The quiet result is for this antenna in whatever placement was used and says nothing about other setups.
- This record does not explain why this site is quieter than the others.

## What this means for the frozen scope
- The gate and the every-visit tuning gate passed everything, and the run finished with an honest observation document. Nothing about the freeze needs to change on this evidence.
- Yield in visits passed by venue so far: 192 at 304 Lincoln Ave (this run), 12502 Mukilteo Speedway (11-18), Highway 99 (11-19 and 11-27), then 165 and 161 (Highway 99), 162 (4323 196th St SW), 113, 73, 60, 31 and 0.

## Evidence
- Published in the dataset `bgilbert1984/scythe-uhf-rtl-sdr-evidence` as `data/runs/run_20261129_muk304/` (commit `ca5fadd20514532066b3323b935f6b895100c32c`): the 192 spool windows, journal, observation document, schedule, declaration, run declaration,
  launch authorization, run log and a manifest. The 192 spool hashes were checked against the journal before upload and 10 files were re-downloaded and matched `SHA256SUMS`.
- The local run directory (`~/s521_runs/antenna_on_304_Lincoln_Ave_20261129`, 1.6 GB) was deleted on 2026-11-30 at the owner's request after the dataset copy was verified file by file on dedirock (3,057 files in the mirror, 0 mismatches against `SHA256SUMS`); the dataset is now the only full copy besides the dedirock mirror. No `tar | zstd` archive was made.
- In this repo (`scripts/s521_antenna_on_run/`): `observation_run_20261129_muk304_visits.json` (per-visit gate results, same shape as the other runs' files).
