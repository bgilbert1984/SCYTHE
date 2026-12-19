"""Build (and, with --push, commit) a `derived/<kind>/<name>/` directory of the Hugging Face dataset: results computed from the dataset itself.

  python hf_release_derived.py --kind persistence --name run_20261219_evt4thave_127mm --stage DIR --parent SHA FILE [FILE ...] [--note-from 'old text' --note-to 'new text'] [--push]

Copies the given files (results, the evidence note, the exact code that produced them) into the directory, writes its MANIFEST.sha256, adds the `derived/` row to the README
table (once) and, with --note-from/--note-to, replaces one sentence of the README (for example "no processing of this run has been done"). The commit's parent is pinned.
Derived results are not raw data: the directory says so in its own README.txt, with the dataset commit they were computed at.
"""
import argparse
import hashlib
import json
import os
import shutil
import sys

from huggingface_hub import CommitOperationAdd, HfApi, hf_hub_download

RID = "bgilbert1984/scythe-uhf-rtl-sdr-evidence"
ROW_ANCHOR = "| `data/runs/<run>/` |"
ROW = ("| `derived/<kind>/<name>/` | results computed from the data in this repository at a pinned commit (not raw data): the result documents, the evidence note and the exact code "
       "that produced them, with `README.txt` and `MANIFEST.sha256`. Observation only; no origin claim |")


def sha_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for ch in iter(lambda: f.read(1 << 20), b""):
            h.update(ch)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+"); ap.add_argument("--kind", required=True); ap.add_argument("--name", required=True); ap.add_argument("--stage", required=True)
    ap.add_argument("--parent", required=True); ap.add_argument("--computed-at", required=True, help="dataset commit the results were computed at")
    ap.add_argument("--note-from"); ap.add_argument("--note-to"); ap.add_argument("--push", action="store_true"); ap.add_argument("--message")
    a = ap.parse_args()
    api = HfApi(); assert api.dataset_info(RID).sha == a.parent, "dataset head moved"
    dl = lambda f: hf_hub_download(RID, f, repo_type="dataset", revision=a.parent, force_download=True)
    stage = os.path.abspath(a.stage); shutil.rmtree(stage, ignore_errors=True); os.makedirs(stage)
    rel = "derived/%s/%s" % (a.kind, a.name); d = os.path.join(stage, "dir"); os.makedirs(d)
    for f in a.files:
        shutil.copy(f, os.path.join(d, os.path.basename(f)))
    open(d + "/README.txt", "w").write(
        "Derived results (not raw data) for %s, computed from this dataset at commit %s.\n"
        "Files: the result documents, the evidence note and the code that produced them (copied unchanged). MANIFEST.sha256 lists every file here.\n"
        "These are observation-only results: frequency, persistence and load-control state; no audio, no content, no origin claim.\n" % (a.name, a.computed_at))
    man = "\n".join("%s  %s" % (sha_file(os.path.join(d, f)), f) for f in sorted(os.listdir(d)) if f != "MANIFEST.sha256") + "\n"
    open(d + "/MANIFEST.sha256", "w").write(man)
    ops = [(os.path.join(d, f), "%s/%s" % (rel, f)) for f in sorted(os.listdir(d))]
    t = open(dl("README.md")).read()
    if ROW_ANCHOR in t and "| `derived/<kind>/<name>/` |" not in t:
        i = t.index(ROW_ANCHOR); j = t.index("\n", i); t = t[:j + 1] + ROW + "\n" + t[j + 1:]
    if a.note_from:
        assert t.count(a.note_from) == 1, ("note text count", t.count(a.note_from)); t = t.replace(a.note_from, a.note_to)
    open(stage + "/README.md", "w").write(t)
    sums = open(dl("SHA256SUMS")).read().splitlines()
    drop = {dest for _, dest in ops} | {"README.md"}
    rows = [l for l in sums if l.strip() and l.split("  ", 1)[1][2:] not in drop] + ["%s  ./%s" % (sha_file(s), dest) for s, dest in ops] + ["%s  ./README.md" % sha_file(stage + "/README.md")]
    rows.sort(key=lambda l: l.split("  ", 1)[1]); open(stage + "/SHA256SUMS", "w").write("\n".join(rows) + "\n")
    files = ops + [(stage + "/README.md", "README.md"), (stage + "/SHA256SUMS", "SHA256SUMS")]
    json.dump({"head": a.parent, "files": files}, open(stage + "/plan.json", "w"), indent=1)
    print("parent", a.parent[:8], "files in commit", len(files), "derived dir", rel, "bytes", sum(os.path.getsize(s) for s, _ in ops))
    if a.push:
        info = api.create_commit(repo_id=RID, repo_type="dataset", parent_commit=a.parent, operations=[CommitOperationAdd(path_in_repo=dest, path_or_fileobj=src) for src, dest in files],
                                 commit_message=a.message or "Add derived %s results for %s" % (a.kind, a.name),
                                 commit_description="Derived, observation-only results computed from this dataset at commit %s; not raw data." % a.computed_at)
        print("COMMIT", info.commit_url, info.oid)
    else:
        print("DRY RUN: nothing written to the hub; plan in %s/plan.json" % stage)
    return 0


if __name__ == "__main__":
    sys.exit(main())
