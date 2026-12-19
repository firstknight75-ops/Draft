# Phase N0 remediation report — NONPROD

**Status:** implemented and verified in the current NONPROD working tree.
**Branch:** `arena/0ec63324-draft`
**Assessment baseline:** `3964dc94b04aec1f7da8a1b8a30cdfb18f5d49a7`
**Current branch base:** `59faac6ae24c1a7cd5ae6f31a962c4d8cc7ce3ec`
**Pull request:** #19 remains open and unmerged.

This is a scoped external-application SDK remediation, not a production
deployment, production authorization, or a claim of exactly-once delivery by the
Brain itself. The Brain runtime was not modified.

## Scope closed

| Assessment gap | Remediation | Verification |
|---|---|---|
| F-01: initial `governance_request` timeout could become `FAILED` and permit a second request | A durable invocation marker is committed before transmission. Timeout, missing/malformed replies, and uncertain transport outcomes remain `RECONCILIATION_REQUIRED`; retries do not resend. Reconciliation recovers the request ID by the prepared correlation ID in the authoritative audit. Definite refusals remain terminal. | Real-Brain lost-response/restart test, interrupted-invocation test, definite-refusal test, and full suite. |
| F-02: restart lost ingress/preparation identity | Ingress, handoff, and submission state now use durable, atomically written, cross-process-locked registries. Exact retries retain the original identity; changed payloads conflict instead of receiving a new handoff. | Restart, changed-payload, concurrency, cross-process, and legacy-derived lifecycle tests. |
| F-03/F-04: shared journal/deployment could permit cross-application approval or audit visibility | Application IDs and immutable configuration bindings namespace records. Approval finds only owned request records and verifies authoritative correlation IDs. Audit views include only owned correlation IDs. The fixture uses independent Brain homes and distinct application principals/token values. | Shared-journal negative tests, shared-Brain-home probe, correlation-filter regression, and independent lifecycle tests. |
| F-05: public `SIGNED_REQUIRED` configuration was not a usable public signed flow | Public client initialization rejects it with `ConfigurationError: SIGNED_REQUIRED_UNSUPPORTED` before credential use or durable-state creation. Public signed-export/verifier threading is not exposed. | Signed-initialization regression and full suite. Internal injected-verifier tests remain internal controls only. |
| F-06: token custody and stale credentials | POSIX token files must be regular, non-symlink files with exact mode `0600`; unsafe modes are rejected without chmodding. Non-POSIX custody fails closed. Token hashes are pinned and rechecked on reconstruction. | Configuration permission, symlink, stale-hash, and simulated non-POSIX tests. |
| Recovery and durable-state gaps | Missing/corrupt/incompatible journals fail closed, including deletion during an active client operation. Stable per-application sidecars detect rebinding. Legacy migration is constrained and rejects mixed or ambiguous records. Approval loss is recovered from authoritative events without inventing approval evidence. | Journal-loss, rebind, migration, mixed-record, committed-lost-approval, and uncommitted-lost-approval tests. |

## Public compatibility and scope decisions

- The existing public methods remain `submit`, `approve`, `reconcile`,
  `submission_status`, `read_governance_audit`, `initialize`, and
  `provision_governance`.
- `reconcile` accepts an optional `request_id` ownership check. Submission
  outcomes add `application_id`; existing fields and lifecycle behavior remain
  intact except for the N0 recovery fixes.
- `application_id` is **optional** for backward-compatible v1 configuration
  loading. Omission derives a stable `derived-…` identity from the existing Brain
  deployment, source, owner-policy, and principal binding. Explicit `null` is
  invalid. Distinct explicit IDs are recommended for independent applications,
  especially when sharing a journal or deployment namespace.
- An omitted-ID client can migrate a single recognized legacy submission journal
  and reconstruct with the same derived identity. Mixed, unrecognized, or
  ambiguous legacy shared journals fail closed and require an explicit audited
  migration. Omitted-ID compatibility mode cannot join an already
  application-bound shared journal as a new identity.
- `SIGNED_REQUIRED` is intentionally rejected as unsupported by the public SDK.
  This does not claim signed-source support.

## Verification performed

### Complete Ingress suite

```bash
PYTHONDONTWRITEBYTECODE=1 /tmp/sezar-final-shim-venv/bin/python -B \
  -m unittest discover -s ingress/tests -t . -v
```

