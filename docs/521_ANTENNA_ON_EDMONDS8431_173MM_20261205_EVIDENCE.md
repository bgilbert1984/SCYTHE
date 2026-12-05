# §5.21 antenna-on observation with a 173 mm antenna: 8431 244th St SW, Edmonds (2026-12-05)

Evidence record of one leg of the owner's antenna-length (A-B-A) test, at a new venue. It changes no frozen file, test or behaviour. Everything about the venue, the antenna and the 50 ohm load is the owner's statement and was not verified.

## What ran
- Run `521-ANTENNA-ON-173MM-8431-244th-St-SW-20261205` by `rf_antenna_on_run.py` (run-path files unchanged), 2026-12-05 from 08:39:14 to 08:46:45 PST, at 8431 244th St SW, Edmonds, WA 98026 (`site_key` `edmonds8431`, a new address), antenna connected, gain 29.0 dB, receiver SN 71874552 (E4000), rtl_tcp on 127.0.0.1:1234 at 2,048,000 S/s, started fresh by the launch script (the leftover `rtl_tcp` of the previous run was stopped by PID first).
- Antenna and load: **the confirmation message stated neither.** It read "Run the A-B-A antenna-length test", with the digest. The 173 mm length is taken from the run id the owner wrote in the declaration; the run is an antenna-on run, so the 50 ohm load was not fitted. Both are recorded in the launch authorization's `operator_statements` as taken from the declaration and not as the owner's statements. **The placement (on a ground plane, hand-held or clamped) is not recorded.**
- Authorization chain: frozen declaration sha256 `94b86ebe...2d795c`; run declaration digest `98b174dba35469dd402997c6f0c1b550a702b78b5c7d66aac5f7ca3a2c2a1e43`, which matches the canonical digest of the owner-edited declaration and was verified by `verify_launch_authorization` before launch; launch authorization sha256 `d0f310392cf9149980fe314b776dffb4b03a48f3328aacdc21094e971fd40096`, status AUTHORIZED on the owner's own confirmation naming that digest (recorded verbatim). The digest covers this one run: the other legs of the A-B-A test need their own declarations and digests. The declaration was an owner edit of an earlier one (new run id, site and output directory; same seed and schedule) and was copied unchanged to a new file before the run. First attempt succeeded.
- Evidence class `ANTENNA_ON_OBSERVATION_ONLY`: no catalogue entries, classifications or promotions. **No load-fitted baseline was taken at this venue.**

## Result
| measure | value |
|---|---|
| visits acquired / refused | 192 / 0 |
| visits passing the frozen visit gate | **192 / 192** |
| tunings scored (all 3 visits pass) | **64 / 64** |
| refusals | none; no clipping (0.00% in every window) |
| visits with both canary sides detected | 192; weaker-side excess 11.2 / 13.8 / 15.7 dB (min / median / max) |
| sample std (every 4th window, first 4 MiB) | 0.92 / 1.05 / 1.33 LSB |
| candidates per visit | median 566 (318 to 1,628) |
| lower band (LO under 440 MHz) / upper band | 111 of 111 / 81 of 81 |

This is the quietest run since 304 Lincoln Ave. For comparison, the load-fitted sets at healthy venues read a sample std of 0.74 to 0.75 LSB and a weaker-side excess of 16.5 to 16.8 dB; this run reads 1.05 LSB (about +3 dB of window power) and 13.8 dB, so the antenna side adds a little, and the canary lines are never lost. No baseline was taken here, so the receiver's own level at this venue is assumed to be normal, not measured.

## What this means
- At a quiet venue a 173 mm antenna passes every visit, so the shorter antenna is not in itself a cause of the poor gate results at 13601 Highway 99 (19 of 192 at 173 mm on 2026-12-02): that run's difference from this one is the venue (or the day, or the placement), not the length. This is one run and does not say what a 538 mm antenna would read here; the 538 mm leg taken 15 minutes later (`docs/521_ANTENNA_ON_EDMONDS8431_538MM_20261205_EVIDENCE.md`) reads about 2 dB less window power and a 2 dB higher canary excess than this run, with every visit passing in both.
- The persistence pass, the line dynamics and the excess spectrum have not been run on this run.

## Evidence
- Published in the dataset `bgilbert1984/scythe-uhf-rtl-sdr-evidence` as `data/runs/run_20261205_edmonds8431_173mm/` (commit `57756c77c2bab9bf8122da3a166074b1e934f324`; remote `SHA256SUMS` equal to the local one, 15 files re-downloaded and matched): 192 spool windows, journal, observation document, schedule, declaration, run declaration, launch authorization, run log and manifest.
- Local directory: `~/s521_runs/antenna_on_173mm_8431-244th-St-SW-20261205` (1.6 GB). No `tar | zstd` archive and no off-host copy has been made.
- In this repo (`scripts/s521_antenna_on_run/`): `observation_run_20261205_edmonds8431_173mm_visits.json` (per-visit gate results, same shape as the other runs' files).
