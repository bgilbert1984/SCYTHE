# §5.21 load-fitted baseline at 18900 44th Ave W, with the 417.600 and 422.400 MHz lines measured with no antenna (2026-11-29)

Evidence record. It changes no frozen file, test or behaviour, and it does not change the persistence classifier's wording. Everything about the venue and the 50 ohm load is the owner's statement and was not verified.

## Why this set was taken
The persistence pass listed three persistent lines on multiples of 4.8 MHz (28.8 MHz / 6): 403.200, 417.600 and 422.400 MHz. The load-fitted set `muk12502_load_20261128` (PR #520) showed 403.200 MHz present with the antenna off and the load fitted. This set tests the other two the same way. The standard eight
load-fitted tunings cannot observe either line, so it adds the schedule tunings that can.

## What was captured
- `lynn18900_load_20261129`: 48 captures, 2026-11-29 from 09:05:13 to 09:07:06 PST, at 18900 44th Ave W, Lynnwood, WA 98036 (venue stated by the owner), gain 29.0 dB, receiver SN 71874552 (E4000), rtl_tcp on 127.0.0.1:1234 at 2,048,000 S/s, started fresh for the set.
- The standard 8 tunings (schedule indices 0, 8, ..., 56) at the 4 retune offsets (0, -100, +200, -50 kHz), plus tunings 18, 21, 22 and 23 at the same offsets. Tuning 18 (centre 417.087 MHz) can observe 417.600 MHz; tunings 21, 22 and 23 (421.704, 422.156 and 422.739 MHz) can observe 422.400 MHz.
- The owner stated "Antenna-Off > Load-On" and then, choosing the comb option, "with comb, venue is 18900 44th Ave W". A load-fitted set has no digest and no launch authorization. The message that first gave the venue also carried a digest for an antenna-on declaration whose antenna field said the antenna was connected, which contradicted
  the stated Antenna-Off and Load-On; that digest was not used, and the capture log records this. The owner's statements are recorded in the log's purpose.

## Baseline result
The frozen gate passed 48/48 with both canary lines detected on every capture and no clipping. Weaker-side excess 16.3 dB median (14.8 to 18.1), sample std 0.77 LSB, both in line with the earlier load sets (16.6-16.9 dB, 0.75-0.77 LSB). On the standard 8 tunings the floor is +0.05 dB (lower-band mean) and +0.08 dB (upper) from the pooled load-fitted reference,
within the earlier sets' +-0.2 dB. The four extra tunings have no floor reference, so their floor-rise values are empty in the dataset. The receiver was in its normal state for this measurement.

## The two lines with the load fitted
Measured by `scripts/s521_persistence/measure_line_in_capture_set.py SET_DIR FREQ_HZ` (peak level over the local floor within +-3 kHz of the expected bin, same eligibility mask as the persistence pass):

**417.600 MHz** (4 captures, all of tuning 18):

| capture | centre (MHz) | offset from the centre (kHz) | peak over floor (dB) | peak at (MHz) |
|---|---|---|---|---|
| t018_d+0 | 417.0874 | +512.6 | 11.7 | 417.5999 |
| t018_d-100000 | 416.9874 | +612.6 | 11.8 | 417.5999 |
| t018_d+200000 | 417.2874 | +312.6 | 11.3 | 417.5999 |
| t018_d-50000 | 417.0374 | +562.6 | 13.9 | 417.5999 |

**422.400 MHz** (12 captures, tunings 21, 22 and 23):

| capture | centre (MHz) | offset (kHz) | peak over floor (dB) | peak at (MHz) |
|---|---|---|---|---|
| t021_d+0 | 421.7042 | +695.8 | 11.7 | 422.4002 |
| t021_d-100000 | 421.6042 | +795.8 | 11.6 | 422.3997 |
| t021_d+200000 | 421.9042 | +495.8 | 11.4 | 422.4002 |
| t021_d-50000 | 421.6542 | +745.8 | 11.4 | 422.3997 |
| t022_d+0 | 422.1561 | +243.9 | 11.5 | 422.4001 |
| t022_d-100000 | 422.0561 | +343.9 | 11.9 | 422.4001 |
| t022_d+200000 | 422.3561 | +43.9 | 8.5 | 422.4001 |
| t022_d-50000 | 422.1061 | +293.9 | 11.7 | 422.4001 |
| t023_d+0 | 422.7389 | -338.9 | 12.0 | 422.3999 |
| t023_d-100000 | 422.6389 | -238.9 | 11.7 | 422.3999 |
| t023_d+200000 | 422.9389 | -538.9 | 12.7 | 422.3999 |
| t023_d-50000 | 422.6889 | -288.9 | 12.0 | 422.3999 |

Summary: 417.600 MHz is present in all 4 captures at 11.3-13.9 dB (median 11.7) and 422.400 MHz in all 12 at 8.5-12.7 dB (median 11.7), each with the peak at the same absolute frequency (spread 0.0 and 0.5 kHz, at most one 0.5 kHz bin) from centres 0.3 and 1.3 MHz apart.
The lowest value (8.5 dB, t022_d+200000) is the capture where the line sits only 43.9 kHz from the centre, close to the DC guard.

**Controls.** The same measurement at four frequencies 50 kHz either side of the lines (417.550, 417.650, 422.350 and 422.450 MHz) reads 0.1 to 0.4 dB with the peak position wandering over 3.0 to 5.2 kHz, i.e. noise. So the 8.5-13.9 dB readings above are real lines, not the highest point of a noise floor.
For comparison, the mean level of these two lines in the antenna-on runs, where the persistence pass detected them, was at most 12.7 dB (417.600 MHz) and 11.2 dB (422.400 MHz).

## What this shows and does not show
- With the antenna removed and the load fitted, both lines are still there, at levels like those seen with the antenna, at the same absolute frequency while the tuned centre moves by hundreds of kHz. So neither comes through the antenna port, and neither is a fixed-offset artefact of the tuner. Together with 403.200 MHz (PR #520) that makes three lines
  on the 4.8 MHz grid, all present with no antenna, which supports a clock-derived comb on the receiver or host side, as the persistence pass hypothesized.
- It does not separate the receiver itself from the host and the USB path (the dongle is on a usbip link), nor exclude a source radiating directly onto the dongle's case. It is one set at one venue on one day.
- The classifier is unchanged: it still never emits `INSTRUMENT_ORIGIN_CONFIRMED`, and whether this and the 403.200 MHz measurement are enough for a stronger label is a decision for the owner, not made here.
- The lines on the 3.2 MHz and whole-MHz groups (for example 448.000, 405.002, 426.002 and 450.002 MHz) are not covered by this set.
- Lines that depend on the antenna, for example the nine absent with the load fitted on 2026-11-27, behave differently: they disappear. They are not shown here to be free of receiver-side mixing.

## Evidence
- Published in the dataset `bgilbert1984/scythe-uhf-rtl-sdr-evidence` as `data/canary_sets/lynn18900_load_20261129/` (commit `fadcbedc2bf293fbfa0482f1fb11dc3a90a855f8`): the 48 captures, capture script and log, `gate_eval.py` and `gate_results.json`; the dataset's captures table has 3,172 rows. 12 files were re-downloaded and matched `SHA256SUMS`.
- Local directory: `~/s521_runs/lynn18900_load_20261129` (403 MB). No `tar | zstd` archive and no off-host copy has been made.
- In this repo: `scripts/s521_persistence/measure_line_in_capture_set.py` reproduces the tables above from the set directory.