Latest review run result: **Ran 104 tests in 114.754s — OK** (an earlier run also
passed 104 tests in 115.035s). This includes the real NONPROD Brain
initialization/provisioning, controlled handoff, readiness, mapping, ingress,
configuration, and N0 acceptance tests. The complete output is preserved in
`/tmp/phase-n0-review/ingress-suite.log`.

Focused suite evidence, reported separately from the 104-test total:

- Approval lost-response tests: **Ran 2 tests in 21.871s — OK**
  (`/tmp/phase-n0-review/approval-lost-response.log`).
- Restart/idempotency tests: **Ran 7 tests in 52.674s — OK**
  (`/tmp/phase-n0-review/restart-idempotency.log`).
- Credential/token permission tests: **Ran 4 tests in 0.011s — OK**
  (`/tmp/phase-n0-review/credential-token.log`).

### Standalone two-application fixture

```bash
PYTHONDONTWRITEBYTECODE=1 /tmp/sezar-final-shim-venv/bin/python -B \
  examples/external_app_client/two_application_fixture.py
```

Result (standalone fixture, not a unittest count):

```json
{
  "a": {
    "accepted": "ACCEPTED",
    "pending_request_id": "bea14506b2154dcf8356cebed4ae4fda"
  },
  "b": {
    "accepted": "ACCEPTED",
    "pending_request_id": "d3a6db50f4b843e79208e39fb6b7189e"
  }
}
```

Complete output: `/tmp/phase-n0-review/two-application-fixture.log`.

### Supplementary shared-Brain-home probe

A temporary two-application probe used one real Brain home, one shared SDK
journal, distinct application principals/tokens, and a shared governance policy.
Observed output (a standalone probe, not a unittest count):

```text
cross_approval APPLICATION_ISOLATION
audit_isolation True True
status_isolation True
accepted ACCEPTED ACCEPTED
events 3da26a1ce65c460da6c7756511d62821 1 1
events 030508c11ccb405c98095e23364fa464 1 1
```

Complete output and the probe script are preserved under
`/tmp/phase-n0-review/shared-brain-probe.log` and
`/tmp/phase-n0-review/shared_brain_probe.py`. This probe supplements, rather
than replaces, the permanent suite.

## Limits and deferred capabilities

- Actual execution was on the current POSIX environment. Non-POSIX token custody
  was simulated in unit tests; no actual Windows validation is claimed.
- Public signed-source ingestion, managed credential rotation/revocation,
  remote/hybrid transport, backup/restore automation, learning/eligibility public
  APIs, independent receipt-verification APIs, and cross-version Brain/SDK
  upgrade verification remain deferred or unverified.
- Runtime requester/approver sessions remain separate. The existing governance
  provisioning path still uses its combined setup author/approver CLI session;
  it is not represented as fully separated setup credential custody.
- No production readiness, production authorization, or exactly-once Brain
  governance-request guarantee is claimed. The SDK invocation marker and audit
  reconciliation are the duplicate-prevention boundary.

## Principal files

- `ingress/durable.py`: application-bound durable state, locking, identity
  sidecars, validation, and constrained legacy migration.
- `ingress/handoff/submit.py`: write-ahead invocation state, recovery, approval,
  execution, isolation, and transport classification.
- `ingress/integration/config.py` and `client.py`: compatible identity
  configuration, credential custody, scoped facade, and signed-mode rejection.
- `ingress/service.py` and `ingress/handoff/prepare.py`: durable ingress and
  preparation identity.
- `examples/external_app_client/two_application_fixture.py`: independent
  two-application NONPROD acceptance fixture.
- `ingress/tests/test_n0_remediation.py`: permanent N0 regression and acceptance
  coverage.
- `docs/EXTERNAL_MULTI_APPLICATION_ASSESSMENT.md`: preserved assessment evidence.
- `docs/EXTERNAL_INTEGRATION_CONTRACT_v1.md` and
  `ingress/integration/README.md`: updated contract and operating guidance.

This report was prepared before the independent-review commit. No merge,
protected-ref change, or production deployment was performed as part of this
report; the exact commit, parent, push, and worktree details are recorded in
`/tmp/phase-n0-review/handoff.json`.
