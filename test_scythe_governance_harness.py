"""Acceptance tests for the governance-receipt harness (design section 16.5, proposed). Synthetic requests only: no Dedirock, no network."""
import ast
import os
import tempfile
import threading
import unittest

import scythe_governance_harness as g

STATEMENT = "I approve the displayed declaration and frozen request for the specified host and window. This approval does not instruct execution."
EXEC_STATEMENT = "I instruct execution of the frozen request now, for the specified host and window."


class Rig:
    def __init__(self):
        self.clock = g.Clock()
        self.idp = g.StubIdentityProvider(self.clock)
        for sub in ("alice", "bob"):
            self.idp.add_user(sub)
        self.signer = g.SyntheticSigner()
        now = self.clock.now()
        self.frozen = g.FrozenRequest("d" * 64, "r" * 64, "p" * 64, "synthetic-host", now - 60, now + 3600, "ATTEMPT-SYNTH-1")
        self.artifacts = {k: getattr(self.frozen, k) for k in ("declaration_sha256", "request_sha256", "package_sha256")}
        self.svc = g.GovernanceService(self.idp, self.clock, self.signer, lambda: dict(self.artifacts))
        self.expected = self.frozen.as_dict()

    def approve(self, kind, *, proposer="alice", approver="bob", request_receipt=None, statement=None, code="000000", delay=0):
        statement = statement or (STATEMENT if kind == "request" else EXEC_STATEMENT)
        p = self.svc.create_pending(kind, self.frozen, proposer, approver, statement, request_receipt)
        tf = self.svc.start_step_up(p)
        v = self.svc.complete_step_up(p, tf, code)
        self.clock.advance(delay)
        return self.svc.issue_receipt(v, p.statement_sha256)

    def request_receipt(self, **kw):
        return self.approve("request", **kw)

    def execute_receipt(self, req, **kw):
        return self.approve("execute", request_receipt=req, **kw)

    def verify(self, receipt, kind, **kw):
        return g.verify_receipt(receipt, expected=kw.pop("expected", self.expected), required_kind=kind, signer=self.signer, clock=self.clock, **kw)


class AuthenticationBoundary(unittest.TestCase):
    def setUp(self):
        self.r = Rig()
        self.p = self.r.svc.create_pending("request", self.r.frozen, "alice", "bob", STATEMENT)

    def test_a_session_login_is_not_a_step_up(self):
        token = self.r.idp.login("bob")                      # fresh auth_time, valid issuer: still just a password login
        self.assertEqual((token["authenticationType"], "amr" in token), ("PASSWORD", False))
        with self.assertRaises(g.StepUpError):
            self.r.svc.complete_step_up(self.p, "session-token-or-refresh-token-is-not-a-twoFactorId", "000000")

    def test_a_twofactorid_works_once(self):
        tf = self.r.svc.start_step_up(self.p)
        self.r.svc.complete_step_up(self.p, tf, "000000")
        with self.assertRaises(g.StepUpError):
            self.r.svc.complete_step_up(self.p, tf, "000000")

    def test_wrong_issuer_audience_or_subject_is_rejected(self):
        for kw in ({"issuer": "idp.other"}, {"audience": "someone-else"}):
            tf = self.r.svc.start_step_up(self.p)
            with self.assertRaises(g.StepUpError, msg=str(kw)):
                self.r.svc.complete_step_up(self.p, tf, "000000", **kw)

    def test_a_trusted_device_exemption_is_not_a_step_up(self):
        self.r.idp.users["bob"]["skip"] = True
        tf = self.r.svc.start_step_up(self.p)
        with self.assertRaises(g.StepUpError):
            self.r.svc.complete_step_up(self.p, tf, "")

    def test_a_revoked_account_cannot_approve(self):
        tf = self.r.svc.start_step_up(self.p)
        self.r.idp.users["bob"]["active"] = False
        with self.assertRaises(g.StepUpError):
            self.r.svc.complete_step_up(self.p, tf, "000000")

    def test_a_stale_step_up_is_refused_at_issuance(self):
        v = self.r.svc.complete_step_up(self.p, self.r.svc.start_step_up(self.p), "000000")
        self.r.clock.advance(g.FRESHNESS_S + 1)
        with self.assertRaises(g.StepUpError):
            self.r.svc.issue_receipt(v, self.p.statement_sha256)

    def test_the_freshness_bound_is_inclusive(self):
        v = self.r.svc.complete_step_up(self.p, self.r.svc.start_step_up(self.p), "000000")
        self.r.clock.advance(g.FRESHNESS_S)
        self.assertEqual(self.r.svc.issue_receipt(v, self.p.statement_sha256).payload["approval_kind"], "request")

    def test_proposer_and_approver_must_differ(self):
        with self.assertRaises(g.StepUpError):
            self.r.approve("request", proposer="bob", approver="bob")

    def test_an_unapproved_method_cannot_approve(self):
        with self.assertRaises(g.StepUpError):
            self.r.approve("request", code="recovery")

    def test_a_wrong_code_does_not_approve(self):
        with self.assertRaises(g.StepUpError):
            self.r.approve("request", code="123456")


