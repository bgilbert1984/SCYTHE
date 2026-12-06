"""Local governance-receipt harness: SYNTHETIC requests only. No Dedirock, no network, no execution capability.

A test bed for the design in docs/research/governance_receipt_architecture.md section 16 (proposed, non-operative, owner review
pending). It models the three assertions the design keeps apart:
  identity     -> StubIdentityProvider  (a stand-in for the identity provider; it models the documented behaviour that a native
                                         step-up token records no step-up: authenticationType PASSWORD, no amr, auth_time = issuance)
  intent       -> GovernanceService     (starts an action-bound challenge for ONE pending approval, verifies it, signs a receipt)
  enforcement  -> verify_receipt + ConsumptionLedger + authorize_launch  (offline checks, then an atomic single-use claim)
`authorize_launch` returns a decision about a synthetic request; it launches nothing, imports nothing that can reach a host, and has
no way to. Time bounds are the section 16.9 defaults and are PROPOSED, not adopted.

Stand-ins, stated plainly: the signer is HMAC-SHA256 (the real design specifies Ed25519 over RFC 8785 JCS, section 6); `jcs` here is a
minimal RFC 8785 subset (strings, integers, booleans, null, arrays, objects; floating-point numbers are refused). Nothing here is a
security implementation; it exists so the acceptance checklist of section 16.5 can be written as running tests.
"""
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import threading
from dataclasses import dataclass, field

SCHEMA = "governance-receipt/2"
POLICY = "gate-d-rev6"                      # proposed policy label; not adopted
VERIFICATION_PROFILE = "harness-1"
FRESHNESS_S = 60                            # step-up completion -> issuance   (proposed default)
EXECUTE_VALIDITY_S = 300                    # execute receipt validity         (proposed default)
SKEW_S = 5                                  # maximum clock uncertainty        (proposed default)
APPROVED_METHODS = ("totp",)                # a method the harness accepts; recovery codes and skips are not approved


def jcs(o):
    """Minimal RFC 8785 canonical JSON (no floats)."""
    if o is None:
        return "null"
    if o is True:
        return "true"
    if o is False:
        return "false"
    if isinstance(o, int):
        return str(o)
    if isinstance(o, float):
        raise ValueError("floating-point numbers are not part of the harness canonical form")
    if isinstance(o, str):
        return json.dumps(o, ensure_ascii=False)
    if isinstance(o, (list, tuple)):
        return "[" + ",".join(jcs(x) for x in o) + "]"
    if isinstance(o, dict):
        return "{" + ",".join(jcs(k) + ":" + jcs(o[k]) for k in sorted(o, key=lambda k: k.encode("utf-16-be"))) + "}"
    raise TypeError(type(o).__name__)


def sha256_hex(data):
    return hashlib.sha256(data if isinstance(data, bytes) else data.encode()).hexdigest()


class Clock:
    """Injectable time; `uncertainty_s` models an unsynchronised clock."""

    def __init__(self, now=1_000_000, uncertainty_s=0):
        self._now, self.uncertainty_s = now, uncertainty_s

    def now(self):
        return self._now

    def advance(self, s):
        self._now += s


class SyntheticSigner:
    """HMAC-SHA256 stand-in for the Ed25519 signer. One key per kid; the verifier holds the same table (a real trust store would not)."""

    def __init__(self, keys=None):
        self.keys = dict(keys or {"kid-1": secrets.token_bytes(32)})
        self.active = next(iter(self.keys))
        self.revoked = set()

    def sign(self, data, kid=None):
        kid = kid or self.active
        return kid, hmac.new(self.keys[kid], data, hashlib.sha256).hexdigest()

    def verify(self, kid, data, sig):
        if kid not in self.keys or kid in self.revoked:
            return False
        return hmac.compare_digest(hmac.new(self.keys[kid], data, hashlib.sha256).hexdigest(), sig)


class StepUpError(Exception):
    pass


