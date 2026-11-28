# §5.21 antenna-on observation: 19200 44th Ave W, Lynnwood, with a load-fitted baseline after it (2026-11-28)

Evidence record. It changes no frozen file, test or behaviour. Everything about the venue, the antenna and the 50 ohm load is the owner's statement and was not verified.

## What ran
- **The run.** `521-Antenna-ON-19200-44th-Ave-W-20261128` by `rf_antenna_on_run.py` (the run-path files `rf_antenna_on_run.py`, `rf_spur_catalogue_sequencer.py`, `rf_canary_gate.py` and `rf_antenna_on_declaration.py` are unchanged since the Harbour Pointe R2 run),
  2026-11-28 from 13:46:27 to 13:54:01 PST, at 19200 44th Ave W, Lynnwood, WA 98036 (a different address from the earlier `lynn` captures at 2608 196th St SW), antenna connected, gain 29.0 dB, receiver SN 71874552 (E4000),
  rtl_tcp on 127.0.0.1:1234 at 2,048,000 S/s, started fresh by the launch script.
- Antenna: the owner states 583 mm. The length is not in the confirmed run declaration, whose antenna note says "length and placement not stated"; it is recorded in the launch authorization's `operator_statements` only. The 50 ohm load was off,
  i.e. not fitted (owner statement).
- Authorization chain: frozen declaration sha256 `94b86ebe...2d795c`; run declaration digest `dd618d5029b2dd193370cd8fadeb1e26e1a9e60d357381b98627870f8c7000a2`, computed by the owner and verified against the declaration file before anything was recorded;
  launch authorization file sha256 `03577cb69062d8776c700787c1152efba5274b19095df486d58b53fe1ac4546e`, status AUTHORIZED on the owner's own confirmation naming that digest, the venue, the antenna length and the load state (recorded verbatim in the file).
  The declaration was an owner edit of the previous one (new run id, site and output directory; same seed and so the same 192-visit schedule) and was copied unchanged to a new file before the run, so that a later overwrite of the original could not change what was authorized.
- Evidence class `ANTENNA_ON_OBSERVATION_ONLY`: no catalogue entries, classifications or promotions.
- No earlier attempt: the run started on the first try. **Suricata was running** on the Windows host (capturing the host's Wi-Fi adapter) during this run; it was started at 08:50 that day and had not been running during any earlier run in this dataset.

## Result
| measure | value |
|---|---|
| visits acquired / refused | 192 / 0 (every visit on its first attempt) |
| visits passing the frozen visit gate | 31 / 192 |
| tunings scored (all 3 visits pass) | 1 / 64 (tuning 0) |
| refusals | 138 `CANARY_NOT_DETECTED`, 23 `CANARY_BELOW_MIN_EXCESS`; no clipping refusal (clipping at most 0.0004%) |
| visits with both sides detected | 54; weaker-side excess 10.0 / 11.3 / 14.2 dB (min / median / max) |
| weakest passing visit | 11.1 dB (median of passing visits 12.0 dB) |
| tunings by visits passed | 3 passed: 1; 2: 4; 1: 20; 0: 39 |
| sample std (first 4 MiB of each window) | 1.01 / 2.03 / 6.87 LSB (min / median / max) |
| candidates per visit | median 318.5 |

## Structure
No band split and no step in time: lower band 16/100, upper band 15/92, 17 then 14 across the two halves, and by blocks of 16 visits 0, 1, 4, 5, 4, 3, 4, 0, 3, 2, 1, 4 of 16. The windows are not periodic (the lag-184 match is 0.14 median) and the sample std varies from visit to visit, so this is not
a wedged-device run: the gate refused visits as designed.

## The load-fitted baseline taken straight afterwards
`lynn19200_load_20261128` (canary set: 8 tunings at 4 retune offsets, 29.0 dB, E4000, 32 captures, started 14:06 PST): the owner stated "Antenna-off, Load is On" and did not restate the venue, taken as 19200 44th Ave W. Suricata was running during it.
- The frozen gate passed 32/32 with both canary lines detected on every capture and no clipping; weaker-side excess 15.9 dB median (14.7 to 16.9), against 16.6-16.9 dB medians in the four earlier load sets; sample std 0.83 LSB, against 0.75-0.77.
- The floor sits about +0.5 dB above the pooled load-fitted reference (lower-band mean +0.53 dB, upper-band +0.47 dB), the same offset as `hwy99_load_20261127` and outside the "within about 0.2 dB of zero" of the earlier load sets.

## What the two together show and do not show
- The receiver passes cleanly with the load fitted, so the receiver is not what refused most of the antenna-on visits.
- The antenna-on run's sample std (2.03 LSB median) is about 8 dB above the baseline's (0.83 LSB) in power, and the canary lines are lost in that extra power on most visits. The extra power therefore arrives through the antenna side at this venue. Whether it is
  air at the venue, local electronics, or something else is not identified.
- For comparison, the earlier Lynnwood captures at 2608 196th St SW passed 19/32 (2026-11-16) and 18/32 (2026-11-18), with weaker-side medians of 13.1 and 11.9 dB; this venue is a different address and the comparison is only indicative.
- **The Suricata question is open.** Suricata was running for the run and for this baseline. A load-fitted set taken earlier that day, before it started, had a floor +0.08 dB from the reference (not part of this record); 2026-11-27's load set, with no Suricata running, was at +0.5 dB. So Suricata does not explain the floor offset by itself,
  and whether it adds noise at UHF is not tested by these runs. A load-fitted set with Suricata stopped, taken at this venue, would test it.
- No load-fitted set was taken before the run, so the receiver's state at the start of the run is not shown directly.

## What this means for the frozen scope
- The gate and the every-visit tuning gate refused most visits as designed, and the run finished with an honest observation document. Nothing about the freeze needs to change on this evidence.
- Yield by venue so far, in visits passed: 192 (Highway 99, 11-19 and 11-27), 192 (12502 Mukilteo, 11-18), 165 and 161 (Highway 99), 113 (12502, 11-17), 73 (Harbour Pointe), 60 (12426), 31 (19200 44th Ave W), 0 (1400 6th Ave).

## Evidence
- Published in the dataset `bgilbert1984/scythe-uhf-rtl-sdr-evidence` as `data/runs/run_20261128_lynn19200/` and `data/canary_sets/lynn19200_load_20261128/` (commit `0205b795cadf3a9fc43bc922c689fab5954157de`): the run's 192 spool windows, journal, observation document, schedule, declaration, run declaration, launch authorization, run log and manifest;
  the baseline's 32 captures, capture script and log, `gate_eval.py` and `gate_results.json`. The 192 run hashes were checked against the journal before upload and 14 files were re-downloaded and matched `SHA256SUMS`.
- Local directories: `~/s521_runs/antenna_on_19200_44th_Ave_W_20261128` (1.6 GB) and `~/s521_runs/lynn19200_load_20261128`. No `tar | zstd` archive and no off-host copy has been made.
- In this repo (`scripts/s521_antenna_on_run/`): `observation_run_20261128_lynn19200_visits.json` (per-visit gate results, same shape as the other runs' files).
