# SUPER SEZAR — Public External Integration Contract `sezar.integration/v1`

**Status:** NONPROD · **Contract version:** 1.0.0 · **Package:** `sezar.integration` (`__version__ = 1.0.0`; `ingress.integration` is a compatibility alias)
**Base commit:** `0fbfcab4f877e9c0aa26ff0ae9b8431d8b23c194` · **Environment:** NONPROD

This document defines the stable, versioned contract between independent external
applications and the SUPER SEZAR Brain through the controlled Ingress boundary.
It is an integration-platform contract: external applications own their UI,
users, business data and workflows; this contract governs only how data and
requests cross into Brain governance.

## 0. Fixed architecture decisions (restated, not reopened)

- Brain remains **independent per application** — one configuration binds one
  application source, one company and one Brain deployment. There is no shared
  central Brain.
- External applications own their UI, users, business data and workflows.
- Ingress is the controlled external data-entry boundary.
- Brain retains authority over identity, authorization, governance, approval,
  execution, audit and learning.
- **No external application may bypass the official Brain CLI or controlled
  handoff.** Every Brain-side effect in this contract is produced by
  `python -m rc3.independent` (the official, versioned NONPROD CLI).
- Management approval remains mandatory wherever governance requires it;
  the requester can never approve their own request.

## N0 remediation addendum (NONPROD)

This review baseline adds an optional explicit `application_id` to the v1 JSON
configuration and binds it to an immutable application/configuration binding.
Omitting the field preserves existing v1 configurations: a stable identity is
derived from the existing Brain deployment, source, owner-policy, and principal
binding. Independent applications should supply distinct explicit IDs, especially
when they share a journal or deployment namespace. The binding is stored with
durable ingress, preparation, submission, approval, inspection, and reconciliation
records. A shared journal is only a namespaced storage facility; each application
still has an independent Brain home and retains Brain-side authorization authority.

A durable invocation marker is committed before the first `governance_request`.
The SDK never resends that request after an uncertain invocation. Reconciliation
uses the prepared correlation ID in the authoritative Brain audit, even if the
local request ID is absent. Missing, corrupt, incompatible, or deleted
initialized state fails closed. Public `SIGNED_REQUIRED` configuration is
rejected during client initialization with `SIGNED_REQUIRED_UNSUPPORTED`; no
public signed-export completion is claimed. POSIX token files must be regular,
non-symlink files with exact mode `0600`; unsafe permissions are never changed
automatically. Credential hash pinning is verified on reconstruction and does
not implement automatic rotation or revocation.

## 1. Public surface vs internal implementation

**Public (stable, versioned — what applications may depend on):**

| Element | Name |
|---|---|
| Package | `sezar.integration` (imports: `IntegrationConfig`, `SezarIntegrationClient`, error classes); `ingress.integration` remains a compatibility alias |
| Config contract | `sezar.integration-config/v1` (JSON file) |
| Submission outcome | `sezar.integration.submission/v1` (dict returned by `submit`/`approve`/`reconcile`/`submission_status`) |
| Client methods | `submit`, `approve`, `reconcile` (optional `request_id` ownership check), `submission_status`, `read_governance_audit`, `initialize`, `provision_governance` |
| Error taxonomy | `IntegrationError` and subclasses, each with a stable `code` |
| Package version | `sezar.integration.__version__` (semver) |

**Internal (implementation detail — may change without a contract version bump):**

- Everything under `ingress/service.py`, `ingress/mapping/`, `ingress/adapters/`,
  `ingress/contracts*`, `ingress/idempotency.py`, `ingress/integrity.py`, and the
  implementation modules under `ingress/integration/` (use the public facade)
- Everything under `ingress/handoff/` (`prepare`, `submit`, `provision`,
  `lifecycle`, `registry`)
- The Brain package (`rc3.*`), its schema, its database, its CLI JSON envelope
  (`brain.cli/v1`), governance tables and audit chain internals
- The shape of internal records (`sezar.handoff/v1`, `sezar.handoff-submission-record/v1`,
  `sezar.submission-journal/v1`)

Applications must not import any internal module, must not open Brain storage,
and must not construct `brain.cli/v1` requests by hand. The one deliberate
exception is documented *setup* tooling: one-time NONPROD governance bootstrap
may call `ingress.handoff.ensure_ingest_governance` (or the package's
`provision_governance()` wrapper), which itself goes through the official CLI.

## 2. Versioning and compatibility rules

- The contract version is `sezar.integration/v1`; the package version is semver
  (`MAJOR.MINOR.PATCH`).
