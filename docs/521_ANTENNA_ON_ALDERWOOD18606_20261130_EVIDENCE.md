# §5.21 antenna-on observation: 18606 Alderwood Mall Pkwy, Lynnwood (2026-11-30), and the load-fitted baseline for the 304 Lincoln Ave run (2026-11-29)

Evidence record. It changes no frozen file, test or behaviour. Everything about the venues, the antenna and the 50 ohm load is the owner's statement and was not verified.

## Part 1. The antenna-on run at 18606 Alderwood Mall Pkwy

### What ran
- Run `521-ANTENNA-ON-18606-Alderwood-Mall-Pkwy-20261130` by `rf_antenna_on_run.py` (the run-path files `rf_antenna_on_run.py`, `rf_spur_catalogue_sequencer.py`, `rf_canary_gate.py` and `rf_antenna_on_declaration.py` are unchanged since the Harbour Pointe R2 run),
  2026-11-30 from 17:05:44 to 17:13:17 PST, at 18606 Alderwood Mall Pkwy, Lynnwood, WA 98037, antenna connected, gain 29.0 dB, receiver SN 71874552 (E4000), rtl_tcp on 127.0.0.1:1234 at 2,048,000 S/s, started fresh by the launch script.
- Antenna: the owner states 538 mm. The length is not in the confirmed run declaration, whose antenna note says "length and placement not stated"; it is recorded in the launch authorization's `operator_statements` only. The placement (on a ground plane or hand-held) was not stated and is not recorded.
  The 50 ohm load was off, i.e. not fitted (owner statement).
- Authorization chain: frozen declaration sha256 `94b86ebe...2d795c`; run declaration digest `229860e9b137b4fb663331e056844495b4b7b7752cd354f01f813899dacae6d8`, computed by the owner and verified against the declaration file before anything was recorded;
  launch authorization file sha256 `7d45291d9c04b03ad08a8452db993d79d09360eccf0baaf7ea84bab690660729`, status AUTHORIZED on the owner's own confirmation naming that digest, the venue, the antenna length and the load state (recorded verbatim in the file).
  The declaration was an owner edit of an earlier one (new run id, site and output directory; same seed and so the same 192-visit schedule) and was copied unchanged to a new file before the run.
- Evidence class `ANTENNA_ON_OBSERVATION_ONLY`: no catalogue entries, classifications or promotions. No earlier attempt: the run started on the first try.

### Result
| measure | value |
|---|---|
| visits acquired / refused | 192 / 0 (every visit on its first attempt) |
| visits passing the frozen visit gate | 70 / 192 |
| tunings scored (all 3 visits pass) | 2 / 64 (tunings 2 and 46) |
| refusals | 71 `CANARY_BELOW_MIN_EXCESS`, 51 `CANARY_NOT_DETECTED`; no clipping refusal (clipping at most 0.0001%) |
| visits with both sides detected | 141; weaker-side excess 10.0 / 11.0 / 12.9 dB (min / median / max) |
| weakest passing visit | 11.0 dB (median of passing visits 11.6 dB) |
| tunings by visits passed | 3 passed: 2; 2: 22; 1: 20; 0: 20 |
| sample std (first 4 MiB of each window) | 1.06 / 1.39 / 7.38 LSB (min / median / max) |
| candidates per visit | median 515 |

### Structure
No band split and no step in time: lower band 36/100, upper band 34/92, 35 then 35 across the two halves, and by blocks of 16 visits 3, 7, 5, 3, 8, 9, 7, 3, 8, 6, 5, 6 of 16. The windows are not periodic (the lag-184 match is 0.26 median) and the sample std varies from visit to visit,
so this is not a wedged-device run: the gate refused visits as designed.

### What is not shown
- **No load-fitted baseline was taken at this venue**, before or after the run, so the receiver's own state during the run is shown only by comparison with the other load-fitted sets. The run's sample std (1.39 LSB median) is about 5.4 dB above the load-fitted level of 0.74-0.83 LSB, and the canary lines are lost in that extra power on most visits,
  so the extra power arrived through the antenna side if the receiver was in its normal state, which was not measured here.
- The antenna's placement is not recorded, and the 538 mm length is the owner's statement. This record does not explain why the venue is noisier than 304 Lincoln Ave the day before. For comparison, the other two Lynnwood venues passed 31/192 (19200 44th Ave W, sample std 2.03 LSB) and 162/192 (4323 196th St SW, 1.12 LSB).

## Part 2. The load-fitted baseline for the 304 Lincoln Ave run
`muk304_load_20261129` (canary set: 8 tunings at 4 retune offsets, 29.0 dB, E4000, 32 captures, started 16:01 PST on 2026-11-29, about 40 minutes after the 304 Lincoln Ave run ended): the owner stated "Antenna-Off > Load-On > Proceed with baseline at 304 Lincoln Ave". A load-fitted set has no digest and no launch authorization;
the statements are recorded in the capture log's purpose. The XTR re-enumerated on the USB bus between the run and the baseline (it is the same dongle, SN 71874552), and a first attempt at the baseline hit a stale `rtl_tcp` and failed with a connection reset before any capture; it was repeated and none of that attempt is in the set.
- The frozen gate passed 32/32 with both canary lines detected on every capture and no clipping. Weaker-side excess 16.8 dB median (15.2 to 18.0), sample std 0.75 LSB, candidates per capture median 2,075. The floor is -0.07 dB (lower-band mean) and -0.09 dB (upper) from the pooled load-fitted reference, within the earlier sets' +-0.2 dB: the receiver was in its normal state.
- **What it shows about the 304 Lincoln Ave run** (`docs/521_ANTENNA_ON_MUK304_20261129_EVIDENCE.md`): that run read a weaker-side excess of 16.6 dB and a sample std of 0.75 LSB, the same as this baseline's 16.8 dB and 0.75 LSB, and its floor at the 24 visits on the standard tunings was +0.32 dB from the reference, about 0.4 dB above this baseline.
  So the receiver was healthy and the 304 Lincoln Ave site was within about 0.4 dB of the receiver's own floor: it really was that quiet. That record's statement that no baseline was taken is superseded by this one.

## What this means for the frozen scope
- The gate and the every-visit tuning gate behaved as designed in both runs, and each finished with an honest observation document. Nothing about the freeze needs to change on this evidence.
- Yield in visits passed by venue so far: 192 (304 Lincoln Ave, 12502 Mukilteo Speedway, Highway 99 twice), 165, 162, 161, 113, 73, 70 (this run), 60, 31 and 0.

## Evidence
- Published in the dataset `bgilbert1984/scythe-uhf-rtl-sdr-evidence` as `data/runs/run_20261130_alderwood18606/` and `data/canary_sets/muk304_load_20261129/` (commit `f1e18ed253fb78662504ee9462690b0837098e97`): the run's 192 spool windows, journal, observation document, schedule, declaration, run declaration, launch authorization, run log and manifest, and the baseline's 32 captures,
  capture script and log, `gate_eval.py` and `gate_results.json`. The 192 run hashes were checked against the journal before upload and 14 files were re-downloaded and matched `SHA256SUMS`.
- Local directories: `~/s521_runs/antenna_on_18606-Alderwood-Mall-Pkwy-20261130` (1.6 GB) and `~/s521_runs/muk304_load_20261129` (269 MB). No `tar | zstd` archive and no off-host copy under the 2026-11-10 archive scheme has been made.
- In this repo (`scripts/s521_antenna_on_run/`): `observation_run_20261130_alderwood18606_visits.json` (per-visit gate results, same shape as the other runs' files).
