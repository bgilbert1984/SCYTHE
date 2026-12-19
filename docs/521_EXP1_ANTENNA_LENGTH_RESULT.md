# §5.21 experiment 1 (antenna-length response of lines): result, INCONCLUSIVE (2026-12-18)

Run as bound on dedirock, 2026-12-18, from `~/prereg_run` (files from `origin/main` `fa0e73f7`). Sealed spec digest `8533e0436c299564ec943cab149d6b80d21c7401a4363aac66354686c44dc797`; record chain hash `feca2dc451af0039f5957a6f6a013f229008f8d3bc70f03d1d33121b6ac01d08` (analysis, extraction, `prereg.py`, `persistence_pass.py` bound). No capture window was opened: inputs are derived documents (run detection documents `out11`, load detection documents `out11c`, excess documents), listed with hashes in `scripts/s521_prereg/records/exp1_input_documents_sha256.txt`. Block table sha256 `9ecebfc24ffa8ce93e9ade6e866db53b9093262b35929d3c59131f4140272bc3`; result file `records/exp1_result.json`, sha256 `1a4dd705019cec3ac0c1693750e5fd818820c0930d1e6067c58e434913b5aeef`.

## Result
| Block | lines | class C | class R | unclassified | status |
|---|---|---|---|---|---|
| Edmonds 8431 (173/345/538 mm) | 69 | 62 | 4 | 3 | INCONCLUSIVE |
| Edmonds 456 Admiral Way (173/327 mount2/538 mm) | 19 | 12 | 1 | 6 | INCONCLUSIVE |
| Highway 99 (538/173 mm) | 25 | 23 | 1 | 1 | INCONCLUSIVE |

Every block has fewer than the pre-registered 10 lines in class R, so no statistic or p-value was computed. Overall decision (and at 0.5, 1.0 and 2.0 dB): **INCONCLUSIVE**. This says nothing for or against antenna dependence of lines.

## Why class R was small
Class R lines are the lines of the matched load-fitted baseline (within 50 Hz). The extraction step's rule for a baseline line (detected in at least half of at least 2 observing visits of a load document) was a choice the spec left to the code; with 88, 23 and 88 baseline visits it gave 7, 1 and 7 baseline lines. The rule was fixed before the data were extracted and was not changed after seeing the counts.

## Diagnostics (not results)
Near-miss pairs (lines of different runs 1 kHz apart, not merged): 0, 1, 1. Lines dropped as unobservable in some run: 1, 2, 17. Reported only, secondary: median movement of class C lines between the two 327 mm Admiral Way mounts, 1.10 dB (12 lines).

## Status of the data
These 12 sets have now been used for this pre-registered question. Any follow-up with a different baseline rule is a new specification made after the class counts were seen, so it can claim PRESPECIFIED_NONBLIND at most, with this result listed in `prior_observations`. The exposure ledger is not edited here: the sealed record pins its hash.

## Not done
A new spec (version 2), the receiver model, and an ABA or randomized-order capture, which is what separates antenna effect from time drift.
