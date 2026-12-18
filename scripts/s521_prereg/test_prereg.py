"""Tests for the pre-registration tool, the partition and the exposure ledger. Run from this directory: python test_prereg.py"""
import copy
import json
import os
import shutil
import tempfile
import unittest

import partition as pt
import prereg as pr

HERE = os.path.dirname(os.path.abspath(__file__))
SPEC = pr.load_json(os.path.join(HERE, "exp1_antenna_length.spec.json"))
PART = pr.load_partition()
LEDGER = pr.load_ledger()
REG = pr.load_registry()


class Digest(unittest.TestCase):
    def test_independent_of_key_order_and_sensitive_to_content(self):
        a = {"x": 1, "y": {"b": [1, 2], "a": "é"}}
        b = {"y": {"a": "é", "b": [1, 2]}, "x": 1}
        self.assertEqual(pr.spec_digest(a), pr.spec_digest(b))
        self.assertNotEqual(pr.spec_digest(a), pr.spec_digest(dict(a, x=2)))
        self.assertEqual(len(pr.spec_digest(a)), 64)


class Validate(unittest.TestCase):
    def test_the_experiment_1_draft_is_valid_and_reports_its_exposure(self):
        exposed = pr.validate_spec(SPEC)
        self.assertTrue(exposed)
        self.assertEqual(SPEC["claim_class"], "PRESPECIFIED_NONBLIND")

    def test_a_blind_claim_on_data_the_ledger_says_were_read_is_refused(self):
        with self.assertRaisesRegex(pr.PreregError, "CONFIRMATORY_BLIND refused"):
            pr.validate_spec(dict(SPEC, claim_class="CONFIRMATORY_BLIND"))

    def test_a_blind_claim_is_allowed_only_where_nothing_was_read_in_the_family_or_domain(self):
        empty = {"entries": []}
        pr.validate_spec(dict(SPEC, claim_class="CONFIRMATORY_BLIND"), ledger=empty)

    def test_an_unregistered_family_is_refused_not_treated_as_unseen(self):
        with self.assertRaisesRegex(pr.PreregError, "not registered"):
            pr.validate_spec(dict(SPEC, question_family="some_new_family", claim_class="CONFIRMATORY_BLIND"))

    def test_exposure_domains_must_be_registered_and_include_the_familys_domain(self):
        with self.assertRaisesRegex(pr.PreregError, "exposure_domains"):
            pr.validate_spec(dict(SPEC, exposure_domains=["line_persistence"]))
        with self.assertRaisesRegex(pr.PreregError, "exposure_domains"):
            pr.validate_spec(dict(SPEC, exposure_domains=["antenna_length_response", "nonsense"]))

    def test_a_domain_parent_overlap_blocks_a_blind_claim_even_without_an_exact_family_match(self):
        # an earlier read of the sibling family (broadband) only
        ledger = {"entries": [{"question_families": ["antenna_length_response_broadband"], "sets_read": ["run_20261202_hwy99_173mm"]}]}
        spec = copy.deepcopy(SPEC)
        spec["population"]["included_sets"] = ["run_20261202_hwy99_173mm"]
        spec["claim_class"] = "CONFIRMATORY_BLIND"
        with self.assertRaisesRegex(pr.PreregError, "CONFIRMATORY_BLIND refused"):
            pr.validate_spec(spec, ledger=ledger)
        # without the domain listed in a spec of another domain the sibling read does not count (family registered elsewhere)
        other = dict(spec, question_family="receiver_model", exposure_domains=["receiver_artifact"])
        pr.validate_spec(other, ledger=ledger)

    def test_nonblind_with_exposed_data_must_list_what_was_seen(self):
        spec = {k: v for k, v in SPEC.items() if k != "prior_observations"}
        with self.assertRaisesRegex(pr.PreregError, "prior_observations"):
            pr.validate_spec(spec)

    def test_missing_fields_and_bad_enums_are_listed(self):
        for k in pr.REQUIRED:
            spec = {a: b for a, b in SPEC.items() if a != k}
            with self.assertRaises(pr.PreregError, msg=k):
                pr.validate_spec(spec)
        with self.assertRaises(pr.PreregError):
            pr.validate_spec(dict(SPEC, claim_class="PROVEN"))
        with self.assertRaises(pr.PreregError):
            pr.validate_spec(dict(SPEC, stage="test"))

    def test_sets_must_belong_to_the_stage_named(self):
        dev = next(s["set_id"] for s in PART["sets"] if s["stage"] == "development")
        spec = copy.deepcopy(SPEC)
        spec["population"]["included_sets"] = spec["population"]["included_sets"] + [dev]
        with self.assertRaisesRegex(pr.PreregError, "outside stage 'confirmation'"):
            pr.validate_spec(spec)
        spec["population"]["included_sets"] = ["no_such_set"]
        with self.assertRaisesRegex(pr.PreregError, "not in the partition"):
            pr.validate_spec(spec)

    def test_the_spec_blocks_are_inside_the_population(self):
        inc = set(SPEC["population"]["included_sets"])
        for name, b in SPEC["population"]["blocks"].items():
            self.assertTrue(set(b["runs"]) | {b["load_baseline"]} <= inc, name)


