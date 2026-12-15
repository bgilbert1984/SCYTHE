# §5.21 slice 3B: demodulator corrections, validation plan and a draft capture declaration (DRAFT, HELD)

**Status: DRAFT.** No capture has been made, authorized or scheduled. The declaration in section 4 has no digest, grants nothing, and cannot be run: every capture needs the owner's own confirmation naming the frozen declaration's SHA-256, its window and the steps, as for every run. It changes no frozen file. Nothing here has touched a dataset window.

## 1. Corrections made to the slice 3A code (synthetic IQ only)
These came from a review of #590; each was checked before it was changed.

| finding | checked | change |
|---|---|---|
| wideband SNR read from a 120 kHz extraction | **confirmed**: a station at 75 kHz deviation read 19.96 dB when the true SNR was 40 dB (the noise edges lay inside the signal) | each channel has its own wide extraction and noise edges; 200 kHz broadcast FM uses a 500 kHz channel with noise read at 130-240 kHz. Test: 40, 25 and 15 dB read within 2 dB |
| de-emphasis fixed at 750 us | true | per channel (750 us assumed for land-mobile style, 75 us for broadcast) and a `deemph_tau` argument (50 us for other regions); the value is reported |
| pilot and RDS before filtering | missing | `broadcast_features` reads the 19 kHz pilot and 57 kHz subcarrier on the raw discriminator output: `pilot_db`, `pilot_dev_hz`, `rds_db`. (My first version understated the pilot deviation by a factor 1.41, a one-sided-spectrum error, caught by the test.) |
| voice-band against total deviation | true | `total_peak_dev_hz` (whole multiplex) is reported beside the 300-3000 Hz figure, which is labelled `voice_band` |
| VAD against music, tones, continuous narration | partly | the squelch floor now comes from the measured SNR, not from the clip's own quiet frames, so narration without pauses is detected. Recorded limits (tests): sustained music is not speech; narration with envelope modulation under CV 0.4 is **missed**. Synthetic stand-ins only: this is not validation |

## 2. What slice 3B can and cannot validate
- **Labelled positive for speech: NOAA weather radio only** (continuous synthesized narration; pauses between messages). Broadcast FM has speech and music in unknown proportions and no audio is kept to label it, so FM windows validate **deviation, SNR, pilot and RDS**, not the voice detector.
- **Labelled negative: the terminated windows** (no voice, no signal; internal lines only).
- 3 x 10 s per tuning and condition is a **feasibility run, not statistical validation**: it can show the pipeline runs on real IQ and that the measurements are in the right place. A larger independent set needs its own declaration (slice 3D).
- Content is not retained: demodulated audio exists only in memory and the outputs are the tier-1 features of the plan.

## 3. Pass criteria, fixed before any capture
Failures are reported, not tuned away.
1. **Terminated windows (6):** none classed `analog_voice_like`; the 403.200 MHz-type internal lines are not in these tunings and are not scored.
2. **NOAA, antenna on (3 windows):** SNR measured on the target channel; `analog_voice_like` in at least 2 of 3 windows if SNR is 10 dB or more. Measured deviation is recorded and compared with the nominal narrowband FM figure (to be checked against a source before the comparison is made).
3. **Broadcast FM, antenna on (3 windows, two stations):** `pilot_db` of at least 20 dB and `rds_db` of at least 6 dB for each station (the 2026-11-09 analysis found the pilot 34-37 dB over adjacent multiplex and decoded RDS from both: `docs/SCYTHE1_FM_GAIN_AND_RDS_RESULTS.md`); SNR and `total_peak_dev_hz` recorded (US limit 75 kHz).
4. **Clipping:** a window above 0.001% clipping is excluded and reported.
5. The same code revision processes every window; the output JSON carries window sha256, code sha256 and the declaration digest.

## 4. Draft declaration: SCYTHE-521-DEMOD-VALIDATION-01 (HELD)
| field | value |
|---|---|
| operation | receive-only validation of the §5.21 demodulator on public broadcast sources and a terminated control |
| receiver | NESDR SMArt XTR, E4000 (serial, sensor id and site recorded at freeze; not chosen here) |
| format | 2.048 MS/s, interleaved uint8 IQ |
| tunings | **100.000 MHz** (99.9 MHz at -100 kHz, 100.7 MHz at +700 kHz); **162.450 MHz** (KHB60 162.550 at +100 kHz, 162.425 at -25 kHz, 162.400 at -50 kHz) |
| gain | the larger of 14.0 and 19.0 dB whose preflight clipping is at most 0.001% (19 dB is what the 2026-11-09 RDS decode used; the FM level is venue-dependent: `docs/521_CANARY_THRESHOLD_PROPOSAL_DRAFT.md`) |
| conditions | antenna on; 50 ohm load fitted (owner action between the two sets; the order is recorded) |
| repetitions | 3 x 10 s per tuning and condition: 12 windows, about 492 MB raw IQ |
| outputs | tier-1 features, quality metrics, provenance; **no audio, no transcripts, no raw IQ published** (raw IQ to the HF dataset only if the owner then asks) |
| stop conditions | the established ones: device disconnect, stream loss, clipping above limit, change of conditions invalidates the applicable capture |
| authorization | **not granted** |

Two choices differ from the review's draft, for these reasons:
- **NOAA centre 162.450 MHz, not 162.650.** The XTR's ±255,996 Hz canary pair falls at 162.394 MHz with a 162.650 centre, 6 kHz from the 162.400 MHz channel. At 162.450 the canaries are at 162.194 and 162.706 MHz, clear of every NOAA channel, and the KHB60 channel is 100 kHz from DC.
- **Whether the canary gate applies to the FM tuning is an owner decision.** The canary (both ±256 kHz lines, minimum excess 11.0 dB) was lost in strong FM at 14 dB in earlier tests (`scythe-521-catalogue-reproducibility`: recovered 2 of 8 at 14 dB), so the gate would refuse a good FM capture. Proposed: record the canary state at every FM visit but do not use it as a pass condition for this feasibility run, and keep clipping at most 0.001% as the guard. This needs the owner's decision before freezing.

Not verified: reception of KHB60 at the declared site (162.425 MHz, WWG24, is the alternate), the nominal NOAA deviation, and the station frequencies listed (to be checked against the FCC and NOAA listings at freeze).

## 5. Sequence
| slice | deliverable |
|---|---|
| 3B | this PR: corrections, synthetic regression tests, plan and draft declaration |
| 3C | the authorized captures (needs the owner's digest, window and steps), results to HF and an evidence PR; no dedirock processing unasked |
| 3D | larger independent validation and false-positive characterization, its own declaration |
| 3E | RF evidence integration into the hypergraph and offline bundle |
| research | continuous receiver characterization, evidence decay, counterfactual replay through alternative demodulators |
