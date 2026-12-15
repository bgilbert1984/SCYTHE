#!/usr/bin/env python3
"""Runs the frozen unblind.py unchanged, but fetches each group's four captures from the pinned HF revision into a temp directory first and
deletes them afterwards (the antenna-on sets are not in the local mirror and the host disk is nearly full). Verification of every file's sha256
stays in calibrate.prepare. Usage: python unblind_fetch.py <unblind.py arguments, with --root ignored but required>."""
import os
import shutil
import tempfile

from huggingface_hub import hf_hub_download

import unblind as ub

REPO, REV = "bgilbert1984/scythe-uhf-rtl-sdr-evidence", "3a51b04bda3661c0af3ae4c13a8d8146dc915cb8"
_orig = ub.run_group


def run_group_fetch(job):
    g, _ = job
    tmp = tempfile.mkdtemp(prefix="rfi01_", dir=os.path.expanduser("~/rfi01"))
    try:
        for f in g["file"]:
            hf_hub_download(REPO, f, repo_type="dataset", revision=REV, local_dir=tmp)
        return _orig((g, tmp))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


ub.run_group = run_group_fetch

if __name__ == "__main__":
    ub.main()
