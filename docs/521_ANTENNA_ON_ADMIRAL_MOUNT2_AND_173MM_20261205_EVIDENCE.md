# §5.21 antenna-on observations at 456 Admiral Way, Edmonds: the second mount and a 173 mm antenna (2026-12-05)

Evidence record of two further runs at 456 Admiral Way (the first, with a poor mount, is `docs/521_ANTENNA_ON_ADMIRAL327MM_20261205_EVIDENCE.md`). It changes no frozen file, test or behaviour. Everything about the venue, the antenna and the 50 ohm load is the owner's statement and was not verified. A third run at this venue (538 mm, 16:12 PST) followed and is not part of this record.

## What ran
All three runs: `rf_antenna_on_run.py` (run-path files unchanged), 456 Admiral Way, Edmonds, WA 98020 (`site_key` `edmonds456`), antenna connected, gain 29.0 dB, receiver SN 71874552 (E4000), same seed and 192-visit schedule, each started on its first attempt after the XTR was re-attached. Evidence class `ANTENNA_ON_OBSERVATION_ONLY`: no catalogue entries, classifications or promotions. **No load-fitted baseline was taken at this venue.**
- **Second 327 mm run (set `run_20261205_admiral327mm_mount2`), 15:33:58 to 15:41:30 PST.** A repeat of the first run under the **same run declaration digest** `23f5a965d4bf854410e4e54903776c980690a22ab40cf4a252342aed980424ee` (so the same run id `521-ANTENNA-ON-327MM-456-Admiral-Way-20261205` and the same launch authorization, sha256 `3aa030b2682f65a426a27be38de2827a30e3f032559ca22ee9d93dc593f6911e`), after the owner changed the mount ("I got a much better mount"). The first run's files were moved aside so the declared output directory was empty. The message named only the digest: the length was not restated (the run id says 327 mm, and the photograph shows the whip extended farther than in the first photograph, so **the length of this run is unconfirmed**), and the load state is that of an antenna-on run.
- **173 mm run (set `run_20261205_admiral173mm`), 15:52:22 to 15:59:54 PST.** Run `521-ANTENNA-ON-173MM-456-Admiral-Way-20261205`; run declaration digest `486da79cffdee95bb3fc8aa0642dc762e737c53e74b66966789a2d91c36bd6f8` (verified against the canonical digest of the owner-edited declaration by `verify_launch_authorization` before launch); launch authorization sha256 `10c10a5d5d5b1e3f734ed385ff4df6d17d898dd7f461aac93ab95920c314a9c8`, status AUTHORIZED on the owner's confirmation ("Run 173 mm at Admiral Way", with the digest, recorded verbatim). The owner stated the length and not the load state; whether the whip was measured with a ruler was not stated. The first run of the owner's drift test at this venue.

## Antenna placement (second mount)
A photograph by the owner (15:29:45 PST, before both runs) is `docs/images/521_admiral327mm_mount2_antenna_20261205.jpg` (metadata removed; the owner keeps the original). The magnetic base now rests on a **flat painted steel plate** on the counter (white paint, chipped), not on the wire rack of the first mount; the whip is vertical. The AC power adapter of the first photograph is not in view. A wall TV is playing above, an LED string hangs on the window, and the edge of a laptop is at the lower right. These could add noise; the photograph cannot show it. The mount was not restated for the 173 mm run and is taken as unchanged.

## Result
| measure | 327 mm, rack (first run) | 327 mm, steel plate | 173 mm, steel plate |
|---|---|---|---|
| visits passing the gate | 81 / 192 | 93 / 192 | **114 / 192** |
| tunings scored | 6 / 64 | 14 / 64 | **21 / 64** |
| refusals | 59 below-min, 52 not-detected | 55 below-min, 43 not-detected, 1 below-min + clipping | 51 below-min, 27 not-detected |
| clipping | none | 1 visit at 8.54% of samples | none |
| visits with both canary sides / weaker side median (min to max) | 140 / 11.3 dB | 149 / 11.2 dB (10.0 to 22.2) | 165 / 11.7 dB (10.0 to 18.5) |
| sample std, median over all 192 windows | 1.47 LSB | 1.47 LSB (1.16 to 2.27) | **1.36 LSB** (1.00 to 1.77) |
| candidates per visit (median) | 421 | 491 (321 to 1,885) | 477 (224 to 2,526) |
| lower band / upper band passed | 40 of 111 / 41 of 81 | 50 of 111 / 43 of 81 | 43 of 111 / **71 of 81** |

Paired by visit position (identical schedules):
- **The better mount changed nothing measurable.** Steel plate against rack: sample std ratio 1.02 median (lower in 46% of visits), canary excess -0.14 dB median; 36 visits pass in both runs, 57 only on the plate, 45 only on the rack.
- **173 mm against the 327 mm runs:** the 173 mm window has a lower sample std than the rack run in 64% of visits (median ratio 0.95) and than the steel-plate run in 77% (0.93), with a canary excess +0.45 and +0.54 dB higher, and passes 63 visits that the steel-plate run also passes.

## What this means
- **The raised floor at this venue (about +6 dB over the receiver's normal level, 1.47 against 0.74 LSB) did not come from the mount.** Moving from a wire rack beside an AC adapter to a steel plate away from it left the window power and the gate result essentially where they were. That fits a floor that belongs to the venue, but no baseline was taken here, so the receiver and the venue are still not separated.
- **A 173 mm antenna reads slightly less power than the 327 mm runs here, the opposite of the Edmonds runs at 8431 244th St SW, where 173 mm read the most** (`docs/521_ANTENNA_ON_EDMONDS8431_345MM_AND_BASELINE_20261205_EVIDENCE.md`). So there is no direction of effect that holds at both venues from these runs alone; the three runs here are also in time order (15:05, 15:34, 15:52), and a drift over the afternoon fits the fall as well as the length does.
- The mount of the second and the third runs was not measured or restated beyond the photograph.
- The persistence pass, the line dynamics and the excess spectrum have not been run on these runs.

## Evidence
- Published in the dataset `bgilbert1984/scythe-uhf-rtl-sdr-evidence`: `data/runs/run_20261205_admiral327mm_mount2/` (commit `c57369bab127dc1adf1826eb6071ca0b8e050832`) and `data/runs/run_20261205_admiral173mm/` (commit `4fda3842bf0908c94829a2dd078216ab79f06ce8`). Each commit holds 192 spool windows, journal, observation document, schedule, declaration, run declaration, launch authorization, run log and manifest; for both, the remote `SHA256SUMS` equals the local one and 15 files (8 windows and 7 documents) were re-downloaded and matched.
- Local directories: `~/s521_runs/antenna_on_327MM-456-Admiral-Way-20261205` and `antenna_on_173MM-456-Admiral-Way-20261205` (1.6 GB each), and the first run in `..._firstmount`. No archive has been made.
- In this repo (`scripts/s521_antenna_on_run/`): `observation_run_20261205_admiral327mm_mount2_visits.json` and `observation_run_20261205_admiral173mm_visits.json`.
