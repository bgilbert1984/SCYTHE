# §5.21 pre-registration, partition and exposure ledger (slice S0, 2026-12-18)

Metadata only: no capture window, IQ file or detection document was read to build this. Inputs are `sets.json` of the dataset mirror (revision `5c3966253780a5a067b773463c17c124a22da797`, sha256 `5107357734bc7fd533e1435741092d5615932a574418f977076ca3a280e7dc68`; `scripts/s521_prereg/sets_input.json` is that file without the free-text purpose field) and the evidence records already in `docs/`.

## Why
The 25 antenna-on runs hold 4,800 windows. Earlier analyses (persistence, dynamics, hopping, RFI-01 1A/1B, the length comparisons) have already read most of them, so a new idea tested on the same windows is exploration, not confirmation. Three pieces keep the two apart:

1. **Partition** (`partition.py`, `partition_v1.json`): split by site group, never by window. Everything of a group (antenna runs, antenna-on canary sets, load-fitted sets) sits on one side.
   - **Confirmation:** the groups with a within-day antenna-length contrast: `edmonds` (8431 244th St SW and 456 Admiral Way merged: one town, one day) and `hwy99`. The owner's decision, 2026-12-18: the length-contrast blocks all go to confirmation.
   - **Development / validation:** the other 14 groups ordered by SHA-256 of a fixed salt plus the group name; the first two thirds are development (10 groups), the rest validation (4 groups: harbourpointe, lynn, lynn4323, muk304). Set `feasibility_20261114` has no site key and goes to development.
   - Counts (sets): development 27, validation 8, confirmation 30. Observation runs: 9, 3, 13.
   - The partition is an output of the rules in `partition.py`; `partition.py --check` and the tests fail if the committed file differs.
2. **Exposure ledger** (`exposure_ledger.json`): which sets each earlier analysis read, by question family, with the quantity examined and links to its record and code. Where a record does not say exactly which sets were read, the entry says all runs or all load-fitted sets, erring toward "seen". An analysis that is not recorded in the repository is not in the ledger, so absence is not proof that data are unseen.
3. **Pre-registration records** (`prereg.py`): a spec with hypothesis, null, population (included sets, exclusions, unit), preprocessing, receiver-model version, candidate-selection rule, primary metric, thresholds, multiple-comparison treatment, limitations and the stopping rule; sealed by SHA-256 of its canonical JSON.

## Partition stage is not claim class
A set in the confirmation partition can still support only PRESPECIFIED_NONBLIND or EXPLORATORY analysis, because exposure is tracked separately. "Confirmation set" does not mean "blind confirmation".

## Family registry (`family_registry.json`)
Question families sit in exposure domains (antenna_length_response, line_persistence, receiver_artifact, retune_and_settling). A spec names its family and its `exposure_domains`; CONFIRMATORY_BLIND fails if an earlier read touched the exact family or any family of a listed domain. An unregistered family is refused, never treated as unseen. Example: Highway 99 has had no line-level length analysis, but its broadband length response was read, so a lines claim there cannot be blind.

## Enforced by the tool
- A spec's sets must all lie in the stage it names, and in the partition.
- `CONFIRMATORY_BLIND` is refused if any included set was read for the same question family. Such data can carry `PRESPECIFIED_NONBLIND` (plan fixed before this analysis; data not unseen) with the earlier observations listed, or `EXPLORATORY`.
- `seal` needs the digest the owner confirmed (`--confirm-sha`), as the freeze tools do.
- The sealed record also pins the sha256 of the partition and the ledger; `bind-code` adds the analysis code hashes chained to the spec digest; `assert_ready_to_read` refuses until the code is bound and nothing has changed.
- A result record must carry the spec digest and read only sets inside the pre-registered population (`check_result`).
- Stopping rule written into every spec: no hypothesis found in these 4,800 antenna-on windows may be confirmed with the same windows.

## Experiment 1 draft (`exp1_antenna_length.spec.json`; NOT sealed)
Antenna-length response of lines, within site and day, three blocks (Edmonds 8431, Edmonds 456, Highway 99 pair). The draft says what it is: PRESPECIFIED_NONBLIND, because the broadband length effect and per-line lists for the Edmonds runs were already seen (ledger E06 to E09). Candidate lines (not on the load baseline, not on the 128 kHz comb) are compared with receiver-side lines by how much they move between lengths after the broadband change is removed; exact permutation test, Holm over three blocks, decision needs a hit in each of the two independent environments. Stated limits: length is confounded with time (one run order, 10 to 60 minutes apart), lengths are operator statements, two independent environments, and the Admiral Way rack-mount run is excluded as a length point.