class StubIdentityProvider:
    """What the provider's documentation describes, nothing more: a challenge is started with application state, completed once,
    and the completion returns that state; the access token after it says PASSWORD, carries no amr, and auth_time = issuance."""

    def __init__(self, clock, issuer="idp.synthetic", audience="governance"):
        self.clock, self.issuer, self.audience = clock, issuer, audience
        self.users, self.challenges = {}, {}

    def add_user(self, sub, *, active=True, trusted_device_skips_mfa=False):
        self.users[sub] = {"active": active, "skip": trusted_device_skips_mfa}

    def login(self, sub):
        """A normal password login: a session token that is NOT a step-up."""
        return {"sub": sub, "iss": self.issuer, "aud": self.audience, "authenticationType": "PASSWORD", "auth_time": self.clock.now()}

    def start_challenge(self, sub, state):
        tf = secrets.token_hex(8)
        self.challenges[tf] = {"sub": sub, "state": dict(state), "used": False}
        return tf

    def complete_challenge(self, two_factor_id, code, *, issuer=None, audience=None):
        ch = self.challenges.get(two_factor_id)
        if ch is None or ch["used"]:
            raise StepUpError("unknown or already used twoFactorId")
        ch["used"] = True
        u = self.users.get(ch["sub"])
        if not u or not u["active"]:
            raise StepUpError("user revoked or unknown")
        skipped = u["skip"]
        if not skipped and code != "000000":
            raise StepUpError("wrong code")
        return {"state": ch["state"], "sub": ch["sub"], "method": "recovery" if code == "recovery" else "totp", "skipped": skipped,
                "token": {"iss": issuer or self.issuer, "aud": audience or self.audience, "sub": ch["sub"],
                          "authenticationType": "PASSWORD", "auth_time": self.clock.now()}}   # no amr, by the documented behaviour


@dataclass(frozen=True)
class FrozenRequest:
    declaration_sha256: str
    request_sha256: str
    package_sha256: str
    host: str
    window_start: int
    window_end: int
    attempt_id: str

    def as_dict(self):
        return dict(self.__dict__)


@dataclass
class Pending:
    transaction_id: str
    challenge_id: str
    kind: str                       # "request" | "execute"
    frozen: FrozenRequest
    proposer_sub: str
    approver_sub: str
    statement: str
    request_receipt_sha256: str = None
    issued: bool = False

    @property
    def statement_sha256(self):
        return sha256_hex(self.statement)


@dataclass
class Verified:
    pending: Pending
    verified_at: int
    method: str
    idp_claims: dict
    evidence_sha256: str


@dataclass
class Receipt:
    payload: dict
    kid: str
    signature: str
    statement: str                  # the retained statement text
    evidence: dict = field(default_factory=dict)

    def sha256(self):
        return sha256_hex(jcs(self.payload))


