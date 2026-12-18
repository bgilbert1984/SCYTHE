#!/usr/bin/env python3
"""Pre-registration records for §5.21 analyses: one small machine-readable spec per experiment, sealed with a SHA-256 before any data are read.

A record is {"spec": {...}, "spec_sha256": H, "frozen_utc": T, ["code_binding": {...}]}. H is the SHA-256 of the canonical JSON of `spec` (sorted keys,
no whitespace, ASCII). A result record names H and the sets it read; `check_result` refuses a result whose digest differs from the sealed spec or whose
data are outside the spec's population. The partition (`partition.py`) says which stage each set belongs to; the exposure ledger says what earlier
analyses already read. Hard rule, enforced in `validate_spec`:

    No hypothesis discovered in these windows may be confirmed using the same windows.

A spec can therefore only claim CONFIRMATORY_BLIND on data nothing in the ledger has examined for that question family; otherwise it must say
PRESPECIFIED_NONBLIND (the plan was fixed before this analysis, but the data were not unseen) or EXPLORATORY.

usage:
  python prereg.py check SPEC.json              validate a spec against the partition and ledger
  python prereg.py digest SPEC.json             print the digest a seal would record
  python prereg.py seal SPEC.json --confirm-sha H --out RECORD.json     seal; refuses unless H equals the digest of the spec as it stands
  python prereg.py bind-code RECORD.json FILE... add the analysis code hashes (needed before any data are read)
  python prereg.py verify RECORD.json           re-check digest, partition and code binding
"""
import argparse
import datetime
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))

CLAIM_CLASSES = ("CONFIRMATORY_BLIND", "PRESPECIFIED_NONBLIND", "EXPLORATORY")
STAGES = ("development", "validation", "confirmation")
REQUIRED = ("experiment_id", "question_family", "stage", "claim_class", "hypothesis", "null", "population", "preprocessing", "receiver_model_version",
            "candidate_selection_rule", "primary_metric", "thresholds", "multiple_comparison_treatment", "limitations", "stopping_rule")
REQUIRED_POPULATION = ("included_sets", "excluded", "unit_of_analysis")
REQUIRED_THRESHOLDS = ("alpha", "minimum_effect")


class PreregError(Exception):
    pass


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def spec_digest(spec):
    return hashlib.sha256(canonical(spec).encode("ascii")).hexdigest()


def file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_json(path):
    with open(path, encoding="utf8") as f:
        return json.load(f)


def load_partition(path=None):
    return load_json(path or os.path.join(HERE, "partition_v1.json"))


def load_ledger(path=None):
    return load_json(path or os.path.join(HERE, "exposure_ledger.json"))


def exposed_sets(ledger, family):
    """Sets (or the wildcard 'ALL_RUNS' / 'ALL_LOAD_FITTED') that an earlier analysis in this question family already read."""
    out = set()
    for e in ledger["entries"]:
        if family in e["question_families"]:
            out.update(e["sets_read"])
    return out


def _is_exposed(set_id, kind, condition, exposed):
    if set_id in exposed:
        return True
    if "ALL_RUNS" in exposed and kind == "observation_run":
        return True
    if "ALL_LOAD_FITTED" in exposed and condition == "load_fitted_50ohm":
        return True
    return False


def validate_spec(spec, partition=None, ledger=None):
    """Raises PreregError listing every problem; returns the sets of the spec that earlier analyses already read."""
    partition, ledger = partition or load_partition(), ledger or load_ledger()
    errors = []
    for k in REQUIRED:
        if k not in spec or spec[k] in (None, "", [], {}):
            errors.append("missing field: " + k)
    pop = spec.get("population") or {}
    for k in REQUIRED_POPULATION:
        if k not in pop or pop[k] in (None, "", [], {}):
            errors.append("population." + k + " missing")
    for k in REQUIRED_THRESHOLDS:
        if k not in (spec.get("thresholds") or {}):
            errors.append("thresholds." + k + " missing")
    if spec.get("claim_class") not in CLAIM_CLASSES:
        errors.append("claim_class must be one of %s" % (CLAIM_CLASSES,))
    if spec.get("stage") not in STAGES:
        errors.append("stage must be one of %s" % (STAGES,))
    if errors:
        raise PreregError("; ".join(errors))
    info = {s["set_id"]: s for s in partition["sets"]}
    stage_of = {s["set_id"]: s["stage"] for s in partition["sets"]}
    inc = pop["included_sets"]
    unknown = [s for s in inc if s not in stage_of]
    if unknown:
        errors.append("sets not in the partition: %s" % unknown)
    wrong = sorted(s for s in inc if s in stage_of and stage_of[s] != spec["stage"])
    if wrong:
        errors.append("sets outside stage '%s': %s" % (spec["stage"], wrong))
    if not partition.get("sets_json_sha256"):
        errors.append("partition has no input hash")
    seen = exposed_sets(ledger, spec["question_family"])
    exposed = sorted(s for s in inc if s in info and _is_exposed(s, info[s]["kind"], info[s]["condition"], seen))
    if exposed and spec["claim_class"] == "CONFIRMATORY_BLIND":
        errors.append("CONFIRMATORY_BLIND refused: %d included set(s) were already read for question family '%s' (%s%s). Use "
                      "PRESPECIFIED_NONBLIND, or use data nothing has examined." % (len(exposed), spec["question_family"], ", ".join(exposed[:4]),
                                                                                  ", ..." if len(exposed) > 4 else ""))
    if spec["claim_class"] == "PRESPECIFIED_NONBLIND" and exposed and not spec.get("prior_observations"):
        errors.append("PRESPECIFIED_NONBLIND with exposed data must list prior_observations (what was already seen)")
    if errors:
        raise PreregError("; ".join(errors))
    return exposed


