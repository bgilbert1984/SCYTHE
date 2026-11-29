# §5.21 load-fitted test of the 3.2 MHz and whole-MHz lines at 18900 44th Ave W (2026-11-29)

Evidence record. It changes no frozen file, test or behaviour, and it does not change the persistence classifier's wording. Everything about the venue, the antenna state and the 50 ohm load is the owner's statement and was not verified.

## Why this set was taken
The persistence pass listed lines that sit on three groupings of the receiver's 28.8 MHz reference clock or its neighbours: multiples of 4.8 MHz (28.8 / 6), multiples of 3.2 MHz (28.8 / 9) and whole MHz. The load-fitted sets `muk12502_load_20261128` (PR #520) and `lynn18900_load_20261129` (PR #522) showed the three 4.8 MHz lines
(403.200, 417.600 and 422.400 MHz) present with the antenna off and the load fitted. This set tests lines from the other two groupings the same way. Three of the whole-MHz lines (426.002, 449.997 and 450.002 MHz) were already absent with the load fitted on 2026-11-27; they are measured here again as a consistency control.

## What was captured
- `lynn18900_load_20261129b`: 40 captures, 2026-11-29 from 09:48:17 to 09:49:52 PST, gain 29.0 dB, receiver SN 71874552 (E4000), rtl_tcp on 127.0.0.1:1234 at 2,048,000 S/s, started fresh for the set.
- The standard 8 tunings (schedule indices 0, 8, ..., 56) at the 4 retune offsets (0, -100, +200, -50 kHz), plus tunings 7 and 45. The standard tunings can observe 416.000, 426.002, 449.997 and 450.002 MHz; tuning 7 can observe 405.002 MHz and tuning 45 can observe 448.000 MHz.
- The owner asked "Test the 3.2 MHz and whole-MHz lines with the load fitted" and then stated "XTR Attached > 50 Ω load fitted > Antenna-Off". The venue was not restated; it is taken as 18900 44th Ave W, Lynnwood, WA 98036, where the previous load-fitted set was taken that morning, and the dataset labels it `inferred_from_adjacent_captures`.
  A load-fitted set has no digest and no launch authorization; the owner's statements are recorded in the capture log's purpose.
- 408.000 MHz (whole MHz and a 4.8 MHz multiple) cannot be observed by any schedule tuning with the usual eligibility rules and was not tested.

## Baseline result
The frozen gate passed 40/40 with both canary lines detected on every capture and no clipping. Weaker-side excess 16.5 dB median (15.5 to 18.7), sample std 0.74 LSB, in line with the earlier load sets. On the standard 8 tunings the floor is -0.11 dB (lower-band mean) and +0.03 dB (upper) from the pooled load-fitted reference,
within the earlier sets' +-0.2 dB. The two extra tunings have no floor reference, so their floor-rise values are empty in the dataset. The receiver was in its normal state.

## The six lines with the load fitted
Measured by `scripts/s521_persistence/measure_line_in_capture_set.py SET_DIR FREQ_HZ` (peak level over the local floor within +-3 kHz of the expected bin, same eligibility mask as the persistence pass). Per-capture values are in `line_measurements.json` in the set directory.

| line | grouping | captures that can observe it | peak over floor with the load fitted (min / median / max, dB) | controls 50 kHz either side (median, dB) |
|---|---|---|---|---|
| 405.002 MHz | whole MHz | 4 (tuning 7) | 0.2 / 0.3 / 0.5 | 0.2, 0.3 |
| 416.000 MHz | 3.2 MHz | 4 (tuning 16) | 0.2 / 0.3 / 0.6 | 0.2, 0.3 |
| 426.002 MHz | whole MHz | 4 (tuning 24) | 0.2 / 0.3 / 0.4 | 0.2, 0.2 |
| 448.000 MHz | 3.2 MHz and whole MHz | 4 (tuning 45) | 0.2 / 0.3 / 0.4 | 0.2, 0.2 |
| 449.997 MHz | whole MHz | 3 (tuning 48) | 0.1 / 0.2 / 0.2 | 0.3, 0.2 |
| 450.002 MHz | whole MHz | 3 (tuning 48) | 0.1 / 0.2 / 0.2 | 0.3, 0.1 |

None of the six lines is present: each reads at the level of its controls, and the position of the highest point wanders over 0.5 to 6 kHz, i.e. noise. For comparison, 403.200 MHz read 33.0-36.0 dB and 417.600 and 422.400 MHz read 8.5-13.9 dB with the load fitted. A scan of all 40 captures for any line present at one absolute
frequency in at least 3 captures from centres at least 50 kHz apart found none. None of the fourteen 4.8 MHz-grid frequencies in 403.2-465.6 MHz falls inside this set's coverage, so that scan says nothing about the 4.8 MHz lines.

## What this shows and does not show
- These six lines depend on the antenna: with it removed they disappear. A comb generated in the receiver or the host would stay, as the 4.8 MHz lines do. So the 3.2 MHz and whole-MHz groupings are not receiver or host clock lines, at least for these six. They were seen with the antenna mainly at Highway 99 (site-local in the persistence pass),
  which fits something near that venue radiating and being picked up by the antenna. This record does not identify a source, and it does not exclude receiver-side mixing of an antenna-borne signal.
- Of the lines tested with the load fitted so far, the ones that persist are exactly the three on the 4.8 MHz grid: 403.200, 417.600 and 422.400 MHz. Two of them (403.200 and 422.400 MHz) also happen to be multiples of 3.2 MHz, and 416.000 and 448.000 MHz, which are multiples of 3.2 MHz but not of 4.8 MHz, are absent. So membership of the 3.2 MHz grid does not predict a receiver-side line,
  and the earlier excess of lines near multiples of 3.2 MHz and whole MHz is not evidence for a receiver-side clock comb (it may reflect an antenna-borne source with regularly spaced lines). The plan's reading is corrected accordingly.
- It is one set at one venue on one day, taken at a different place from where most of these lines were seen with the antenna. A line that was present at Highway 99 and absent here with the load fitted is what an antenna-borne line looks like, but a Highway 99 load-fitted set would be the direct check.
- The classifier is unchanged and still never emits `INSTRUMENT_ORIGIN_CONFIRMED`.

## Evidence
- Published in the dataset `bgilbert1984/scythe-uhf-rtl-sdr-evidence` as `data/canary_sets/lynn18900_load_20261129b/` (commit `6b2eeabc20eee202a462a4e315ab0334f6ce4676`): the 40 captures, capture script and log, `gate_eval.py`, `gate_results.json` and `line_measurements.json`; the dataset's captures table has 3,212 rows. 12 files were re-downloaded and matched `SHA256SUMS`.
- Local directory: `~/s521_runs/lynn18900_load_20261129b` (336 MB). No `tar | zstd` archive and no off-host copy has been made.
- In this repo: `scripts/s521_persistence/measure_line_in_capture_set.py` reproduces the table from the set directory.
