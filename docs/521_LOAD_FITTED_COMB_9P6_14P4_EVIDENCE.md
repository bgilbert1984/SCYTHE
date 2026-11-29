# §5.21 load-fitted comb: the 4.8 MHz grid is fully tested and follows multiples of 9.6 and 14.4 MHz; every persistent line now has a load-fitted observation (2026-11-29)

Evidence record and results. It changes no frozen file, test or behaviour, and it does not change the persistence classifier's wording: a control state is recorded next to a class and never changes it or confirms an origin. Everything about the venue, the antenna state and the 50 ohm load is the owner's statement and was not verified.

## Why this set was taken
The previous results (PR #524) left 16 of the 31 persistent lines, and 11 of the 14 frequencies on the 4.8 MHz grid (28.8 MHz / 6), without any load-fitted observation: no earlier load-fitted capture could observe them. This set was designed to close those gaps.

## What was captured
- `lynn18900_load_20261129c`: 88 captures at 29.0 dB, 2026-11-29, at Lynwood Rec Center, 18900 44th Ave W, Lynnwood (the owner stated the venue and that it had not changed), receiver SN 71874552 (E4000), rtl_tcp started fresh for the set. The owner stated "Load-On, Antenna Off" and gave the go-ahead for the capture "covering the remaining untested lines".
  A load-fitted set has no digest and no launch authorization; the statements are recorded in the capture log's purpose.
- 17 schedule tunings (10, 12, 18, 20, 25, 29, 30, 35, 36, 37, 43, 49, 51, 53, 54, 58, 60) chosen by a greedy cover so that each persistent line and 4.8 MHz-grid frequency that no earlier load-fitted capture could observe is observed by at least three of the four retune offsets; the standard tunings 0, 24 and 48 as a receiver-health
  check; and two custom centres outside the schedule (`tuning_index` 100: 408.000 MHz, 101: 432.000 MHz, each with line offsets of 150 and 300 kHz either side), because 408.000, 408.005 and 432.000 MHz fall between schedule tunings.
- Baseline result: the frozen gate passed 88/88 with no clipping; weaker-side excess 16.6 dB median (14.3 to 17.9), sample std 0.76 LSB; the floor at tunings 0, 24 and 48 is +0.05, -0.01 and -0.02 dB from the pooled load-fitted reference. The receiver was in its normal state.

## The 4.8 MHz grid with the load fitted
Each frequency is measured in every load-fitted capture, from all 15 load-fitted sets (560 captures), that can observe it (peak over the local floor within +-3 kHz; `LOAD_PRESENT` needs at least 60% of the observing captures at 6 dB or more, `LOAD_ABSENT` at least 80% under 3 dB):

| MHz | n (f = n x 4.8 MHz) | harmonic of | with the load | captures showing it / observing | median (dB) | strongest (dB) |
|---|---|---|---|---|---|---|
| 403.2 | 84 | 28.8 MHz (n divisible by 6) | present | 11/11 | 35.4 | 36.0 |
| 408.0 | 85 | neither (n has no factor 2 or 3) | ambiguous | 0/4 | 2.3 | 4.8 |
| 412.8 | 86 | 9.6 MHz only (n even) | present | 4/4 | 10.5 | 11.0 |
| 417.6 | 87 | 14.4 MHz only (n divisible by 3) | present | 8/8 | 11.8 | 13.9 |
| 422.4 | 88 | 9.6 MHz only (n even) | present | 12/12 | 11.7 | 12.7 |
| 427.2 | 89 | neither (n has no factor 2 or 3) | absent | 0/4 | 0.2 | 0.3 |
| 432.0 | 90 | 28.8 MHz (n divisible by 6) | present | 6/6 | 31.1 | 41.6 |
| 436.8 | 91 | neither (n has no factor 2 or 3) | absent | 0/4 | 0.3 | 0.4 |
| 441.6 | 92 | 9.6 MHz only (n even) | present | 4/4 | 13.7 | 14.5 |
| 446.4 | 93 | 14.4 MHz only (n divisible by 3) | present | 4/4 | 14.2 | 15.0 |
| 451.2 | 94 | 9.6 MHz only (n even) | present | 4/4 | 13.4 | 13.5 |
| 456.0 | 95 | neither (n has no factor 2 or 3) | ambiguous | 0/4 | 4.5 | 4.5 |
| 460.8 | 96 | 28.8 MHz (n divisible by 6) | present | 4/4 | 31.9 | 32.4 |
| 465.6 | 97 | neither (n has no factor 2 or 3) | absent | 0/3 | 0.2 | 0.2 |

**Nine of the fourteen are present, and the pattern is exact:** a frequency is present if and only if n is even or divisible by 3, that is, if it is a multiple of 9.6 MHz (28.8 / 3) or of 14.4 MHz (28.8 / 2). The five with no factor of 2 or 3 (n = 85, 89, 91, 95, 97) are absent (427.2, 436.8, 465.6 MHz) or weak and ambiguous
(408.0 and 456.0 MHz, 4.8 and 4.5 dB, neither clearly present nor clearly absent). The strength follows the same structure: the three multiples of 28.8 MHz itself are strongest (403.2: 35.4 dB median, 432.0: 31.1, 460.8: 31.9; the single strongest capture reads 41.6 dB), the multiples of 14.4 MHz only
are 11.8-14.2 dB and the multiples of 9.6 MHz only 10.5-13.7 dB.

What this fits: harmonics of clock frequencies derived from the 28.8 MHz reference (28.8, 14.4 and 9.6 MHz). That is a match, not a proof of where the lines are made. They are present with the antenna removed and the load fitted, at fixed absolute frequency from centres hundreds of kHz apart, so they do not come through the antenna.
This record does not separate the receiver from the host and the USB path (the dongle is on a usbip link), nor exclude a source radiating onto the dongle; it is one venue on one day for the newest captures (earlier ones were at other venues).

## What the antenna-on runs saw
The same frequencies in the 11 antenna-on runs, counting the visits that can observe each (eligibility mask, clipped visits excluded) and those where the detector found a line within +-2 kHz:

| MHz | harmonic of | antenna-on visits that can observe it | line detected | runs with a detection |
|---|---|---|---|---|
| 403.2 | 28.8 MHz | 97 | 95 | 11 of 11 |
| 412.8 | 9.6 MHz | 32 | 0 | 0 of 11 |
| 417.6 | 14.4 MHz | 32 | 6 | 2 of 11 |
| 422.4 | 9.6 MHz | 96 | 14 | 2 of 11 |
| 432.0 | 28.8 MHz | 22 | 18 | 10 of 11 |
| 441.6 | 9.6 MHz | 33 | 1 | 1 of 11 |
| 446.4 | 14.4 MHz | 75 | 20 | 9 of 11 |
| 451.2 | 9.6 MHz | 65 | 2 | 2 of 11 |
| 460.8 | 28.8 MHz | 22 | 19 | 11 of 11 |

The multiples of 28.8 MHz are seen in nearly every antenna-on visit that can observe them; the weaker 9.6 and 14.4 MHz members are mostly missed by the 10 dB detection threshold with the antenna on (detected in 0-27% of the visits that can observe them), because the antenna's own noise raises the floor. **A limitation of the persistence rule:** 432.000 and 460.800 MHz are among the strongest lines, but in each run
only two visits can observe them (the rule needs three), so they never appear among the persistent lines even though they are detected in 18 of 22 and 19 of 22 observing visits. Pooling visits across runs for strong lines would list them; that is not done here.

## Persistent lines: every one now has a load-fitted observation
178 distinct RF-fixed frequencies in the 11 runs; 31 persistent. **28 of the 31 are absent with the load fitted (they depend on the antenna) and 3 are present (403.200, 417.600 and 422.400 MHz); none is ambiguous and none is unobserved** (PR #524 had 12, 3 and 16). The antenna-dependent group includes the widest multi-site lines,
**452.050 MHz (6 of 10 observing runs, up to 38 dB) and 464.906 MHz (6 of 10, up to 24 dB)**, which read 0.2-0.4 dB with the load: they come through the antenna and are not receiver lines.

| MHz | class | runs detecting / observing | venues detecting | load-fitted control | load captures showing it / observing | strongest with the load (dB) |
|---|---|---|---|---|---|---|
| 400.9065 | multi site partial | 2/11 | lynn4323, muk12426 | absent | 0/56 | 0.7 |
| 401.2380 | site local persistent | 2/11 | hwy99 | absent | 0/56 | 0.4 |
| 403.2000 | consistent with internal mixing | 11/11 | harbourpointe, hwy99, lynn19200, lynn4323, muk12426, muk12502, sea6thave | present | 11/11 | 36.0 |
| 404.9920 | site local persistent | 2/10 | hwy99 | absent | 0/5 | 0.3 |
| 405.0020 | site local persistent | 2/10 | hwy99 | absent | 0/5 | 0.5 |
| 408.0050 | site local persistent | 2/10 | hwy99 | absent | 0/4 | 0.3 |
| 410.6560 | site local persistent | 2/11 | hwy99 | absent | 0/4 | 0.2 |
| 410.6720 | site local persistent | 2/11 | hwy99 | absent | 0/4 | 0.3 |
| 417.6000 | multi site partial | 2/10 | hwy99, muk12502 | present | 8/8 | 13.9 |
| 419.9915 | multi site partial | 2/11 | lynn4323, muk12426 | absent | 0/3 | 0.4 |
| 422.4000 | multi site partial | 2/11 | hwy99, muk12502 | present | 12/12 | 12.7 |
| 426.0020 | site local persistent | 2/11 | hwy99 | absent | 0/60 | 0.7 |
| 431.5855 | site local persistent | 2/10 | hwy99 | absent | 0/8 | 0.3 |
| 432.0660 | site local persistent | 2/11 | hwy99 | absent | 0/7 | 0.3 |
| 438.7550 | site local persistent | 2/10 | hwy99 | absent | 0/4 | 2.1 |
| 439.0775 | multi site partial | 2/10 | lynn4323, muk12426 | absent | 0/4 | 0.4 |
| 442.4860 | site local persistent | 2/11 | hwy99 | absent | 0/4 | 0.4 |
| 445.0495 | site local persistent | 2/11 | hwy99 | absent | 0/53 | 1.5 |
| 445.0550 | site local persistent | 3/11 | hwy99 | absent | 0/54 | 1.2 |
| 447.9170 | site local persistent | 2/11 | hwy99 | absent | 0/4 | 0.3 |
| 448.0003 | multi site partial | 3/11 | hwy99, muk12426 | absent | 0/4 | 0.4 |
| 449.9970 | multi run single site others unclear | 2/11 | hwy99 | absent | 0/46 | 0.7 |
| 450.0020 | site local persistent | 3/11 | hwy99 | absent | 0/46 | 1.0 |
| 450.0610 | site local persistent | 2/11 | muk12502 | absent | 1/60 | 6.2 |
| 452.0500 | multi site partial | 6/10 | hwy99, muk12426, muk12502 | absent | 0/3 | 0.2 |
| 452.4340 | multi site partial | 4/11 | hwy99, lynn19200, lynn4323 | absent | 0/4 | 0.4 |
| 454.0560 | site local persistent | 2/11 | hwy99 | absent | 0/4 | 0.5 |
| 454.2500 | multi site partial | 3/10 | hwy99, lynn19200, lynn4323 | absent | 0/4 | 0.8 |
| 454.2560 | multi site partial | 3/10 | hwy99, lynn19200, lynn4323 | absent | 0/4 | 0.3 |
| 456.0050 | multi run single site others unclear | 2/11 | hwy99 | absent | 0/4 | 0.2 |
| 464.9060 | multi site partial | 6/10 | hwy99, lynn19200, lynn4323, muk12426, muk12502 | absent | 0/4 | 0.4 |

Single-run lines (147): 130 absent, 2 present (444.289 MHz, the weak line found in #524, and 446.400 MHz, the 14.4 MHz harmonic above), 2 ambiguous and 13 unobserved.

## The 3.2 MHz grid
Of the 3.2 MHz-grid members not on the 4.8 MHz grid, 11 of 14 can now be observed with the load and all 11 are absent (at most 1.0 dB): 406.4, 409.6, 416.0, 419.2, 425.6, 435.2, 438.4, 444.8, 448.0, 454.4 and 457.6 MHz. 428.8, 464.0 and 467.2 MHz remain unobserved. Membership of the 3.2 MHz grid does not predict a receiver-side line; the relevant structure is multiples of 9.6 and 14.4 MHz.

## Limits
- The thresholds (6 dB present, 3 dB absent, 60% / 80% of the observing captures, at least 3 captures) are my choices, hashed into the results; the two ambiguous grid members (408.0 and 456.0 MHz) sit between them.
- `LOAD_ABSENT` means absent in the load-fitted captures that could observe it, taken at other times and venues; a receiver-side line that comes and goes would be missed.
- The harmonic relationship is a match against clock-derived frequencies, not an identification of the generating circuit. The classifier still never emits `INSTRUMENT_ORIGIN_CONFIRMED`; whether this and the earlier load-fitted measurements justify a stronger label is a decision for the owner.
- The persistence rule's three-visit minimum hides strong lines that only two visits per run can observe (432.000 and 460.800 MHz);  the weaker 9.6 and 14.4 MHz members are mostly missed by the detection threshold with the antenna on.

## Evidence and reproducibility
- Published in the dataset `bgilbert1984/scythe-uhf-rtl-sdr-evidence` as `data/canary_sets/lynn18900_load_20261129c/` (commit `9783c6c742323f23b6c9ac821043e7afb3b2624f`): the 88 captures, capture script and log, `gate_eval.py`, `gate_results.json` and `line_measurements.json`; the captures table has 3,300 rows. 12 files were re-downloaded and matched `SHA256SUMS`.
- The dedirock mirror was updated to that revision (2,857 files, 0 mismatches, 15 load-fitted sets) and the persistence pass rerun there (11 runs, 560 load-fitted captures); results in `scripts/s521_persistence/results_with_load_controls_20261129_rev9783c6c7.json` (provenance: dataset revision, per-document hashes, code and configuration hashes, software commit `738e2490e101a41c79e95db1d8d328cda1609f42`).
  The previous results file is marked superseded.
- Local directory: `~/s521_runs/lynn18900_load_20261129c` (738 MB). No archive or off-host copy.
