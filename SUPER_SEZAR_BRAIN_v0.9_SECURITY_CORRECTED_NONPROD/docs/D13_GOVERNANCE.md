# D13 — Central Governance & Authorization

## Authority model

D13 extends the existing local Brain runtime. It does not add a second identity provider or tenant store.

- Actor identity and base role are read from the owner-protected `principals.json` after the existing token hash check.
- Company scope is taken only from protected `deployment.json` and the database's `deployment_scope` binding.
- The request's company/tenant claims are checked for equality; they never establish identity or scope.
- The existing `require_mfa` TOTP policy and signed entitlement verifier remain authoritative. A policy cannot require MFA unless deployment MFA is enabled.
- No operation policy is synthesized. A missing, expired, revoked, suspended, or ambiguous active policy denies the protected operation.

## Policy version contract

`governance_policies` stores immutable policy versions. A version contains its policy ID, version, company, governed operation, required roles, required permission grants, approval count, approver roles, MFA/license requirements, maximum request age, explicit resource/input eligibility conditions, effective/expiry times, creator, reason, and predecessor hash.

Policy lifecycle is event-sourced:

`DRAFT → PENDING_APPROVAL → ACTIVE`

A different auditor must approve the policy author. An active policy is never edited. A new version is created and independently approved; activation suspends the previous active policy for that operation. Rejected, suspended, revoked, and expired versions remain in history.

## Grants and four-eyes controls

A grant is bound to one actor, one deployment company, a permission, optional resource scope, validity interval, and creator. A second auditor must activate it. The creator cannot approve their own grant. Revocation is a new immutable governance event; expired or revoked grants do not authorize operations.

Operational requests use the active policy's `approval_count` and `approver_roles`. The requester cannot approve their own request; each approver must also hold the policy's scoped operation grants. Each approver is unique and the approval records the request fingerprint and policy hash. Approval evidence is unusable after a policy version change or request fingerprint mismatch.

## Request and execution lifecycle

`governance_request` validates identity, role, company, operation, resource, grants, policy, MFA and request input. It persists an immutable request and records `VALIDATED` followed by `PENDING_APPROVAL` or `VALIDATED` (when the policy requires no approval).

`governance_execute` rechecks the same constraints at execution. The request owner must be the executor. It verifies the active policy version, current grants, request fingerprint, approval count, age, MFA and entitlement. A changed policy invalidates an earlier approval. Execution and its receipt occur under one SQLite `BEGIN IMMEDIATE` transaction; nested service transactions use savepoints so authorization and the database operation share the same commit boundary.

Protected operations called directly through `invoke` are rejected. They must enter through `governance_request` and `governance_execute`. The governance executor calls the same existing operation handler; it does not replace business engines.

## Governed operation registry

The current protected CLI operations are:

- Evidence and data: `ingest`, `ingest_csv`, `ingest_signed_csv`, `evidence_precedence_policy`, `evidence_conflict_transition`.
- Cases and management: `case_create`, `case_change`, `management_enqueue`, `management_step`, `workflow_event`.
- Knowledge and learning: `catalog_change`, `skill_promote`, `learning`.
- Model and decision policy: `policy_approve`, `forecast_model_propose`, `forecast_model_change`.
- Workflow execution: `workflow_step`, `event_process`, `event_retry`, `event_cancel`, `event_worker_process`, `event_worker_recover`, `worker_process`, `worker_recover`.
- Detection: `detection_configure`, `detection_step`, `detection_review`.

Read and analysis operations remain outside four-eyes approval and retain their existing role/scope checks. Enqueue/claim/status/replay operations that do not execute the governed action are not implicitly promoted to approval-required operations.

## Audit and integrity

Each policy, grant, request, approval, denial, revalidation, execution, rejection, cancellation, revocation, expiry and failure appends a governance event. Events include company, actor, entity/resource, state, relevant policy/version and fingerprints, correlation ID for requests, timestamp, and predecessor hash. Governance event, policy, grant, request, approval and execution receipt tables are protected against update/delete. The existing journal/hash-link audit is appended in the same transaction.

`governance_audit_read` verifies the D13 event chain before returning it. It does not expose credentials, tokens or MFA secrets.

## CLI operations

- `governance_policy_create`, `governance_policy_submit`, `governance_policy_approve`, `governance_policy_read`
- `governance_grant`, `governance_grant_approve`
- `governance_authorize`, `governance_request`, `governance_approve`, `governance_reject`, `governance_execute`
- `governance_revoke` (request, policy or grant target)
- `governance_audit_read`

The JSON Schema adds these operations to `brain.cli/v1` and constrains their input contracts.

## Migration and recovery

Schema migration 15 is additive. It creates policy, grant, request, approval, execution-receipt and append-only governance-event tables and indexes/triggers. No existing rows or prior migrations are rewritten. Existing schema versions migrate forward through the current migration runner.

Rollback is by restoring the pre-migration database backup together with the matching application release. Do not manually drop D13 tables or lower `user_version`; a prior binary does not understand schema 15.

## Deliberate limits

- The runtime remains a single-company database deployment; every CLI operation requires an authenticated principal and a deployment-bound company, and cross-company access is denied rather than multiplexed in one database.
- Base roles remain owner-protected deployment configuration. D13 adds explicit, company-bound permission grants; it does not accept roles or grants from request payloads.
- Governance policy/grant administration is restricted to registered auditors, with independent activation.
- No business operation is auto-approved by a language model. Human approval is explicit and recorded.
- This is a build deliverable; tests and acceptance are not claimed as run.
