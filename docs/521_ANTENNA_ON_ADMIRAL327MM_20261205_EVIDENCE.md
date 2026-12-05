# §5.21 antenna-on observation with a 327 mm antenna: 456 Admiral Way, Edmonds (2026-12-05)

Evidence record of one run at a new venue, with a recorded mount that is a poor one. It changes no frozen file, test or behaviour. Everything about the venue, the antenna and the 50 ohm load is the owner's statement and was not verified.

## What ran
- Run `521-ANTENNA-ON-327MM-456-Admiral-Way-20261205` by `rf_antenna_on_run.py` (run-path files unchanged), 2026-12-05 from 15:05:05 to 15:12:37 PST, at 456 Admiral Way, Edmonds, WA 98020 (`site_key` `edmonds456`, a new address; the owner stated "Venue Switched to 456 Admiral Way, Edmonds, WA 98020"), antenna connected, gain 29.0 dB, receiver SN 71874552 (E4000), rtl_tcp on 127.0.0.1:1234 at 2,048,000 S/s, started fresh by the launch script after the XTR was re-attached (it had been detached when the owner moved).
- Antenna and load: **the confirmation message stated neither the length nor the load state.** The 327 mm length is taken from the run id the owner wrote in the declaration; the run is an antenna-on run, so the 50 ohm load was not fitted. Both are recorded in the launch authorization as taken from the declaration, not as the owner's statements.
- Authorization chain: frozen declaration sha256 `94b86ebe...2d795c`; run declaration digest `23f5a965d4bf854410e4e54903776c980690a22ab40cf4a252342aed980424ee`, which matches the canonical digest of the owner-edited declaration and was verified by `verify_launch_authorization` before launch; launch authorization sha256 `3aa030b2682f65a426a27be38de2827a30e3f032559ca22ee9d93dc593f6911e`, status AUTHORIZED on the owner's own confirmation naming that digest (recorded verbatim, including "Run Authorized"). The declaration was an owner edit of an earlier one (new run id, site and output directory; same seed and schedule) and was copied unchanged to a new file before the run. First attempt succeeded.
- Evidence class `ANTENNA_ON_OBSERVATION_ONLY`: no catalogue entries, classifications or promotions. **No load-fitted baseline was taken at this venue.**

## Antenna placement (from a photograph)
A photograph by the owner (2026-12-05 15:02:14 PST, three minutes before the run) is `docs/images/521_admiral327mm_antenna_20261205.jpg` (metadata removed; the owner keeps the original).
- The telescopic whip stands **vertically on its black magnetic base, which rests on a white-coated wire rack shelf** of a food-service counter (an open wire grid, not a steel plate, so the ground plane under the base is poor), with bags of plastic cups beside it and a stainless steel counter and an overhead appliance nearby.
- **A black laptop-style AC power adapter lies on the same rack a few centimetres from the base**, and its cables run alongside the whip. A switching power supply that close is a likely source of broadband noise. The whip is extended to a middle length that fits roughly with 327 mm by comparison with the base; a photograph is not a measurement.
- This is a different mount and different surroundings from the three runs at 8431 244th St SW (a steel junction box on a wall; `docs/521_ANTENNA_ON_EDMONDS8431_345MM_AND_BASELINE_20261205_EVIDENCE.md`), so this run cannot be put in their length comparison.

## Result
| measure | value |
|---|---|
| visits acquired / refused | 192 / 0 |
| visits passing the frozen visit gate | **81 / 192** |
| tunings scored (all 3 visits pass) | **6 / 64** (tunings 15, 37, 39, 43, 45, 53) |
| refusals | 59 `CANARY_BELOW_MIN_EXCESS`, 52 `CANARY_NOT_DETECTED`; no clipping (0.00% in every window) |
| visits with both canary sides detected | 140; weaker-side excess 10.0 / 11.3 / 14.4 dB (min / median / max) |
| weakest passing visit | 11.0 dB (median of passing visits 11.8 dB) |
| tunings by visits passed | 3 passed: 6; 2: 19; 1: 25; 0: 14 |
| sample std, median over all 192 windows (first 4 MiB) | **1.47 LSB** (1.16 to 2.17) |
| candidates per visit | median 421 (114 to 1,597) |
| lower band (LO under 440 MHz) / upper band | 40 of 111 / 41 of 81 |

By blocks of 16 visits the passes are 7, 3, 3, 0, 7, 12, 6, 5, 9, 8, 11, 10 (32 in the first 96 visits, 49 in the last 96).

## What this means
- The window power is about 6 dB over the level of the load-fitted receiver at healthy venues (0.74 to 0.75 LSB), with no clipping, and the canary lines are lost on 111 of 192 visits: the usual pattern of a raised broadband floor. The receiver's own state at this venue was **not measured**, so the extra power could in principle be the receiver's own; the healthy baselines taken at the other venues the same day (0.74 LSB at 8431 244th St SW at 12:28) make that less likely, but they are a different venue and not a control.
- The mount (a wire rack, with a power adapter next to the base) is a likely contributor, and it is recorded so that it can be told apart from the venue: **a poor mount is a documented condition of this run, not a defect in it.** Nothing here separates the adapter from the rest of the venue; that would take a baseline with the adapter on and a run (or baseline) with it unplugged.
- The gate behaved as designed and no visit was refused. Yield in visits passed by venue so far, for comparison: 192 (several venues, including 8431 244th St SW at all three lengths), 165, 162, 161, 113, 97, 81 (this run and 19401), 73, 70, 60, 50, 31, 19 and 0.
- The persistence pass, the line dynamics and the excess spectrum have not been run on this run.

## Evidence
- Published in the dataset `bgilbert1984/scythe-uhf-rtl-sdr-evidence` as `data/runs/run_20261205_admiral327mm/` (commit `37fce1edb1bcb84a532d9eb2a46c08696673bef2`): 192 spool windows, journal, observation document, schedule, declaration, run declaration, launch authorization, run log and manifest; the remote `SHA256SUMS` equals the local one and 15 files (8 windows and 7 documents) were re-downloaded and matched.
- Local directory: `~/s521_runs/antenna_on_327MM-456-Admiral-Way-20261205` (1.6 GB). No `tar | zstd` archive and no off-host copy has been made.
- In this repo (`scripts/s521_antenna_on_run/`): `observation_run_20261205_admiral327mm_visits.json` (per-visit gate results, same shape as the other runs' files).
