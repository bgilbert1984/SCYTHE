# §5.21 antenna-on observation with a 538 mm antenna: 1116 Hewitt Ave, Everett (2026-12-12)

Evidence record of one antenna-on run at a new venue. It changes no frozen file, test or behaviour. Everything about the venue, the antenna and the 50 ohm load is the owner's statement and was not verified.

## What ran
- Run `521-ANTENNA-ON-538MM-1116-Hewitt-Ave-202612012` by `rf_antenna_on_run.py` (run-path files unchanged), 2026-12-12 from **13:39:53 to 13:47:35 PST**, at 1116 Hewitt Ave, Everett, WA 98201, antenna connected, gain 29.0 dB, receiver SN 71874552 (E4000), rtl_tcp on 127.0.0.1:1234 at 2,048,000 S/s, started fresh by the launch script. The start time is when the launch script was started (13:39:53) and the end time is when the run was seen to finish (13:47:35); both were noted from the host clock.
- The run id string in the declaration ends `…202612012` (the owner's edit; probably meant `20261212`). It is part of the run declaration digest, so it was left unchanged; the output directory and the dataset set name use `20261212`.
- Antenna and load: the owner's confirmation stated "Load-Off", "Antenna-On at 538 mm" and the venue ("Venue is 1116 Hewitt Ave, Everett, WA 98201"). The run is an antenna-on run, so the 50 ohm load was not fitted. The placement was **not stated and no photograph has been provided** for this venue, and whether the whip was measured with a ruler was not stated.
- Authorization chain: frozen declaration sha256 `94b86ebe99f88c4963d62553516d02af92703f2c4e33af36a56d9dfb032d795c`; run declaration digest `34dab3d7874a6bb1f81837945aca68ae59d6f5ff58c67ab3f5b736b66f67b324`, which matches the canonical digest of the owner-edited declaration (`run_declaration_r5.json`, copied unchanged to `run_declaration_r25.json` apart from the authorization reference) and was verified by `verify_launch_authorization` before launch; launch authorization sha256 `0112e84ee985dfa16ea1425a72f902280274ba3b94bca5da4756b9720c126232`, status AUTHORIZED on the owner's own confirmation naming that digest (recorded verbatim). The owner gave the time window as "Now + 8 minutes for the run", recorded as 13:39:53 to 13:46:53 PST (seven minutes after writing, because the message arrived earlier) and enforced at launch.
- **Three launches.** The first two (13:26:03 and 13:29:31 PST, authorizations r23 and r24) stopped at step 2 of the launch script, before any device command, because an `rtl_tcp` process (PID 402808, running for 19 hours) would not exit when asked. No data was acquired and no gain or retune command was sent in either. After the XTR was re-attached (USB device 018 to 019) the process still held the old handle; the owner then authorized a SIGKILL of that one process (done 13:38:08 PST), and the third launch (this run) succeeded. The windows of the first two authorizations expired; each launch had its own authorization file.
- Evidence class `ANTENNA_ON_OBSERVATION_ONLY`: no catalogue entries, classifications or promotions. **No load-fitted baseline was taken at this venue.**

## Result
| measure | 538 mm, Hewitt Ave |
|---|---|
| visits acquired / refused | 192 / 0 |
| visits passing the frozen visit gate | **187 / 192** |
| tunings scored | **59 / 64** |
| gate failures | 4 below-min canary excess (positions 5, 41, 68, 138), 1 canary not detected (position 1) |
| clipping | none (maximum 0.0 %) |
| weaker-side canary excess, median (min to max), 191 visits with both sides detected | 13.7 dB (10.9 to 16.2) |
| sample std, median over all 192 windows (first 4 MiB) | 1.04 LSB (min 0.81) |
| candidates per visit, median | 734.5 |
| lower band / upper band passed | 100 of 100 / 87 of 92 |
| early half / late half pass rate | 0.97 / 0.98 (no changepoint of note) |

For comparison, the two earlier 538 mm runs: 456 Admiral Way, Edmonds (2026-12-05): 185 / 192 passed, 57 / 64 tunings, 13.2 dB median weaker-side excess, 1.07 LSB median sample std; 8431 244th St SW, Edmonds (2026-12-05): 192 / 192, 64 / 64, 15.9 dB, 0.84 LSB. This run sits between them on the gate and close to the Admiral Way run on excess and window power. Different venues, days and times; no baseline was taken here, so this does not say how far the venue is above the receiver's own level.

Sample std is heavy-tailed: 26 of the 192 windows exceed 2 LSB (maximum 43.9 in the first 4 MiB), while the median is 1.04. Those windows were not examined; they could be transient signals in the window or a change in the receiver state, and this record does not say which.

## What this means
- **It is one run at one new venue.** It shows the receiver and the frozen gate worked normally on a fresh `rtl_tcp` after the stale process was removed; it does not by itself support a statement about the venue's noise or about antenna length.
- The receiver's own state at this venue was **not measured**. The persistence pass, the line dynamics and the excess spectrum have not been run on this run, and by the standing rule (owner, 2026-12-08) it is added to the dataset only and not processed on dedirock.

## Evidence
- Published in the dataset `bgilbert1984/scythe-uhf-rtl-sdr-evidence` as `data/runs/run_20261212_hewitt538mm/` (commit `f7788c44445f98d3767115ae39d16bf7dcd4a142`): 192 spool windows (each 8,388,608 bytes), journal, observation document, schedule, declaration, run declaration, launch authorization, run log and manifest. The remote holds 200 files; the LFS sha256 of all 192 windows equals the local manifest, and 15 files (all 7 documents and 8 windows) were re-downloaded and matched.
- Local directory: `~/s521_runs/antenna_on_538MM-1116-Hewitt-Ave-20261212` (1.6 GB). No `tar | zstd` archive and no off-host copy has been made.
- In this repo (`scripts/s521_antenna_on_run/`): `observation_run_20261212_hewitt538mm_visits.json` (per-visit gate results, same shape as the other runs' files).
