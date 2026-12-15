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
2. **NOAA, antenna on (3 windows):** SNR measured on the target channel; `analog_voice_like` in at least 2 of 3 windows if SNR is 10 dB or more. Measured deviation is recorded; it is compared with a nominal figure only once a source for it exists (see the checks below).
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
| antenna | the 538 mm antenna (owner's statement, as in the 2026-12-08 and 2026-12-12 runs); mount and venue recorded at freeze |
| conditions | antenna on; 50 ohm load fitted (owner action between the two sets; the order is recorded) |
| repetitions | 3 x 10 s per tuning and condition: 12 windows, about 492 MB raw IQ |
| outputs | tier-1 features, quality metrics, provenance; **no audio, no transcripts, no raw IQ published** (raw IQ to the HF dataset only if the owner then asks) |
| stop conditions | the established ones: device disconnect, stream loss, clipping above limit, change of conditions invalidates the applicable capture |
| authorization | **not granted** |

Two choices differ from the review's draft, for these reasons:
- **NOAA centre 162.450 MHz, not 162.650.** The XTR's ±255,996 Hz canary pair falls at 162.394 MHz with a 162.650 centre, 6 kHz from the 162.400 MHz channel. At 162.450 the canaries are at 162.194 and 162.706 MHz, clear of every NOAA channel, and the KHB60 channel is 100 kHz from DC.
- **Whether the canary gate applies to the FM tuning is an owner decision.** The canary (both ±256 kHz lines, minimum excess 11.0 dB) was lost in strong FM at 14 dB in earlier tests (`scythe-521-catalogue-reproducibility`: recovered 2 of 8 at 14 dB), so the gate would refuse a good FM capture. Proposed: record the canary state at every FM visit but do not use it as a pass condition for this feasibility run, and keep clipping at most 0.001% as the guard. This needs the owner's decision before freezing.

### Checks on the draft's assumptions (2026-12-14)
- **KHB60 is on 162.550 MHz: verified from public pages.** A December 2024 Washington military department document ([Tab B-11 NWS Information](https://mil.wa.gov/asset/6778202ad5ec0/Tab%20B-11_NWS%20Information%2012-18-24.pdf)) lists KHB-60 Seattle at 162.550 MHz on Cougar Mountain, and an NWS outage notice ([weather.gov/sew](https://www.weather.gov/sew/capitol_peak_randle_nwr_outage)) names it as an alternate on 162.550 MHz. The same frequency is used by other NWR stations (Neah Bay, Yakima), so a signal on 162.550 MHz need not be KHB60; the transmitter site is not something the IQ can show. The WWG24 (162.425 MHz) alternate was not checked against a current listing.
- **Nominal NOAA deviation: not verified.** No NWS or FCC page found gives it. A forum post ([RadioReference](https://forums.radioreference.com/threads/mode-for-noaa-weather-broadcasts.439856/)) says 5 kHz deviation, 16K0F3E; that is consistent with Carson's rule (2 x (5 + 3) = 16 kHz) but is a forum claim. **Criterion 2 therefore does not compare against a nominal deviation:** it records the measured value, and the comparison is made only after a source (an FCC emission designator for a named transmitter, or an NWS engineering document) is found.
- **Reception with the 538 mm antenna: not testable without a capture.** Only a receive at the site can show it, and the dataset has nothing below 400 MHz. Geometry only, not a prediction: 538 mm is about 0.29 of a wavelength at 162.55 MHz and about 0.18 at 100 MHz (the 400-470 MHz runs used it at 0.7 to 0.8). The first step of the declaration is therefore a **preflight reception check**: one short antenna-on capture at each tuning, SNR and clipping read, before any scored window. If the NOAA channel is below 10 dB SNR, 162.425 MHz is tried; if neither works, the NOAA arm is reported as not testable at this site rather than moved. The preflight is a capture and needs the same authorization as the rest.

## 5. Sequence
| slice | deliverable |
|---|---|
| 3B | this PR: corrections, synthetic regression tests, plan and draft declaration |
| 3C | the authorized captures (needs the owner's digest, window and steps), results to HF and an evidence PR; no dedirock processing unasked |
| 3D | larger independent validation and false-positive characterization, its own declaration |
| 3E | RF evidence integration into the hypergraph and offline bundle |
| research | continuous receiver characterization, evidence decay, counterfactual replay through alternative demodulators |
