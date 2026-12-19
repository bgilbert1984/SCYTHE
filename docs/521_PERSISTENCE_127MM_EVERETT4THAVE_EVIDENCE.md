# §5.21 persistence on the 127 mm run at 12811 4th Ave W, Everett (2026-12-19)

Evidence record and results. It changes no frozen file, test or behaviour: the persistence code (`persistence_pass.py`, hash `072920aa...`, identical on dedirock and in the repository) ran with the same `--settled` mode and thresholds as the earlier records (`docs/521_PERSISTENCE_25RUNS_LYNNWOOD840_EVIDENCE.md`). The evidence class stays observation-only; no catalogue entry, classification or origin claim. Run on the owner's request ("Stream from HF, run the persistence pass with load controls").

Dataset revision `7ec0349fbbbf976581c2a90a8013b3a653a44594` (the commit that added the run and its baseline). Every window was read from the hub at that revision (`--remote-only`, 8 MiB at a time in an isolated temporary cache) and checked against the manifest's sha256; nothing but the small result documents was kept on dedirock.

## 1. What was run
- **Run:** `run_20261219_evt4thave_127mm` (12811 4th Ave W, Everett, `site_key` `evt4thave`, 127 mm antenna as the operator stated, 2026-12-19). 192 of 192 visits verified and processed; **187 visits used, 5 excluded** by the settled-window rule; observable fraction of 400-470 MHz 0.832; 247 line detections over the visits.
- **Gate result of the run itself:** only 9 of 192 visits passed the canary gate (157 had the canary not detected on at least one side), see the dataset README. The persistence pass does not use the canary gate and excludes the canary lines from detection; the weak canary is a property of the capture that this record does not explain.
- **Load controls:** all 28 load-fitted sets at this revision (1,579 captures), including the baseline taken at the same venue straight after the run (`everett4thave_load_20261219_p1` to `_p3`, 264 captures, gate 264/264). `controls` refuses an incomplete control inventory, so the other 22 sets were streamed again at this revision; they are not new data.
- **Classification of one run:** `classify` and `controls` were run with `--sets run_20261219_evt4thave_127mm`, because by default they require the 25-run inventory. With one run, no frequency can be seen in a second run, so every line is `SINGLE_RUN` (or the 403.2 MHz reference harmonic).
- **Matched-venue controls:** `venue_controls.py` skips `SINGLE_RUN` lines. `venue_controls_single_run.py` (new, in this PR) applies the same `matched_states` function and the pass's own `control_state` rule to them; it changes nothing else.

Results: `results_settled_127mm_20261219_rev7ec0349f.json` (sha256 `9d0a0e52bbb492e4...`), `results_with_load_controls_127mm_20261219_rev7ec0349f.json` (`03729a94494df273...`), `venue_controls_single_20261219_rev7ec0349f.json` (`7b9a1ed942997a77...`), all in `scripts/s521_persistence/`.

## 2. Result: 26 RF-fixed lines, one run
Class counts: 1 `REFERENCE_HARMONIC_CANDIDATE` (403.2 MHz) and 25 `SINGLE_RUN`. Pooled load control: 14 present (including 403.2), 7 absent, 5 ambiguous. **Venue-matched** load control (the three `everett4thave` baseline passes only): 14 present, 7 absent, 4 ambiguous, 1 with no usable matched control (407.999 MHz, not observed by the baseline). No line changes between present and not-present from pooled to matched.

