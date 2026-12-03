# §5.21 antenna-on observation and load-fitted baseline: 11817 Harbour Pointe Blvd, Mukilteo (2026-12-02)

Evidence record. It changes no frozen file, test or behaviour. Everything about the venue, the antenna and the 50 ohm load is the owner's statement and was not verified.

## Part 1. The antenna-on run
### What ran
- Run `521-ANTENNA-ON-11817-Harbour-Pointe-Blvd-20261202` by `rf_antenna_on_run.py` (run-path files unchanged), 2026-12-02 from 17:16:49 to 17:24:21 PST, at 11817 Harbour Pointe Blvd, Mukilteo, WA 98275 (a different address from the 10100 Mukilteo Speedway run, so its `site_key` is `muk11817`), antenna connected, gain 29.0 dB, receiver SN 71874552 (E4000), rtl_tcp on 127.0.0.1:1234 at 2,048,000 S/s, started fresh by the launch script.
- Antenna: the owner states 538 mm; the 50 ohm load was off (not fitted). Both are owner statements recorded in the launch authorization's `operator_statements`; the confirmed declaration's antenna note says length and placement not stated, and the placement is not recorded.
- Authorization chain: frozen declaration sha256 `94b86ebe...2d795c`; run declaration digest `d18d43e4f039fe0b13e64371f10488dfd6240581973c0bf6a8bf00c27b14eba2`, which matches the canonical digest of the owner-edited declaration and was verified by `verify_launch_authorization` before launch; launch authorization sha256 `e7fd4cf1d67dae04d92f2a408b06ea8e1d3c8d6238a288197985a4f96803a121`, status AUTHORIZED on the owner's own confirmation naming that digest, the venue, the antenna length and the load state (recorded verbatim). The declaration was an owner edit of an earlier one (new run id, site and output directory; same seed and schedule) and was copied unchanged to a new file before the run.
- Launch history: the first launch attempt stopped itself before acquiring any window because the `rtl_tcp` left from the load-fitted capture at 19401 Alderwood Mall Pkwy could not exit (it sat in a kernel USB wait, state `D`, and survived `kill -9` and a USB re-attach; it cleared when the WSL host was restarted and the XTR attached again). The run started on the second launch with no visit retried.
- Evidence class `ANTENNA_ON_OBSERVATION_ONLY`: no catalogue entries, classifications or promotions.

### Result
| measure | value |
|---|---|
| visits acquired / refused | 192 / 0 |
| visits passing the frozen visit gate | 50 / 192 |
| tunings scored (all 3 visits pass) | 5 / 64 (tunings 40, 42, 58, 59, 60) |
| refusals | 103 `CANARY_NOT_DETECTED`, 39 `CANARY_BELOW_MIN_EXCESS`; no clipping refusal (clipping 0.00% in every window) |
| visits with both canary sides detected | 89; weaker-side excess 10.0 / 11.2 / 28.8 dB (min / median / max) |
| weakest passing visit | 11.0 dB (median of passing visits 11.8 dB) |
| tunings by visits passed | 3 passed: 5; 2: 14; 1: 7; 0: 38 |
| sample std (every 4th window, first 4 MiB) | 1.20 / 1.81 / 2.39 LSB |
| candidates per visit | median 186 |
| lower band (LO under 440 MHz) / upper band | 3 of 111 / 47 of 81 |

**Band split:** almost all of the lower band failed (3 of 111) while the upper band passed 47 of 81. There is no step in time (23 passed in the first 96 visits, 27 in the last 96; by blocks of 16: 3, 2, 7, 2, 8, 1, 2, 4, 8, 4, 5, 4).

## Part 2. The load-fitted baseline
`muk11817_load_20261202` (canary set, 29.0 dB, E4000, 17:37:07 to 17:40:34 PST, about 13 minutes after the run ended): the owner stated "Antenna Off > Load-On > Ready for baseline at this venue". A load-fitted set has no digest and no launch authorization; the statement is recorded in the capture log's purpose. It has 88 captures in the same layout as `lynn19401_load_20261201`: the 8 standard tunings at the 4 standard retune offsets (32 captures) and one capture at retune offset 0 for each of the other 56 schedule tunings.
- The frozen gate passed **88/88** with no clipping and both canary lines detected on every capture. Weaker-side excess at the standard tunings 16.7 dB median (the earlier healthy sets are 16.5 to 16.8 dB); sample std 0.74 LSB.
- The floor is **-0.12 dB (lower band) and -0.13 dB (upper)** from the pooled load-fitted reference, within the earlier sets' +-0.2 dB. The receiver was in its normal state.

## What this means
- The run's windows carry about 7.7 dB more power than the load-fitted receiver (sample std 1.81 LSB median against 0.74) with no clipping, and the canary lines are lost in that extra power on most lower-band visits. The receiver was healthy (baseline 88/88), so the extra power came in through the antenna side. This is inferred from the baseline, not measured directly, and the cause of the lower-band concentration is not identified.
- This is a different failure from `docs/521_ANTENNA_ON_ALDERWOOD19401_20261201_EVIDENCE.md`: there the run clipped and the load-fitted floor was itself raised (+1.24 / +3.16 dB); here nothing clipped and the load-fitted floor is at the reference. The load-fitted set is therefore a usable "load absent" control at this venue, with the usual leakage caveat.
- The gate behaved as designed and no visit was refused. Yield in visits passed by venue so far: 192 (304 Lincoln Ave, 12502 Mukilteo Speedway, Highway 99 twice), 165, 162, 161, 113, 81, 73, 70, 60, 50 (this run), 31 and 0.
- The persistence pass has not been run on this run or this control set.

## Evidence
- Published in the dataset `bgilbert1984/scythe-uhf-rtl-sdr-evidence`: the run as `data/runs/run_20261202_muk11817/` (commit `168603b0bfd2de89660a9a85ecce77257215b323`: 192 spool windows, journal, observation document, schedule, declaration, run declaration, launch authorization, run log and manifest; remote `SHA256SUMS` equal to the local one, 15 files re-downloaded and matched) and the baseline as `data/canary_sets/muk11817_load_20261202/` (commit `3f43bca11139f069715b7200b9623660652984cf`; remote `SHA256SUMS` equal to the local one, 15 files re-downloaded and matched: 88 captures, capture script and log, `gate_eval.py` and `gate_results.json`).
- Local directories: `~/s521_runs/antenna_on_11817-Harbour-Pointe-Blvd-20261202` (1.6 GB) and `~/s521_runs/muk11817_load_20261202` (738 MB). No `tar | zstd` archive and no off-host copy has been made.
- In this repo (`scripts/s521_antenna_on_run/`): `observation_run_20261202_muk11817_visits.json` (per-visit gate results, same shape as the other runs' files).
