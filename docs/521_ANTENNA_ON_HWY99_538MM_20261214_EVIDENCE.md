# §5.21 antenna-on observation with a 538 mm antenna: 13601 Highway 99, Everett (2026-12-14)

Evidence record of one antenna-on run at an address already in the dataset. It changes no frozen file, test or behaviour. Everything about the venue, the antenna and the 50 ohm load is the owner's statement and was not verified.

## What ran
- Run `521-ANTENNA-ON-538MM-13601-Highway-99-20261214` by `rf_antenna_on_run.py` (run-path files unchanged), 2026-12-14, windows spooled **19:24:32 to 19:32:01 PST**, at 13601 Highway 99, Everett, WA 98204 (`site_key` `hwy99`, the address of the 2026-11-19, 11-24, 11-26, 11-27 and 12-02 runs), antenna connected, gain 29.0 dB, receiver SN 71874552 (E4000), rtl_tcp on 127.0.0.1:1234 at 2,048,000 S/s, started fresh by the launch script. The times are the first and last spooled window's file times on the host clock.
- Antenna and load: the owner's confirmation stated "Antenna 538 mm, load off, venue 13601 Highway 99". The run is an antenna-on run, so the 50 ohm load was not fitted. The declaration's antenna note says length and placement were not stated, and the placement is not recorded; the length and load state are the owner's statements recorded in the launch authorization's `operator_statements`.
- Authorization chain: frozen declaration sha256 `94b86ebe99f88c4963d62553516d02af92703f2c4e33af36a56d9dfb032d795c`; run declaration digest `8d9e18292e0b1c3c72058048cb67e3570fb7c83adf66862ce9084b852884621e` (the canonical digest of the owner-edited `run_declaration_r5.json`, copied to `run_declaration_r6.json` apart from the authorization reference; recomputed before launch by the launch script and verified by `verify_launch_authorization`); launch authorization sha256 `4025521f0fb457cf182ed655350aed537c80266fe9b4f877a7ac775faa6d278b`, status AUTHORIZED, window 19:24:22 to 19:33:22 PST, on the owner's own confirmation naming both digests. The owner stated the window (now + 8 minutes) and the `rtl_tcp` replacement; the orchestrator stop and restart was described to the owner before they replied and is not separately stated in their words.
- **Three launches.** (1) 19:14 PST: stopped at step 2, before any device command, because `rtl_tcp` PID 635984 (running 15 hours, its log ending in USB transfer failures) ignored a plain kill for 20 s. No data was acquired. (2) 19:20 PST, after an owner-authorized SIGKILL of that one process: `rtl_tcp` exited with USB register errors after five visits (a `ConnectionResetError` at visit 6); five visits were journaled and are not part of this set (kept locally, not evidence). The XTR was then re-attached by the owner (new USB device number), and the orchestrator's own `rtl_tcp` (PID 802240) was replaced on the owner's instruction. (3) 19:24 PST: this run, all 192 visits. The authorization file and the log in the dataset are the third launch's; the earlier windows' files and logs were overwritten by the relaunches.
- Evidence class `ANTENNA_ON_OBSERVATION_ONLY`: no catalogue entries, classifications or promotions. **No load-fitted baseline was taken with this run.** The load-fitted sets of this address from other days (`hwy99_load_20261127`, `hwy99_load_20261202` and others) are not baselines for it.

## Result
| measure | 538 mm, Highway 99, 2026-12-14 |
|---|---|
| visits acquired / refused | 192 / 0 |
| visits passing the frozen visit gate | **185 / 192** |
| tunings scored | **57 / 64** |
| gate failures | 5 clipping above the 0.001% limit (positions 41, 110, 118, 164, 169; at most 0.0016% of samples), 2 `CANARY_BELOW_MIN_EXCESS` (positions 84, 97) |
| weaker-side canary excess, median (min to max), passing visits | 13.0 dB (11.1 to 15.0) |
| sample std, median over all 192 windows (whole window) | 1.16 LSB (one window above 2 LSB, maximum 17.2; not examined) |

For comparison at the same address with the same stated antenna length and gain: 192/192 on 2026-11-19, 161/192 on 2026-11-24, 165/192 on 2026-11-26, 192/192 on 2026-11-27, and **97/192 on 2026-12-02** (78 visits above the clipping limit, weaker-side excess 11.7 dB median; `docs/521_ANTENNA_ON_HWY99_20261202_EVIDENCE.md`). This run has 5 visits above the clipping limit against 78 on 2026-12-02 and a weaker-side excess about 1.3 dB higher. Different days and times; no baseline was taken here, and this record does not say why the clipping differs.

## What this means
- **It is one more run at an address with six earlier runs.** It shows the receiver and the frozen gate worked normally on a fresh `rtl_tcp` after the stale process and a USB-error exit were dealt with. It does not by itself support a statement about the venue's noise or about antenna length.
- The receiver's own state at this venue on this day was **not measured**. The persistence pass, line dynamics, excess spectrum and any other analysis have not been run on this run, and by the standing rule (owner, 2026-12-08) it is added to the dataset only and not processed on dedirock.

## Evidence
- Published in the dataset `bgilbert1984/scythe-uhf-rtl-sdr-evidence` as `data/runs/run_20261214_hwy99_538mm/` (commit `3a51b04bda3661c0af3ae4c13a8d8146dc915cb8`): 192 spool windows (each 8,388,608 bytes), journal, observation document, schedule, declaration, run declaration, launch authorization, run log and manifest. The remote holds 200 files in that directory; the LFS sha256 of all 192 windows equals the local manifest, and 10 files (4 documents and 6 windows) were re-downloaded and matched. README, `captures.parquet` (6,675 rows), `sets.parquet` (66 rows), `sets.json` and `SHA256SUMS` were updated in the same commit.
- Local directory: `~/s521_runs/antenna_on_538MM-13601-Highway-99-20261214` (1.6 GB); the failed second launch's partial output is `…_failed_attempt2`. No `tar | zstd` archive and no off-host copy has been made.
- In this repo (`scripts/s521_antenna_on_run/`): `observation_run_20261214_hwy99_538mm_visits.json` (per-visit gate results, same shape as the other runs' files).
