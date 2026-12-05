# §5.21 antenna-on observation with a 538 mm antenna, and the length comparison at 8431 244th St SW, Edmonds (2026-12-05)

Evidence record of the second leg of the owner's antenna-length test. It changes no frozen file, test or behaviour. Everything about the venue, the antenna and the 50 ohm load is the owner's statement and was not verified.

## What ran
- Run `521-ANTENNA-ON-538MM-8431-244th-St-SW-20261205` by `rf_antenna_on_run.py` (run-path files unchanged), 2026-12-05 from 09:01:45 to 09:09:17 PST, at 8431 244th St SW, Edmonds, WA 98026 (`site_key` `edmonds8431`), antenna connected, gain 29.0 dB, receiver SN 71874552 (E4000), rtl_tcp on 127.0.0.1:1234 at 2,048,000 S/s, started fresh by the launch script. It follows the 173 mm run of the same morning (08:39 to 08:47 PST, `docs/521_ANTENNA_ON_EDMONDS8431_173MM_20261205_EVIDENCE.md`) by about 15 minutes, with the same address, seed and 192-visit schedule.
- Antenna and load: **the confirmation message stated neither** ("Proceed with Digest ..."). The 538 mm length is taken from the run id the owner wrote in the declaration; the run is an antenna-on run, so the 50 ohm load was not fitted. Both are recorded in the launch authorization as taken from the declaration and not as the owner's statements. The placement is recorded from the owner's photographs (section "Antenna placement" below) and is the same for both runs: vertical, on a magnetic base on a small steel junction box.
- Authorization chain: frozen declaration sha256 `94b86ebe...2d795c`; run declaration digest `8aeaaac18cc015f74f0df79acef107cbc120f26fb60af77af1b83a591e1a9155`, which matches the canonical digest of the owner-edited declaration and was verified by `verify_launch_authorization` before launch; launch authorization sha256 `d7283839b80008e500f7a39c4c0b6955da4119db747aec0205f5d92b881ca489`, status AUTHORIZED on the owner's own confirmation naming that digest (recorded verbatim). The declaration was an owner edit of an earlier one and was copied unchanged to a new file before the run. First attempt succeeded.
- Evidence class `ANTENNA_ON_OBSERVATION_ONLY`: no catalogue entries, classifications or promotions. **No load-fitted baseline was taken at this venue.**

## Result and the comparison with the 173 mm run
| measure (same address, same morning) | 538 mm | 173 mm |
|---|---|---|
| visits passing the frozen visit gate | 192 / 192 | 192 / 192 |
| tunings scored | 64 / 64 | 64 / 64 |
| clipping | none | none |
| weaker-side canary excess (median; min to max) | **15.9 dB** (13.8 to 18.0) | 13.8 dB (11.2 to 15.7) |
| sample std, median over all 192 windows (first 4 MiB) | **0.84 LSB** (0.73 to 0.98 over every 4th window) | 1.04 LSB |
| candidates per visit (median) | 860 | 566 |
| lower band / upper band sample std | 0.83 / 0.82 LSB | 1.04 / 1.05 LSB |

Paired by visit position (the schedules are identical): the 538 mm window has a lower sample std than the 173 mm window in **100% of the 192 visits** (median ratio 0.79, 10th to 90th percentile 0.67 to 0.87, about 2 dB less window power) and a higher weaker-side canary excess in 98% (median +2.0 dB, 10th to 90th percentile +0.9 to +3.3 dB). The difference is the same in the lower and the upper band. For reference, the load-fitted sets at healthy venues read 0.74 to 0.75 LSB and 16.5 to 16.8 dB, so at this venue the 538 mm run sits close to the receiver's own level and the 173 mm run about 3 dB above it. No baseline was taken here.

## Antenna placement (from two photographs)
Two photographs by the owner (2026-12-05, 08:39:48 PST as the 173 mm run started, and 09:17:01 PST, 8 minutes after this run ended) show the setup. The second is `docs/images/521_edmonds8431_538mm_antenna_20261205.jpg` and the first is filed with the 173 mm record (`docs/images/521_edmonds8431_173mm_antenna_20261205.jpg`); metadata is removed from both and the owner keeps the originals.
- The telescopic whip stands **vertically on a black magnetic base on the face of a steel electrical junction box** (about 10 cm square, judged against the whip) fixed to a wall, beside a metal conduit; the coax cable leaves the base downward and runs along the conduit. The box is the same in both photographs. At about 0.69 m per wavelength at 433 MHz, the box is a small ground plane, not a large flat one. The second photograph shows the whip fully extended, which fits roughly with 538 mm by comparison with the box; a photograph is not a measurement, and the length remains the owner's statement (here, taken from the run id).
- **Possible nearby noise sources:** a plug-in Zevo unit (white, with blue LEDs) is plugged into an outlet on a second box on the same conduit, about a metre above the antenna base, and a string of coloured LED lights hangs at the top left of the second photograph. Neither is visible in the first photograph. Whether either was powered during the runs is not known. If they were, they would have raised the floor in both legs; they are a caveat on the absolute level at this venue, not on the length comparison, since the placement was the same.

## What this means
- **The direction agrees with the Highway 99 pair, whatever the order.** At 13601 Highway 99 on 2026-12-02 the 538 mm run came first and the 173 mm run second, and the 173 mm run read about 1.8 dB more excess and a lower canary excess (`docs/521_EXCESS_SPECTRUM_HWY99_LENGTH_EVIDENCE.md`). At Edmonds the 173 mm run came first and the 538 mm run second, and the 173 mm run again reads more window power and a lower canary excess. A slow drift of the venue over the hour would flip sign with the order; the same direction in both orders, at two venues, is what a length effect would give, and it is not what drift alone gives.
- It is still two pairs. The placement of the two Edmonds runs is recorded and was the same, but it was not recorded for the two Highway 99 runs; the runs are minutes apart, and the cause is not tested: a better-matched (quarter-wave) antenna picking up more in-band noise would fit, but so would a difference in how the antenna sat at Highway 99. The size of the effect differs (about 2 dB window power at Edmonds against 1.8 dB of excess at Highway 99) and the venue-to-venue variation of the excess (+0.15 to +7.3 dB) is far larger than either.
- The persistence pass, the line dynamics and the excess spectrum have not been run on the Edmonds runs.

## Evidence
- Published in the dataset `bgilbert1984/scythe-uhf-rtl-sdr-evidence` as `data/runs/run_20261205_edmonds8431_538mm/` (commit `623577b66dcdf016916899a2d63f77b7d420265f`; remote `SHA256SUMS` equal to the local one, 15 files re-downloaded and matched; the README entries for the two Edmonds runs were updated with the recorded placement in a later commit, `5621e9d2baf1d1065cd173f24d96c62fd51ab6ce`): 192 spool windows, journal, observation document, schedule, declaration, run declaration, launch authorization, run log and manifest.
- Local directory: `~/s521_runs/antenna_on_538mm_8431-244th-St-SW-20261205` (1.6 GB). No `tar | zstd` archive and no off-host copy has been made.
- In this repo (`scripts/s521_antenna_on_run/`): `observation_run_20261205_edmonds8431_538mm_visits.json` (per-visit gate results, same shape as the other runs' files).
