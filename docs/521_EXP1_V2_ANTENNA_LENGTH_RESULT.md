# §5.21 experiment 1, version 2 (antenna-length response of lines): result, INCONCLUSIVE (2026-12-20)

Run as bound on dedirock, 2026-12-20, from `~/prereg_run_v2` (files from `origin/main` `42c562f8`). Sealed V2 spec digest `e80472a9086530adcd7bd12a6c0b0254d5c5c4aa8a92f1068091f580f0026ae5`; record chain hash `e9fe02a1f2797c56faf1d31b1a7ba8f74f2199f1c07a4c5fa6e16290ba3c1649` (`exp1_v2_analysis.py` `8f2b3db9...`, `exp1_v2_extract.py` `199c82fd...`, `exp1_analysis.py`, `exp1_extract.py`, `prereg.py` and `persistence_pass.py` `072920aa...` bound). No capture window was opened: inputs are the same 21 derived documents as V1 (hashes in `exp1_v2_input_documents_sha256.txt`, identical to `exp1_input_documents_sha256.txt`; all 21 verified before the run). The extraction table has sha256 `db9197c609d73225d792c05c9c976e355fc7bef707f2e2a5b4a218859588a091` and the result `8c5d580e0d233e642521379f7904063ea10eabf171cc412cd51cd95cff68a552`.

V2 changes one thing from V1: classes R and C come from the frozen `persistence_pass.control_state` against the block's matched load-fitted document (LOAD_PRESENT is R; LOAD_ABSENT outside the 128 kHz comb is C; anything else is unclassified). Nothing else in the rule was changed, and nothing was changed after the counts were seen.

## Result
| Block | lines | class C | class R | unclassified | status |
|---|---|---|---|---|---|
| Edmonds 8431 (173/345/538 mm) | 69 | 26 | 2 | 41 | INCONCLUSIVE |
| Edmonds 456 Admiral Way (173/327 mount2/538 mm) | 19 | 0 | 1 | 18 | INCONCLUSIVE |
| Highway 99 (538/173 mm) | 25 | 11 | 2 | 12 | INCONCLUSIVE |

Every block has fewer than the pre-registered 10 lines in class R (and Admiral Way also in class C), so no statistic or p-value was computed. Overall decision (and at 0.5, 1.0 and 2.0 dB): **INCONCLUSIVE**. This says nothing for or against antenna dependence of lines.

## Why
- **Most lines were not observed by the load baseline.** Load states of the pooled lines were: Edmonds 8431: 27 absent, 2 present, 40 unobserved; Admiral Way: 0 absent, 1 present, 18 unobserved; Highway 99: 12 absent, 2 present, 11 unobserved (counts from the table's diagnostics). The matched baselines are 88-capture sets that tune only the 8 standard tunings, so a line at another tuning is `LOAD_UNOBSERVED` and cannot be class C or R. That, not the control rule, is what empties both classes.
- **V1 and V2 disagree on class C** (62/12/23 in V1, 26/0/11 in V2) because V1 counted a line as C unless it matched a baseline line, while V2 requires the baseline to have observed it. V2's reading is the stricter one and was fixed before the data were run.
- Diagnostics (not results): near-miss pairs 0, 1, 1; lines dropped as unobservable 1, 2, 17; baseline lines (V1's rule, shown for comparison) 7, 1, 7.

## Status of the data
These 12 sets have now been used for two pre-registered specifications (V1 and V2), both inconclusive for the same reason. The exposure ledger is not edited here; the sealed records pin its hash. A further spec on the same sets would be a third look at the same windows and can claim PRESPECIFIED_NONBLIND at most, with V1 and V2 in `prior_observations`.

## What would resolve it
The limiting input is the baseline, not the antenna data. A matched load-fitted baseline that tunes all 64 schedule tunings (the full 192-visit schedule with the 50 ohm load fitted, at the same venue and day as the antenna-length runs) would let every line be classed; a venue where the antenna length is also varied would be needed for the statistic. Neither exists, and nothing here is a request to capture one.

## Not done
The receiver model, an ABA or randomized-order antenna capture (which separates antenna effect from time drift), and any claim about lines or antennas.
