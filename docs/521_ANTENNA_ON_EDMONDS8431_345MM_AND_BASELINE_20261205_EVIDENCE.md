# §5.21 antenna-on observation with a 345 mm antenna, the load-fitted baseline, and the three-length comparison at 8431 244th St SW, Edmonds (2026-12-05)

Evidence record of the third leg of the owner's antenna-length test, of the load-fitted baseline taken after it, and of the excess spectrum of the three lengths against that baseline. It changes no frozen file, test or behaviour. Everything about the venue, the antenna and the 50 ohm load is the owner's statement and was not verified.

## Part 1. The 345 mm run
- Run `521-ANTENNA-ON-345MM-8431-244th-St-SW-20261205` by `rf_antenna_on_run.py` (run-path files unchanged), 2026-12-05 from 12:10:59 to 12:18:31 PST, at 8431 244th St SW, Edmonds, WA 98026 (`site_key` `edmonds8431`), antenna connected, gain 29.0 dB, receiver SN 71874552 (E4000), same seed and schedule as the 173 mm (08:39) and 538 mm (09:01) runs of the same morning.
- Antenna and load: the owner's message stated the length ("Run 345 mm at Edmonds"; also in the declaration's run id) and not the load state (an antenna-on run, so not fitted). The placement was not restated and is taken as the same mount as the 173 mm and 538 mm runs (section "Antenna placement" below).
- Authorization chain: frozen declaration sha256 `94b86ebe...2d795c`; run declaration digest `77a453efda57edff4f3d897e2736bad88acf99e2c0e97ee44feefb6e7d5b2cb8`, which matches the canonical digest of the owner-edited declaration and was verified by `verify_launch_authorization` before launch; launch authorization sha256 `221c404a6ac1034bb3a97378344798b212a5535388eb2d73e6c3f5b0c702b2f5`, status AUTHORIZED on the owner's own confirmation naming that digest (recorded verbatim).
- **First attempt aborted.** The first launch (about 10:33 PST) acquired visits 0 to 189 and aborted at visit 190 when the XTR dropped off USB (kernel `USB disconnect`, then `ConnectionResetError` from rtl_tcp), at 10:41 PST; no observation document was written. The 190 recorded visits (all passed, no clipping) are kept locally in `antenna_on_345mm_8431-244th-St-SW-20261205_aborted` and are **not** in the dataset. After the owner re-attached the device the run was repeated under the same digest (the authorization's stop condition asks for a new run after a re-attach) into an empty output directory; no visit of the repeat was retried. The record below is the repeat.
- Evidence class `ANTENNA_ON_OBSERVATION_ONLY`: no catalogue entries, classifications or promotions.

### Result
| measure | 345 mm | 538 mm | 173 mm |
|---|---|---|---|
| visits passing the gate / tunings scored | 192 / 192 and 64 / 64 | 192 / 192 and 64 / 64 | 192 / 192 and 64 / 64 |
| clipping | none | none | none |
| weaker-side canary excess, median (min to max) | **16.4 dB** (14.9 to 18.2) | 15.9 dB (13.8 to 18.0) | 13.8 dB (11.2 to 15.7) |
| sample std, median over all 192 windows | **0.78 LSB** | 0.82 | 1.04 |
| candidates per visit (median) | 1,184 (807 to 7,733) | 860 | 566 |

## Part 2. The load-fitted baseline
`edmonds8431_load_20261205` (canary set, 29.0 dB, E4000, 12:28 to 12:32 PST, 10 minutes after the 345 mm run ended): the owner stated "Load-On > Antenna-Off > Proceed with the load-fitted baseline at Edmonds". A load-fitted set has no digest and no launch authorization; the statement is recorded in the capture log's purpose. 88 captures in the same layout as the other recent baselines (the 8 standard tunings at the 4 standard retune offsets and one capture at retune offset 0 for each of the other 56 schedule tunings). The plug-in LED unit and the LED lights were left as they were.
- The frozen gate passed **88/88** with no clipping and both canary lines on every capture; weaker-side excess 16.9 dB median at the standard tunings, sample std 0.741 LSB.
- The floor is **-0.12 dB (lower band) and -0.06 dB (upper)** from the pooled load-fitted reference, within the earlier sets' +-0.2 dB: the receiver was in its normal state at the end of the morning. **The lit LED unit and lights do not raise the receiver's floor without the antenna** (unlike the raised floor at 19401). Whether they add pickup through the antenna is not tested by this baseline. The baseline was taken once, after the three runs, so it does not show the receiver's floor during the morning.

## Part 3. Excess spectrum of the three lengths against this baseline (`excess_spectrum.py`)
Each window reduced to its settled part and subtracted from the baseline capture of the same tuning on the absolute frequency axis; compared per visit position (the schedules are identical). Results: `excess_spectrum_edmonds8431_{173,345,538}mm_20261205_rev079427d7.json`.

| | 173 mm | 538 mm | 345 mm |
|---|---|---|---|
| median excess over the baseline floor (192 visits) | **+2.80 dB** (range +1.6 to +5.2) | +0.84 dB (-0.4 to +2.2) | **+0.24 dB** (-0.6 to +1.7) |
| lower band / upper band | +2.78 / +2.86 | +1.19 / +0.11 | +0.22 / +0.27 |
| correlation of excess with frequency | +0.03 | -0.78 | +0.53 |
| visits with a narrow line over the baseline (median lines per visit) | 171 of 192 (2) | 162 (2) | 94 (0) |
| profile spread within a visit | 1.70 dB | 1.69 | 1.70 |

- **Paired by visit:** the 173 mm window is above the 345 mm window in **100% of the 192 visits (median +2.5 dB; 10th to 90th percentile +1.6 to +3.5)** and above the 538 mm window in 100% (+2.1 dB; +1.0 to +3.2); the 538 mm window is above the 345 mm window in 71% (+0.45 dB; -0.65 to +1.6). The 173 mm excess is the same in both bands; the 538 mm excess is larger in the lower band (+1.19 against +0.11 dB).
- At 345 mm and 538 mm the antenna adds almost nothing over the receiver's own floor (+0.2 and +0.8 dB); at 173 mm it adds about +2.8 dB. All three are flat raises of the floor plus a few narrow lines, not structure.

## Antenna placement (from three photographs)
Three photographs by the owner (2026-12-05: 08:39:48 PST as the 173 mm run started, 09:17:01 PST after the 538 mm run, and 10:35:41 PST during the aborted first 345 mm attempt) show the whip **vertical on a black magnetic base on the face of the same small steel junction box** (about 10 cm square) fixed to a wall beside a metal conduit, in all three. The third is `docs/images/521_edmonds8431_345mm_antenna_20261205.jpg` (metadata removed; the owner keeps the originals); the first two are filed with the 173 mm and 538 mm records. The whip in the third photograph is extended to a middle length that fits roughly with 345 mm by comparison with the box; a photograph is not a measurement. **The completed 345 mm run (12:11 to 12:18) has no photograph**; the same mount is assumed.
- **The plug-in Zevo unit (white, with blue LEDs) and the string of coloured LED lights are lit in the 09:17 and 10:35 photographs**, so they were on after the 538 mm run and during the aborted first 345 mm attempt; the first photograph does not show them, so for the 173 mm run it is not known. This corrects the 173 mm and 538 mm records, which said the power state was not known. They do not raise the receiver's floor (Part 2). If they were off during the 173 mm run and on afterwards, that would lower the 173 mm reading relative to the others, the opposite of what was observed.

## What this means
- **The ordering is not monotonic in length and not simply in time.** By excess over the baseline the order is 173 mm (+2.8), 538 mm (+0.8), 345 mm (+0.2 dB); in time the runs are 173 mm (08:39), 538 mm (09:01), 345 mm (12:11), so the excess falls with time in the first two and again at the third, and the earlier argument that the same direction in both run orders at two venues separates length from drift was too strong (two venues can drift in different directions). What the three-length data do show is that **173 mm is the outlier, +2 dB or more above the other two in every visit**, while 345 mm and 538 mm are close to the receiver's floor.
- The cause is not identified. A change in the venue between 08:39 and 12:11, the antenna's match at 173 mm, and unrecorded differences in how the whip sat would each fit. The Highway 99 pair of 2026-12-02 (538 mm then 173 mm, 173 mm higher by +1.8 dB) agrees in direction with 173 mm being the high one; 345 mm has no counterpart there.
- Repeating 173 mm (a second 173 mm run after the 345 mm one) and a second baseline at 08:30 the next morning would test whether the 173 mm result moves with time. Neither has been taken.
- The persistence pass and the line dynamics have not been run on the Edmonds runs.

## Evidence
- Published in the dataset `bgilbert1984/scythe-uhf-rtl-sdr-evidence`: the run as `data/runs/run_20261205_edmonds8431_345mm/` (commit `d9f568ee531aa2cf398543f3dc709c56befa1dc6`: 192 spool windows, journal, observation document, schedule, declaration, run declaration, launch authorization, run log and manifest; remote `SHA256SUMS` equal to the local one, 15 files re-downloaded and matched) and the baseline as `data/canary_sets/edmonds8431_load_20261205/` (commit `079427d763d3582985ca361c08801d461f3e88a7`, same checks). The aborted attempt is not in the dataset. The README entries of the three Edmonds runs state the placement and that a baseline was taken.
- Local directories: `~/s521_runs/antenna_on_345mm_8431-244th-St-SW-20261205` (1.6 GB), `~/s521_runs/antenna_on_345mm_8431-244th-St-SW-20261205_aborted` (the 190 aborted visits) and `~/s521_runs/edmonds8431_load_20261205` (738 MB). No archive has been made.
- In this repo: `scripts/s521_antenna_on_run/observation_run_20261205_edmonds8431_345mm_visits.json` (per-visit gate results), the three excess-spectrum results in `scripts/s521_persistence/`, and `docs/images/521_edmonds8431_345mm_antenna_20261205.jpg`.