class Seal(unittest.TestCase):
    def test_seal_needs_the_digest_the_owner_confirmed(self):
        with self.assertRaisesRegex(pr.PreregError, "not the confirmed"):
            pr.seal(SPEC, "0" * 64)
        rec = pr.seal(SPEC, pr.spec_digest(SPEC), now="2026-01-01T00:00:00Z")
        self.assertEqual(rec["spec_sha256"], pr.spec_digest(SPEC))
        self.assertTrue(pr.verify(rec))

    def test_any_edit_after_sealing_is_detected(self):
        rec = pr.seal(SPEC, pr.spec_digest(SPEC))
        bad = copy.deepcopy(rec)
        bad["spec"]["thresholds"]["alpha"] = 0.2
        with self.assertRaisesRegex(pr.PreregError, "spec digest"):
            pr.verify(bad)
        bad = dict(rec, partition_sha256="0" * 64)
        with self.assertRaisesRegex(pr.PreregError, "partition changed"):
            pr.verify(bad)
        bad = dict(rec, exposure_ledger_sha256="0" * 64)
        with self.assertRaisesRegex(pr.PreregError, "ledger changed"):
            pr.verify(bad)

    def test_data_may_not_be_read_until_the_analysis_code_is_bound(self):
        rec = pr.seal(SPEC, pr.spec_digest(SPEC))
        with self.assertRaisesRegex(pr.PreregError, "not bound"):
            pr.assert_ready_to_read(rec)
        root = tempfile.mkdtemp()
        try:
            open(os.path.join(root, "analysis.py"), "w").write("print(1)\n")
            bound = pr.bind_code(rec, ["analysis.py"], root=root)
            self.assertTrue(pr.assert_ready_to_read(bound, root=root))
            open(os.path.join(root, "analysis.py"), "w").write("print(2)\n")
            with self.assertRaisesRegex(pr.PreregError, "bound code changed"):
                pr.assert_ready_to_read(bound, root=root)
            tampered = copy.deepcopy(bound)
            tampered["code_binding"]["chain_sha256"] = "0" * 64
            open(os.path.join(root, "analysis.py"), "w").write("print(1)\n")
            with self.assertRaisesRegex(pr.PreregError, "does not chain"):
                pr.verify(tampered, root=root)
        finally:
            shutil.rmtree(root)

    def test_a_result_must_reference_the_digest_and_stay_in_the_population(self):
        rec = pr.seal(SPEC, pr.spec_digest(SPEC))
        inc = SPEC["population"]["included_sets"]
        self.assertTrue(pr.check_result({"spec_sha256": rec["spec_sha256"], "sets_read": inc[:3]}, rec))
        with self.assertRaisesRegex(pr.PreregError, "sealed spec digest"):
            pr.check_result({"spec_sha256": "0" * 64, "sets_read": inc[:1]}, rec)
        with self.assertRaisesRegex(pr.PreregError, "outside the pre-registered population"):
            pr.check_result({"spec_sha256": rec["spec_sha256"], "sets_read": inc[:1] + ["muk304_something"]}, rec)


