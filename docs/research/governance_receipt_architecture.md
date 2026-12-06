# Governance receipt architecture — a FusionAuth-backed approval layer for operator declarations

**Status: design proposal only. Not implemented. Does not change any merged protocol, any running
request, or any authorization state.** In particular it does not alter attempt
`GATED3-20261016T011954Z-7dc517`, the frozen Gate D request `GATE_D_REQUEST.PROPOSED_NOT_AUTHORIZED.md`,
or the `gate-c-operator-declaration/1` schema used by that attempt. This document captures a
2026-10-16 design discussion about a *future* identity/approval layer that could sit in front of
the operator-declaration mechanism this repository already uses — nothing here is a precondition
for, or a substitute for, the manual confirmation flow Gate C/Gate D currently require.

## 1. Motivation

Gate C and Gate D (`metamorphic_r4_gate_c_preflight.md`, `metamorphic_r4_gate_d_protocol.md`)
require an *operator declaration* — a small signed-in-intent-only JSON document
(`gate-c-operator-declaration/1`) asserting that no maintenance, reboot, or reclaim of the replay
host is planned during a stated window, plus a package digest and a host identifier. Today, the
declaration is drafted as a file, and its SHA-256 is confirmed by the operator typing the exact
digest back in conversation. That is deliberately strict (see the project's standing rule that
only a direct, first-person, present-tense statement naming the exact digest counts as
confirmation — never something the assistant infers or supplies itself) but it is also repetitive:
every attempt, and every declaration replacement within an attempt, requires the same manual
round-trip.

`docs/FusionAuthSSO.md` proposed using FusionAuth (OIDC) to authenticate the operator and capture
approval, instead of relying on chat-based digest confirmation alone. The design that follows is
the result of pressure-testing that idea: where should identity-proof live, how does it interact
with the existing digest-based custody chain, and what does it need to guarantee to be worth
building.

## 2. Four trust domains, none with unilateral authority

The core property this design preserves is that **no single component can both authenticate,
approve, validate, and execute**:

| Layer | Responsibility | Answers |
|---|---|---|
| Identity (FusionAuth, OIDC) | Authenticate the human; verify role/MFA | "Who approved this?" |
| Governance Service | Bind an approval to immutable artifact hashes and a policy version | "What exactly was approved, under which rules?" |
| Gate C Validator | Independently verify the declaration, the receipt, and host state | "Does reality satisfy the protocol?" |
| Gate D Launcher | Execute only once every prior gate has passed | "May execution proceed?" |

Concretely:
- FusionAuth cannot decide that the replay host is in the required maintenance state.
- Gate C cannot authenticate the operator — it only ever sees artifacts, never a live identity call.
- Gate D cannot manufacture authentication or validation; it still only runs after Gate C passes.
- The Governance Service cannot silently alter a declaration or request — it only ever references
  them by hash, so a reference is either exactly right or it fails verification.

```
               ┌──────────────────────┐
               │ FusionAuth (OIDC)    │
               │ Identity + MFA       │
               └──────────┬───────────┘
                          │ ID Token
                          ▼
                 ┌─────────────────┐
                 │ Governance API  │
                 │                 │
                 │ validates JWT   │
                 │ records approval│
                 │ immutable log   │
                 └───────┬─────────┘
                         │
                         │ signed receipt
                         ▼
            governance_receipt.json
                         │
                         ├──────────────┐
                         ▼              ▼
      operator_declaration.json   append-only audit log

                         │
                         ▼

                 Gate C validator
           (unchanged enforcement)
```

## 3. The declaration schema stays untouched

`gate-c-operator-declaration/1` is not modified. Adding JWT/OIDC fields directly into it would
break its existing digest identity and would conflate "what was declared" with "who is vouching
for the declarer" — two different claims with different trust models. Instead, a **separate**
document carries the identity proof and references the declaration (and, per §4, the request) by
hash:

```jsonc
// governance-receipt/1 (conceptual; signed payload, not literal file contents)
{
  "receipt_schema": "governance-receipt/1",
  "policy_version": "gate-d-rev5",
  "verification_profile": "scythe-governance-1",
  "declaration_sha256": "...",
  "request_sha256": "...",
  "approved_by_sub": "...",        // OIDC subject — immutable identity anchor
  "approved_by_display": "...",    // convenience for humans only, never authoritative
  "approval_id": "...",
  "issued_at": "...",
  "oidc_jti": "...",               // token uniqueness / replay detection
  "kid": "..."                     // signing key identifier, for rotation
}
```