class ApprovalIntegrity(unittest.TestCase):
    def setUp(self):
        self.r = Rig()

    def test_a_challenge_for_one_approval_cannot_complete_another(self):
        a = self.r.svc.create_pending("request", self.r.frozen, "alice", "bob", STATEMENT)
        b = self.r.svc.create_pending("request", self.r.frozen, "alice", "bob", STATEMENT)
        tf = self.r.svc.start_step_up(a)
        with self.assertRaises(g.StepUpError):
            self.r.svc.complete_step_up(b, tf, "000000")

    def test_a_challenge_cannot_be_transferred_between_operators(self):
        a = self.r.svc.create_pending("request", self.r.frozen, "alice", "bob", STATEMENT)
        tf = self.r.idp.start_challenge("alice", {"transaction_id": a.transaction_id, "challenge_id": a.challenge_id})   # started for another identity
        with self.assertRaises(g.StepUpError):
            self.r.svc.complete_step_up(a, tf, "000000")

    def test_frozen_artifacts_changed_during_approval_are_rejected(self):
        p = self.r.svc.create_pending("request", self.r.frozen, "alice", "bob", STATEMENT)
        v = self.r.svc.complete_step_up(p, self.r.svc.start_step_up(p), "000000")
        self.r.artifacts["request_sha256"] = "x" * 64
        with self.assertRaises(g.StepUpError):
            self.r.svc.issue_receipt(v, p.statement_sha256)

    def test_the_displayed_statement_must_be_the_signed_statement(self):
        p = self.r.svc.create_pending("request", self.r.frozen, "alice", "bob", STATEMENT)
        v = self.r.svc.complete_step_up(p, self.r.svc.start_step_up(p), "000000")
        with self.assertRaises(g.StepUpError):
            self.r.svc.issue_receipt(v, g.sha256_hex("a different statement"))

    def test_a_pending_approval_issues_one_receipt(self):
        p = self.r.svc.create_pending("request", self.r.frozen, "alice", "bob", STATEMENT)
        v = self.r.svc.complete_step_up(p, self.r.svc.start_step_up(p), "000000")
        self.r.svc.issue_receipt(v, p.statement_sha256)
        with self.assertRaises(g.StepUpError):
            self.r.svc.issue_receipt(v, p.statement_sha256)

    def test_an_execute_approval_needs_the_request_receipt(self):
        with self.assertRaises(ValueError):
            self.r.svc.create_pending("execute", self.r.frozen, "alice", "bob", EXEC_STATEMENT)

    def test_a_request_receipt_cannot_serve_as_execute(self):
        v = self.r.verify(self.r.request_receipt(), "execute")
        self.assertFalse(v.ok)
        self.assertTrue(any("cannot serve" in x for x in v.reasons))

    def test_the_receipt_never_claims_an_amr_the_provider_did_not_report(self):
        rc = self.r.request_receipt()
        self.assertNotIn("amr", rc.payload)
        self.assertNotIn("amr", rc.payload["idp_claims"])
        self.assertEqual(rc.payload["step_up_verifier"], "governance-service")
        self.assertEqual(rc.payload["idp_claims"]["authenticationType"], "PASSWORD")

    def test_every_binding_field_is_checked_at_verification(self):
        rc = self.r.request_receipt()
        for k, bad in (("declaration_sha256", "0" * 64), ("request_sha256", "0" * 64), ("package_sha256", "0" * 64),
                       ("host", "other-host"), ("window_start", 1), ("window_end", 2), ("attempt_id", "ATTEMPT-OTHER")):
            v = self.r.verify(rc, "request", expected=dict(self.r.expected, **{k: bad}))
            self.assertFalse(v.ok, k)
            self.assertTrue(any(k in x for x in v.reasons), k)

    def test_a_receipt_for_one_attempt_label_cannot_be_reused_for_another(self):
        rc = self.r.request_receipt()
        self.assertFalse(self.r.verify(rc, "request", expected=dict(self.r.expected, attempt_id="ATTEMPT-SYNTH-2")).ok)

    def test_signature_policy_kid_and_schema_checks(self):
        rc = self.r.request_receipt()
        self.assertTrue(self.r.verify(rc, "request").ok)
        tampered = g.Receipt(dict(rc.payload, host="other-host"), rc.kid, rc.signature, rc.statement)
        self.assertFalse(self.r.verify(tampered, "request", expected=dict(self.r.expected, host="other-host")).ok)
        self.assertFalse(self.r.verify(g.Receipt(rc.payload, "kid-unknown", rc.signature, rc.statement), "request").ok)
        self.assertFalse(self.r.verify(rc, "request", accepted_policies=("gate-d-rev5",)).ok)
        self.assertFalse(self.r.verify(g.Receipt(dict(rc.payload, receipt_schema="governance-receipt/1"), rc.kid, rc.signature, rc.statement), "request").ok)
        self.r.signer.revoked.add(rc.kid)
        self.assertFalse(self.r.verify(rc, "request").ok)

    def test_the_retained_statement_must_match_its_hash(self):
        rc = self.r.request_receipt()
        self.assertFalse(self.r.verify(g.Receipt(rc.payload, rc.kid, rc.signature, "an edited statement"), "request").ok)

    def test_the_signature_covers_the_canonical_form_not_the_key_order(self):
        rc = self.r.request_receipt()
        reordered = g.Receipt(dict(reversed(list(rc.payload.items()))), rc.kid, rc.signature, rc.statement)
        self.assertTrue(self.r.verify(reordered, "request").ok)

    def test_an_execute_receipt_must_bind_the_exact_request_receipt(self):
        req = self.r.request_receipt()
        ex = self.r.execute_receipt(req)
        self.assertTrue(self.r.verify(ex, "execute", request_receipt=req).ok)
        other = self.r.request_receipt()                       # a different request receipt for the same request
        v = self.r.verify(ex, "execute", request_receipt=other)
        self.assertFalse(v.ok)
        self.assertTrue(any("exact request receipt" in x for x in v.reasons))
        self.assertFalse(self.r.verify(ex, "execute").ok)


