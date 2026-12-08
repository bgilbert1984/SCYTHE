# §5.21 persistence: why seven site-local lines changed class, and sensitivity to the settled-window minimum (2026-12-09)

Evidence record and results. It changes no frozen file, test or behaviour: `persistence_pass.py` (hash `072920aa...`) is unchanged and identical on dedirock and in the repository. The two sensitivity runs used scratch copies of that file that differ in one line (`SETTLED_MIN_SLICES = 15` and `= 60`; the default is 30), which are not committed. The evidence class stays observation-only; no catalogue entry, classification or origin claim is made or changed.

Both parts follow `docs/521_PERSISTENCE_WHOLE_VS_SETTLED_24RUNS_EVIDENCE.md` and answer two questions it left open. Dataset revision `5b88a6737fcec1bb7195ec3f4907ac804dd2d900`, the same 24 antenna-on runs, detection settled mode throughout.

## 1. Why seven site-local persistent lines changed class
In the whole-window results seven lines are `SITE_LOCAL_PERSISTENT`; in the settled results none is. The rule (`classify_frequency`): a line detected in two or more runs at one site is site-local only if every other covering run is QUIET (under 20% persistence). The settled pass changes exactly one other-site run per line from QUIET to something else (`site_local_class_changes_20261209_rev5b88a673.json`):

| line (MHz) | other-site run | detecting / covering visits, whole to settled | persistence | new state |
|---|---|---|---|---|
| 407.855 | hwy99 (2026-11-26) | 0/4 to 1/4 | 0 to 0.25 | INTERMEDIATE |
| 410.618 | muk12426 | 1/6 to 1/5 | 0.167 to 0.20 | INTERMEDIATE |
| 430.074 | muk12502 | 0/5 to 1/5 | 0 to 0.20 | INTERMEDIATE |
| 442.486 | muk11817 | 1/9 to 3/9 | 0.11 to 0.33 | INTERMEDIATE |
| 445.7685 | lynn4323 | 1/8 to 3/6 | 0.125 to 0.50 | INTERMEDIATE |
| 450.002 | harbourpointe | 1/10 to 3/10 | 0.10 to 0.30 | INTERMEDIATE |
| 445.3635 | lynn4323 | 1/8 to 4/6 | 0.125 to 0.667 | DETECTING (class becomes MULTI_SITE_PARTIAL) |

- Five of the six INTERMEDIATE cases are additional detecting visits at the second site that the whole-window average hid.
- 410.618 MHz is a threshold edge, not a new detection: 1/6 (0.167) becomes 1/5 (0.200) because one window was excluded in settled mode, and 0.20 is the QUIET limit.
- 445.3635 MHz is different in kind: the second site now meets the detection rule (persistence 0.667 over 6 covering visits, at least 0.6).
- The earlier record described six lines; the seventh (445.3635 MHz, to MULTI_SITE_PARTIAL) was among the seven listed there as changed and is recorded here.
- Each change withholds a "site-local" claim; none removes a detection.

## 2. Sensitivity to the settled-window minimum
Settled mode excludes a visit whose settled part is shorter than `SETTLED_MIN_SLICES` 20 ms slices (default 30, 0.6 s). Detection and classification (no load-fitted controls) were rerun at 15 and 60 slices (`results_settled_min15slices_...json`, `results_settled_min60slices_...json`); `compare_min_slices.py` matches lines one to one within 1.5 kHz against the default results (`results_settled_20261206_rev5b88a673.json`).

| minimum slices | visits used / excluded | distinct RF-fixed | single-run | site-local | multi-site partial | multi-run single-site |
|---|---|---|---|---|---|---|
| 15 | 4,311 / 297 | 462 | 331 | 49 | 64 | 17 |
| 30 (default) | 4,238 / 370 | 457 | 328 | 48 | 62 | 18 |
| 60 | 3,863 / 745 | 393 | 281 | 53 | 41 | 17 |

- 15 against 30: 453 lines matched, 446 with the same class; 9 lines only at 15 (8 single-run, 1 multi-site partial), 4 only at 30. The default is not sensitive to halving the minimum.
- 60 against 30: 383 matched, 353 with the same class; 74 lines are lost at 60 (69 single-run, 5 multi-site partial), 10 appear only at 60. Doubling the minimum removes about 375 more visits (745 against 370) and mostly weak single-run lines; the site-local count rises (53) because fewer other-site runs qualify as covering.
- The load-fitted control states were not recomputed for these runs.

## What this does and does not show
- The class changes in §1 are what the sensitivity gain looks like at the classification step; they are consistent across seven lines and not an error in either mode.
- The persistent-class counts at 15 and 30 slices agree within a few lines; the default is within the stable range. At 60 slices the picture changes more because many more visits are dropped.
- Not tested: whether the excluded visits are systematically different (by site, run or time of day), and the cause of the start-of-window transient.
