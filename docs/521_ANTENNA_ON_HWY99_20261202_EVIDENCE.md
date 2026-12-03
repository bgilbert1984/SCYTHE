# §5.21 antenna-on observation and load-fitted baseline: 13601 Highway 99, Everett (2026-12-02)

Evidence record. It changes no frozen file, test or behaviour. Everything about the venue, the antenna and the 50 ohm load is the owner's statement and was not verified.

## Part 1. The antenna-on run
### What ran
- Run `521-ANTENNA-ON-HWY99-20261202` by `rf_antenna_on_run.py` (run-path files unchanged), 2026-12-02 from 20:54:20 to 21:01:52 PST, at 13601 Highway 99, Everett, WA 98204 (`site_key` `hwy99`, the address of the 2026-11-19, 11-24, 11-26 and 11-27 runs), antenna connected, gain 29.0 dB, receiver SN 71874552 (E4000), rtl_tcp on 127.0.0.1:1234 at 2,048,000 S/s, started fresh by the launch script.
- Antenna: the owner states 538 mm; the 50 ohm load was off (not fitted). Both are owner statements recorded in the launch authorization's `operator_statements`; the confirmed declaration's antenna note says length and placement not stated, and the placement is not recorded.
- Authorization chain: frozen declaration sha256 `94b86ebe...2d795c`; run declaration digest `2165650349d86ee7a9241d104bddf31b722a0ff401cd65e461050a456bc803c5`, which matches the canonical digest of the owner-edited declaration and was verified by `verify_launch_authorization` before launch; launch authorization sha256 `d1606229ba2e858eb7fe4b8bd5ad5db7b81c404cec142d7e7cc35bc5df5fc6e2`, status AUTHORIZED on the owner's own confirmation naming that digest, the venue, the antenna length and the load state (recorded verbatim). The declaration was an owner edit of an earlier one (new run id, site and output directory; same seed and schedule) and was copied unchanged to a new file before the run. First attempt succeeded.
- Evidence class `ANTENNA_ON_OBSERVATION_ONLY`: no catalogue entries, classifications or promotions.

### Result
| measure | value |
|---|---|
| visits acquired / refused | 192 / 0 |
| visits passing the frozen visit gate | 97 / 192 |
| tunings scored (all 3 visits pass) | 21 / 64 (tunings 2 to 13, 15, 17, 18 and 21 to 26) |
| refusals (reasons overlap) | 78 clipping above the limit, 36 `CANARY_BELOW_MIN_EXCESS`, 11 `CANARY_NOT_DETECTED` |
| by reason set | 97 none, 48 clipping only, 24 below-min + clipping, 12 below-min only, 6 not-detected + clipping, 5 not-detected only |
| clipping | 78 visits above the 0.001% limit, at most 0.0045% (median of those 0.0019%) |
| visits with both canary sides detected | 181; weaker-side excess 10.1 / 11.7 / 14.1 dB (min / median / max) |
| weakest passing visit | 11.0 dB (median of passing visits 12.0 dB) |
| tunings by visits passed | 3 passed: 21; 2: 10; 1: 14; 0: 19 |
| sample std (every 4th window, first 4 MiB) | 1.13 / 1.43 / 2.83 LSB |
| candidates per visit | median 430 |
| lower band (LO under 440 MHz) / upper band | 83 of 111 / 14 of 81 |

The upper band is much weaker than the lower (14 of 81 against 83 of 111) and no step in time (47 passed in the first 96 visits, 50 in the last 96). This address passed 192/192 on 2026-11-19 and 161/192 on 2026-11-24.

## Part 2. The load-fitted baseline
`hwy99_load_20261202` (canary set, 29.0 dB, E4000, 21:08:28 to 21:11:55 PST, about 7 minutes after the run ended): the owner stated "Antenna-Off > Load On > Proceed with load-fitted baseline". A load-fitted set has no digest and no launch authorization; the statement is recorded in the capture log's purpose. It has 88 captures in the same layout as `lynn19401_load_20261201`: the 8 standard tunings at the 4 standard retune offsets and one capture at retune offset 0 for each of the other 56 schedule tunings. The first launch attempt stopped itself because the `rtl_tcp` of the run would not exit after TERM (state `Ssl`, not the kernel wait seen earlier); it was killed by PID and the second launch ran with no capture lost.
- The frozen gate passed **88/88** with no clipping and both canary lines detected on every capture. Weaker-side excess at the standard tunings 16.8 dB median; sample std 0.74 LSB.
- The floor is **-0.09 dB (lower band) and -0.11 dB (upper)** from the pooled load-fitted reference, within the earlier sets' +-0.2 dB. The receiver was in its normal state.

## What this means
- The run's windows carry about 5.7 dB more power than the load-fitted receiver (sample std 1.43 LSB median against 0.74) and the slight clipping appears on 78 visits (at most 0.0045%). The receiver was healthy (baseline 88/88, no clipping), so the extra power came in through the antenna side. This is inferred from the baseline; the excess spectrum of this run against this baseline has not been computed yet.
- This baseline is a usable "load absent" control at this venue, with the usual leakage caveat, and it adds a same-venue control for the four earlier Highway 99 runs.
- The gate behaved as designed and no visit was refused. The persistence pass has not been run on this run or this control set.

## Evidence
- Published in the dataset `bgilbert1984/scythe-uhf-rtl-sdr-evidence` as `data/runs/run_20261202_hwy99/` and `data/canary_sets/hwy99_load_20261202/` (commit `087d8a1f4e302a939414195a48438e49a11db7db`; remote `SHA256SUMS` equal to the local one, 15 files re-downloaded and matched): the run's 192 spool windows, journal, observation document, schedule, declaration, run declaration, launch authorization, run log and manifest; the baseline's 88 captures, capture script and log, `gate_eval.py` and `gate_results.json`.
- Local directories: `~/s521_runs/antenna_on_hwy99_20261202` (1.6 GB) and `~/s521_runs/hwy99_load_20261202` (738 MB). No `tar | zstd` archive and no off-host copy has been made.
- In this repo (`scripts/s521_antenna_on_run/`): `observation_run_20261202_hwy99_visits.json` (per-visit gate results, same shape as the other runs' files).
