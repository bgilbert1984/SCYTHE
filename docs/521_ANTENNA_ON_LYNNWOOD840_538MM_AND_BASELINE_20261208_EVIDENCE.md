# §5.21 antenna-on observation with a 538 mm antenna and the load-fitted baseline: 3000 184th St SW #840, Lynnwood (2026-12-08)

Evidence record of one run and its baseline at a new venue. It changes no frozen file, test or behaviour. Everything about the venue, the antenna and the 50 ohm load is the owner's statement and was not verified. **The run and the baseline were made in an earlier working session; their directories were found complete afterwards and were published under the owner's instruction to add them to the dataset.**

## Part 1. The antenna-on run
- Run `521-ANTENNA-ON-538MM-3000-184th-St-SW-#840-20261208` by `rf_antenna_on_run.py` (run-path files unchanged), 2026-12-08 from 17:04:29 to 17:12:01 PST, at 3000 184th St SW #840, Lynnwood, WA 98037 (`site_key` `lynnwood840`, a new address), antenna connected, gain 29.0 dB, receiver SN 71874552 (E4000), rtl_tcp on 127.0.0.1:1234 at 2,048,000 S/s, on its first attempt, with the same seed and 192-visit schedule as the other runs. The `#` of the run id and of the local directory name is dropped from the dataset set id (`run_20261208_lynnwood840_538mm`).
- Antenna and load: the owner's confirmation ("5.21 Run Authorized > Digest ...") **stated neither the antenna length, the venue nor the load state.** The 538 mm length is taken from the run id the owner wrote in the declaration, the venue from the declaration's site, and the run is an antenna-on run (load not fitted). The launch authorization records each of these as taken from the declaration and not as the owner's statements, and that no photograph had been provided when it was written.
- Authorization chain: frozen declaration sha256 `94b86ebe...2d795c`; run declaration digest `fb7402de863acddcfa8057ed35da8c5a286fdc12f1d5c567b1c7c45ad05a8e92`, which matches the canonical digest of the declaration body (re-computed for this record); launch authorization sha256 `e0a961adcb4f00618d05e674af4e84a8f70c06e5ae28c5a09249f7d99b8a2ab4`, status AUTHORIZED on the owner's own confirmation naming that digest (recorded verbatim).
- Evidence class `ANTENNA_ON_OBSERVATION_ONLY`: no catalogue entries, classifications or promotions.

### Antenna placement (from a photograph)
A photograph by the owner (2026-12-08 17:00:59 PST, four minutes before the run) is `docs/images/521_lynnwood840_538mm_antenna_20261208.jpg` (metadata removed; the owner keeps the original). The telescopic whip stands **vertically on a black magnetic base attached to the vertical face of a blue painted steel frame** (a tall metal structure carrying yellow bins), fully extended and rising above the frame, in a large indoor space with a high corrugated ceiling and a glass wall; the coax leaves the base downward. The length of the whip is not measurable from the photograph and remains the owner's run id.

### Result
| measure | value |
|---|---|
| visits acquired / refused | 192 / 0 |
| visits passing the frozen visit gate | **190 / 192** |
| tunings scored | **62 / 64** (the two unscored tunings are 46 and 54) |
| refusals | 2 `CLIPPING_ABOVE_LIMIT`: position 160 (448.77 MHz, 0.0023% of samples) and 173 (456.0 MHz, 0.0021%) |
| visits with both canary sides detected | 192; weaker-side excess 14.3 / 16.1 / 17.4 dB (min / median / max) |
| sample std (first 4 MiB of every window) | **0.80 LSB median**; 0.70 to 0.9 in all but 9 windows; **32.2 LSB at position 110 (465.7 MHz) and 22.8 at position 109 (452.46 MHz)**, both of which passed the gate; 1.5 to 1.8 in two more |
| candidates per visit | median 1,240 (779 to 15,590) |
| lower band (LO under 440 MHz) / upper band | 111 of 111 / 79 of 81 |

Two consecutive visits (109 and 110) have a sample std 28 to 40 times the normal level and still pass the gate with clipping under the limit. Nothing in this record says what they are; they were not examined.

## Part 2. The load-fitted baseline
`lynnwood840_load_20261208` (canary set, 29.0 dB, E4000, 17:18:05 to 17:21:32 PST, six minutes after the run ended). The owner's statement as recorded in the capture log: "Antenna-Off > Load-On > Proceed to capture load fitted baseline"; **the message first read "Load-Off" and the owner corrected it to "Load-On"**. The venue is the declared site of the run just before; the owner, asked to confirm it, replied only "Load-On I meant to say". A load-fitted set has no digest and no launch authorization. 88 captures in the layout of the other recent baselines (the 8 standard tunings at the 4 standard retune offsets and one capture at offset 0 for each of the other 56 schedule tunings).
- The frozen gate passed **88/88** with no clipping and both canary lines on every capture; weaker-side excess 16.6 dB median at the standard tunings, sample std 0.747 LSB.
- The floor against the pooled load-fitted reference is **+0.00 dB (lower band) and +0.25 dB (upper)**: -0.08, -0.04, -0.08, +0.13 and +0.07 dB at tunings 0, 8, 16, 24 and 32, and +0.10, +0.25 and +0.40 dB at tunings 40, 48 and 56. The lower band is within the earlier sets' +-0.2 dB; the upper band, and the top tuning in particular, sits slightly above it. The receiver was in its normal state, with a mild rise toward the top of the band.

## What this means
- This is a quiet venue: the run passes 190 of 192 visits with the window power at about +0.6 dB over the receiver's own level (0.80 against 0.747 LSB), comparable to 304 Lincoln Ave and the three runs at 8431 244th St SW.
- The baseline shows the receiver healthy, so the clean result is not a receiver artefact. The slight rise of the baseline floor toward the top of the band is small and is the only departure.
- The two clipping refusals and the two windows with a very large sample std lie at 448 to 466 MHz; they are the only departures of the antenna-on run, and are not explained.
- The mount (a blue steel frame) was recorded, but nothing at this venue was varied: it is one run at one antenna length with a baseline taken afterwards. The persistence pass, the line dynamics and the excess spectrum have not been run on it.

## Evidence
- Published in the dataset `bgilbert1984/scythe-uhf-rtl-sdr-evidence`: the run as `data/runs/run_20261208_lynnwood840_538mm/` (commit `40a64198e49e64018439da2ce954f33f3808fce6`: 192 spool windows, journal, observation document, schedule, declaration, run declaration, launch authorization, run log and manifest; remote `SHA256SUMS` equal to the local one, 15 files re-downloaded and matched) and the baseline as `data/canary_sets/lynnwood840_load_20261208/` (commit `5c3966253780a5a067b773463c17c124a22da797`; remote `SHA256SUMS` equal to the local one and all 98 files of the commit re-downloaded and matched: 88 captures, capture script and log, `gate_eval.py` and `gate_results.json`).
- Local directories: `~/s521_runs/antenna_on_538MM-3000-184th-St-SW-#840-20261208` (1.6 GB) and `~/s521_runs/lynnwood840_load_20261208` (705 MB). No archive has been made.
- In this repo: `scripts/s521_antenna_on_run/observation_run_20261208_lynnwood840_538mm_visits.json` (per-visit gate results) and `docs/images/521_lynnwood840_538mm_antenna_20261208.jpg`.
