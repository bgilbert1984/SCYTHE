# §5.21 load-fitted baseline at 12502 Mukilteo Speedway, with the 403.200 MHz line measured with no antenna (2026-11-28)

Evidence record. It changes no frozen file, test or behaviour, and it does not change the persistence classifier's wording. Everything about the venue and the 50 ohm load is the owner's statement and was not verified.

## Why this set was taken
The persistence pass over the nine antenna-on runs found a line at 403.200 MHz at all five venues in every run that could observe it (up to 33 dB), at the same absolute frequency whichever way the receiver was tuned, equal to 14 x 28.8 MHz, the receiver's reference-clock
frequency. It was classified `CONSISTENT_WITH_INTERNAL_MIXING` and left as a hypothesis because no terminated-input measurement could observe it: none of the standard eight load-fitted tunings reaches 403.2 MHz. This set adds the three schedule tunings that can.

## What was captured
- `muk12502_load_20261128`: 44 captures, 2026-11-28 from 08:27:07 to 08:28:51 PST, at 12502 Mukilteo Speedway, Mukilteo, WA (venue stated by the owner), gain 29.0 dB, receiver SN 71874552 (E4000), rtl_tcp on 127.0.0.1:1234 at 2,048,000 S/s, started fresh for the set.
- The standard 8 tunings (schedule indices 0, 8, ..., 56) at the 4 retune offsets (0, -100, +200, -50 kHz), as in the other load-fitted sets, plus tunings 4, 5 and 6 at the same offsets. Those three (centres 402.46, 403.49 and 403.94 MHz) are the only schedule tunings from which 403.200 MHz falls inside the eligible part of the pass-band.
- The owner stated "Antenna-Off, 50 Ohm Load-On" and the venue, and chose this capture with "Option 1, load baseline at 12502 Mukilteo, include the 403.2 MHz tunings". A load-fitted set has no digest and no launch authorization. An earlier message in the same session confirmed a digest for an antenna-on declaration while stating Load-On;
  that was not acted on, because the declaration said the antenna was connected, and the owner then chose this procedure instead. The capture log records the owner's statements as its purpose.
- It was taken before Suricata was started on the Windows host that day (Suricata started at 08:50 PST; none had been running since 2026-10-14).

## Baseline result
The frozen gate passed 44/44 with both canary lines detected on every capture and no clipping. Weaker-side excess 16.6 dB median (14.2 to 17.5), sample std 0.77 LSB, both in line with the earlier load sets (16.6-16.9 dB, 0.75-0.77 LSB). On the standard 8 tunings the floor is +0.08 dB (lower-band mean) and +0.04 dB (upper) from the pooled
load-fitted reference, i.e. within the earlier sets' +-0.2 dB. The three extra tunings have no floor reference, so their floor-rise values are empty in the dataset. The receiver was in its normal state for this measurement.

## 403.200 MHz with the load fitted
Measured by `scripts/s521_persistence/measure_line_in_capture_set.py SET_DIR 403200000` (peak level over the local floor within +-3 kHz of the expected bin, same eligibility mask as the persistence pass):

| capture | centre (MHz) | offset of 403.200 MHz from the centre (kHz) | peak over floor (dB) | peak at (MHz) |
|---|---|---|---|---|
| t004_d+0 | 402.4555 | +744.5 | 36.0 | 403.2000 |
| t004_d-100000 | 402.3555 | +844.5 | 35.6 | 403.2000 |
| t004_d+200000 | 402.6555 | +544.5 | 35.7 | 403.2000 |
| t004_d-50000 | 402.4055 | +794.5 | 35.7 | 403.2000 |
| t005_d+0 | 403.4928 | -292.8 | 33.6 | 403.1998 |
| t005_d-100000 | 403.3928 | -192.8 | 33.0 | 403.1998 |
| t005_d+200000 | 403.6928 | -492.8 | 34.5 | 403.1998 |
| t005_d-50000 | 403.4428 | -242.8 | 33.3 | 403.1998 |
| t006_d+0 | 403.9410 | -741.0 | 35.4 | 403.2000 |
| t006_d-100000 | 403.8410 | -641.0 | 35.4 | 403.2000 |
| t006_d-50000 | 403.8910 | -691.0 | 35.5 | 403.2000 |

(`t006_d+200000` puts 403.2 MHz beyond the pass-band edge and is not a measurement of it.) In all 11 captures that can observe it the line is present at 33.0-36.0 dB (median 35.4), at 403.1998-403.2000 MHz (spread 0.3 kHz, under one 0.5 kHz bin), from centres between 402.36 and 403.94 MHz, an offset range of -741 to +845 kHz.
For comparison, the mean level of the line in the nine antenna-on runs was 15.3 to 33.1 dB (median 27.6; the 15.3 dB is the 6th Ave run, where the receiver was overloaded).

## What this shows and does not show
- With the antenna removed and the load fitted, the line is still there, at a similar or higher level than with the antenna, at the same absolute frequency while the tuned centre moves by 1.6 MHz. A signal that arrives through the antenna would be removed by the load, and a spur fixed relative to the centre would move with it. So the line does not
  come through the antenna port, and it is not a fixed-offset artefact of the tuner. Together with its frequency (14 x 28.8 MHz) this supports an origin on the receiver or host side, as the persistence pass hypothesized.
- It does not separate the receiver itself from the host and the USB path (the dongle is on a usbip link to the Windows host), nor exclude a source radiating directly onto the dongle's case. Its presence at five venues in every antenna-on run, at the same frequency, makes a local radiator unlikely but does not exclude one.
- It is one set at one venue on one day. The classifier is unchanged: it still never emits `INSTRUMENT_ORIGIN_CONFIRMED`. Whether this measurement meets the bar for that label (the review of #516 asked for a controlled independent discrimination test) is a decision for the owner and is not made here.
- The nine antenna-dependent lines that were absent with the load fitted on 2026-11-27 and this line that is present with it are consistent with the load being a real test: lines that enter through the antenna disappear, this one does not. They still do not exclude receiver-generated mixing of antenna-borne signals for the lines that disappeared.
- The 417.600 and 422.400 MHz lines (multiples of 4.8 MHz, the same clock family) are not covered by this set. Capturing them with the load fitted would test the clock-comb hypothesis the same way.

## Evidence
- Published in the dataset `bgilbert1984/scythe-uhf-rtl-sdr-evidence` as `data/canary_sets/muk12502_load_20261128/` (commit `bb14a9910d4b6615096a4b9c8c0ee8c1a2f47f03`): the 44 captures, capture script and log, `gate_eval.py` and `gate_results.json`; the dataset's captures table has 2,932 rows. 12 files were re-downloaded and matched `SHA256SUMS`.
- Local directory: `~/s521_runs/muk12502_load_20261128` (369 MB). No `tar | zstd` archive and no off-host copy has been made.
- In this repo: `scripts/s521_persistence/measure_line_in_capture_set.py` (with 3 unit tests) reproduces the table above from the set directory.
