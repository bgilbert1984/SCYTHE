# §5.21 roadmap: from persistent lines to UHF demodulation (DRAFT, 2026-12-14)

**Status: DRAFT scoping document.** Nothing here is built, captured or authorized. It changes no frozen file, test or behaviour. It stages the work that `docs/521_SPEECH_CLIP_PRODUCTION_PLAN_DRAFT.md` (#516) lists as slices 3A, 3B and 4 to 6, and records what is already done. Every capture and every content-level step needs its own owner confirmation naming the declaration digest, as for every run.

## Context
The owner wants to find persistent, always-on, rotating transmissions in 400-470 MHz. Today nothing demodulates UHF: the only demodulation anywhere is a one-off offline FM-broadcast + RDS analysis at 100 MHz (`docs/SCYTHE1_FM_GAIN_AND_RDS_RESULTS.md`, 2026-11-09, no code kept). The speech-clip plan (`docs/521_SPEECH_CLIP_PRODUCTION_PLAN_DRAFT.md`, #516) puts demodulation at pipeline step 3 of 8, slices 3A (channelizer/demod/VAD on synthetic IQ) and 3B (validation on known sources), with slice 4 (new dwell capture) HELD and everything content-level fail-closed behind a per-candidate authorization record.

Key facts the roadmap must respect:
- **Existing windows cannot support demodulation of content.** 2.048 s at 2.048 MS/s, first 0.5-1.3 s not steady-state, 3 visits per tuning. They can support descriptive modulation measurement only (already done: `scripts/s521_persistence/line_dynamics.py`, no audio).
- **Candidates are mostly not signals.** Of the persistent lines, the 4.8 MHz-grid ones (403.200, 417.600, 422.400 MHz...) are receiver/host-side (present with load fitted). Hopping scan on 24 runs: strict chains 24 observed vs 24.4 expected by chance. Only residue: narrow-span chains (8 vs 3.2 expected, p~0.017, optimistic) and 430.080 MHz (two windows). The suggested next step in `docs/521_HOPPING_SCAN_24RUNS_AND_NULL_MODEL_EVIDENCE.md` is a dwell capture at 430.080 MHz.
- **Standing rules:** new data go to HF + evidence PR only, no dedirock processing unasked; dedirock is 95% full (6.5 GB free) with scipy absent; no capture without a run declaration naming a digest + owner confirmation (gate strictness); no content-level processing without an authorization record; legal line (47 U.S.C. §605, RCW 9.73) limits what is ever published (tiers 0-3 in the plan).

Intended outcome: a staged, gated route from "no demodulator" to "can say whether a candidate carries voice, a bare carrier, or digital", with each stage ending in a decision the owner can stop at.

## Stages (each its own PR; software-only until Stage 4)

### Stage 0 - Close the open analysis items (no new data, no demod)
Prereqs the owner already named. All on existing HF data; dedirock only on request.
1. **Persistence on settled part: already done** (#557 whole-vs-settled, 24/25 runs). Remaining: reconcile docs so §9/§13 of the plan no longer say "not yet rerun" (docs-only PR).
2. **403.2 MHz terminated test: done** (`muk12502_load_20261128`). Remaining control = different host/USB path to separate receiver from host. Needs owner confirmation as a capture; optional, not blocking demod.
3. **Hopping detection: done on existing windows** (#559). Slow rotation (minutes) is untestable from 7-minute runs; this is the real gap and only a dwell capture closes it.
4. **Settle-transient cause** (tuner PLL vs rtl_tcp/USB buffering): untested. A software-only check on existing windows (compare onset in load-fitted vs antenna-on, vs gain, vs retune step size) narrows it; a new run with longer settle needs a new declaration.
5. Fix doc drift found today: #560 closed (superseded by main's Lynnwood record); the "no baseline at Lynnwood" claim there was wrong.

### Stage 1 - Slice 3A: channelizer + demodulator + VAD on synthetic IQ (software only)
**Status (2026-12-14): implemented in `scripts/s521_demod/` (`dsp.py`, `features.py`, test-only `synth.py`, 21 tests). The voice detector is a dependency-free baseline (squelch, pitch autocorrelation, syllabic envelope) whose thresholds were set on synthetic signals; the pinned external VAD named below is still to come after slice 3B. Known limit found in testing: speech needs 0.5 s of voiced frames, so a 2 s clip dominated by a pause reads as no speech.**
- New module `scripts/s521_demod/` (mirrors `scripts/s521_persistence/` layout). Reuse `line_dynamics.py`: `to_complex`, `channel_spectrum`, `channelize`, `welch`, `settle_onset`, `modulation_tag` (do not fork them; import).
- Components, each pure + unit-tested with deterministic synthetic signals:
  - Channelizer: shift to baseband, FIR low-pass to 12.5/25 kHz (land-mobile style) or 200 kHz (broadcast), decimate. Deterministic.
  - NBFM demod (quadrature discriminator), AM envelope demod as second try; deviation + SNR estimate; classify {voice-like analog, unmodulated carrier, digital-like/unknown} using spectral features, not content.
  - Audio conditioning: de-emphasis, 300-3000 Hz band-pass, resample 16 kHz, squelch segmentation.
  - VAD: pinned version + hash (webrtcvad or Silero); speech-present fraction only. Segments < 0.5 s ignored.
- Hard rules baked in as code, not convention: audio is a transient in-memory array; the module has no function that writes demodulated audio to disk and no transcription dependency; output rows are tier-1 features only (modulation class, deviation, SNR, speech-present fraction, duration).
- Tests: synthetic NBFM tone/voice-like signals at known deviation recover deviation within tolerance; AM; pure carrier -> "carrier"; noise -> no speech; IQ with the XTR uint8 quantisation and the +/-256 kHz canary spur; determinism (same input -> same hash). Python 3.9 compatible (dedirock), numpy only (no scipy there) or add scipy to the venv by owner decision.
- Exit criterion: all synthetic tests pass in CI; no data touched.

**Stage 2 status (2026-12-14): `docs/521_SLICE3B_VALIDATION_PLAN_DRAFT.md` carries the slice 3A corrections, the pass criteria and a HELD draft declaration. Nothing is captured or authorized.**

### Stage 2 - Slice 3B: validation on sources whose content is public (needs owner decision per capture)
Order of least risk, each with a run declaration, digest + window confirmation:
1. **Replay of Stage-1 synthetic IQ** through the real code path (no hardware).
2. **Broadcast FM** (the bridge already sees 99.9 / 100.7 MHz; RDS decode result from 2026-11-09 is ground truth): recover audio features + the 19 kHz pilot/RDS as a cross-check. Capture needs hardware; per memory the owner decides. Compare modulation tags with RDS-confirmed truth.
3. **NOAA weather radio 162.4-162.55 MHz** (public English speech): the first end-to-end VAD + (local) transcription test; tier-2 gate not involved because broadcast.
4. **Owner's own transmitter** (licensed amateur or FRS handset) for a UHF narrowband voice test: confirms NBFM deviation/SNR numbers at 400-470 MHz, the band the candidates are in.
5. **Negative controls:** no-signal windows give no speech; non-English audio rejected by language gate (needs the language-ID model of stage 5, so deferred until then).
- Receiver caveat: the XTR/E4000 front end clips at moderate level in strong bands (canary + clip <= 0.001% guards, PR #477/#478 gate in `rf_canary_gate.py`); reuse those guards on every validation capture.
- Exit criterion: documented per-source agreement between the demodulator's tags and independent truth; error rates with confidence intervals; a written statement of what the XTR at 2.048 MS/s cannot demodulate (e.g. digital voice only detected as "digital, not decoded").

### Stage 3 - Descriptive modulation pass on the 25 existing runs (the candidate question, without audio)
- Apply Stage-1 channelizer to the persistent lines already listed, on settled parts, to produce tier-1 rows: bandwidth, deviation estimate where an FM-like envelope exists, carrier vs modulated, per run and load control. Existing `line_dynamics.py` tags (carrier-like 47, multi-line 31, keyed 2, drift 4, narrowband 1 at 17 runs) are the baseline to improve on, not replace.
- Publishable as tier 0/1 only (no audio, no text). Run on dedirock only if the owner says the existing sets are ready (standing rule); sizeable disk constraint: stream windows from the verified mirror, write only small JSON.
- Output: a ranked list of candidates that are (a) antenna-dependent (load absent), (b) not on the 4.8 MHz receiver comb, (c) modulated rather than carrier. This list is the justification for Stage 4. If it is empty, the roadmap stops here, which is a valid result.

### Stage 4 - New narrowband dwell capture (HELD; owner declaration required)
Only if Stage 2 passes and Stage 3 yields a candidate (430.080 MHz is the one currently recurring). Content of the declaration (to be drafted for the owner, not run):
- Frequencies, dwell (minutes, to see slow rotation), gain 29.0 / canary-on, venue, settle time chosen using Stage-0 item 4, tool versions, hash; bound to the XTR sensor id; follows existing sequencer + visit-gate conventions.
- Matched load-fitted dwell at the same frequencies the same session (so antenna-dependent vs receiver-side is separable) - the Lynnwood case shows the baseline gets taken, record it explicitly this time.
- Per the standing rule it goes to HF + evidence PR; no dedirock processing until asked.
- Nothing here is an authorization; the owner provides digest + time window + steps in their own words.

### Stage 5 - Speech detection and transcription (candidates with an authorization record only)
- Local Whisper-class model, offline, pinned hash; language-ID gate; confidence gates; hallucination rejection; human review against audio; redaction (call signs, names, addresses, numbers, plates).
- Compute on dedirock (user preference) - needs disk and RAM review first (6.5 GB free, 7 GB RAM): model weights + working set may force a cleanup of old mirrors/archives.
- Authorization record format (frequency, capture, window, claimed class, reviewer) specified before this stage starts.

### Stage 6 - Publication
Tier 0/1 tables to HF; tier 2 transcripts only after review and counsel (owner question 3 in the plan, unresolved: who and by when). Public README keeps the "no emitters identified, no locations" statement.

## Decisions needed from the owner (answers shape later stages, not Stage 0/1)
1. Is a dwell capture wanted at all (plan Q1), and is 430.080 MHz the right first target?
2. Tier 2 transcripts: local only, or public dataset (plan Q2)? Counsel timing (Q3).
3. scipy on dedirock acceptable (plan Stage 1 can be numpy-only; scipy simplifies filters)?
4. Which validation sources are acceptable for Stage 2 (broadcast FM, NOAA, own handset)?
5. Different-host/USB-path control for the 4.8 MHz comb: wanted?

## Critical files
- Read/reuse: `scripts/s521_persistence/line_dynamics.py`, `persistence_pass.py`, `hop_null.py`; `rf_canary_gate.py`; `rf_signal_family.py` (family labels, "CONFIRMED_BY_DECODER" semantics); `rf_ppm_calibration.py`.
- Docs to update: `docs/521_SPEECH_CLIP_PRODUCTION_PLAN_DRAFT.md` (slice table, section 9 questions, statuses), new `docs/521_DEMOD_ROADMAP.md` carrying this staging.
- New (Stage 1): `scripts/s521_demod/{channelizer,demod,audio_cond,vad,features}.py` + `test_*.py`; CI line in `.github/workflows` alongside existing 521 tests.

## Verification
- Stage 0: doc diffs reviewed; settle-transient check reproducible from existing mirror windows with hash-pinned inputs.
- Stage 1: unit tests on synthetic IQ pass locally and in CI; static check that no module writes audio to disk or imports a transcription library; determinism check (twice -> same output hash).
- Stage 2: for each source, tags vs independent truth (RDS, NOAA script text, own transmitter settings) with counts and intervals; negative controls clean.
- Stage 3: results JSON with provenance (dataset revision, code hash, per-window sha256) like the persistence pass; load-fitted controls give no modulated candidates.
- Stage 4/5/6: no step runs without an owner message containing the digest, the window, and the steps (see gate-authorization rule).

## Order and PR sizing
Stage 0 docs PR -> Stage 1 (1-2 PRs) -> owner decision gate -> Stage 2 per-source evidence PRs -> Stage 3 evidence PR -> owner decision gate (stop if no candidate) -> Stages 4-6 only on explicit go.