def seal(spec, confirm_sha, partition=None, ledger=None, now=None):
    exposed = validate_spec(spec, partition, ledger)
    d = spec_digest(spec)
    if confirm_sha != d:
        raise PreregError("digest of the spec as it stands is %s, not the confirmed %s" % (d, confirm_sha))
    return {"spec": spec, "spec_sha256": d, "exposed_included_sets": exposed,
            "partition_sha256": file_sha256(os.path.join(HERE, "partition_v1.json")),
            "exposure_ledger_sha256": file_sha256(os.path.join(HERE, "exposure_ledger.json")),
            "frozen_utc": now or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}


def bind_code(record, paths, root=REPO):
    """The analysis code is bound after the plan and before any data are read; its hashes chain to the spec digest."""
    files = {p: file_sha256(os.path.join(root, p)) for p in sorted(paths)}
    binding = {"files": files, "chain_sha256": hashlib.sha256((record["spec_sha256"] + canonical(files)).encode("ascii")).hexdigest()}
    return dict(record, code_binding=binding)


def verify(record, root=REPO):
    if spec_digest(record["spec"]) != record["spec_sha256"]:
        raise PreregError("spec digest does not match the record")
    if record["partition_sha256"] != file_sha256(os.path.join(HERE, "partition_v1.json")):
        raise PreregError("partition changed since sealing")
    if record["exposure_ledger_sha256"] != file_sha256(os.path.join(HERE, "exposure_ledger.json")):
        raise PreregError("exposure ledger changed since sealing")
    cb = record.get("code_binding")
    if cb:
        for p, h in cb["files"].items():
            if file_sha256(os.path.join(root, p)) != h:
                raise PreregError("bound code changed: " + p)
        if cb["chain_sha256"] != hashlib.sha256((record["spec_sha256"] + canonical(cb["files"])).encode("ascii")).hexdigest():
            raise PreregError("code binding does not chain to the spec digest")
    return True


def assert_ready_to_read(record, root=REPO):
    """Call before opening any data: sealed spec, partition and ledger unchanged, analysis code bound and unchanged."""
    verify(record, root)
    if not record.get("code_binding"):
        raise PreregError("analysis code is not bound to the record; bind it before reading data")
    return True


def check_result(result, record):
    """A result record must reference the sealed digest and read only sets the spec included."""
    if result.get("spec_sha256") != record["spec_sha256"]:
        raise PreregError("result does not reference the sealed spec digest")
    read = set(result.get("sets_read", []))
    extra = sorted(read - set(record["spec"]["population"]["included_sets"]))
    if extra:
        raise PreregError("result read sets outside the pre-registered population: %s" % extra)
    return True


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("check", "digest", "verify"):
        sub.add_parser(name).add_argument("file")
    s = sub.add_parser("seal"); s.add_argument("file"); s.add_argument("--confirm-sha", required=True); s.add_argument("--out", required=True)
    b = sub.add_parser("bind-code"); b.add_argument("file"); b.add_argument("paths", nargs="+")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "check":
            exposed = validate_spec(load_json(a.file))
            print("spec valid; %d included set(s) were already read for this question family" % len(exposed))
        elif a.cmd == "digest":
            print(spec_digest(load_json(a.file)))
        elif a.cmd == "seal":
            rec = seal(load_json(a.file), a.confirm_sha)
            json.dump(rec, open(a.out, "w"), indent=1, sort_keys=True)
            print("sealed", rec["spec_sha256"])
        elif a.cmd == "bind-code":
            rec = bind_code(load_json(a.file), a.paths)
            json.dump(rec, open(a.file, "w"), indent=1, sort_keys=True)
            print("bound", rec["code_binding"]["chain_sha256"])
        elif a.cmd == "verify":
            verify(load_json(a.file)); print("record verifies")
    except PreregError as e:
        print("REFUSED:", e, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
