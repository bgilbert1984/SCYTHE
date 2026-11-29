# §5.21 antenna-on observation: 4323 196th St SW, Lynnwood (2026-11-28)

Evidence record. It changes no frozen file, test or behaviour. Everything about the venue, the antenna and the 50 ohm load is the owner's statement and was not verified.

## What ran
- Run `521-Antenna-ON-4323-196th-St-SW_20261128` by `rf_antenna_on_run.py` (the run-path files `rf_antenna_on_run.py`, `rf_spur_catalogue_sequencer.py`, `rf_canary_gate.py` and `rf_antenna_on_declaration.py` are unchanged since the Harbour Pointe R2 run),
  2026-11-28 from 21:49:46 to 21:57:19 PST, at 4323 196th St SW, Lynnwood, WA 98036 (a different address from the earlier Lynnwood captures at 2608 196th St SW and the run at 19200 44th Ave W the same day), antenna connected, gain 29.0 dB,
  receiver SN 71874552 (E4000), rtl_tcp on 127.0.0.1:1234 at 2,048,000 S/s, started fresh by the launch script.
- Antenna: the owner states 583 mm. The length is not in the confirmed run declaration, whose antenna note says "length and placement not stated"; it is recorded in the launch authorization's `operator_statements` only. The 50 ohm load was off,
  i.e. not fitted (owner statement).
- Authorization chain: frozen declaration sha256 `94b86ebe...2d795c`; run declaration digest `c4f52a9eb10bee61e67e1aebbc7cb983f580a334f7c4819abcfb68a80f87a4bf`, computed by the owner and verified against the declaration file before anything was recorded;
  launch authorization file sha256 `e0041561749efeb38aacb5a003d38b5ad3525f28d8679bb95b1cbe156efc3f8e`, status AUTHORIZED on the owner's own confirmation naming that digest, the venue, the antenna length and the load state (recorded verbatim in the file).
  The declaration was an owner edit of an earlier one (new run id, site and output directory; same seed and so the same 192-visit schedule) and was copied unchanged to a new file before the run, so that a later overwrite of the original could not change what was authorized.
- Evidence class `ANTENNA_ON_OBSERVATION_ONLY`: no catalogue entries, classifications or promotions.
- No earlier attempt: the run started on the first try. **Suricata was running** on the Windows host (capturing the host's Wi-Fi adapter) during this run, as it was for the 19200 44th Ave W run earlier that day and was not for any earlier run in this dataset.

## Result
| measure | value |
|---|---|
| visits acquired / refused | 192 / 0 (every visit on its first attempt) |
| visits passing the frozen visit gate | 162 / 192 |
| tunings scored (all 3 visits pass) | 35 / 64 |
| refusals | 13 `CLIPPING_ABOVE_LIMIT`, 12 `CANARY_NOT_DETECTED`, 9 `CANARY_BELOW_MIN_EXCESS` (one visit can carry more than one reason) |
| visits with both sides detected | 180; weaker-side excess 10.1 / 13.0 / 14.9 dB (min / median / max) |
| weakest passing visit | 11.1 dB (median of passing visits 13.1 dB) |
| clipping | 13 refused visits at 0.0011-0.0034% (limit 0.001%); the largest elsewhere is 0.0008% |
| tunings by visits passed | 3 passed: 35; 2: 28; 1: 1; 0: none |
| sample std (first 4 MiB of each window) | 0.89 / 1.12 / 4.27 LSB (min / median / max) |
| candidates per visit | median 988.5 |

## Structure
The pass rate is steady in time (80/96 then 82/96; by blocks of 16 visits 13, 14, 12, 13, 13, 15, 13, 12, 14, 15, 13, 15 of 16). It differs by band: visits with LO below 435 MHz passed 89/100 and at or above 435 MHz 73/92. All 13 clipping refusals are in the upper band
(visits at 442.6-468.8 MHz, none of the 100 lower-band visits), each just over the clipping limit, so the upper-band shortfall is mostly clipping rather than lost canary lines. The windows are not periodic (the lag-184 match is 0.26 median; the low sample std means few distinct values).

## Comparison and what is not shown
This is the third Lynnwood-area venue in the dataset and the strongest of them: 162/192 here, against 31/192 at 19200 44th Ave W earlier the same day (sample std 2.03 LSB there, 1.12 LSB here) and 19/32 and 18/32 in the canary sets at 2608 196th St SW (2026-11-16, 11-18). The two venues from 2026-11-28 are different addresses, were
visited about eight hours apart and cannot be compared beyond that; this record does not explain why they differ.

**No load-fitted baseline was taken at this venue**, before or after the run, so the receiver's own state during the run is not shown. The most recent load-fitted sets were taken that morning and afternoon at two other venues
(`muk12502_load_20261128`, floor within +-0.2 dB of the pooled reference, taken before Suricata started; `lynn19200_load_20261128`, floor +0.5 dB, taken with Suricata running). Suricata was running here, and its effect at UHF is not tested.

## What this means for the frozen scope
- The gate and the every-visit tuning gate behaved as designed and the run finished with an honest observation document. Nothing about the freeze needs to change on this evidence.
- Yield: 35/64 tunings scored here, against 1/64 at 19200 44th Ave W the same day, 64/64 at Highway 99 on 11-27 and 43/64 on 11-26.

## Evidence
- Published in the dataset `bgilbert1984/scythe-uhf-rtl-sdr-evidence` as `data/runs/run_20261128_lynn4323/` (commit `2439ac719e7366fc7b42b0ff75f3c55191c45af6`): the 192 spool windows, journal, observation document, schedule, declaration, run declaration,
  launch authorization, run log and a manifest. The 192 spool hashes were checked against the journal before upload and 10 files were re-downloaded and matched `SHA256SUMS`.
- Local run directory: `~/s521_runs/antenna_on_4323-196th-St-SW_20261128` (1.6 GB). No `tar | zstd` archive and no off-host copy under the 2026-11-10 archive scheme has been made.
- In this repo (`scripts/s521_antenna_on_run/`): `observation_run_20261128_lynn4323_visits.json` (per-visit gate results, same shape as the other runs' files).
