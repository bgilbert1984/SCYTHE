# §5.21 slice 3A (observation only): the persistent lines in time and bandwidth, a sequential-dwell scan, and an acquisition-start transient (2026-11-30)

Evidence record and results. It changes no frozen file, test or behaviour. No audio is demodulated or kept, and nothing here says a line carries voice, or where it comes from. Tags describe a 2.05 s window.

## What was done
New script `scripts/s521_persistence/line_dynamics.py` (numpy only, 16 unit tests on synthetic IQ: carrier, keyed carrier, FM by a tone, voice-like FM, drifting carrier, noise, hopper, flickering lines, start-up transient), run on dedirock at dataset revision `f1e18ed253fb78662504ee9462690b0837098e97`
over the 13 runs and 16 load-fitted sets (3,032 windows, each checked against its manifest sha256; 0 errors), from the detection documents of the 13-run rerun (#528). Results: `line_dynamics_lines_20261130_revf1e18ed2.json`, `line_dynamics_scan_20261130_revf1e18ed2.json`.
- `lines`: for each of the 38 persistent lines and every visit that detected it, the window is channelized to +-16 kHz around the line and measured: 10%-of-peak width (resolution 3.9 Hz, so the narrowest reading is 15.6 Hz), the share of signal power in the peak line within +-8 kHz, on/off structure in 20 ms blocks, and drift. A descriptive tag follows.
  The same measurement is made at the same frequency in every load-fitted capture that can observe it (negative control: 863 measurements).
- `scan`: every window in 20 ms slices; narrowband transients that are not continuous, and chains of them at different frequencies one after another.

## Finding 1: the first 0.5-1.3 s of an antenna-on window is not steady-state
My first pass tagged 596 of 611 line measurements "keyed" with a duty of about 0.6, including 403.200 MHz, which is a clean carrier with the load fitted. Looking at the blocks, the line is absent for the first ~40 blocks and then on for the rest, at the same time in visits at different tunings.
The strong lines of a window reach half of their late-window power only after a median of **26-64 slices (0.52-1.28 s) in the 13 antenna-on runs** (per run: 0.52 s Highway 99 O'Finnigans to 1.28 s 4323 196th St SW; Alderwood 1.24 s; 304 Lincoln Ave 0.76 s; 19200 44th Ave W 1.16 s).
In the five load-fitted sets that had a line strong enough to judge, the same measure is **2-8 slices (0.04-0.16 s)**; most load-fitted sets had no line strong enough to judge, so this comparison rests on five sets.
- The early samples do not show the previous tuning's band at the previous LO offsets (the previous LO was 15-40 MHz away in the cases checked), and show almost no stable lines (strongest 2-12 dB). **The cause is not established.** Candidates: tuner or PLL settling after the retune, and rtl_tcp or USB buffering of pre-retune samples (the default rtl_tcp buffering is of the order of one second at this sample rate). Neither was tested.
- **Consequence for the numbers so far.** Each antenna-on window's spectrum has averaged over a transient start, so a continuous line reads about 1.3-4.3 dB lower than its settled strength (settled fraction 0.37-0.75 of the window), and the 10 dB detection threshold and the visit gate see that diluted figure.
  That makes detection counts conservative; I have not measured whether lines in the unsettled head ever produce a detection of their own, so I do not claim the persistence results are unaffected. The persistence pass has not been rerun on the settled part.
- Everything below measures the **settled part only** (each window trimmed at its onset); windows with fewer than 0.6 s settled (68 of 3,032) are not analysed, and a window with no strong line to judge by is analysed untrimmed (1,321 of the 2,372 analysed antenna-on windows). The load-fitted captures are analysed the same way.

## Finding 2: what the persistent lines look like in the settled window
Tags, by the line's majority over its settled measurements (38 persistent lines): **17 unmodulated-carrier-like, 19 multi-line-or-modulated, 1 narrow drift or slow modulation, 1 narrowband modulated-like. No line is keyed or pulsed in a settled window** (duty 0.95-1.0). Tags over all 612 antenna-on measurements: carrier-like 288, multi-line-or-modulated 226, keyed 48, narrowband modulated-like 9, narrow drift 4, low SNR 3, too short 34.
- **Positive control works.** The three instrument-origin-candidate lines are carrier-like in antenna-on windows (403.200 MHz 102 of 102, 417.600 MHz 6 of 6, 422.400 MHz 20 of 20, widths 15.6-19.5 Hz) and in the load-fitted captures at the same frequency (11 of 11, 7 of 8, 12 of 12). The same line gets the same tag with and without the antenna.
- **Negative control works.** At the antenna-dependent lines' frequencies, 812 of the 863 load-fitted measurements are low SNR (the lines are absent), the others are the three instrument lines and 13 multi-line cases.
- **Carrier-like lines** (all at the 15.6-20 Hz resolution floor, so narrower than the measurement can show): 401.238, 408.005, 420.0175, 426.002, 432.066, 438.755, 439.0775, 447.917, 450.061 and 456.005 MHz, and most of 444.896, 448.000 and 442.486 MHz.
- **Spread lines.** Seven lines are wider or structured, with 10%-widths of 66-527 Hz and little of their power in the peak: 452.050 (109 Hz), 452.434 (277), 454.056 (404), 454.250 (527), 454.256 (176), 464.906 MHz (223), and 431.5855 MHz (66, tagged slow drift). Of these, 452.050 and 464.906 MHz are the widest multi-site lines. The width is a measured fact; whether it is sidebands, modulation or phase noise is not determined.
- **Crowded groups.** The 445 MHz group and 449.997/450.002 MHz read multi-line because other persistent lines lie within +-8 kHz of each, so the "share of power in the peak" drops (0.3-0.7); this is a neighbour effect and not evidence of modulation.

## Finding 3: no evidence of a rotating or hopping transmitter in the existing windows
- **Within a window (20 ms slices, 2,372 settled antenna-on windows, 592 load-fitted windows).** The loose test (any sequence of 3 or more narrowband events at different frequencies, each starting as the last ends) finds chains in 634 antenna-on windows (26.7%) and none in the load-fitted ones, but those are one marginal set of lines flickering across the per-slice threshold, not one transmitter moving.
  The strict test (events isolated in time, so one at a time, at frequencies that do not repeat) finds **20 antenna-on windows (0.84%) and 0 load-fitted windows**, all of 3 or 4 dwells of 40-160 ms. Seven of the 20 span 9-20 kHz (a signal that wanders or steps by a few kHz), one spans 59 kHz, and twelve span 270 kHz-1.8 MHz, which at 3 events per quiet window is what independent bursty sources can do by chance.
  The only frequency that recurs across runs is near **430.080 MHz** (a 4-dwell chain in the 2026-11-17 Mukilteo run and another in 2026-11-18, steps of 4-12 kHz around it). The strict test misses a hopper that has another narrowband event on air at the same time.
- **Across visits (schedule position; there is no per-visit time).** The persistence pass records 48 run-level intermediate states (a line seen in 20-60% of the covering visits) at 35 frequencies, 7 of them persistent lines. 18 of the 48 are 1 detection in 3 covering visits, so most are chance-level marginal detections. A slow rotation (minutes) cannot be tested from 7-minute runs with 3-12 covering visits per frequency.

## What this does not show
- No claim of voice, of modulation type, of a transmitter or of an origin. A width or a flicker tells nothing about content, and a 2 s window cannot support transcripts.
- The tags rest on one window each; the thresholds (width 40 Hz, 500 Hz, 12 kHz; share 0.8; duty 0.9) were set on synthetic signals and are not tuned to the data.
- The settling onset is judged by the window's own strong lines: a window whose strong lines are themselves keyed would give a late onset.

## Suggested next steps (not done)
1. Rerun the persistence pass on the settled part of each window and compare its lines with the 13-run results (dedirock, same mirror).
2. A short test at the receiver to find the cause of the start-up transient (record the first 3 s after a retune with the load fitted). If it is a fixed delay, recording after it needs a new run declaration, which is the owner's decision.
3. A dwell capture at 430.080 MHz if the owner wants the one recurring candidate looked at.