class ExecutionEnforcement(unittest.TestCase):
    def setUp(self):
        self.r = Rig()
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "ledger.db")
        self.ledger = g.ConsumptionLedger(self.path)
        self.req = self.r.request_receipt()
        self.ex = self.r.execute_receipt(self.req)

    def tearDown(self):
        self.tmp.cleanup()

    def launch(self, **kw):
        return g.authorize_launch(kw.pop("ex", self.ex), kw.pop("req", self.req), expected=self.r.expected, signer=self.r.signer,
                                  clock=self.r.clock, ledger=kw.pop("ledger", self.ledger))

    def test_the_end_to_end_positive_case_and_single_use(self):
        self.assertEqual(self.launch(), ("CLAIMED", ["PASS"]))
        d, why = self.launch()
        self.assertEqual(d, "REFUSE")
        self.assertIn("already consumed", why[0])

    def test_concurrent_consumption_permits_one_claim(self):
        wins, n = [], 24
        barrier = threading.Barrier(n)

        def go(i):
            ledger = g.ConsumptionLedger(self.path)             # its own connection and lock: only the database can arbitrate
            barrier.wait()
            wins.append(ledger.claim("approval-X", "launcher-%d" % i))
        ts = [threading.Thread(target=go, args=(i,)) for i in range(n)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(sum(wins), 1)

    def test_a_restart_does_not_restore_consumed_authority(self):
        self.assertEqual(self.launch()[0], "CLAIMED")
        reopened = g.ConsumptionLedger(self.path)               # a new process opening the same file
        self.assertEqual(self.launch(ledger=reopened)[0], "REFUSE")

    def test_a_launcher_crash_after_the_claim_does_not_make_it_reusable(self):
        self.assertEqual(self.launch()[0], "CLAIMED")
        self.ledger.mark(self.ex.payload["approval_id"], "executing")
        self.ledger.mark(self.ex.payload["approval_id"], "interrupted")      # the launcher died
        self.assertEqual(g.ConsumptionLedger(self.path).state(self.ex.payload["approval_id"]), "interrupted")
        self.assertEqual(self.launch(ledger=g.ConsumptionLedger(self.path))[0], "REFUSE")

    def test_an_expired_execute_receipt_is_refused(self):
        self.r.clock.advance(g.EXECUTE_VALIDITY_S + g.SKEW_S + 1)
        d, why = self.launch()
        self.assertEqual(d, "REFUSE")
        self.assertTrue(any("validity period" in x for x in why))
        self.assertIsNone(self.ledger.state(self.ex.payload["approval_id"]))      # refused before any claim

    def test_a_receipt_outside_the_declared_window_is_refused(self):
        self.r.clock.advance(7200)
        self.assertEqual(self.launch()[0], "REFUSE")

    def test_clock_uncertainty_beyond_the_skew_bound_refuses(self):
        self.r.clock.uncertainty_s = g.SKEW_S + 1
        self.assertEqual(self.launch()[0], "REFUSE")
        with self.assertRaises(g.StepUpError):
            self.r.approve("request")

    def test_an_unreachable_ledger_refuses(self):
        with self.assertRaises(g.LedgerUnavailable):
            g.ConsumptionLedger(os.path.join(self.tmp.name, "missing-dir", "ledger.db"))

        class Broken(g.ConsumptionLedger):
            def __init__(self):
                pass

            def claim(self, *a):
                raise g.LedgerUnavailable("disk gone")
        d, why = self.launch(ledger=Broken())
        self.assertEqual(d, "REFUSE")
        self.assertTrue(any("ledger unavailable" in x for x in why))

    def test_an_invalid_receipt_never_becomes_a_manual_authorization(self):
        bad = g.Receipt(self.ex.payload, "kid-unknown", self.ex.signature, self.ex.statement)
        d, why = self.launch(ex=bad)
        self.assertEqual(d, "REFUSE")
        self.assertNotIn(d, ("CLAIMED", "MANUAL", "FALLBACK"))
        self.assertFalse(any("manual" in x.lower() or "fallback" in x.lower() for x in why))

    def test_a_forged_request_receipt_refuses_the_launch(self):
        forged = g.Receipt(self.req.payload, "kid-unknown", self.req.signature, self.req.statement)
        d, _ = self.launch(req=forged)
        self.assertEqual(d, "REFUSE")


class HarnessItself(unittest.TestCase):
    def test_a_verdict_is_never_a_bare_boolean(self):
        with self.assertRaises(TypeError):
            bool(Rig().verify(Rig().request_receipt(), "request"))

    def test_the_canonical_form(self):
        self.assertEqual(g.jcs({"b": [1, True, None], "a": "é\n"}), '{"a":"é\\n","b":[1,true,null]}')
        with self.assertRaises(ValueError):
            g.jcs({"x": 1.5})

    def test_the_harness_can_reach_nothing(self):
        allowed = {"hashlib", "hmac", "json", "os", "secrets", "sqlite3", "threading", "dataclasses"}
        with open(g.__file__) as fh:
            src = fh.read()
        found = set()
        for n in ast.walk(ast.parse(src)):
            if isinstance(n, ast.Import):
                found |= {a.name.split(".")[0] for a in n.names}
            elif isinstance(n, ast.ImportFrom):
                found.add((n.module or "").split(".")[0])
        self.assertLessEqual(found, allowed, "the harness imports something beyond the stdlib allowlist: %s" % sorted(found - allowed))
        self.assertTrue(found.isdisjoint({"socket", "subprocess", "http", "urllib", "requests", "paramiko", "ssl", "asyncio"}))


if __name__ == "__main__":
    unittest.main()
