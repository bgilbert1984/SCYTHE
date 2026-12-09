# §5.21 hopping detection: sequential-dwell scan on 24 runs and a chance (null) model (2026-12-09)

Evidence record and results. It changes no frozen file, test or behaviour: `line_dynamics.py` (hash `bd827e80...`) and `persistence_pass.py` (hash `072920aa...`) are unchanged and identical on dedirock and in the repository; `hop_null.py` is new and imports them unchanged. The evidence class stays observation-only: no audio, no content, no claim of a transmitter, its identity or its origin.

Dataset revision `5b88a6737fcec1bb7195ec3f4907ac804dd2d900` (mirror on dedirock verified). Same settled-window detection documents and load-fitted control documents as `docs/521_PERSISTENCE_WHOLE_VS_SETTLED_24RUNS_EVIDENCE.md`: 24 antenna-on runs and 21 load-fitted sets, 5,289 windows, no errors.

Files (`scripts/s521_persistence/`): `line_dynamics_scan_20261209_rev5b88a673.json` (the scan), `hop_null_20261209_rev5b88a673.json` (the null model: per-window rows and totals) and `hop_null.py`.

## 1. Sequential-dwell scan (`line_dynamics.py scan`), 24 runs
| | antenna-on runs | load-fitted controls |
|---|---|---|
| windows | 4,322 | 967 |
| analysed (settled part long enough) | 4,238 | 965 |
| loose test (3+ narrowband events at different frequencies, each starting as the last ends) | 918 (21.7%) | 2 |
| strict test (isolated events, distinct frequencies) | **24 (0.57%)** | **0** |

- The previous scan (17 runs, `docs/521_LINE_DYNAMICS_17RUNS_EVIDENCE.md`) had 20 strict chains; the seven new runs (Edmonds 8431 and Admiral Way) add four, all wide-span: Admiral Way 327 mm (2) and Edmonds 538 mm (2).
- By run: 12502 Mukilteo Speedway 11-17 (7), Highway 99 11-26 (5), 19200 44th Ave W (3), and 1 to 2 each at seven other runs.
- Eight of the 24 span under 60 kHz (8.6 to 59.2 kHz); 16 span 60 kHz or more.
- 430.08 MHz stays the one recurring frequency, in the same two windows (a 4-dwell chain at 430.073 to 430.089 MHz on 2026-11-17, position 21, and a 3-dwell chain at 430.075 to 430.084 MHz on 2026-11-18, position 185). None of the seven new runs has a chain near it.
- The two load-fitted loose chains are `edmonds8431_load_20261205` position 59 and `lynn19401_load_20261201` position 55.

## 2. Null model: how many strict chains would independent bursty sources produce?
Earlier records said wide-span chains are "what independent bursty sources can do by chance" without measuring it. `hop_null.py` keeps each window's narrowband events (frequencies and durations from the same extraction as the scan) and redraws each event's start time uniformly over the settled part of the window, 200 times, then applies the strict test. Expected counts are the sum of per-window null rates; the spread is the binomial standard deviation of that sum.

| | observed | expected under the null | null SD |
|---|---|---|---|
| strict chains, antenna-on (4,238 windows, 2,208 with 3+ events) | 24 | 24.4 | 4.7 |
| strict chains spanning under 60 kHz, antenna-on | 8 | 3.2 | 1.7 |
| strict chains, load-fitted (965 windows) | 0 | 0.09 | 0.29 |

- **All strict chains: no excess.** 24 observed against 24.4 expected; a Poisson upper tail at 24 is 0.56. The count of strict chains, taken alone, cannot be told from independent random timing.
- **Narrow-span chains: an excess of about five windows.** 8 observed against 3.2 expected; Poisson P(8 or more) is 0.017. This is a weak result and is not claimed as a finding: the 60 kHz limit was set after the earlier records had already described eight chains spanning up to 59 kHz, so the probability is optimistic; six of the eight windows are from one run (Mukilteo, 2026-11-17) and are not independent trials; two comparisons were made; and the null assumes independent event timing and treats windows as independent.
- **Load-fitted controls:** nothing observed, almost nothing expected, so the controls cannot show a difference either way.

## What this does and does not show
- The scan still gives no clear evidence of a hopping transmitter. The wide-span chains are consistent with chance. A small excess of narrow-span chains, mostly from one run and including both 430.08 MHz windows, is the only residue; it is a candidate for a dwell capture, not a detection.
- Not shown: voice, modulation, a transmitter, an origin or a licence status; none can come from 2.05 s windows with 20 ms slices.
- Not testable here: slow rotation over minutes (7-minute runs, 3 to 12 covering visits per frequency, no per-visit time), and a hopper that has another narrowband event on air at the same time (the strict test requires isolation).
- Not run: a null that preserves temporal structure within sources, or a permutation across runs.

## Suggested next step (not done, needs the owner)
A short dwell capture at 430.080 MHz (the one recurring frequency), and a run declaration for it.