class GovernanceService:
    def __init__(self, idp, clock, signer, artifact_reader):
        """`artifact_reader()` returns the CURRENT digests of the frozen artifacts, so a change during approval is detectable."""
        self.idp, self.clock, self.signer, self.read_artifacts = idp, clock, signer, artifact_reader

    def create_pending(self, kind, frozen, proposer_sub, approver_sub, statement, request_receipt=None):
        if kind == "execute" and request_receipt is None:
            raise ValueError("an execute approval needs the request receipt it follows")
        return Pending(secrets.token_hex(8), secrets.token_hex(8), kind, frozen, proposer_sub, approver_sub, statement,
                       request_receipt.sha256() if request_receipt else None)

    def start_step_up(self, pending):
        return self.idp.start_challenge(pending.approver_sub, {"transaction_id": pending.transaction_id, "challenge_id": pending.challenge_id})

    def complete_step_up(self, pending, two_factor_id, code, **provider_overrides):
        r = self.idp.complete_challenge(two_factor_id, code, **provider_overrides)
        if r["state"] != {"transaction_id": pending.transaction_id, "challenge_id": pending.challenge_id}:
            raise StepUpError("challenge state does not match the pending approval")
        if r["sub"] != pending.approver_sub:
            raise StepUpError("challenge completed by a different identity")
        if r["skipped"]:
            raise StepUpError("the provider let the factor be skipped (trusted device): not a step-up")
        if r["method"] not in APPROVED_METHODS:
            raise StepUpError("method %r is not approved for this action" % r["method"])
        t = r["token"]
        if t["iss"] != self.idp.issuer or t["aud"] != self.idp.audience or t["sub"] != pending.approver_sub:
            raise StepUpError("token issuer, audience or subject mismatch")
        evidence = {"idp_claims": {"authenticationType": t["authenticationType"], "auth_time": t["auth_time"]},
                    "state": r["state"], "method": r["method"]}
        return Verified(pending, self.clock.now(), r["method"], evidence["idp_claims"], sha256_hex(jcs(evidence)))

    def issue_receipt(self, verified, presented_statement_sha256):
        p = verified.pending
        if p.issued:
            raise StepUpError("this pending approval already produced a receipt")
        if self.clock.uncertainty_s > SKEW_S:
            raise StepUpError("clock uncertainty exceeds the skew bound")
        if self.clock.now() - verified.verified_at > FRESHNESS_S:
            raise StepUpError("step-up is older than the freshness bound")
        if p.approver_sub == p.proposer_sub:
            raise StepUpError("proposer and approver must differ")
        f = p.frozen.as_dict()
        cur = self.read_artifacts()
        if any(cur.get(k) != f[k] for k in ("declaration_sha256", "request_sha256", "package_sha256")):
            raise StepUpError("the frozen artifacts changed during approval")
        if presented_statement_sha256 != p.statement_sha256:
            raise StepUpError("the statement shown is not the statement signed")
        now = self.clock.now()
        payload = {"receipt_schema": SCHEMA, "policy_version": POLICY, "verification_profile": VERIFICATION_PROFILE,
                   "approval_kind": p.kind, "transaction_id": p.transaction_id, **f,
                   "statement_sha256": p.statement_sha256, "approved_by_sub": p.approver_sub, "proposer_sub": p.proposer_sub,
                   "identity_issuer": self.idp.issuer, "step_up_method": verified.method, "step_up_verified_at": verified.verified_at,
                   "step_up_verifier": "governance-service", "authentication_evidence_sha256": verified.evidence_sha256,
                   "idp_claims": verified.idp_claims, "step_up_max_age_s": FRESHNESS_S, "approval_id": secrets.token_hex(8),
                   "issued_at": now}
        if p.kind == "execute":
            payload["request_receipt_sha256"] = p.request_receipt_sha256
            payload["valid_not_before"], payload["valid_not_after"] = now, now + EXECUTE_VALIDITY_S
        kid, sig = self.signer.sign(jcs(payload).encode())
        p.issued = True
        return Receipt(payload, kid, sig, p.statement, {"authentication_evidence_sha256": verified.evidence_sha256})


@dataclass
class Verdict:
    ok: bool
    reasons: list

    def __bool__(self):
        raise TypeError("a Verdict is not a bare boolean: read .ok and .reasons")


def verify_receipt(receipt, *, expected, required_kind, signer, clock, accepted_policies=(POLICY,), request_receipt=None):
    """Offline checks of section 6 plus the section 16 conditions. `expected` is the frozen request as Gate C sees it."""
    why, p = [], receipt.payload
    if p.get("receipt_schema") != SCHEMA:
        why.append("receipt_schema is not %s" % SCHEMA)
    if not signer.verify(receipt.kid, jcs(p).encode(), receipt.signature):
        why.append("signature does not verify under a trusted, unrevoked kid")
    if p.get("policy_version") not in accepted_policies:
        why.append("policy_version not accepted")
    if p.get("verification_profile") != VERIFICATION_PROFILE:
        why.append("verification_profile not accepted")
    for k in ("declaration_sha256", "request_sha256", "package_sha256", "host", "window_start", "window_end", "attempt_id"):
        if p.get(k) != expected.get(k):
            why.append("%s does not match the frozen request" % k)
    if p.get("approval_kind") != required_kind:
        why.append("approval_kind %r cannot serve as %r" % (p.get("approval_kind"), required_kind))
    if p.get("approved_by_sub") == p.get("proposer_sub"):
        why.append("proposer and approver are the same identity")
    if p.get("statement_sha256") != sha256_hex(receipt.statement):
        why.append("retained statement does not match statement_sha256")
    if clock.uncertainty_s > SKEW_S:
        why.append("clock uncertainty exceeds the skew bound")
    now = clock.now()
    if required_kind == "execute":
        if not (p.get("valid_not_before", 1 << 60) - SKEW_S <= now <= p.get("valid_not_after", -1) + SKEW_S):
            why.append("execute receipt is outside its validity period")
        if not (expected["window_start"] <= now <= expected["window_end"]):
            why.append("the declared window is not current")
        if request_receipt is None or p.get("request_receipt_sha256") != request_receipt.sha256():
            why.append("execute receipt does not bind the exact request receipt")
    return Verdict(not why, why or ["PASS"])


