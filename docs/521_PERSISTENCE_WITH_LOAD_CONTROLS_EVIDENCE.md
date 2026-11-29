# §5.21 persistence pass with load-fitted controls: dataset mirror on dedirock and the 11-run results (2026-11-29)

Evidence record and results. It changes no frozen file, test or behaviour. The class names and the classifier's wording are unchanged: a control state is recorded next to a class and never changes it or confirms an origin.

## What was done
1. **A verified local mirror of the dataset on dedirock** (the laptop is on slow wifi; dedirock reads from Hugging Face at about 75 MB/s). Pinned to dataset revision `6b2eeabc20eee202a462a4e315ab0334f6ce4676`: the 11 antenna-on observation runs and the 14 load-fitted canary sets at 29.0 dB, 2,763 files, about 21 GB, at `~/s521_mirror/dataset`.
   Every file was checked against the dataset's `SHA256SUMS`: 0 mismatches, 0 missing, in under 5 minutes.
2. **The persistence pass extended with load-fitted controls** (`scripts/s521_persistence/persistence_pass.py`, 72 unit tests). `detect --mirror-root` reads windows from the mirror (each still checked against its manifest sha256 and validated like any detection document); `detect --controls` runs the same detector on the 29.0 dB load-fitted
   canary sets and keeps each capture's SNR-over-floor spectrum; `controls` then measures every classified frequency in every load-fitted capture that can observe it (the persistence pass's eligibility mask, plus a little extra margin at the canary lines and the pass-band edge, as `measure_line_in_capture_set.py` does) and records one state:
   - `LOAD_PRESENT`: at least 60% of the observing captures show it (peak over floor within +-3 kHz of at least 6 dB), so it does not come through the antenna;
   - `LOAD_ABSENT`: at least 80% of them clearly lack it (under 3 dB), so it depends on the antenna;
   - `LOAD_AMBIGUOUS`: in between; `LOAD_UNOBSERVED`: fewer than 3 captures can observe it, so nothing is concluded.
3. **All 11 runs reprocessed** (2,112 windows) under the new code on dedirock, and the 14 control sets (472 captures); every detection document was validated against the manifest at the record level, as in the earlier corrected pass.