Owner decisions folded in: 1.0 dB is the minimum practically interesting effect (not a measurement uncertainty), with a non-decisive table at 0.5/1.0/2.0 dB; 10 lines per class is a feasibility floor, not ten independent sources; the Admiral rack run is excluded as a primary point and kept as a prespecified secondary; lines in the 128 kHz band that do not match the load baseline are unclassified; the test is a Monte Carlo permutation (100,000 draws, fixed seed, p = (b+1)/(B+1)). The analysis code (`exp1_analysis.py`) does not exist yet; it is written and bound after sealing, before any window is read. Per the standing rule, any run on dedirock waits for the owner's go.

## Not done here
No receiver model, no analysis, no capture. A capture in an ABA or randomized order would separate antenna effect from time drift and is the larger gain; it needs its own declaration.

## Experiment 1 analysis code (`exp1_analysis.py`)
The pre-registered statistics only, tested on synthetic block tables; it reads no capture data. Spec values (blocks, runs, thresholds, sensitivity levels) come from the sealed record; the code fixes what the spec leaves to it (Monte Carlo B = 100,000, seed 521001 plus block index, censor level 10 dB = the detection threshold, 50 Hz and 128 kHz / 1 kHz rules). Holm treats a block without enough lines as p = 1. The "permutation interval" is the central 95% of the permuted D values. The CLI refuses unless the sealed record verifies, this file is bound to it (`prereg.py bind-code`), and the table's sets lie inside the pre-registered population.

Not covered here: the extraction step that turns windows into the block table (line merging within 50 Hz, levels at every run, broadband excess). It is a separate file and must be written, tested on synthetic IQ and bound on its own before any window is read. Binding `exp1_analysis.py` is a following PR once this one is merged, so the bound hash is that of the merged file.

## Experiment 1 extraction (`exp1_extract.py`)
Builds the block table from derived documents only: the settled-part detection documents of the runs, the detection documents of the load-fitted baselines, and the `excess_spectrum.py` documents. It opens no IQ window. It refuses whole-window run documents, documents from another dataset revision, and excess documents made against another baseline.

- **Run lines:** persistent RF-fixed lines of each primary run, pooled and merged within 50 Hz. The detection tool bins at 1 kHz, so 50 Hz means the same bin; `diagnostics.near_miss_pairs` counts lines of different runs 1 kHz apart that were not merged. This is a known limit of the data the spec points at; it is reported, not corrected.
- **Levels:** per run, the mean over the visits that can observe the bin of (SNR if detected, else the 10 dB detection threshold). A line that fewer than 3 visits observe in some run of the block is dropped and counted.
- **Baseline lines:** load-document bins detected in at least half of at least 2 observing visits. These two numbers and the censored mean are choices the spec leaves to the code; they are bound with the file.
- **Broadband excess:** median over the excess document's visits that passed the gate, are unclipped and have enough settled slices.

Tested on synthetic documents. The run and load detection documents and the excess documents for the 12 pre-registered sets have to exist (dedirock holds none of them for this block as far as this PR knows) and be produced under the frozen tools; producing them reads the windows, so it needs the owner's go and the sealed record bound to this file first. Binding `exp1_extract.py` (and rebinding the set of bound files) is the next PR, after this one merges.

## Experiment 1 version 2 code (`exp1_v2_extract.py`, `exp1_v2_analysis.py`)
V2 changes the class rule only. The extraction reuses V1's table building and adds, per pooled line, the state of the frozen `persistence_pass.control_state` rule against the block's matched load-fitted document (which must carry per-visit `snr_db`; the `out11c` documents do). The analysis imports V1's movement, permutation, Holm and decision functions unchanged and classifies by state: LOAD_PRESENT is class R, LOAD_ABSENT outside the 128 kHz comb band is class C, the rest is unclassified.

Synthetic-tested only; the spec is still the unsealed draft (`exp1_v2_antenna_length.spec.draft.json`, digest `e80472a9…6ae5`). Order from here, each its own step: owner review of the draft, seal with the confirmed digest, bind these files (plus V1's `exp1_analysis.py`, `exp1_extract.py`, `prereg.py`, `persistence_pass.py`) to the V2 record, then run on the derived documents. Both commands refuse a record that is not a bound V2 record. If V2 is below the feasibility floor too, that is its result; the spec allows no further rule change after the counts are seen.