| MHz | peak SNR dB | visits detecting / covering | pooled load control (present of observing captures) | matched-venue load control (present of observing captures) |
|---|---|---|---|---|
| 403.2000 | 29.5 | 9 / 9 | present (45 of 46) | present (8 of 8) |
| 406.5010 | 15.6 | 8 / 8 | absent (0 of 131) | absent (0 of 18) |
| 406.5080 | 24.7 | 8 / 8 | absent (0 of 131) | absent (0 of 18) |
| 407.2960 | 13.9 | 6 / 6 | present (102 of 119) | present (14 of 15) |
| 407.9990 | 11.8 | 3 / 3 | ambiguous (0 of 4) | unobserved (0 of 0) |
| 411.3920 | 16.4 | 4 / 4 | ambiguous (3 of 13) | ambiguous (0 of 3) |
| 415.4880 | 14.7 | 10 / 10 | present (88 of 113) | present (11 of 15) |
| 415.6160 | 10.9 | 8 / 10 | ambiguous (36 of 99) | ambiguous (5 of 15) |
| 417.6000 | 14.8 | 3 / 3 | present (17 of 19) | present (2 of 3) |
| 419.7120 | 12.3 | 4 / 5 | ambiguous (11 of 25) | ambiguous (3 of 6) |
| 427.9040 | 12.6 | 3 / 3 | present (11 of 11) | present (3 of 3) |
| 436.0960 | 16.7 | 4 / 4 | present (11 of 11) | present (3 of 3) |
| 444.2880 | 16.7 | 3 / 3 | present (66 of 75) | present (8 of 9) |
| 444.4160 | 14.1 | 5 / 5 | present (116 of 121) | present (17 of 18) |
| 444.7870 | 11.6 | 7 / 9 | absent (0 of 121) | absent (0 of 18) |
| 444.9890 | 13.8 | 9 / 9 | absent (0 of 121) | absent (0 of 18) |
| 445.0560 | 24.6 | 8 / 11 | absent (6 of 123) | absent (0 of 18) |
| 448.3840 | 11.2 | 6 / 6 | present (16 of 26) | present (4 of 6) |
| 448.5120 | 13.1 | 6 / 6 | present (25 of 35) | present (7 of 9) |
| 452.6080 | 18.1 | 4 / 4 | present (21 of 25) | present (4 of 6) |
| 454.0560 | 17.0 | 3 / 3 | absent (0 of 15) | absent (0 of 3) |
| 454.2500 | 12.9 | 2 / 3 | absent (0 of 15) | absent (0 of 3) |
| 455.9980 | 11.5 | 3 / 4 | ambiguous (1 of 15) | ambiguous (0 of 3) |
| 456.7040 | 13.0 | 8 / 9 | present (121 of 125) | present (16 of 18) |
| 464.8960 | 13.5 | 3 / 3 | present (15 of 15) | present (3 of 3) |
| 468.9920 | 13.6 | 3 / 3 | present (11 of 11) | present (3 of 3) |

- **Absent at the matched venue (7):** 406.501, 406.508, 444.787, 444.989, 445.056, 454.056 and 454.250 MHz are in the antenna-on run and in none of the 18 (or 3) baseline captures that observe them. 445.056 MHz also shows in 6 of 123 pooled captures from other venues; at this venue it is 0 of 18. 406.508 MHz (24.7 dB) and 445.056 MHz (24.6 dB) are the strongest of these.
- **403.2 MHz** is present with the load fitted (8 of 8 at this venue, 45 of 46 pooled), as at every earlier venue: it does not come through the antenna.
- The baseline observes each line in only 3 to 18 captures at this venue (8 standard tunings, 3 passes), so a "present" or "absent" state rests on few captures.

## What this means
- Seven of the 26 lines depend on the antenna at this venue by the pass's own rule. That is a control state, not an identification, and it is one run on one day.
- With one run there is no persistence across runs, so this record does not say whether any of these lines recur; the 25-run record had 129 persistent lines and none of the lines here has been tested against it. Comparison to the earlier 25 runs was not done.
- Only 9 of 192 visits passed the canary gate while the baseline at the same venue passed all 264 captures. The canary lines are excluded from detection, so the line list is not directly affected, but the cause of the weak canary is not identified and was not examined here.

## Limits
- One run, one antenna length (127 mm as stated), one venue; nothing was varied.
- The 187 used visits come from the settled-window rule; the 5 excluded visits are not examined.
- The matched control is the same-venue baseline taken after the run, not during it.
- No catalogue entry, classification or origin claim. Band assignments of the lines were not looked at.
