# §5.21 load-fitted baseline at 456 Admiral Way, Edmonds: an incomplete set, 23 of 88 captures (2026-12-05)

Evidence record. It changes no frozen file, test or behaviour. The venue and the 50 ohm load are the owner's statement and were not verified.

## What was done
`edmonds456_load_20261205` (canary set, 29.0 dB, E4000), taken at 456 Admiral Way, Edmonds, WA 98020 after the four antenna-on runs of the afternoon at this venue (327 mm twice, 173 mm and 538 mm; `docs/521_ANTENNA_ON_ADMIRAL327MM_20261205_EVIDENCE.md`, `docs/521_ANTENNA_ON_ADMIRAL_MOUNT2_AND_173MM_20261205_EVIDENCE.md`, `docs/521_ANTENNA_ON_ADMIRAL538MM_20261205_EVIDENCE.md`). The owner stated "Antenna-Off Load-On at Venue 456 Admiral Way, Edmonds, WA 98020 > Proceed with Baseline Run"; a load-fitted set has no digest and no launch authorization, and the statement is recorded in the capture log's purpose. The planned layout was the 88 captures of the other recent baselines (the 8 standard tunings at the 4 standard retune offsets and one capture at offset 0 for each of the other 56 tunings).
- **The capture aborted after 23 of the 88** (16:36 to 16:37 PST): the stream fell short (`VisitRefused: only 655360 of 1048576 bytes inside 3.0 s`) and the XTR then left the USB bus. A first launch had stopped earlier because the device was not attached. The owner, who had to leave, **accepted the 23 captures as the baseline.** The 23 are complete 8 MiB windows (all live).
- **What they cover:** tunings 0 to 16, 401 to 417 MHz, the lowest quarter of the band: tunings 0 and 8 at the four retune offsets, tuning 16 at offset 0, and tunings 1 to 7 and 9 to 15 at offset 0. **Nothing above 417 MHz was captured.** The upper band has no baseline at this venue.
- **`capture_log.json` was reconstructed afterwards** from `capture.out` and the schedule (centre = schedule centre + retune offset; the first and last file times give the start and end), because the script writes the log only at the end; the file says so. The wording of the purpose is the script's own.
- The frozen gate and floor method as for the other baselines (`gate_recomputed_uniform` false, not in the pooled reference). `floor_rise_by_set.parquet` has no row for this set (3 of the 8 standard tunings).

## Result
- Gate **23/23**, no clipping, both canary lines on every capture; weaker-side excess 16.5 dB median (15.7 to 17.4).
- Floor against the pooled load-fitted reference: **+0.00 dB at tuning 0, -0.07 dB at tuning 8, -0.14 dB at tuning 16**, within the earlier sets' +-0.2 dB: the receiver was in its normal state in this range.
- Sample std 0.748 LSB median (0.741 to 1.04). By tuning (median): 0.74 to 0.75 at tunings 0 to 3 and 7 to 11, **about 1.0 LSB at tunings 4, 5 and 6 (about 404 to 406 MHz)**, and 0.77 to 0.80 at tunings 12 to 16. With the load fitted and no antenna, some venue energy reaches the unshielded receiver at tunings 4 to 6 (about +2.5 dB over the normal level), as at 19401.

## What the baseline says about the four runs
Window power at the same tunings (0 to 16: 51 visits per run) over this baseline's own level at each tuning:

| run | power over the baseline | visits passed at these tunings (of 51) |
|---|---|---|
| 327 mm, wire rack | +5.5 dB | 16 |
| 327 mm, steel plate | +5.2 dB | 39 |
| 173 mm | +4.6 dB | 25 |
| 538 mm | +2.5 dB | 49 |

- **The raised floor at this venue, in 401 to 417 MHz, is not the receiver's own.** The receiver was normal here, so the +2.5 to +5.5 dB the antenna-on windows carry came in through the antenna side (the venue, the nearby equipment, or both). This holds only for the range the baseline covers; above 417 MHz it is not measured.
- The ordering of the four runs is the same as in their own records (538 mm lowest, the two 327 mm runs highest). The four runs are in time order and their power falls in that order, so length and time are still not separated; a second 173 mm run after the 538 mm one would be needed.
- The venue energy at about 404 to 406 MHz that reaches the receiver with the load fitted is a caution for the persistence controls: a line near 404 to 406 MHz read with the load fitted at this venue may be local leakage, not a receiver line.

## Evidence
- Published in the dataset `bgilbert1984/scythe-uhf-rtl-sdr-evidence` as `data/canary_sets/edmonds456_load_20261205/` (commit `5b88a6737fcec1bb7195ec3f4907ac804dd2d900`; the remote `SHA256SUMS` equals the local one and all 32 files of the commit, the 23 captures and the 9 documents, were re-downloaded and matched): the 23 captures, `capture.py`, `capture.out`, the reconstructed `capture_log.json`, `gate_eval.py` and `gate_results.json`.
- Local directory: `~/s521_runs/edmonds456_load_20261205_partial` (193 MB). No archive has been made.