- **MAJOR** bump = breaking change: renamed/removed methods, changed required
  config keys, changed outcome `status` vocabulary, narrowed error classes.
- **MINOR** bump = additive only: new optional config keys, new outcome fields,
  new error codes, new methods.
- **N0 compatibility:** `application_id` is optional. Omission derives a stable
  identity from the existing configuration instead of requiring a breaking
  configuration migration. Supply an explicit, distinct ID for independent
  applications that need an unambiguous shared-journal namespace.
- **PATCH** fix = behavior fixes with no interface change.
- Unknown JSON keys in `sezar.integration-config/v1`, including every nested
  configuration section and principal binding, are rejected recursively
  (`CONFIG_INVALID`) so typos fail closed instead of being silently ignored.
- **N0 application identity:** when present, `application_id` must be a non-empty
  string of at most 128 characters; explicit `null` is invalid. When omitted,
  the SDK derives a stable `derived-…` identity from the existing deployment,
  source, policy, and principal binding. A single legacy submission journal can
  be migrated only by an omitted-ID client and only when every record has the
  recognized legacy submission shape. Mixed, unrecognized, or ambiguous shared
  legacy journals fail closed and require an explicit, audited migration rather
  than being silently claimed by one application.
- Outcome dicts and error `code` strings listed in this contract are stable
  within a MAJOR version. Consumers must branch on `code`, not on message text.
- Deprecated elements remain functional for one MINOR series and are documented
  here before removal in the next MAJOR.

## 3. Source registration and identification

- A source is identified by `source.source_id` (e.g. `erp-a`) and registered
  only through configuration — `IngressService` accepts a batch only from an
  authorized source id with an enabled `source_type` and `schema_version`
  (`UNAUTHORIZED_SOURCE`, `UNSUPPORTED_SCHEMA` otherwise).
- Each batch carries a `batch_id` (1–128 chars, `[A-Za-z0-9][A-Za-z0-9._:-]*`).
  Within one application, the pair `(source_id, batch_id)` is the ingress
  idempotency key (`sezar.ingress-idempotency/v1`). The public SDK namespaces
  that key by the immutable application binding, so equal source/batch IDs in
  two applications cannot collide in a shared journal.
- Re-submitting identical bytes under the same application/identity returns the
  original immutable envelope receipt; different bytes under the same identity
  are rejected (`DUPLICATE_BATCH`). This binding survives client reconstruction
  and process restart.

## 4. Company and business-period binding

Three independent bindings must agree, or the request fails closed:

1. **Configuration ↔ deployment:** `binding.company_id` must equal
   `deployment.json`'s `company` (`BRAIN_COMPANY_MISMATCH` at config load), and
   every configured principal must be scoped to that company in
   `principals.json` (`PRINCIPAL_COMPANY_MISMATCH`).
2. **Payload ↔ configuration:** every row's `company` must equal the bound
   company (`COMPANY_SCOPE_MISMATCH` at mapping, before any Brain call).
3. **Owner policy ↔ source/company:** the owner-approved policy is keyed by
   `(source_id, company_id)` and scoped to declared evidence types
   (`NO_OWNER_POLICY`, `POLICY_SCOPE_MISMATCH`, `POLICY_EXPIRED`).

`business_period` (`start`, `end`, `as_of` ISO dates) must be ordered with
`as_of >= end`, and every row's `day` must fall inside the period
(`INVALID_BUSINESS_PERIOD`, `iso_date_within_period`). `as_of_timestamp`
(UTC) is the batch's data-freshness claim and is carried into the artifact.

## 5. Data submission and validation

`SezarIntegrationClient.submit(raw=..., batch_id=..., as_of_timestamp=...,
business_period=..., ...)` runs the accepted all-or-nothing pipeline:

1. **Ingress accept** (`sezar.ingress-envelope/v1`): source/type/schema
   authorization, size limits (non-empty, ≤ 5 MB), SHA-256 digesting,
   required-field validation, canonical envelope, idempotent receipt.
2. **Mapping + validation** (`map_and_validate`): profile-based field mapping
   with field-level lineage, company/period/uniqueness/unit checks — a rejected
   row rejects the whole batch.
3. **Preparation** (`HandoffPreparer`): owner-policy authorization, CLI contract
   validation against the checked-in `brain.cli.v1` schema, artifact
   fingerprinting (`sezar.handoff/v1`, status `PREPARED`).

Nothing in steps 1–3 has a Brain-side effect. Rejections raise typed
`ValidationError` / `AuthorizationError` with stable codes. For the public SDK,
ingress and preparation reservations are durable, application-bound, atomically
written, and cross-process locked. A corrupt or incompatible reservation is a
state error, not permission to substitute a new payload.

