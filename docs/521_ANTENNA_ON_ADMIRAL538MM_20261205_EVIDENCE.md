# §5.21 antenna-on observation with a 538 mm antenna: 456 Admiral Way, Edmonds (2026-12-05)

Evidence record of the fourth run at this venue and the second of the owner's drift test (the others: `docs/521_ANTENNA_ON_ADMIRAL327MM_20261205_EVIDENCE.md` and `docs/521_ANTENNA_ON_ADMIRAL_MOUNT2_AND_173MM_20261205_EVIDENCE.md`). It changes no frozen file, test or behaviour. Everything about the venue, the antenna and the 50 ohm load is the owner's statement and was not verified.

## What ran
- Run `521-ANTENNA-ON-538MM-456-Admiral-Way-20261205` by `rf_antenna_on_run.py` (run-path files unchanged), 2026-12-05 from 16:12:19 to 16:19:50 PST, at 456 Admiral Way, Edmonds, WA 98020 (`site_key` `edmonds456`), antenna connected, gain 29.0 dB, receiver SN 71874552 (E4000), same seed and 192-visit schedule as the three earlier runs here, 20 minutes after the 173 mm run, on its first attempt.
- Antenna and load: the owner's confirmation stated the length ("Antenna-On at 538 mm"; also in the declaration's run id) and that it is an antenna-on run (load not fitted). It did not restate the venue (the declaration's site is used) or the mount (taken as unchanged from the second mount of the photograph of 15:29 PST: a magnetic base on a flat painted steel plate). Whether the whip was measured with a ruler was not stated.
- Authorization chain: frozen declaration sha256 `94b86ebe...2d795c`; run declaration digest `4e24c07cde4427b631f6b1546d7b05d7012fb73b68a0f1b87b8f191269bd2278`, which matches the canonical digest of the owner-edited declaration and was verified by `verify_launch_authorization` before launch; launch authorization sha256 `8a7d14415cc72d3988afee3f6d40feb4b8a9e0d54aafb5493deda8b475c1c03a`, status AUTHORIZED on the owner's own confirmation naming that digest (recorded verbatim). The declaration was an owner edit of an earlier one and was copied unchanged to a new file before the run.
- Evidence class `ANTENNA_ON_OBSERVATION_ONLY`: no catalogue entries, classifications or promotions. **No load-fitted baseline was taken at this venue** (an attempt after the runs aborted when the XTR dropped off USB after 23 of 88 captures; see the baseline record when it is made).

## Result
| measure | 538 mm | 173 mm | 327 mm, steel plate | 327 mm, rack |
|---|---|---|---|---|
| visits passing the gate | **185 / 192** | 114 | 93 | 81 |
| tunings scored | **57 / 64** | 21 | 14 | 6 |
| clipping | none | none | 1 visit (8.5%) | none |
| refusals | 7 below-min | 51 below-min, 27 not-detected | 55 below-min, 43 not-detected, 1 below-min + clipping | 59 below-min, 52 not-detected |
| weaker-side canary excess, median | **13.2 dB** | 11.7 | 11.2 | 11.3 |
| sample std, median over all 192 windows | **1.07 LSB** | 1.36 | 1.47 | 1.47 |
| candidates per visit (median) | 431 | 477 | 491 | 421 |
| lower band / upper band passed | 104 of 111 / 81 of 81 | 43 / 71 | 50 / 43 | 40 / 41 |

Paired by visit position (identical schedules): the 538 mm window has a lower sample std than the 173 mm window in **every one of the 192 visits** (median ratio 0.79; 10th to 90th percentile 0.72 to 0.86) and than the steel-plate and rack 327 mm windows in 99% (median 0.73 and 0.75); its weaker-side canary excess is higher by a median 1.7 dB (against 173 mm), 2.2 dB and 2.2 dB, and 112, 91 and 77 visits pass in both.

## What this means
- **This is by far the cleanest run at this venue**, with the mount, the venue and the afternoon the same as the others. Of the four lengths-and-mounts here, the longest antenna passes 185 visits and the shorter ones pass 81 to 114.
- **Length and time are not separated.** The four runs are in time order 327 mm rack (15:05), 327 mm plate (15:34), 173 mm (15:52) and 538 mm (16:12), and their window power falls in that order (1.47, 1.47, 1.36, 1.07 LSB), so a drift through the afternoon fits as well as the length does. A second 173 mm run after this one would separate them: near 1.36 LSB means the length, near 1.07 means time. It has not been taken.
- **Across venues**, the 538 mm window reads less power than the 173 mm window at all three venues where both were taken (13601 Highway 99 and 8431 244th St SW, in both run orders, and here): the most consistent length-related result so far, but each pair has a time order, a mount that was not measured, and no baseline at the venue except 8431 244th St SW.
- The receiver's own state at this venue was **not measured**. The persistence pass, the line dynamics and the excess spectrum have not been run on this run.

## Evidence
- Published in the dataset `bgilbert1984/scythe-uhf-rtl-sdr-evidence` as `data/runs/run_20261205_admiral538mm/` (commit `9ddf10fd985fb39704841c4e869d3dc9e276ba05`): 192 spool windows, journal, observation document, schedule, declaration, run declaration, launch authorization, run log and manifest; the remote `SHA256SUMS` equals the local one and 15 files (8 windows and 7 documents) were re-downloaded and matched.
- Local directory: `~/s521_runs/antenna_on_538MM-456-Admiral-Way-20261205` (1.6 GB). No archive has been made.
- In this repo (`scripts/s521_antenna_on_run/`): `observation_run_20261205_admiral538mm_visits.json`.