class Partition(unittest.TestCase):
    def test_the_committed_partition_is_what_the_rules_produce_from_the_input(self):
        rows = json.load(open(os.path.join(HERE, "sets_input.json")))
        sha = json.load(open(os.path.join(HERE, "sets_input.meta.json")))["sets_json_sha256"]
        self.assertEqual(json.loads(json.dumps(pt.build(rows, sha), sort_keys=True)), PART)

    def test_every_set_has_exactly_one_stage_and_a_group_stays_together(self):
        ids = [s["set_id"] for s in PART["sets"]]
        self.assertEqual(len(ids), len(set(ids)))
        stages = {}
        for s in PART["sets"]:
            if s["group"]:
                stages.setdefault(s["group"], set()).add(s["stage"])
            else:
                self.assertEqual(s["stage"], "development")
        self.assertTrue(all(len(v) == 1 for v in stages.values()), stages)
        for stage, groups in PART["groups"].items():
            for g in groups:
                self.assertEqual(stages[g], {stage})

    def test_confirmation_is_exactly_the_length_contrast_groups(self):
        rows = json.load(open(os.path.join(HERE, "sets_input.json")))
        self.assertEqual(pt.contrast_groups(rows), ["edmonds", "hwy99"])
        self.assertEqual(PART["groups"]["confirmation"], ["edmonds", "hwy99"])
        for s in PART["sets"]:
            if s["group"] in ("edmonds", "hwy99"):
                self.assertEqual(s["stage"], "confirmation")

    def test_the_other_groups_follow_the_hash_rule(self):
        import hashlib
        import math
        rest = sorted((g for st in ("development", "validation") for g in PART["groups"][st]),
                      key=lambda g: hashlib.sha256((pt.SALT + g).encode()).hexdigest())
        n_dev = math.ceil(len(rest) * 2 / 3)
        self.assertEqual(rest[:n_dev], sorted(PART["groups"]["development"], key=lambda g: hashlib.sha256((pt.SALT + g).encode()).hexdigest()))
        self.assertEqual(set(rest[n_dev:]), set(PART["groups"]["validation"]))

    def test_stated_lengths_come_from_names_or_the_one_documented_exception(self):
        self.assertEqual(pt.stated_length("run_20261205_edmonds8431_345mm"), 345)
        self.assertEqual(pt.stated_length("run_20261202_hwy99"), 538)
        self.assertIsNone(pt.stated_length("run_20261126_hwy99"))

    def test_the_input_hash_is_recorded(self):
        self.assertEqual(len(PART["sets_json_sha256"]), 64)


class Ledger(unittest.TestCase):
    def test_every_path_and_set_it_names_exists(self):
        root = os.path.dirname(os.path.dirname(HERE))
        ids = {s["set_id"] for s in PART["sets"]}
        for e in LEDGER["entries"]:
            self.assertTrue(e["question_families"], e["id"])
            for p in e["analysis_docs"] + e["analysis_code"]:
                self.assertTrue(os.path.exists(os.path.join(root, p)), (e["id"], p))
            for s in e["sets_read"]:
                self.assertTrue(s in ids or s in LEDGER["wildcards"], (e["id"], s))
        for r in LEDGER["post_mirror_runs_read"]:
            self.assertTrue(os.path.exists(os.path.join(root, r["doc"])), r)

    def test_every_family_in_the_ledger_is_registered(self):
        for e in LEDGER["entries"]:
            for f in e["question_families"]:
                self.assertIsNotNone(pr.domain_of(REG, f), (e["id"], f))

    def test_the_length_contrast_blocks_are_recorded_as_read_for_the_questions_already_asked(self):
        doms = ["antenna_length_response"]
        self.assertIn("run_20261205_edmonds8431_173mm", pr.exposed_sets(LEDGER, REG, "antenna_length_response_lines", doms))
        # Highway 99 had no line-level length analysis: exposed by the broadband family, not by the exact lines family
        self.assertNotIn("run_20261202_hwy99_173mm", pr.exposed_sets(LEDGER, REG, "antenna_length_response_lines", []))
        self.assertIn("run_20261202_hwy99_173mm", pr.exposed_sets(LEDGER, REG, "antenna_length_response_lines", doms))


class Spec(unittest.TestCase):
    def test_experiment_1_carries_its_declared_meanings(self):
        t = SPEC["thresholds"]
        self.assertEqual(t["minimum_effect"], 1.0)
        self.assertEqual(t["sensitivity_table_not_decisive"], [0.5, 1.0, 2.0])
        self.assertIn("not an estimate of measurement uncertainty", t["minimum_effect_meaning"])
        self.assertIn("does not assert ten independent sources", t["minimum_lines_meaning"])
        self.assertIn("100000", SPEC["primary_metric"]["test"])
        self.assertIn("(b + 1) / (B + 1)", SPEC["primary_metric"]["test"])
        self.assertNotIn("exact", SPEC["primary_metric"]["test"])
        self.assertIn("neither C nor R", SPEC["candidate_selection_rule"]["unclassified"])
        self.assertEqual(SPEC["exposure_domains"], ["antenna_length_response"])


class SealedRecords(unittest.TestCase):
    def test_every_committed_sealed_record_still_verifies(self):
        d = os.path.join(HERE, "records")
        for f in sorted(os.listdir(d)):
            if f.endswith(".sealed.json"):
                rec = pr.load_json(os.path.join(d, f))
                self.assertTrue(pr.verify(rec), f)
                self.assertEqual(rec["spec_sha256"], pr.spec_digest(rec["spec"]))


if __name__ == "__main__":
    unittest.main(verbosity=1)