## 6. Mapping profiles

- Profiles live in the checked-in catalog `ingress/mapping/profiles.v1.json`
  (`sales_metric`, `sales_performance`, `inventory`, `receivables`,
  `cost_performance_inputs`); `binding.profile_name` must name an existing
  profile (`PROFILE_UNKNOWN` at config load).
- The profile fixes the source→target field rules, target evidence type and
  uniqueness key; `mapping_version` and `mapping_sha256` are recorded in the
  artifact and folded into the submission fingerprint, so changing mapping
  under an existing batch identity fails closed
  (`HANDOFF_IDEMPOTENCY_CONFLICT`).

## 7. Preparation and approval lifecycle

Lifecycle vocabulary (from the accepted `lifecycle.STATUSES`):
`PREPARED → AUTHORIZED → SUBMITTED → ACCEPTED | REJECTED | FAILED |
RECONCILIATION_REQUIRED`.

- `submit()` with governance requiring approval returns
  `sezar.integration.submission/v1` with `awaiting_approval: true`,
  `status: "PREPARED"`, `governance_status: "PENDING_APPROVAL"` and the
  `request_id`.
- **Management approval** is recorded by `approve(request_id, reason=...)`,
  which uses the *approver session only* (separate credential custody — the
  requester token is not present in that session). The submission record pins
  the application ID/binding and requester/approver/reconciler principals. The
  SDK also verifies that authoritative request events carry the owned
  correlation ID before approval; a forged or cross-application local record is
  denied (`APPLICATION_ISOLATION`). The Brain independently refuses
  self-approval (`requester cannot approve their own request`, surfaced as
  `ApprovalError` with `PermissionError`), enforces approver role, scoped
  permission grant, one-approval-per-principal, freshness window and fingerprint
  integrity.
- Calling `submit()` again with identical arguments after approval resumes the
  same record and executes; `governance_status` moves
  `PENDING_APPROVAL → APPROVED`, `status` moves `PREPARED → AUTHORIZED → …`.
- A denial/permission failure during approval raises `ApprovalError` and never
  changes the lifecycle state (management decisions are not auto-retried).

## 8. Submission and reconciliation

- Execution (`governance_execute`) is performed by the **requester principal**
  (only the authenticated request owner may execute), through the official CLI.
- An uncertain outcome (timeout/lost reply) is **fail-closed**:
  `submit()` raises `OutcomeUnknownError` (`RECONCILIATION_REQUIRED` or
  `BRAIN_CLI_TIMEOUT`) with `submission_idempotency_key` attached. Automatic
  retry is refused until `reconcile()` (same arguments as `submit()`) observes
  a definite state in the authoritative governance audit.
- The durable pre-request invocation marker is written before transmission. A
  retry after a lost response, restart, or repeated retry never sends a second
  `governance_request` for that operation. If the local request ID is absent,
  `reconcile()` scans the authoritative audit for the prepared correlation ID
  and recovers the request identity; multiple matching request IDs or an
  unavailable/ambiguous audit remain unknown and fail closed.
- `reconcile()` folds the observed state into the durable record:
  `EXECUTED → ACCEPTED`, `EXECUTION_FAILED/EXPIRED/… → FAILED`,
  `REJECTED → REJECTED`, `PENDING_APPROVAL → PREPARED`; if the audit itself is
  unreachable or no event is found after an uncertain invocation, the status
  stays `RECONCILIATION_REQUIRED`, never a fabricated `FAILED`. A definite
  refusal remains terminal and is not rewritten by a later empty probe.
- Optional `reconcile(request_id=...)` explicitly checks that the request is
  owned by the configured application before recovery. Cross-application
  approval, inspection, and reconciliation attempts are denied; ordinary
  raw/batch reconciliation remains isolated by application correlation.
- `REJECTED` submissions refuse re-submission of the same key
  (`HANDOFF_REJECTED`); a corrected batch requires a corrected payload (and a
  new batch id only when bytes/scope change).

## 9. Idempotency and duplicate prevention

Four stacked layers (all accepted behavior, unchanged):

| Layer | Key | Guarantee |
|---|---|---|
| Ingress | application binding + `(source_id, batch_id)` | identical retry → original envelope; divergent retry → `DUPLICATE_BATCH` |
| Preparation | application binding + `(source_id, batch_id)` + request/mapping fingerprint | divergent re-prepare → `HANDOFF_IDEMPOTENCY_CONFLICT` |
| Submission | application-scoped `submission_idempotency_key` (SHA-256 of handoff id + request digest) | durable journal: `ACCEPTED` retry → `deduplicated: true`, no CLI call, no second execution |
| Brain governance | `request_id` / request fingerprint / prepared correlation ID | approvals bound to exact request+policy hash; execution only by request owner; audit chain proves single execution |