## Does the method reproduce what we already measured?
Yes. In the antenna-on persistence results: 403.200 MHz is `LOAD_PRESENT` in 11 of 11 observing captures (median 35.4 dB, as in #520), 417.600 MHz in 4 of 4 and 422.400 MHz in 12 of 12 (as in #522). The six lines tested last in #523 (405.002, 416.000, 426.002, 448.000, 449.997, 450.002 MHz) are `LOAD_ABSENT`, as are
the lines already checked against the 2026-11-27 set (426.002, 445.050, 445.055, 449.997 and 450.002 MHz, 0 of 39-52 captures each), and 450.061 MHz is `LOAD_ABSENT` too (1 of 52 captures reads 6.2 dB).

## Results for the 11 runs
178 distinct RF-fixed frequencies (the first corrected pass found 169 in 9 runs); 147 appear in one run only. The other 31 persistent, with the control state beside each class:

| class | load-fitted control: present | absent | unobserved |
|---|---|---|---|
| consistent with internal mixing | 1 | 0 | 0 |
| multi-site partial | 2 | 2 | 7 |
| site-local persistent | 0 | 9 | 8 |
| multi-run single-site, others unclear | 0 | 1 | 1 |
| single run | 1 | 79 | 67 |

- **Of the 31 persistent lines, 3 are present with the load (403.200, 417.600, 422.400 MHz), 12 are absent (they depend on the antenna) and 16 are unobserved** (no load-fitted capture can observe them yet). None is ambiguous.
- Almost every persistent line that a load-fitted capture can observe is antenna-dependent. The receiver- or host-side lines found so far are the three on the 4.8 MHz grid plus one new one (below).
- The two Lynnwood runs of 2026-11-28 (19200 and 4323) and the extra runs changed the multi-site picture: new multi-site lines at 400.9065, 419.9915 and 439.0775 MHz, and 452.434 and 454.25 MHz joining the multi-site group. Of these only 400.9065 MHz can be observed with the load, and it is absent.

Full table of the persistent lines (single-run lines and per-run detail are in `results_with_load_controls_20261129.json`):

| MHz | class | runs detecting / observing | venues detecting | load-fitted control | load captures showing it / observing | strongest (dB) |
|---|---|---|---|---|---|---|
| 400.9065 | multi site partial | 2/11 | lynn4323, muk12426 | absent | 0/52 | 0.7 |
| 401.2380 | site local persistent | 2/11 | hwy99 | absent | 0/52 | 0.4 |
| 403.2000 | consistent with internal mixing | 11/11 | harbourpointe, hwy99, lynn19200, lynn4323, muk12426, muk12502, sea6thave | present | 11/11 | 36.0 |
| 404.9920 | site local persistent | 2/10 | hwy99 | absent | 0/5 | 0.3 |
| 405.0020 | site local persistent | 2/10 | hwy99 | absent | 0/5 | 0.5 |
| 408.0050 | site local persistent | 2/10 | hwy99 | unobserved | 0/0 | - |
| 410.6560 | site local persistent | 2/11 | hwy99 | unobserved | 0/0 | - |
| 410.6720 | site local persistent | 2/11 | hwy99 | unobserved | 0/0 | - |
| 417.6000 | multi site partial | 2/10 | hwy99, muk12502 | present | 4/4 | 13.9 |
| 419.9915 | multi site partial | 2/11 | lynn4323, muk12426 | unobserved | 0/0 | - |
| 422.4000 | multi site partial | 2/11 | hwy99, muk12502 | present | 12/12 | 12.7 |
| 426.0020 | site local persistent | 2/11 | hwy99 | absent | 0/52 | 0.7 |
| 431.5855 | site local persistent | 2/10 | hwy99 | unobserved | 0/0 | - |
| 432.0660 | site local persistent | 2/11 | hwy99 | unobserved | 0/0 | - |
| 438.7550 | site local persistent | 2/10 | hwy99 | unobserved | 0/0 | - |
| 439.0775 | multi site partial | 2/10 | lynn4323, muk12426 | unobserved | 0/0 | - |
| 442.4860 | site local persistent | 2/11 | hwy99 | unobserved | 0/0 | - |
| 445.0495 | site local persistent | 2/11 | hwy99 | absent | 0/52 | 1.5 |
| 445.0550 | site local persistent | 3/11 | hwy99 | absent | 0/52 | 1.2 |
| 447.9170 | site local persistent | 2/11 | hwy99 | absent | 0/4 | 0.3 |
| 448.0003 | multi site partial | 3/11 | hwy99, muk12426 | absent | 0/4 | 0.4 |
| 449.9970 | multi run single site others unclear | 2/11 | hwy99 | absent | 0/39 | 0.7 |
| 450.0020 | site local persistent | 3/11 | hwy99 | absent | 0/39 | 1.0 |
| 450.0610 | site local persistent | 2/11 | muk12502 | absent | 1/52 | 6.2 |
| 452.0500 | multi site partial | 6/10 | hwy99, muk12426, muk12502 | unobserved | 0/0 | - |
| 452.4340 | multi site partial | 4/11 | hwy99, lynn19200, lynn4323 | unobserved | 0/0 | - |
| 454.0560 | site local persistent | 2/11 | hwy99 | unobserved | 0/0 | - |
| 454.2500 | multi site partial | 3/10 | hwy99, lynn19200, lynn4323 | unobserved | 0/0 | - |
| 454.2560 | multi site partial | 3/10 | hwy99, lynn19200, lynn4323 | unobserved | 0/0 | - |
| 456.0050 | multi run single site others unclear | 2/11 | hwy99 | unobserved | 0/0 | - |
| 464.9060 | multi site partial | 6/10 | hwy99, lynn19200, lynn4323, muk12426, muk12502 | unobserved | 0/0 | - |

## New: a weak line present with the load at 444.289 MHz
One single-run line, 444.289 MHz (seen once, at 12426 Mukilteo Speedway, 18.4 dB), is **present in 31 of the 39 load-fitted captures that can observe it** (median 7.3 dB, strongest 10.6 dB). It is not on the 4.8 MHz or 3.2 MHz grid and is not a multiple of 28.8 MHz. Because the load-fitted captures use centres that put it at offsets from +51 to -249 kHz, it is fixed
in absolute frequency, so it does not come through the antenna. It is weak, so most antenna-on visits would lose it under the 10 dB detection threshold, which is why the persistence pass saw it once. This is a receiver- or host-side line nobody had listed; nothing is concluded about its origin.

## The 4.8 MHz grid and the 3.2 MHz grid, measured directly in the load-fitted captures
- **4.8 MHz grid (28.8 MHz / 6), 403.2-465.6 MHz, 14 frequencies:** 3 are observable with the load and all 3 are present (403.200, 417.600, 422.400 MHz). The other 11 (408.0, 412.8, 427.2, 432.0, 436.8, 441.6, 446.4, 451.2, 456.0, 460.8 and 465.6 MHz) have not been observed with the load at all. Whether the comb extends across the band is therefore open.
- **3.2 MHz grid members that are not on the 4.8 MHz grid (14 frequencies):** all 7 that can be observed are absent with the load (406.4, 416.0, 425.6, 435.2, 444.8, 448.0, 457.6 MHz, at most 1.0 dB); 7 are unobserved. This extends #523's result: 3.2 MHz-grid membership does not predict a receiver-side line.

## Coverage gaps and the next load-fitted capture
83 of the 178 classified frequencies, including 16 of the 31 persistent ones and 11 of the 14 4.8 MHz-grid members, are unobserved with the load. A greedy cover over the schedule tunings finds that 17 tunings (10, 12, 18, 20, 25, 29, 30, 35, 36, 37, 43, 49, 51, 53, 54, 58, 60) at the 4 retune offsets, 68 captures, about 4 minutes, would let a load-fitted
set observe 25 of the 28 uncovered targets (the unobserved persistent lines and the remaining 4.8 MHz-grid frequencies). The other three (408.000, 408.005 and 432.000 MHz) fall in gaps between schedule tunings; a load-fitted capture is not limited to the schedule, so they need custom centres. Capturing it needs the owner's usual statements (venue, antenna off, load on).

## Limits
- The thresholds (6 dB present, 3 dB absent, 60% / 80% of the observing captures, at least 3 captures) are my choices, documented in the script's configuration and hashed into the results; they are not frozen values.
- `LOAD_ABSENT` means absent in the load-fitted captures that could observe it, taken at other times and mostly at other venues. A receiver-side line that comes and goes would be missed; the 444.289 MHz line shows the controls can also find weak steady ones.
- The control sets include `load_strong_20261115`, whose captures are at 29.0 dB but use strong-band centres; they count only for frequencies they can observe. Captures without a clipping value are stored with `null` clipping.
- The class never changes with a control state, and the classifier still never emits a confirmed origin. Antenna-borne lines are still not identified as to source, and a line absent with the load does not exclude receiver-side mixing of an antenna-borne signal.

## Evidence and reproducibility
- Results: `scripts/s521_persistence/results_with_load_controls_20261129.json` (provenance: dataset revision, captures parquet and per-run and per-control-set manifest hashes, per-document hashes, configuration and code hashes, software commit `5c84c73574e7854aa2a34f4ca9e8a2d70d36406b`).
- Mirror report: 2,763 files verified, 0 mismatches (`~/s521_mirror/mirror_report.json` on dedirock). Detection files: `~/s521_persist/out3` (runs) and `out3c` (controls); regenerate with `persistence_pass.py detect ... --mirror-root` and `controls`.
- 72 unit tests in `scripts/s521_persistence/test_persistence_pass.py`.
