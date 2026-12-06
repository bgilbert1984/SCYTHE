# Gate D protocol Revision 6: step-up governance receipt channel (NON-OPERATIVE DESIGN DRAFT)

> **This document is not part of the Gate D protocol and changes nothing.** The operative text is
> `metamorphic_r4_gate_d_protocol.md` (Revision 5), which this document does not modify. The only valid authorization channel for
> any Gate D attempt remains the manual channel in that document's §10, unchanged: the exact digest, the first-person present-tense
> confirmation, the separate explicit instruction to execute. Nothing here authorizes any attempt, connects to Dedirock, or applies
> to an attempt already frozen (including `GATED3-20261016T011954Z-7dc517`).
>
> The text below is what Revision 6 *would* add if the owner adopts it. Adoption is a separate, deliberate protocol change made after
> the acceptance conditions in the "Before adoption" section are met; until then this draft exists so that the mechanism can be
> reviewed, built against a local harness with synthetic requests, and tested. Drafted by the assistant, revised after an external
> review of PR #444 (2026-12-06); **no owner review has taken place**, and changing a documented protocol is the owner's decision.

## What Revision 6 would add (draft text)

**Revision 6 (not adopted).** An optional second authorization channel: a governance receipt (`governance_receipt_architecture.md`
§16) issued after a fresh, action-bound step-up, which may satisfy the *typed-digest* and *first-person present-tense* requirements
that the chat-based channel imposes. It would **not** relax the requirement for a separate explicit instruction to execute, the
freshness of the operator declaration, the §6 retrieval acknowledgement, or any other control. It is inactive until the receipt
mechanism is implemented, tested and enabled for a named request by the owner; until then the manual channel is the only valid one.
It would apply prospectively: an attempt already frozen stays governed by the text it was frozen under. No change to §2 through §9
apart from one new §8 stop condition; no change to any frozen scientific tolerance, the r4.1 package, the comparison protocol, the
Gate C four-input transfer boundary, or any historical evidence.

**New §8 stop condition (not adopted; applies only when the §10.1 channel is used).** Receipt verification (receipt document §6, plus
the §10.1 conditions) does not return PASS at the moment of connection, or the `execute` receipt is older than its stated validity,
or the consumption ledger cannot be reached or reports the receipt already consumed -> stop; no connection; no retry under this
attempt label; a new, independent manual authorization under §10 is required to proceed.

### 10.1 Alternative authorization channel: step-up governance receipt (draft)

**Status: draft; inactive.** Nothing in this subsection would take effect until all of the following are true: the governance
service, receipt verifier and consumption ledger described in `governance_receipt_architecture.md` §16 exist and have passed the
acceptance checklist in its §16.5; the owner has recorded, for a named Gate D request, that this channel is enabled for it; and the
request's own text says so (the same rule §10 already applies to authorization by reference). Until then §10 is the only valid channel.

**What the channel can replace, and what it cannot.** The chat-based channel asks the operator to type the exact digest back, in the
first person and present tense, and to give a separate explicit instruction to execute. Those requirements guard three different
things:

| Requirement | Guards against | In the receipt channel |
|---|---|---|
| Exact digest typed back | approving something other than what was reviewed; stale or accidental confirmation | **Replaced** by system binding: the governance service computes the digests itself, the approval screen shows them, and the signed receipt covers them (`declaration_sha256`, `request_sha256`, the package digest, host, window, `attempt_id`) |
| First person, present tense | the assistant, or anything other than the operator, inferring or supplying an approval from a conversation | **Replaced** by an authenticated, action-bound act: only the person who completes the provider challenge for this exact pending approval can create a receipt, and the receipt records the exact statement the operator saw (`statement_sha256`; the statement stays first-person and is retained) |
| Separate explicit instruction to execute | authorization and execution collapsing into one act | **Kept, not relaxed.** An `execute` receipt is a different `approval_kind`, needs its own challenge, binds the exact `request` receipt, and may be issued only after it exists. Issuing the `request` receipt executes nothing |

**Conditions (all required).**
1. **Fresh, action-bound step-up.** Each receipt is preceded by a fresh interactive challenge started *for that exact pending
   approval* (receipt document §16.3), completed within the freshness bound at the moment of issuance. A session token, a refresh
   token or a recent login does not satisfy this, and a response indicating that MFA can be skipped (a trusted device, a remembered
   browser) is insufficient.
2. **Binding.** The receipt covers the declaration digest and the frozen request digest together, plus the package digest, host,
   window, `attempt_id`, `policy_version` and `verification_profile` (receipt document §4 and §16.2).
3. **Proposer and approver differ** (the ADR 0006 rule, retained).
4. **Separate `execute` receipt, bounded and single-use.** It carries a validity period, must be verified no more than that period
   before §7 step 3 with the declared window current, and is consumed exactly once through a durable, atomic consumption ledger
   (receipt document §16.7); a launcher crash after consumption never makes it reusable.
5. **No inference by the assistant, and no standing approval.** The assistant cannot hold the challenge factor and cannot issue a
   receipt. A receipt is never reused for another attempt label.
6. **Verification at the enforcement point.** Gate C and the launcher verify the receipt offline against the trust store and refuse
   on anything but PASS; consumption additionally needs the ledger, and an unreachable ledger refuses. Gate C never calls the
   identity provider.
7. **Fallback is a new manual authorization, never automatic.** If a receipt cannot be verified for any reason, the manual channel of
   §10 remains available and unchanged, but a failed receipt authorizes nothing and is not converted into a manual authorization;
   the operator must give a new, independent §10 authorization.

**What this channel does not do.** It does not attest that the host is in the declared state, does not prove execution occurred
(receipt document §12), and does not make an approver's mistake impossible, only attributable. Execution still happens only after
Gate C and the §7 sequence pass.

## Before adoption (all required; none done)
1. The running FusionAuth release, its licensed features and the tenant's MFA and trusted-device policy are verified
   (receipt document §16.8), and the release is pinned.
2. The transaction-bound step-up (receipt document §16.3) is tested against that release, including that the provider's token does
   not by itself identify a stepped-up session.
3. A local governance harness with synthetic requests (no Dedirock connection, no execution capability) issues receipts, verifies
   them offline and consumes them atomically, and the checklist in receipt document §16.5 passes.
4. The owner fixes the freshness bound, the `execute` validity period and the clock-skew bound (§16.9 proposes defaults; none is
   adopted).
5. The owner adopts Revision 6 through a separate protocol change that moves the text above into the operative protocol.