The submission journal (`sezar.submission-journal/v1`) is written atomically
(`fsync` + `os.replace` + directory `fsync`), owner-only `0600`, and guarded by
an advisory `flock` so concurrent writers in separate processes cannot lose
records (F3). Ingress, handoff, submission, and operation records use separate
application/purpose namespaces in that journal. A per-application identity
sidecar detects deletion of an initialized journal; missing/corrupt state is
never treated as a new operation. Brain itself does not deduplicate
`governance_request` by correlation ID, so the SDK invocation marker—not a
claimed Brain idempotency feature—is the duplicate-prevention boundary.

## 10. Response and error contracts

Success/terminal outcomes are `sezar.integration.submission/v1` dicts:

```
contract, package_version, status, governance_status, awaiting_approval,
request_id, handoff_id, submission_idempotency_key, application_id,
execution_receipt, approval, attempts, deduplicated, error, brain_response,
updated_at
```

- `brain_response` is the verbatim official CLI reply (`brain.cli/v1`) when an
  execution succeeded — direct proof the official CLI was used.
- Failures raise `IntegrationError` subclasses with stable `code`:

| Class | Meaning | Retry guidance |
|---|---|---|
| `ConfigurationError` | config/credential/company binding invalid (no Brain call made) | fix configuration |
| `ValidationError` | ingress/mapping/handoff validation rejected the payload | fix payload; identical retry stays idempotent |
| `AuthorizationError` | source/company/policy/grant boundary refused | do not retry unchanged; requires authorization change |
| `ApprovalError` (subclass of `AuthorizationError`) | approval refused (self-approval, role, grant, reason) | route to a valid independent approver |
| `RejectedError` | Brain rejected the handoff (terminal for this key) | new corrected batch only |
| `OutcomeUnknownError` | outcome unknown — retry prohibited | call `reconcile()` with identical arguments, then branch on its status |
| `BrainUnavailableError` | CLI unreachable/unusable/audit unreadable | if a durable invocation marker exists or the outcome is uncertain, reconcile before retrying; otherwise records remain resumable |

Messages never contain tokens, SQL, or stack traces; `code` values are the
stable branching surface.

## 11. Evidence and audit references

- Every accepted submission outcome exposes `request_id`,
  `submission_idempotency_key`, `handoff_id` and (on execution)
  `execution_receipt` — the receipt is the Brain's fingerprint over
  `{request_id, actor, company, operation, request_hash, result}`.
- `read_governance_audit()` returns the authoritative governance
  authorization events (chronological, paginated with `after_sequence`,
  integrity-chained). Request-scoped events include `REQUESTED`,
  `VALIDATED`, `PENDING_APPROVAL`, `APPROVAL_RECORDED` (actor = approver),
  `APPROVED`, `REVALIDATED`, `EXECUTED` (details carry the same
  `execution_receipt`), or `EXECUTION_FAILED`.
- Applications should persist `request_id` + `execution_receipt` as their
  evidence references and join them to their own business records. The prepared
  correlation ID and durable invocation marker prevent an uncertain initial
  request from being retransmitted; `correlation_id` alone is only an audit
  lookup key and does not make Brain's `governance_request` idempotent. The audit
  chain (`integrity.head`) lets an auditor re-verify the chain independently.

## 12. External integration method evaluation

| Method | Assessment |
|---|---|
| **Python SDK/library (chosen)** | The accepted implementation is already a Python library behind the official CLI subprocess. Smallest surface, typed errors, no new runtime, no listening socket, no new attack surface, directly testable. |
| **Command-line integration** | Viable but strictly weaker: no typed contract, callers would shell out and parse JSON themselves, credential handling gets harder, and it adds no capability the SDK lacks (the SDK *is* the CLI wrapper). Kept as an internal mechanism, not a public interface. |
| **HTTP API/gateway** | **Not justified for the initial release.** No cross-language consumer exists yet, no scale requirement exists, and an HTTP server would introduce a new network attack surface, session/auth design and deployment artifact — all of which must be re-governed. Re-evaluate only when a non-Python application with a demonstrated need appears; any future gateway must call this same package (never re-implement governance). |

**Recommendation:** ship the **Python SDK (`sezar.integration`)** as the sole
public integration method for v1. It is the smallest safe and maintainable
release: one package, zero daemons, zero open ports, all Brain effects through
the official CLI.
