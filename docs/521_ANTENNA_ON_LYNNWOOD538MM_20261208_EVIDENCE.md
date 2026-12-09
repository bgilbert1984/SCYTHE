# §5.21 antenna-on observation with a 538 mm antenna: 3000 184th St SW #840, Lynnwood (2026-12-08)

Evidence record of the first run at this venue. It changes no frozen file, test or behaviour. Everything about the venue and the antenna is the owner's statement or the owner's photograph and was not verified.

## What ran
- Run `521-ANTENNA-ON-538MM-3000-184th-St-SW-#840-20261208` by `rf_antenna_on_run.py` (run-path files unchanged), 2026-12-08 from 17:04:29 to 17:12:01 PST, at 3000 184th St SW #840, Lynnwood, WA 98037, antenna connected, gain 29.0 dB, receiver SN 71874552 (E4000), 192 visits on the schedule used at the earlier venues (the visit LO frequencies equal those of the 12-05 538 mm runs), on its first attempt.
- Authorization chain: frozen declaration sha256 `94b86ebe...2d795c`; run declaration digest `fb7402de863acddcfa8057ed35da8c5a286fdc12f1d5c567b1c7c45ad05a8e92`, which matches the canonical digest of the owner-edited declaration and was verified by `verify_launch_authorization` before launch; launch authorization sha256 `e0a961adcb4f00618d05e674af4e84a8f70c06e5ae28c5a09249f7d99b8a2ab4`, status AUTHORIZED on the owner's confirmation "5.21 Run Authorized > Digest ..." (recorded verbatim). The declaration was copied unchanged to a new file before the run.
- What the confirmation did not state: the antenna length (538 mm comes from the declaration's run id only; the declaration's own antenna note says length and placement were not stated; whether it was measured was not stated), the load state (the declaration is an antenna-on run), the placement, and the venue (the declaration's site is used). These are recorded as not stated in the authorization.
- Evidence class `ANTENNA_ON_OBSERVATION_ONLY`: no catalogue entries, classifications or promotions. **No load-fitted baseline was taken at this venue.**

## The photograph
`docs/images/521_lynnwood840_538mm_antenna_20261208.jpg` (the owner's photograph, file name time 17:00:59 PST, about 3.5 minutes **before** the run started; metadata removed, the owner keeps the original). It shows a telescoping whip standing vertically with several sections visible, on a black magnetic base stuck to a **vertical** blue painted steel face of a cart or frame, the coax leading down; a yellow plastic bin behind, a window wall to the right and a metal-deck ceiling above (an indoor commercial space). The mount differs from the earlier runs (a horizontal steel plate or a junction box). The length cannot be read from the photograph (no scale reference), and the photograph shows the setup before the run, not during it.

## Result
| measure | Lynnwood 538 mm | Edmonds 8431, 538 mm | Admiral Way, 538 mm |
|---|---|---|---|
| visits passing the gate | **190 / 192** | 192 | 185 |
| tunings scored | **62 / 64** | | 57 |
| refusals | 0 (2 visits failed on clipping above the limit) | | 7 below-min |
| weaker-side canary excess, median | **16.1 dB** (14.3 to 17.4) | 15.9 | 13.2 |
| sample std, median over all 192 windows | **0.80 LSB** | 0.78 | 1.07 |
| candidates per visit (median) | **1,240** | 860 | 431 |
| lower band / upper band passed | 111 of 111 / 79 of 81 | | 104 of 111 / 81 of 81 |

- Failed visits: positions 160 (448.765 MHz) and 173 (455.996 MHz), both `CLIPPING_ABOVE_LIMIT` (0.0023% and 0.0021%; the limit is 0.001%); a third visit (position 18) clipped 0.0004%, under the limit.
- Two consecutive windows are far stronger than all others: position 109 (LO 452.459 MHz, sample std 22.8 LSB, 15,590 candidates) and 110 (LO 465.696 MHz, std 32.2 LSB); both passed the gate. The median std is 0.80 and the 99th percentile 3.7 LSB. Nothing is claimed about the cause.
- Paired by visit position (the schedules are identical), the weaker-side canary excess is higher than at Admiral Way by a median 2.8 dB and than at Edmonds by 0.2 dB, and the candidate count is 2.9 and 1.4 times as high.

## What this means
- This is a clean run by the gate (190 of 192), with a median window power like the Edmonds 538 mm run (0.80 against 0.78 LSB) and well under the Admiral Way one (1.07).
- Many more narrowband candidates per visit than at either earlier 538 mm venue (1,240 against 860 and 431). Venue, mount (vertical steel face), time of day (17:04) and the surroundings all differ from the other runs, so this does not isolate any one of them, and the candidate count is the detector's candidate list, not a count of signals.
- The receiver's own state at this venue was **not measured** (no load-fitted baseline here). The persistence pass, line dynamics and excess spectrum have not been run on this run.

## Evidence
- Local directory: `~/s521_runs/antenna_on_538MM-3000-184th-St-SW-#840-20261208` (1.6 GB: 192 spool windows, journal, observation document, schedule, declaration). Not yet published to the dataset `bgilbert1984/scythe-uhf-rtl-sdr-evidence`, and no archive has been made.
- In this repo (`scripts/s521_antenna_on_run/`): `observation_run_20261208_lynnwood538mm_visits.json`.