Gate C's policy then becomes: require a matching governance receipt whose signature verifies,
*in addition to* the existing declaration checks it already performs — without ever modifying the
declaration schema or the existing digest-based custody chain.

## 4. Bind the declaration **and** the request together

An early version of this design signed only `declaration_sha256`. That is a weaker guarantee than
it looks: an approval of the declaration alone says "this person approved this declarer's
identity," not "this person approved this exact execution plan." A declaration could, in
principle, later be paired with a different or stale Gate D request document without
re-approval.

Signing `declaration_sha256` **and** `request_sha256` together closes that gap. The approval
becomes "this person approved this declaration *for this exact* execution plan," which is the
correct unit of approval for something that triggers real command execution on a real host.

```
Operator Declaration ──▶ SHA-256 A ─┐
                                     ├──▶ Governance Receipt (signs A + B together)
     Gate D Request    ──▶ SHA-256 B ─┘
```

## 5. Gate C stays deliberately ignorant of FusionAuth

Gate C should never call FusionAuth, or any live identity service, directly:

```
FusionAuth → Governance Service → Signed Receipt → Gate C
```

Gate C's only required inputs are:
- the receipt schema version,
- the signature algorithm,
- a trusted public key set.

This means Gate C keeps operating correctly even if FusionAuth is unavailable, as long as a
receipt was already issued — and it keeps Gate C's test surface to fixed artifacts (declaration,
request, receipt, trust store) rather than a live identity dependency.

## 6. Cryptographic specification

Rather than leaving "a signed JSON document" to each implementation's own judgment, the format is
specified precisely enough to be an interoperability target:

- **Payload canonicalization:** RFC 8785 (JSON Canonicalization Scheme, JCS) — the signature covers
  the canonicalized payload, not "the JSON" as originally serialized, so two semantically identical
  receipts with different key ordering or whitespace must still produce the same signature.
