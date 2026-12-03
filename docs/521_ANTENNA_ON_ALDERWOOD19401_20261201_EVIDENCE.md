# §5.21 antenna-on observation and load-fitted baseline: 19401 Alderwood Mall Pkwy, Lynnwood (2026-12-01)

Evidence record. It changes no frozen file, test or behaviour. Everything about the venue, the antenna and the 50 ohm load is the owner's statement and was not verified.

## Part 1. The antenna-on run
### What ran
- Run `521-ANTENNA-ON-19401-Alderwood-Mall-Pkwy-20261201` by `rf_antenna_on_run.py` (run-path files unchanged), 2026-12-01 from 18:30:15 to 18:37:48 PST, at 19401 Alderwood Mall Pkwy, Lynnwood, WA 98036 (a different address from the 18606 run the day before, so its `site_key` is `alderwood19401`), antenna connected, gain 29.0 dB, receiver SN 71874552 (E4000), rtl_tcp on 127.0.0.1:1234 at 2,048,000 S/s, started fresh by the launch script.
- Antenna: the owner states 538 mm; the 50 ohm load was off (not fitted). Both are owner statements recorded in the launch authorization's `operator_statements`; the confirmed declaration's antenna note says length and placement not stated, and the placement is not recorded.
- Authorization chain: frozen declaration sha256 `94b86ebe...2d795c`; run declaration digest `43cb3d65652f5cb0a4a219655a6a283831192249e0a67ec9c83273b359a8eb1e`, which matches the canonical digest of the owner-edited declaration and was verified by `verify_launch_authorization` before launch; launch authorization sha256 `1f7b2e1354b2f2dc20181e4b17b691c7409af0588777dc39a2fa80a315f92ba8`, status AUTHORIZED on the owner's own confirmation naming that digest, the venue, the antenna length and the load state (recorded verbatim). The declaration was an owner edit of an earlier one (new run id, site and output directory; same seed and schedule) and was copied unchanged to a new file before the run. First attempt succeeded.
- Evidence class `ANTENNA_ON_OBSERVATION_ONLY`: no catalogue entries, classifications or promotions.

### Result
| measure | value |
|---|---|
| visits acquired / refused | 192 / 0 |
| visits passing the frozen visit gate | 81 / 192 |
| tunings scored (all 3 visits pass) | 8 / 64 (tunings 5, 11, 12, 15, 20, 21, 24, 25) |
| refusals (reasons overlap) | 60 clipping above the limit, 45 `CANARY_BELOW_MIN_EXCESS`, 44 `CANARY_NOT_DETECTED` |
| by reason set | 81 none, 28 below-min only, 23 not-detected only, 22 clipping only, 21 not-detected + clipping, 17 below-min + clipping |
| clipping | 0.00 to 40.58% of samples; above 1% on the visits near 433 MHz (30.8%) and 463 MHz (40.6%), 0.01% or less elsewhere |
| visits with both canary sides detected | 148; weaker-side excess 10.0 / 11.5 / 21.3 dB (min / median / max) |
| weakest passing visit | 11.0 dB (median of passing visits 11.8 dB) |
| tunings by visits passed | 3 passed: 8; 2: 17; 1: 23; 0: 16 |
| sample std (every 4th window, first 4 MiB) | 1.17 / 1.43 / 4.97 LSB |
| candidates per visit | median 846 |
| lower band (LO under 440 MHz) / upper band | 58 of 111 / 23 of 81 |

No step in time (37 passed in the first 96 visits, 44 in the last 96; by blocks of 16: 0, 6, 4, 9, 8, 10, 8, 6, 6, 9, 9, 6).

## Part 2. The load-fitted baseline
`lynn19401_load_20261201` (canary set, 29.0 dB, E4000, started 18:41 PST, about 4 minutes after the run ended): the owner stated "Load-On > Antenna-Off > Venue is 19401 Alderwood Mall Pkwy". A load-fitted set has no digest and no launch authorization; the statement is recorded in the capture log's purpose. It has 88 captures: the 8 standard tunings at the 4 standard retune offsets (32 captures) and one capture at retune offset 0 for each of the other 56 schedule tunings, so every tuning of the run has a load-fitted counterpart.
- The frozen gate passed **88/88** with no clipping (0.00%) in any capture. Where the run clipped on 60 visits, the load-fitted receiver did not clip at any tuning. Weaker-side excess at the standard tunings 15.1 dB median (the other load sets are 16.5 to 16.8 dB).
- **The floor is not at the pooled reference.** On the 32 standard-tuning captures the floor is **+1.24 dB (lower band) and +3.16 dB (upper band)** from the pooled load-fitted reference, rising with frequency from +0.61 dB at tuning 0 to +3.93 dB at tuning 56 (the other load-fitted sets are within +-0.2 dB, except `hwy99_load_20261127` at +0.5 dB). Sample std is 0.95 LSB median (0.74 to 0.75 for the sets of the previous days). With the load fitted and the antenna off, energy still reaches the unshielded receiver at this venue.
  The cause is not identified. Strong local signals are one candidate (the antenna-on run clipped at 433 and 463 MHz), but no capture here separates that from a receiver change.

## What this means
- The gate behaved as designed: clipping and the lost canary lines are what a strong or raised floor does, and no visit was refused. The clipping did not appear in the load-fitted set, so the overload in the run came through the antenna side; the raised floor in the baseline shows the venue's energy also reaches the receiver without the antenna.
- For the persistence controls, this baseline cannot be treated as a clean "load absent" control at this venue, in the sense of the 445 MHz caveat in `docs/521_PERSISTENCE_13RUNS_CONTROLS_EVIDENCE.md`: a line read with the load fitted here may be local leakage. It is a new control set that the persistence pass has not yet been run on.
- Yield in visits passed by venue so far: 192 (304 Lincoln Ave, 12502 Mukilteo Speedway, Highway 99 twice), 165, 162, 161, 113, 81 (this run), 73, 70, 60, 31 and 0.

## Evidence
- Published in the dataset `bgilbert1984/scythe-uhf-rtl-sdr-evidence` as `data/runs/run_20261201_alderwood19401/` and `data/canary_sets/lynn19401_load_20261201/`: the run's 192 spool windows, journal, observation document, schedule, declaration, run declaration, launch authorization, run log and manifest; the baseline's 88 captures, capture script and log, `gate_eval.py` and `gate_results.json`. Dataset commit: `2baad54feea817cf8eaff6d4e1135021461f8052`. The remote `SHA256SUMS` equals the local one, and 14 files (8 windows and 6 documents) were re-downloaded at that commit and matched it.
- Local directories: `~/s521_runs/antenna_on_19401-Alderwood-Mall-Pkwy-20261201` (1.6 GB) and `~/s521_runs/lynn19401_load_20261201` (738 MB). No `tar | zstd` archive and no off-host copy has been made.
- In this repo (`scripts/s521_antenna_on_run/`): `observation_run_20261201_alderwood19401_visits.json` (per-visit gate results, same shape as the other runs' files).
