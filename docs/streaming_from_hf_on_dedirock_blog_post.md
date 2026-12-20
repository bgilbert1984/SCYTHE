# Wring It Out Without Copying It: Streaming the Evidence From Hugging Face

**Date:** December 20, 2026
**Author:** SCYTHE Core Engineering Team
**Category:** Evidence-Centered Computing, RF, Data Handling, §5.21

---

For a few weeks dedirock held a 46 GB mirror of our public RF evidence set. Its disk
went from 57% to 98% full, a 970 MB graph snapshot out-of-memory-killed the live
hypergraph, and every new capture needed a decision about what to delete first.
This week we deleted the mirror and ran two persistence passes anyway. The passes
read the data straight from Hugging Face, one window at a time, and kept none of it.
This post describes how that works and what it does and does not give you.

## The problem

The dataset (`bgilbert1984/scythe-uhf-rtl-sdr-evidence`, public, CC0) holds 192-visit
runs and 88-capture load-fitted baseline sets. Each window is 8 MiB of interleaved
uint8 I/Q at 2.048 MS/s. A single run is about 1.5 GB, so the whole set runs to tens
of gigabytes. The persistence pass needs to look at every window once and keep only
a handful of numbers per window (which narrow lines appeared, at what SNR). Most of
those 46 GB were being kept so that something could look at each byte once.

## What `--remote-only` does

`scripts/s521_persistence/persistence_pass.py detect ... --remote-only` fetches each
window when a worker needs it and throws it away when the worker is done:

1. **Pin a revision.** The run is given a full 40-character commit SHA. A branch or tag
   name is refused, because it can move. Every byte read comes from that one commit.
2. **Fetch the manifest first.** `metadata/captures.parquet` is read at the pinned
   revision. It lists every window with its path, its sha256 and the inputs the
   analysis depends on (tuned centre, retune offset, position, clipping, site).
3. **Stream one window at a time.** Each worker downloads one window into a private
   temporary directory, so the shared Hugging Face cache is never touched, checks
   that it is exactly 8,388,608 bytes and that its sha256 matches the manifest,
   computes the spectrum and the line list, then deletes the directory.
4. **Keep only the small document.** The output is one JSON detection document per
   run (about 70 KB), with provenance: dataset revision, hash of `captures.parquet`,
   hash of the manifest rows, hash of the analysis config and of the code.
5. **Reconcile before accepting.** A later step only accepts a detection document if
   its visit records match the authoritative manifest one for one, the expected run
   inventory is complete with no duplicates, and the document's own hash is right.
   Provenance is checked against the records, never trusted on its own.

A bad window does not get quietly skipped. A short read or a hash mismatch records an
error for that visit and the run does not reconcile.

## What it cost

Both runs finished in about ten minutes each, with two workers. Nothing but the
detection documents and logs was written to dedirock; peak scratch was a couple of
windows per worker. Retiring the mirror took dedirock from 98% to 57% disk use, 49 GB
free. Before deleting it we verified the mirror against the hub, and kept a short
record of that in `~/s521_persist/mirror_retired_20261219/`.

We used it twice this week:

- the 127 mm antenna-on run at 12811 4th Ave W, Everett, which found 26 RF-fixed lines
  (evidence PR #617, derived results on HF);
- the 538 mm run at 621 Front St, Mukilteo, which found 11 (evidence PR #621, derived
  results on HF).

Both passes used the same code hash, `--settled` mode and thresholds. Details and
limits are in `docs/521_PERSISTENCE_127MM_EVERETT4THAVE_EVIDENCE.md` and
`docs/521_PERSISTENCE_621FRONT_538MM_EVIDENCE.md`.

## Controls come from the same place

Load-fitted controls (50 ohm load, antenna off) tell you whether a line comes through
the antenna or from the receiver. `controls` needs the full load-fitted inventory at
the same revision, so we streamed all 28 sets (1,579 captures) once and kept their
28 small documents. The second run reused them. That is why those documents are the
one thing we left on dedirock after deleting the 621 Front St results: removing them
would stop either record from being reproduced. `classify` and `controls` also refuse
an incomplete inventory, so a single run needs `--sets` to say what it is.

## Putting the results back where the data is

The results go back to the dataset under `derived/persistence/<run>/`. They are built
by `scripts/s521_antenna_on_run/hf_release_derived.py`, which is a dry run by default,
asserts that the hub head still equals the commit it was built against, writes a
manifest and extends `SHA256SUMS`. The commit is a normal fast-forward on the dataset,
and after it lands we re-download every file and compare hashes. Anyone can then
re-stream the same revision and reproduce a result.

## Limits

- **It is not faster.** It trades disk for network. Each pass re-downloads the data, so
  it suits analyses you run a handful of times, not ones you iterate on all day.
- **It needs the hub reachable** and a pinned revision that stays available.
- **Code that wants to look at windows twice** (a second analysis, a different
  threshold) pays for the download again. If that becomes the pattern, a verified
  mirror is the better tool.
- **A pass says nothing beyond what its detector measures.** The persistence results
  are frequency, persistence and SNR, with load-control states recorded beside them.
  They are not identifications and they make no claim about origin.

## The rule that came out of it

New captures go to Hugging Face and an evidence PR first. The analysis streams from
there, writes a small signed-off document, and the raw windows are never copied to a
second place that has to be kept in sync, paid for or cleaned up. The dataset is the
only copy that matters, and every claim points at a commit.