- **Digest:** SHA-256 (consistent with every other artifact in this project's custody chain).
- **Signature:** Ed25519.
- **Receipt schema:** `governance-receipt/1`.

Verification becomes a deterministic algorithm, specified in the protocol rather than left to each
implementation:

1. Parse JSON.
2. Validate against `governance-receipt/1`.
3. Canonicalize via RFC 8785.
4. Verify the Ed25519 signature using the public key identified by `kid`.
5. Verify `declaration_sha256` matches the declaration under review.
6. Verify `request_sha256` matches the frozen request under review.
7. Verify `policy_version` is one Gate C is configured to accept.
8. Produce PASS/FAIL with an explicit reason — never a bare boolean.

## 7. Three version axes that evolve independently

- `receipt_schema` — the wire format of the receipt itself.
- `policy_version` — which governance rules were in force at approval time (e.g. `gate-d-rev5`),
  so a protocol revision later cannot be retroactively applied to an old approval.
- `verification_profile` — which verifier implementation/configuration checked it.

Separating these means a protocol revision doesn't force a receipt-format change, a receipt-format
revision doesn't force a policy change, and a verifier upgrade doesn't force either.

## 8. Trust anchor as its own versioned artifact

Governance public keys are their own independently versioned trust store, not a FusionAuth or
Governance Service runtime detail:

```
trust_store/
    governance_keys.json
    governance_keys.sig
```

```jsonc
{
  "version": 3,
  "keys": [
    {"kid": "2026-q4-ed25519", "algorithm": "Ed25519", "public_key": "...", "status": "active"},
    {"kid": "2026-q2-ed25519", "algorithm": "Ed25519", "public_key": "...", "status": "retired"}
  ]
}
```

This gives Gate C a stable trust anchor independent of both FusionAuth's and the Governance
Service's runtime availability, and lets signing keys rotate (via `kid`) without invalidating
historical receipts.

## 9. Offline verification

Given only five static artifacts — the package, the declaration, the Gate D request, the
governance receipt, and the trusted public keys — a third party can reproduce every governance
decision entirely offline, with no access to FusionAuth, Dedirock, SCYTHE's own infrastructure,
GitHub, or any database. This is the property most worth preserving in any real implementation:
it is what makes the governance trail independently auditable years later, not just at the moment
of approval.

## 10. Future extensibility without touching Gate C's validation logic

Because the receipt is evidence over fixed hashes rather than a live decision, the same model
extends to:
- multiple independent signatures over the same declaration/request pair,
- threshold approval policies (e.g. 2-of-3 approvers, or role-based: "Research Lead" + "Operator"),
- expiration or revocation metadata, enforced by governance policy rather than Gate C itself,
- hardware-backed signing (WebAuthn / security keys),
- external auditors issuing additional attestations over the same artifacts.

Each of these is an added governance concern, not a modification to the execution validator.

## 11. Relationship to the existing protocol

This design does not replace or amend `metamorphic_r4_gate_c_preflight.md` or
`metamorphic_r4_gate_d_protocol.md`. If built, it would sit in front of the existing
`gate-c-operator-declaration/1` mechanism as an optional identity/approval layer: Gate C's
enforcement point gains one additional check (a valid, matching governance receipt) without any
change to the declaration schema, the RECHECK mechanism, the retrieval custody tooling, or any
other control those documents already define. Building it is explicitly **not required** to adopt
any of this — the current manual declaration/confirmation flow remains fully valid on its own.

## 12. Threat model — what this does not protect against

Making the receipt mechanism's security boundary explicit, rather than leaving it implied:

- It does **not** attest that the host was actually in the declared maintenance state. It attests
  only that an authenticated identity approved a declaration that *claims* that state.
- It does **not** prove execution occurred, or occurred as described. It is an approval artifact,
  not an execution record.
- It does **not** replace Gate C validation. Gate C still independently checks the declaration's
  own fields, host state, and environment; the receipt adds one more check, it does not subsume
  the others.
- It does **not** replace Gate D authorization. A valid receipt means a declaration was approved
  for a specific request — it is not itself the bounded, explicit authorization to execute that
  this project's standing practice requires (see [`scythe-gate-authorization-strictness`] in
  project memory, and the GATED3 request's own authorization-by-reference mechanism). Under the proposed (non-adopted) Revision 6 channel
  (§16 below; the non-operative design draft) an `execute`-kind receipt, issued separately and after a fresh step-up, is
  the explicit instruction to execute for requests that enable that channel. A `request`-kind receipt never is.
- It does **not** prevent an operator from approving an incorrect or false declaration. The
  signature proves *who* approved it, not that what they approved was true. A compromised or
  careless operator identity can still approve a bad declaration; the receipt makes that act
  attributable and auditable, not impossible.
- It does **not** detect or prevent a compromised signing key from issuing a valid-looking receipt
  for a declaration/request pair the real operator never saw. Key custody (§14) is a prerequisite
  this document assumes, not something the receipt format itself guarantees.

## 13. Trust assumptions

For the verification algorithm in §6 to mean what it claims to mean, the following must hold —
documented explicitly so a later security review can check each one rather than inferring them:

- The FusionAuth identity asserted by `approved_by_sub` is itself trustworthy — i.e. FusionAuth's
  own authentication (including MFA, if configured) has not been bypassed or spoofed.
- Governance signing keys are protected; a private key's confidentiality is what makes `kid`-based
  verification meaningful at all.
- The verifier (Gate C) trusts exactly the public keys listed, at the status (`active`/`retired`),
  in the trust store it is configured to read — not some other key set.
- SHA-256 remains collision-resistant for custody purposes, consistent with every other digest in
  this project's evidence chain.
- The canonicalization algorithm is fixed to RFC 8785 (JCS); any verifier that canonicalizes
  differently will compute a different signature input and reject a legitimate receipt, or (worse,
  if implemented loosely) accept a tampered one.
- **(Added with §16.)** The identity provider authenticates the operator and, for a native step-up, does not itself record the step-up in the token; the governance service verifies the challenge it started for one pending approval and signs its own attestation (§16.3); the governance service's clock and the verifier's clock agree to within the skew bound (§16.9). The behaviour of this FusionAuth tenant and release has **not been verified** (§16.8).
- `oidc_jti` is actually checked for uniqueness by the Governance Service at issuance time, to make
  the stated replay-detection property real rather than aspirational.

## 14. Future evolution — a general artifact-approval pattern, not a Gate D special case

Nothing about §§2–9 is specific to replay execution. The same binding — a signed receipt over two
(or more) artifact hashes, under a policy version, verifiable offline against a versioned trust
store — could govern approvals for evidence publication, protocol revisions, dataset freezes,
benchmark baselines, release candidates, or paper submission packages, with the same
`governance-receipt/1` schema in each case rather than a proliferation of receipt types per use
case. This document only specifies the Gate D use case; generalizing it is future work, not implied
by anything merged here.

## 15. Current status

No code or protocol changes are implied by this document. **(Updated.)** §16 proposes an alternative way to give a Gate D approval; it is a non-operative design for owner review (the protocol text it would amend is a separate draft, `gate_d_rev6_step_up_design_DRAFT.md`), is not adopted, and nothing in it is implemented today. This design discussion does not
constitute, and should not be read as, a Gate D execution authorization for any attempt, including
`GATED3-20261016T011954Z-7dc517`.

## 16. Step-up approval in place of typed-digest confirmation (proposed; non-operative design)

**Status: proposal for owner review. Not implemented, not adopted, and not part of the operative Gate D protocol.** The protocol
text it would amend is drafted separately in `gate_d_rev6_step_up_design_DRAFT.md`, which is explicitly non-operative; the operative
protocol (`metamorphic_r4_gate_d_protocol.md`, Revision 5) is unchanged. The manual confirmation flow described in §1 remains the
only valid channel and the fallback at every point. This section was revised after an external review of the first draft (2026-12-06);
the FusionAuth facts below were checked against FusionAuth's published documentation on that date, not against this deployment.

### 16.1 What changes, and what does not
Today the operator confirms by typing the exact digest, in the first person and present tense, and separately instructs execution
(§1). This section lets a receipt, issued after a fresh, action-bound step-up, stand in for the first two requirements. Three
assertions must stay separate, and each has one owner:

| Assertion | Question | Who establishes it |
|---|---|---|
| Identity | Who authenticated? | the identity provider (FusionAuth) |
| Intent | What exactly did they approve? | the governance service, which binds and signs it |
| Enforcement | May the action proceed? | Gate C and the Gate D launcher |

An authenticated user is not an approval of a particular operation; the receipt is what turns the one into the other.
- **typed digest -> system binding.** The governance service computes the digests, the approval screen shows them, the signature
  covers them.
- **first person, present tense -> an authenticated, statement-bound act.** The approval screen keeps the first-person wording, the
  receipt records `statement_sha256`, and the exact statement is retained as an artifact, so a deliberate, worded confirmation stays
  part of the record without transcription.
- **separate instruction to execute -> unchanged.** It stays a distinct approval (§16.4).

### 16.2 Receipt additions (`governance-receipt/2`, proposed)
Adding required fields changes the wire format, so under §7 this is a new `receipt_schema`, not a silent extension of `/1`:
```jsonc
{
  "receipt_schema": "governance-receipt/2",
  "policy_version": "gate-d-rev6",            // not adopted until the owner adopts Revision 6
  "verification_profile": "...",               // the independent version axis of §7 is kept
  "approval_kind": "request" | "execute",
  "attempt_id": "...",                         // explicit, immutable
  "transaction_id": "...",                     // the pending approval this receipt completes
  "declaration_sha256": "...", "request_sha256": "...",
  "package_sha256": "...", "host": "...", "window_start": "...", "window_end": "...",
  "request_receipt_sha256": "...",             // execute only: the exact request receipt it follows
  "statement_sha256": "...",                   // digest of the exact approval text shown; the text is retained
  "approved_by_sub": "...", "proposer_sub": "...",   // must differ
  "identity_issuer": "...",                    // the identity provider's trust domain
  "step_up_method": "...",                     // the method actually used, as attested by the governance service
  "step_up_verified_at": "...",                // from the governance service's own clock
  "step_up_verifier": "governance-service",    // who verified the challenge (not the provider's claims)
  "authentication_evidence_sha256": "...",     // digest of the sanitized evidence kept alongside
  "idp_claims": { },                           // only what the provider actually reported (e.g. auth_time); amr only if reported
  "step_up_max_age_s": 60,                     // the bound that was enforced (a proposed default, §16.9)
  "valid_not_before": "...", "valid_not_after": "...",   // meaningful for "execute"
  "approval_id": "...", "issued_at": "...", "kid": "..."
}
```
**Provenance is explicit.** Claims the provider reported go in `idp_claims`; what the governance service itself verified goes in the
`step_up_*` fields and is signed as the governance service's attestation. A value the provider did not report (see §16.3, `amr`) is
never fabricated or copied into `idp_claims`. `/1` receipts remain verifiable under their own `policy_version`; a verifier refuses a
`/1` receipt for a request that requires `/2`.

### 16.3 Step-up: an action-bound challenge, not a second login
**What FusionAuth documents** (checked 2026-12-06; the live tenant is unverified, §16.8):
- Step-up is done with the Multi-Factor APIs: the application starts a challenge (`POST /api/two-factor/start`, which accepts
  application-defined state and a code), completes it (`POST /api/two-factor/login`), and the completion response returns that state
  and a trust token; a `twoFactorId` works once. The MFA status API with the `stepUp` action tells the application whether a challenge
  is needed.
- **The access token issued after a native step-up does not record it:** `authenticationType` is `PASSWORD`, `amr` is absent and
  `auth_time` is the issuance time, so the token alone cannot distinguish a stepped-up session from a password login. FusionAuth's
  guidance is to record the time of each completed step-up in the application's own server-side session and compare it against a
  window the application chooses.
- OIDC `prompt=login` and `max_age` (available since 1.60.0) can force re-authentication, but **they are not a guarantee**: the
  parameters can be removed in the browser, so the application must inspect `auth_time` after the code exchange and reject a stale
  token. A successful OAuth callback alone never authorizes issuing a receipt. This path proves recent authentication, not a second
  factor.

**Consequences for the design.**
1. The governance service starts the challenge itself, for one specific pending approval, carrying that approval's `transaction_id`
   and a challenge identifier it generated; after completion it checks that the returned state and the authenticated user match the
   pending record before signing. The browser cannot substitute any bound value in the completion request.
2. The service records `step_up_verified_at` from its own clock and signs the attestation; the freshness bound is measured from that
   moment to issuance, not from when the operator started reading the screen.
3. `amr` is never assumed. If the tenant does not report it for this flow, the receipt says the governance service attested the
   method (`step_up_verifier`), and does not claim the provider did.
4. Any provider response that lets the factor be skipped (a trusted device, a remembered browser, an exemption) is **insufficient**
   for a Gate D approval; trusted-device behaviour must be switched off or proven irrelevant for this action.
5. Method strength: a TOTP code can be phished; WebAuthn is the preferred longer-term method, and binding a WebAuthn assertion to the
   exact transaction needs its own design.
6. **The earlier fallback is withdrawn.** The first draft suggested the governance service require a fresh TOTP code itself, noting
   that the repository has TOTP. The repository does contain TOTP code (`totp_gate.py`, the operator TOTP endpoints), but nothing
   here establishes that its enrollment, verification and login enforcement meet this purpose, and it is not relied on until it has
   its own implementation and security acceptance tests. **The fallback is the manual channel only** (§16.4 and the design draft).

### 16.4 Two receipt kinds
A `request` receipt says the operator approved this declaration for this exact request. An `execute` receipt says the operator
instructs execution now. They are separate approvals with separate challenges. An `execute` receipt requires an existing, verifying
`request` receipt and **binds it by `request_receipt_sha256`** (not only by the shared digests), is bounded by its validity period and
the declared window, and is single-use through the ledger of §16.7. Issuing either executes nothing; execution remains Gate C then the
protocol's §7 sequence. If a receipt fails verification, the manual channel stays available, but the failure is not converted into a
manual authorization: the operator must give a new, independent §10 authorization.

### 16.5 Acceptance checklist (proposed; none of it has been run)
Each item must FAIL issuance or verification unless marked positive. A harness with synthetic requests and a stub identity layer
(no Dedirock connection, no execution capability) is the place to run them; the identity-layer items need a stub of the provider
and, before adoption, a test against the pinned FusionAuth release.
*Authentication boundary.* a stolen session token does not produce a receipt; a removed `prompt=login` parameter does not bypass
freshness; a refresh token cannot satisfy a fresh challenge; a wrong issuer, audience, subject or nonce is rejected; a trusted-device
exemption cannot bypass the approval challenge; an account or role revoked before issuance cannot approve; stale `auth_time`; an
approval from a session with no step-up; `approved_by_sub` equal to `proposer_sub`.
*Approval integrity.* a `request` challenge cannot authorize execution; a challenge cannot be transferred between operators; frozen
artifacts changed during approval are rejected; a challenge state that does not match the pending record is rejected; the displayed
statement differing from the signed statement; an unapproved MFA or recovery method; `request_sha256`, `declaration_sha256`,
`package_sha256`, host, window or `attempt_id` not matching; `statement_sha256` not matching the retained text; `policy_version` not
accepted; unknown `kid`; a receipt re-used for another attempt label; an `execute` receipt whose `request_receipt_sha256` does not
match.
*Execution enforcement.* concurrent consumption permits at most one execution claim; a process restart does not restore consumed
authority; an expired, out-of-window or revoked `execute` receipt is refused; clock uncertainty beyond the skew bound refuses; an
unreachable consumption ledger refuses; an invalid receipt cannot trigger an automatic manual fallback. And one positive end-to-end
case.

### 16.6 Threat-model additions
- **Session riding / cross-site request / script injection into the page.** Mitigated by a per-approval challenge that injected
  script cannot complete; not mitigated against a fully compromised browser that the operator authenticates in. Even WebAuthn does
  not prove a human saw the correct transaction; a separate trusted approval device that displays the operation, host, attempt,
  window and digests would, and is a possible longer-term step.
- **A token in the wrong hands.** The console places a session token in a query string (`/api/entities/stream?token=`), which
  reaches access logs and can be pasted by accident. That token must never be sufficient to approve; the action-bound challenge is
  what makes it insufficient. Removing the token from URLs is a separate security change and is tracked separately.
- **The assistant or another automated agent with the operator's session.** It cannot hold the challenge factor and cannot issue a
  receipt; the proposer and approver must also differ.
- **Operator misled by what the screen shows.** The binding is only as good as what the approval screen displays; the displayed
  statement is hashed into the receipt and retained, so a later review can see exactly what was approved.
- **Trusted-device or skip-MFA behaviour** becoming standing authorization (§16.3, item 4).
- **Compromise of the governance signing key.** The receipt signer must be isolated from the application that serves the approval
  screen, with rotation and revocation (§8 trust anchors) and a published key-compromise procedure before adoption.
- **Clock skew.** Freshness and validity checks depend on agreeing clocks (§13); see §16.9.

### 16.7 Single use needs state: a durable consumption ledger
A static offline verifier can establish a receipt's signature, artifact integrity, attestation, policy compliance and time validity.
It cannot establish whether another verifier already consumed it, so an offline check (§9) is necessary but not sufficient for
single-use execution authority. The `execute` receipt therefore needs a durable, atomic consumption record:
```
approved -> execute-authorized -> consumed -> executing -> completed | aborted | interrupted
```
The claim `execute-authorized -> consumed` is atomic and happens before any gate that can launch; at most one claimant succeeds. If
the launcher crashes after consumption, the receipt **does not** become reusable; a new `execute` approval is required. An
unreachable or inconsistent ledger refuses. This is consistent with ADR 0006: approval does not itself constitute execution.

### 16.8 What the current FusionAuth deployment establishes, and what it does not
From `deploy/fusionauth-compose.yml` and `deploy/fusionauth-bootstrap-kickstart.json` on `main` (read, not run):
| Property | Status |
|---|---|
| Service bound to loopback (`127.0.0.1:9011`) | confirmed in configuration |
| Image `fusionauth/fusionauth-app:latest` | **not pinned**; undesirable for a reproducible governance system |
| Kickstart | provisions an API key only; no MFA, trusted-device or Gate D policy |
| Running FusionAuth version | unverified |
| Tenant MFA policy, trusted-device policy | unverified |
| Licensed features (several MFA features are tier-dependent) | unverified |
| Behaviour of the step-up flow's claims on this release | unverified |
Once the required behaviour has been tested against one release, pin that release and, ideally, the image digest. To inspect the
deployment read-only on the host that runs the containers (Docker is not present on the machine where this document was revised):
`docker inspect scythe-fusionauth --format 'Configured image: {{.Config.Image}}  Image ID: {{.Image}}'`; the running version comes
from the documented `GET /api/system/version` with an appropriately scoped API key, entered interactively and never written down.
No part of this was run against a live tenant when this section was written.

### 16.9 Proposed time bounds (defaults to start the engineering from; none adopted, the owner fixes them)
| Bound | Proposed default | Notes |
|---|---|---|
| Step-up freshness | 60 s | from successful challenge completion to receipt issuance, not from when the operator began reading |
| `execute` receipt validity | 5 min | must also cover the mandatory preflight sequence without letting an expired authorization launch a job |
| Maximum clock skew | 5 s | fail closed outside it; name one authoritative time source |
| `execute` receipt uses | 1 | durably and atomically consumed (§16.7) |

### 16.10 Signing key and retained artifacts
The receipt signer is isolated from the approval-screen application, with rotation and revocation controls. The exact approved
statement, the displayed digests and the sanitized authentication evidence are retained alongside each receipt, so that
`statement_sha256` and `authentication_evidence_sha256` refer to something that can still be read.
