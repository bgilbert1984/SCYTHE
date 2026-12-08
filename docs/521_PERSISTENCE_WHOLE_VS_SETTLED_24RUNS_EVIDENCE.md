# §5.21 persistence on 24 runs: whole windows against the settled part of each window (2026-12-07)

Evidence record and results. It changes no frozen file, test or behaviour: `persistence_pass.py` (hash `072920aa...`) is unchanged and identical on dedirock and in the repository, and the comparison script is new and read-only. The evidence class stays observation-only; no catalogue entry, classification or origin claim is made or changed.

Purpose: `docs/` and the memory note on the window-start transient say whole-window averages are diluted by roughly 1.3-4.3 dB for continuous lines because the first 0.5-1.3 s of an antenna-on window is not steady state. Every persistence result since 2026-12-01 is computed on the settled part (`detect --settled`). This record measures what that choice changes, on one set of runs.

Dataset revision `5b88a6737fcec1bb7195ec3f4907ac804dd2d900` (mirror on dedirock verified, 5,894 files). Same 24 antenna-on runs and 21 load-fitted sets (965 captures) in both modes; the only difference is `--settled`.

Files (`scripts/s521_persistence/`):
- `results_whole_20261207_rev5b88a673.json`: whole-window results (`window_mode: whole`, controls also whole).
- `results_settled_20261206_rev5b88a673.json`: the settled results (already in the repository).
- `compare_whole_settled.py`: matches lines one to one within 1.5 kHz (nearest first) and tabulates; `whole_vs_settled_20261207_rev5b88a673.json` is its output.

## Results
| | whole window | settled |
|---|---|---|
| distinct RF-fixed frequencies | 298 | 457 |
| single-run | 202 | 328 |
| site-local persistent | 47 | 48 |
| multi-site partial | 36 | 62 |
| multi-run, single site (others unclear) | 12 | 18 |
| consistent with internal mixing | 1 | 1 |

Matching: 288 lines are in both, 10 only in the whole-window results (all single-run) and 169 only in the settled results (154 single-run, 10 multi-site partial, 3 multi-run single-site, 2 site-local persistent).

- On the 288 matched lines the maximum SNR is a median 2.0 dB higher on the settled part (10th-90th percentile 0.9 to 3.2 dB).
- 251 of the 288 keep their class. Changes: 13 single-run to multi-site partial; 5 single-run to site-local persistent; 6 site-local persistent to multi-run single-site; 5 multi-run single-site to multi-site partial; 3 single-run to multi-run single-site; 3 multi-site partial to single-run; 1 site-local persistent to multi-site partial; 1 multi-run single-site to site-local persistent.
- The six site-local persistent lines that become "others unclear" (407.855, 410.618, 430.074, 442.486, 445.7685, 450.002 MHz) have the same detecting runs and site in both modes (2, 2, 2, 2, 2 and 3 runs); the class changes through the classification step. Why was not examined.
- Load-fitted control states: no matched line changes state between the modes.

## What this does and does not show
- The settled part is more sensitive, as the transient note predicted, and the size is consistent with the 1.3-4.3 dB estimate.
- Most of the 169 extra lines are single-run. They are weak short lines that whole-window averaging hid; each is one run and is not evidence of a persistent signal.
- The persistent classes (site-local persistent, multi-site partial) are of similar size apart from reclassification, and the settled results contain the whole-window persistent lines except the reclassifications above.
- Not tested: why the start of a window is not steady state (tuner/PLL settling against rtl_tcp/USB buffering), and whether the 71+ windows excluded in settled mode (settled part under 0.6 s) bias the comparison; the whole-window pass keeps them.