class LedgerUnavailable(Exception):
    pass


class ConsumptionLedger:
    """Durable, atomic single-use record (section 16.7). A claim is an INSERT on a primary key inside an immediate transaction."""

    STATES = ("consumed", "executing", "completed", "aborted", "interrupted")

    def __init__(self, path):
        self.path = path
        self._lock = threading.Lock()
        try:
            with self._conn() as c:
                c.execute("CREATE TABLE IF NOT EXISTS consumption (approval_id TEXT PRIMARY KEY, state TEXT NOT NULL, claimant TEXT NOT NULL)")
        except sqlite3.Error as e:
            raise LedgerUnavailable(str(e))

    def _conn(self):
        c = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        c.execute("PRAGMA journal_mode=WAL")
        return c

    def claim(self, approval_id, claimant):
        """True for exactly one claimant; False if the approval was already consumed; LedgerUnavailable if the ledger cannot answer."""
        try:
            with self._lock:
                c = self._conn()
                try:
                    c.execute("BEGIN IMMEDIATE")
                    try:
                        c.execute("INSERT INTO consumption (approval_id, state, claimant) VALUES (?, 'consumed', ?)", (approval_id, claimant))
                    except sqlite3.IntegrityError:
                        c.execute("ROLLBACK")
                        return False
                    c.execute("COMMIT")
                    return True
                finally:
                    c.close()
        except sqlite3.Error as e:
            raise LedgerUnavailable(str(e))

    def mark(self, approval_id, state):
        assert state in self.STATES
        try:
            c = self._conn()
            try:
                c.execute("UPDATE consumption SET state=? WHERE approval_id=?", (state, approval_id))
            finally:
                c.close()
        except sqlite3.Error as e:
            raise LedgerUnavailable(str(e))

    def state(self, approval_id):
        try:
            c = self._conn()
            try:
                row = c.execute("SELECT state FROM consumption WHERE approval_id=?", (approval_id,)).fetchone()
            finally:
                c.close()
            return row[0] if row else None
        except sqlite3.Error as e:
            raise LedgerUnavailable(str(e))


def authorize_launch(execute_receipt, request_receipt, *, expected, signer, clock, ledger, claimant="launcher-1"):
    """The decision a launcher would take. Returns (decision, reasons); it never launches anything and never falls back to a manual
    authorization: any failure is a refusal that needs a new, independent section 10 authorization."""
    v = verify_receipt(execute_receipt, expected=expected, required_kind="execute", signer=signer, clock=clock, request_receipt=request_receipt)
    if not v.ok:
        return "REFUSE", v.reasons
    rv = verify_receipt(request_receipt, expected=expected, required_kind="request", signer=signer, clock=clock)
    if not rv.ok:
        return "REFUSE", ["request receipt: " + r for r in rv.reasons]
    try:
        if not ledger.claim(execute_receipt.payload["approval_id"], claimant):
            return "REFUSE", ["the execute receipt was already consumed"]
    except LedgerUnavailable as e:
        return "REFUSE", ["consumption ledger unavailable: %s" % e]
    return "CLAIMED", ["PASS"]
