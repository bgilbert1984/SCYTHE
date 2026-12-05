# §5.21 slice 3A (observation only): line dynamics and the sequential-dwell scan on 17 runs (2026-12-04)

Evidence record and results. It changes no frozen file, test or behaviour: `line_dynamics.py` is unchanged since #530 and the persistence code since #531. No audio is demodulated or kept, and nothing here says a line carries voice, or where it comes from. Tags describe a 2.05 s window.
Run on dedirock at dataset revision `47d84a864a64cc68e3cc0dc064214eb34f97fe8b` over the 17 runs and 19 load-fitted sets (3,835 windows, each checked against its manifest sha256; 0 errors) from the settled-mode detection documents and the 17-run persistence results of `docs/521_PERSISTENCE_17RUNS_AND_CROSS_VENUE_EXCESS_EVIDENCE.md`. Results: `line_dynamics_lines_20261204_rev47d84a86.json`, `line_dynamics_scan_20261204_rev47d84a86.json`. Compared with the 13-run results of `docs/521_LINE_DYNAMICS_EVIDENCE.md`. Every window is measured on its settled part (trimmed at its onset); 73 windows had fewer than 0.6 s settled and are not analysed.

## Line tags (`lines`): 85 persistent lines
| | 13 runs (38 lines) | 17 runs (85 lines) |
|---|---|---|
| majority tag, unmodulated-carrier-like | 17 | 47 |
| multi-line-or-modulated | 19 | 31 |
| narrow drift or slow modulation | 1 | 4 |
| **keyed or pulsed** | **0** | **2** |
| narrowband modulated-like | 1 | 1 |
| antenna-on measurements | 612 | 1,370 (carrier-like 661, multi-line 555, keyed 117, drift 24, narrowband 12, low SNR 1) |
| load-fitted measurements | 863 | 2,153 (low SNR 1,969, carrier-like 134, keyed 26, multi-line 17, too short 7) |

- **Positive control holds.** The load-present lines read the same with and without the antenna: 403.200 MHz is carrier-like in 137 of 137 antenna-on measurements and 20 of 20 load-fitted ones; 436.096 MHz 9 of 9 and 3 of 3; 468.992 MHz 6 of 6 and 3 of 3; 452.608 MHz 12 of 13 and 9 of 9; 446.400 MHz 42 of 55 (13 multi-line) and 9 of 10; 417.600 MHz 11 of 14 and 10 of 11. **444.2885 MHz is the exception:** carrier-like in 4 of 7 antenna-on measurements and in 40 of 51 load-fitted ones, but tagged keyed in 11 load-fitted ones (3 each in `lynn19200_load_20261128` and `lynnwood_antoff_20261116`), so its time structure varies between captures.
- **Negative control holds.** 1,969 of the 2,153 load-fitted measurements are low SNR (the antenna-dependent lines are absent with the load). The 26 keyed load-fitted measurements are mostly the receiver-side lines (444.2885 MHz above; 455.9985 MHz in 4 captures of `lynn18900_load_20261129c`) and a few at 411.392, 417.600, 422.3995, 446.400 and 464.896 MHz.
- **Two lines are now majority keyed**, where the 13-run result had none: **417.787 MHz** (4 of 6 measurements, all in the two Highway 99 runs of 2026-12-02, duty 0.72 to 0.87; site-local, load absent) and **455.9985 MHz** (7 of 13, in the 19200 44th Ave W, 11817 Harbour Pointe Blvd and 12426 Mukilteo Speedway runs, duty 0.25 to 0.76; load ambiguous). Each rests on six or thirteen windows, the duty values are well under a clean on-off keying, and the tag says only that the line is not on for the whole settled window.
- **The Highway 99 pair** (538 mm and 173 mm, 259 measurements): carrier-like 158, multi-line 80, keyed 21. **430.074 MHz** (persistent in both runs, load absent) is carrier-like in 10 of 10 measurements, widths 15.6 to 19.5 Hz (the resolution floor), duty 1.0: a steady line, not a dwell. The two runs are one venue on one day, so they are not independent.
- 445.0495 MHz (22 measurements) reads multi-line or keyed in every window, and 449.9932 MHz is multi-line in 62 of 70 and keyed in 8. These sit in the crowded 445 and 450 MHz groups, where neighbouring lines within +-8 kHz lower the peak-power share, as before.

## Sequential-dwell scan (`scan`): still no evidence of a hopping transmitter
- 3,835 windows; 3,762 analysed (2,908 antenna-on, 854 load-fitted), 73 too short once settled.
- **Loose test** (any sequence of 3 or more narrowband events at different frequencies): 729 antenna-on windows (25.1%) and **1** load-fitted window (`lynn19401_load_20261201`, position 55; the 13-run result had none). As before these are mostly marginal lines flickering across the threshold, not one transmitter moving.
- **Strict test** (events isolated in time at frequencies that do not repeat): **20 antenna-on windows (0.69%) and 0 load-fitted windows**, the same 20 as in the 13-run result; **the 536 newly analysed windows, including the whole 2026-12-02 pair, add none.** 19 chains have 3 dwells and 1 has 4, each 20 to 140 ms. Eight span 8.6 to 59 kHz (seven span 8.6 to 19.6 kHz); twelve span 270 kHz or more, which is what independent bursty sources can do by chance. By run: 7 at 12502 Mukilteo Speedway on 11-17, 5 at Highway 99 on 11-26, 3 at 19200 44th Ave W, and one each at five other runs.
- **430.08 MHz stays the one recurring frequency**, in the same two windows: a 4-dwell chain at 430.073 to 430.089 MHz (span 15.8 kHz, 2026-11-17, position 21) and a 3-dwell chain at 430.075 to 430.084 MHz (span 8.6 kHz, 2026-11-18, position 185). No chain in the 2026-12-02 runs lies near it.

## What this does not show
- No claim of voice, of modulation type, of a transmitter or of an origin. A width or a flicker tells nothing about content, and a 2 s window cannot support transcripts.
- The tags rest on one window each; the thresholds (width 40 Hz, 500 Hz, 12 kHz; share 0.8; duty 0.9) were set on synthetic signals and are not tuned to the data. The two newly keyed lines have few measurements.
- A slow rotation (minutes) cannot be tested from 7-minute runs with 3 to 12 covering visits per frequency; the strict test misses a hopper that has another narrowband event on air at the same time.
- The 22 persistent lines added by the 17-run pass are mostly the same-day Highway 99 pair counted as two runs (see the persistence record), so their tags are not independent either.
