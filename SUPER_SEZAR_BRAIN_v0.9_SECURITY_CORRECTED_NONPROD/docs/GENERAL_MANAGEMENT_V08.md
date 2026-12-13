# General management lifecycle — schema 8, NONPROD

This extension consumes the v0.7 `intelligence_snapshots` and `evidence` tables
and writes immutable general revisions to the existing `decisions` table.
`general_decision_revisions` binds each revision to its issue. Legacy
inventory/credit tables and operation names are retained. General decisions are
available through the existing `replay` and `explain` commands.

## Setup and migration

Verify the archive manifest. Install the pinned runtime dependencies as described
in README.md. Run the auditor health command with `--initialize` and the existing
`brain.cli/v1` envelope. For upgrade, take an auditor backup from v0.7 first.
Reverse migration is by restoring the preserved v0.7 snapshot in a separate
private directory and running v0.7. Changes made after migration remain in the v0.8
database.

The general lifecycle requires a company-bound deployment. The assigned owner
is an operator. The reviewer approves and assigns; an auditor dispatches the
authorized request and runs the durable queue. Set up an owner-only 0700
`execution-outbox/` inside the existing private runtime data directory.
`execution_issuers.json` is a private object keyed by issuer ID. Each entry has
`company`, `role` (executor or observer), `adapter` (`file-outbox/v1`),
`public_key_file` (a local PEM basename), and `public_key_sha256` (SHA-256
of exact PEM bytes). Provision private keys to the external authorities outside
the Brain directory. The test uses temporary fixture keys.

## CLI surface

Use the standard `brain.cli/v1` JSON operation envelope:

- `management_enqueue`: takes `event_id`, `issue_id`, `action`,
  `expected_revision`, `payload` and optional `predecessor_id`.
- `management_step`: auditor runs one ready event in a fresh process. It returns
  the event status, committed result or failure reason, or IDLE. Enqueuing the
  same request returns the event's saved status.
- `management_read`: returns the saved issue, revision list, artifacts and events
  in journal order. The existing `replay` reads a pinned decision revision.

Queue entries are ordered by durable sequence, with new ready entries ahead of
retry work. A predecessor must already exist in the same issue. Failure is
visible as DEAD or BLOCKED. A transient outbox filesystem failure has three
total attempts. An operator or auditor can submit a corrected command with
a new event ID and the latest issue revision. Permanent rejections do not
mutate the issue. Use the same request identifier for external deduplication;
the file adapter publishes the same immutable file across a retry.

| Action | Main input and result |
|---|---|
| open | Existing performance, scenario, portfolio or unresolved intake conflict snapshot, classification, severity, subject, dimensions and date range. Creates an issue without a decision. For performance, dimensions must identify a single group and currency. |
| propose | Same-company ranked strategy snapshot with issue evidence, an explicit `inaction` option, and a measurement plan (subject, metric, unit, baseline, target, expected, start/end). Persists proposal and revision. |
| approve or reject | Independent reviewer supplies decision hash; rejection also requires reason and reopens the issue, preserving the rejected revision. |
| assign | Reviewer identifies operator, responsibilities, UTC deadline. |
| request | Assigned operator chooses `file-outbox/v1`; persists the authorization and request. |
| dispatch | Auditor writes the approved envelope to the private filesystem exchange. |
| acknowledge, claim, corroborate | Assigned operator submits `receipt` and matching Ed25519 `signature`. Each phase is stored separately. |
| measure, close | Owner supplies same-subject business_actual observation and uncertainty/external factors; reviewer closes the measurement. |
| learn, approve_learning, publish_learning, rollback_learning | Owner drafts a lesson from the closed outcome. A separate reviewer validates and explicitly publishes it. The pointer can be restored with an audited rollback. |

## Execution and outcome boundary

An adapter process reads the `<request_id>.json` envelope and returns a versioned
signed receipt bound to the request, decision hash, phase and external reference.
The pinned executor supplies acknowledgement and claim. For corroboration, a
separately registered observer with a different Ed25519 key must identify a
distinct observation reference. The Brain checks chronology from file publication,
prior receipt and deadline. Corroboration records independent signed evidence;
physical execution truth and observer independence must be established by the
deployment. The local harness uses separate processes and actual signatures
over fixture events. No live ERP or third-party execution endpoint was used.

Observed results are linked to the frozen baseline, target, expected value and
measurement period. The stored deltas are descriptive. Attributed impact remains
unknown and explicit, even when the observational evidence has an authorized
signature. Turn on the existing signed source policy when observational evidence
must come from a registered issuer.

The learning change in this slice is an advisory knowledge lesson scoped to issue
classification. New issues pin the active lesson and retain it historically.
Decision policies, Skills and models retain their separate existing workflows.
The lifecycle does not automatically update those tracks.

The bundled machine-validatable contracts are under
`contracts/brain.management.v1.schema.json`. The acceptance test validates live
CLI outputs and rejects an incomplete receipt. An advance requires both
structurally valid inputs and the application's reference, revision, role,
evidence, phase and signature checks.

Historical replay verifies the stored receipt signatures against archived public
keys and their fingerprints. That historical check does not grant authority for
a new execution receipt after issuer revocation.
