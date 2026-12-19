# SUPER SEZAR Brain v0.9 — independent external-application integration assessment

**Repository:** `firstknight75-ops/Draft`
**Assessed commit:** `3964dc94b04aec1f7da8a1b8a30cdfb18f5d49a7`
**Branch / PR:** `arena/0ec63324-draft` / PR #19 (`https://github.com/firstknight75-ops/Draft/pull/19`)
**Scope:** read-only assessment of independent external applications using the accepted Python SDK `sezar.integration/v1` and the official Brain CLI. No SUPER SEZAR UI, ERP/CRM/accounting/transaction system, HTTP Gateway, shared central Brain, autonomous decision execution, or production authorization is proposed or implied.

**Method, evidence boundaries, and status vocabulary**

The assessment combined static tracing of the public SDK, ingress/mapping/handoff code, and the checked-in Brain v0.9 runtime with narrowly scoped temporary-fixture probes. Probes ran from a `git archive` of the exact assessed commit under `/tmp/super-sezar-assessment.Pk9JuP/src`, using `/tmp/sezar-final-shim-venv/bin/python` (SQLite 3.54.1) and temporary NONPROD Brain homes. No full test suite was run. The accepted repository worktree was clean at the final audit.

- **IMPLEMENTED** — the named source path exists; this is not, by itself, a claim that every behavior was executed.
- **TESTED** — a targeted probe or test was run for this assessment; its exact scope and limitations are stated.
- **DOCUMENTED** — a contract or README states the behavior; documentation alone is not treated as proof.
- **NOT VERIFIED** — the assessment did not obtain current executable evidence for the stated capability.
- **NOT IMPLEMENTED** — the required public/API path is absent or cannot be driven through the public facade.

All source locations below refer to commit `3964dc94b04aec1f7da8a1b8a30cdfb18f5d49a7` unless another commit is expressly named. Temporary probe scripts and logs are under `/tmp/super-sezar-assessment.Pk9JuP/`; they are assessment artifacts, not repository changes.

---

## 1. Configuration

**Assessment: IMPLEMENTED for one application; NOT sufficient by itself for safe multi-application isolation.**

`IntegrationConfig.from_file` / `IntegrationConfig.from_dict` (`ingress/integration/config.py`) implements the `sezar.integration-config/v1` contract: recursive unknown-key rejection, source/type/schema binding, company/profile/owner-policy binding, credential bindings, optional setup policy/grants, Brain home/runtime paths, and a submission `registry_path`. `SezarIntegrationClient.__init__` (`ingress/integration/client.py`) binds one source, company, mapping profile, Brain home, and journal. The existing example configuration and `examples/external_app_client/synthetic_external_app.py` are a useful reference, but no replacement example was implemented.

A compliant per-application configuration must include, at minimum:

- a distinct `source.source_id`, company/profile/owner-policy binding, and `requested_by` provenance;
- a distinct Brain `home`/deployment and `registry_path` for each application;
- distinct requester, approver, and reconciler principals and token files, with independent setup author/approver identities;
- a unique policy/grant namespace appropriate to that Brain deployment.

The SDK does not validate relationships between separate client configurations. Those are deployment requirements, not controls that can be inferred from the existence of separate Python objects.

### F-02 — Critical: restart loses ingress and preparation idempotency

- **Location:** `ingress/integration/client.py::SezarIntegrationClient.__init__` (constructs `IngressService` without an idempotency store and `HandoffPreparer` without a durable preparer registry); `ingress/service.py::IngressService.__init__`; `ingress/idempotency.py::MemoryIdempotencyRegistry`; `ingress/handoff/registry.py::MemoryHandoffRegistry`.
- **Evidence:** **TESTED**, preparation-only temporary probe; static source confirms that only the submission journal is file-backed.
- **Reproduction:**
  `cd /tmp/super-sezar-assessment.Pk9JuP/src && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. /tmp/sezar-final-shim-venv/bin/python -B /tmp/super-sezar-assessment.Pk9JuP/restart_batch_identity.py`
- **Observed result:** changed bytes under the same source/batch were `ValidationError:DUPLICATE_BATCH` in the original client, but were `ACCEPTED` by a newly constructed client; both `handoff_id` and `submission_idempotency_key` changed (`True` for both).
- **Limitations:** this probe did not call Brain or claim a duplicate execution. It proves pre-Brain identity divergence after reconstruction; the later submission journal cannot recognize the changed payload as the original batch.

This violates the documented `(source_id, batch_id)` duplicate-prevention contract after restart and is a blocking recovery defect.

### F-04 — High/conditional: handoff and submission keys have no application/credential namespace

- **Location:** `ingress/idempotency.py::make_idempotency_key`; `ingress/handoff/prepare.py::HandoffPreparer._prepare` (handoff seed, request digest, submission key, and registry key); `ingress/handoff/submit.py::JsonFileSubmissionRegistry`.
- **Evidence:** **TESTED**, preparation-only probe with two requester principals but identical source/batch/business inputs.
- **Reproduction:**
  `cd /tmp/super-sezar-assessment.Pk9JuP/src && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. /tmp/sezar-final-shim-venv/bin/python -B /tmp/super-sezar-assessment.Pk9JuP/idempotency_namespace_probe.py`
- **Observed result:** `handoff_ids_equal=True`, `submission_keys_equal=True`; the requester principals were `operator1` and `intruder1`, while the registry paths were distinct.
- **Limitations:** the probe deliberately reused `source_id` and `requested_by`. It does not show that correctly separated source IDs collide. It shows that client/principal identity is not part of the key and that a shared journal can alias records when configurations reuse the same business identity.

Unique source IDs and separate journals are therefore mandatory acceptance conditions; a code-level application namespace would require separate authorization and contract consideration.

---

## 2. Client initialization and provisioning

**Assessment: IMPLEMENTED and TESTED for local NONPROD initialization/provisioning; managed rotation/revocation is NOT IMPLEMENTED in the public SDK.**

`SezarIntegrationClient.initialize` calls the official CLI health operation with the reconciler principal and `initialize=True`. `provision_governance` calls `ingress.handoff.provision.ensure_ingest_governance`, which creates/activates the configured ingest policy and permission grants through the official CLI with distinct setup author and approver principals. `BrainCliClient.call` (`ingress/handoff/submit.py`) spawns `python -m rc3.independent`; the public package does not directly open Brain storage.

The temporary probes successfully ran initialization and four-eyes provisioning against real NONPROD Brain homes. A separate two-home probe completed a full application-A cycle with `app_a_status=ACCEPTED`.

Provisioning and rotation boundaries:

- `ingress/handoff/provision.py::INGEST_CSV_POLICY_BODY` and `ensure_ingest_governance` implement the unsigned `ingest_csv` route, one independent approval, and `evidence.ingest` grants. They do not provision a public signed-route SDK flow.
- The setup path creates one `BrainCliClient` containing both setup author and setup approver tokens (`SezarIntegrationClient.provision_governance`). Runtime requester/reconciler and approver sessions are separate, but the setup session is a combined-credential session; it must not be described as fully separated credential custody.
- Token hashes are pinned at configuration load and re-read on client construction. `token_rotation_probe.py` observed `old_binding_after_rotation=ConfigurationError:CREDENTIAL_MISMATCH`, `existing_client_still_uses_old_token=True`, and `reloaded_config_uses_new_token=True`. Thus rotation is fail-closed but requires deliberate configuration/client reconstruction and retirement of the old session; there is no automatic rotation or public revocation workflow.
- **NOT VERIFIED:** a complete operational rotation/revocation exercise, including grant/policy expiry and old-session retirement, was not run.

**Requirements for the synthetic example:** initialize and provision each application once per independent Brain home; record the active policy/version and grant evidence; use separate setup identities; treat rotation and revocation as an explicit operational runbook, not an assumed SDK feature.

---

## 3. Request construction

**Assessment: IMPLEMENTED for unsigned CSV/XLSX ingress and governed request preparation; public SIGNED_REQUIRED flow is NOT IMPLEMENTED.**

`SezarIntegrationClient.submit` calls `_accept_and_prepare`, which runs `IngressService.accept`, mapping/validation, and `HandoffPreparer.prepare`. `HandoffPreparer._prepare` constructs a `brain.cli/v1` `governance_request` containing the nested `ingest_csv` operation (or the internal signed operation), validates the checked-in CLI schema and exact input keys, and rejects nested governance input over 200,000 UTF-8 bytes. Preparation does not itself submit to Brain.

The mapping catalog includes sales, inventory, receivables, performance, and cost-input profiles. `requested_by` is provenance, not authenticated identity; the Brain actor comes from the authenticated token principal. The example must not hand-build CLI requests or import Brain internals.

### F-05 — High/conditional: the public configuration accepts SIGNED_REQUIRED but the public client cannot supply its required inputs

- **Location:** `ingress/integration/config.py::_SUPPORTED_MODES` and `IntegrationConfig.from_dict`; `ingress/integration/client.py::SezarIntegrationClient.__init__` and `_accept_and_prepare`; `ingress/handoff/prepare.py::HandoffPreparer._prepare` (signed branch).
- **Evidence:** **TESTED** public configuration/submission probe; **TESTED** internal unit control with a fake verifier; static source shows the missing public parameters.
- **Reproduction:**
  `cd /tmp/super-sezar-assessment.Pk9JuP/src && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. /tmp/sezar-final-shim-venv/bin/python -B /tmp/super-sezar-assessment.Pk9JuP/config_api_probes.py`
- **Observed result:** `signed_config_loaded=SIGNED_REQUIRED`; public submission returned `ValidationError:SIGNED_PROOF_REQUIRED`. The internal control `ingress.tests.test_mapping_handoff.HandoffTests.test_16_valid_authorized_signed_source_is_verified_by_injected_verifier` passed (`Ran 1 test ... OK`).
- **Limitations:** the internal test uses `FakeSignatureVerifier`; no real Ed25519 issuer, production verifier, or signed Brain end-to-end flow was verified. If signed mode is intentionally internal-only, the public configuration contract still currently exposes an unusable mode.

The minimal synthetic example should explicitly use `OWNER_APPROVED_UNSIGNED` unless a separately authorized signed-SDK design is supplied. It must not silently claim signed-source authenticity from a source allowlist or SHA-256 digest.

---

## 4. Identity and authorization

**Assessment: IMPLEMENTED for Brain token authentication, company binding, role/policy/grant checks, and runtime requester/approver separation; token-file hardening and application-level credential isolation remain gaps.**

The official CLI entry point (`SUPER_SEZAR_BRAIN_v0.9_SECURITY_CORRECTED_NONPROD/runtime/rc3/independent/__main__.py::main`) authenticates the presented token against `principals.json`, checks the principal's company against `deployment.json`, and constructs the Brain with company scope. `rc3/independent/governance.py::Governance.request`, `approve`, and `execute` enforce active policy, roles, scoped grants, request ownership, independent approval, freshness, and request/policy fingerprints. The Brain also refuses requester self-approval and non-owner execution.

The public configuration enforces distinct requester/approver principals, distinct reconciler/approver principals, and rejection of the approver token in the requester/reconciler bindings. `SezarIntegrationClient` places requester and reconciler tokens in one `BrainCliClient`, while the approver token is held by a separate client. These are real controls, but they are not a substitute for distinct credentials per application.

### F-06 — Medium: token-file mode `0600` is documented but not enforced

- **Location:** `ingress/integration/config.py::_read_token` and `PrincipalBinding.read_token`; requirement in `ingress/integration/README.md` §1/§2.
- **Evidence:** **TESTED** configuration probe; static source contains no permission check.
- **Reproduction:** the `config_api_probes.py` command above; observed `permissive_token_mode=0o644` and `permissive_token_config_loaded=operator1`.
- **Limitations:** this proves configuration acceptance, not a token disclosure or Brain authentication bypass. Token hash verification still occurs.

The example acceptance criteria must require owner-only token files and should treat enforcement of that requirement as a hardening task, not as proof of a completed rotation system.

---

## 5. Official Brain submission

**Assessment: IMPLEMENTED for the normal official-CLI path; critical failure-recovery defect F-01 remains.**

`BrainCliClient.call` sends the prepared request through the official versioned CLI and parses its `brain.cli/v1` response. `HandoffSubmitter.submit` records the local submission lifecycle and uses the durable submission journal for later deduplication. Brain-side request identity and approval/execution remain in Brain governance.

### F-01 — Critical: an initial `governance_request` timeout becomes FAILED, cannot be reconciled, and permits another request

- **Location:** `ingress/handoff/submit.py::HandoffSubmitter.submit` lines 538–568 (initial request catches `BrainCliError`, which includes `BrainCliTimeout`), `HandoffSubmitter.reconcile` lines 641–652 (no `request_id` returns FAILED without an audit probe), and `ingress/integration/client.py::SezarIntegrationClient.submit` lines 218–236.
- **Evidence:** **TESTED** with both a fake transport and a real NONPROD Brain wrapper that committed the real request and then lost its response.
- **Fake reproduction:**
  `cd /tmp/super-sezar-assessment.Pk9JuP/src && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. /tmp/sezar-final-shim-venv/bin/python -B /tmp/super-sezar-assessment.Pk9JuP/initial_request_timeout_fake.py`
- **Fake observed result:** first status `FAILED`, `BrainCliTimeout`, no request ID; identical retry made `second_governance_request_calls=2`.
- **Real public-API reproduction:**
  `cd /tmp/super-sezar-assessment.Pk9JuP/src && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. /tmp/sezar-final-shim-venv/bin/python -B /tmp/super-sezar-assessment.Pk9JuP/public_initial_request_timeout.py`
- **Real observed result:** first `FAILED`/`NOT_REQUESTED`/no request ID; `reconcile()` also returned `FAILED`/`NOT_REQUESTED`/no request ID; the identical retry produced a second authoritative request while the public outcome remained `FAILED`/`PENDING_APPROVAL` with `awaiting_approval=False`. The audit contained `authoritative_requested_count_for_handoff=2` and `distinct_request_ids=2`.
- **Limitations:** the real probe did not approve or execute either request, so it does not claim duplicate evidence ingestion or duplicate execution. It does prove two authoritative governance requests for one handoff and a broken public recovery state. The fixture request IDs are random and are not compatibility identifiers.

This directly contradicts the documented fail-closed uncertain-outcome rule. Every initial-request timeout must instead produce an unknown/reconciliation-required outcome, preserve enough identity to audit it, and prohibit an identical resubmission until reconciliation proves the authoritative state.

---

## 6. Approval

**Assessment: IMPLEMENTED and TESTED for the independent happy path; shared deployment/journal configuration can permit cross-application approval (F-03).**

`SezarIntegrationClient.approve` delegates to `HandoffSubmitter.approve_request`, using the approver-only client. Brain independently enforces requester self-approval refusal, approver role, grants, freshness, and fingerprint integrity. The two-independent-homes probe exercised pending submission, independent approval, and accepted execution successfully.

### F-03 — Critical under shared deployment/journal configuration: approval lookup is not application-bound

- **Location:** `ingress/handoff/submit.py::HandoffSubmitter.approve_request` lines 463–483 (`find_by_request_id` followed by the configured approver call) and `JsonFileSubmissionRegistry.find_by_request_id`; `ingress/integration/client.py::SezarIntegrationClient.approve`; Brain `Governance.approve` for the underlying identity checks.
- **Evidence:** **TESTED** real NONPROD shared-home/shared-journal probe with different source IDs and different approver principals.
- **Reproduction:**
  `cd /tmp/super-sezar-assessment.Pk9JuP/src && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. /tmp/sezar-final-shim-venv/bin/python -B /tmp/super-sezar-assessment.Pk9JuP/shared_registry_cross_approval.py`
- **Observed result:** application A was `PREPARED,PENDING_APPROVAL`; the configurations had `shared_registry=True`, `different_sources=True`, and `different_approvers=True`; application B approved A's request with `app_b_cross_approval=SUCCESS`, `cross_approval_governance_status=APPROVED`, and `cross_approval_approver=auditor2`. A's durable record was updated to `auditor2`.
- **Limitations:** this exact Brain-side cross-application approval requires a shared Brain home as well as a shared journal. It does not prove that compliant, separate Brain homes permit cross-application approval, and it did not test a raw CLI bypass. The finding is that the SDK permits and cannot detect this unsafe configuration; separate deployment/journal boundaries must be enforced outside or by the SDK.

A related shared-home probe with separate journals showed that application B could read three of application A's audit events, while its public `approve` returned `ValidationError:UNKNOWN_SUBMISSION` because its local journal lacked the record. That local error is not an isolation control. Approval timeout/lost-response behavior was **NOT VERIFIED** and must be included in the next acceptance phase.

---

## 7. Controlled execution

**Assessment: IMPLEMENTED and TESTED for requester-owned, approved execution and execution-timeout reconciliation; no autonomous decision execution is present in the integration path.**

`HandoffSubmitter._execute` writes a `SUBMITTED` state before calling `governance_execute`. Brain `Governance.execute` revalidates the active policy, request owner, approval evidence, fingerprints, and entitlement before dispatching the governed operation. Only the authenticated request owner may execute; the external application does not directly invoke a decision engine.

The focused existing control
`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. /tmp/sezar-final-shim-venv/bin/python -B -m unittest ingress.tests.test_external_integration_readiness.ExternalIntegrationReadinessTests.test_07_reconciliation_handles_uncertain_outcome -v`
passed (`Ran 1 test ... OK`). It simulates a lost response after real execution, verifies that automatic retry is refused, reconciles to `ACCEPTED`, and finds exactly one `EXECUTED` event.

This control does not mitigate F-01: the defect is in the earlier request-creation path. The next phase must test timeouts before and after both `governance_request` and `governance_execute`, plus process interruption and journal loss.

---

## 8. Result verification

**Assessment: IMPLEMENTED for CLI response capture, execution receipts, and audit comparison; independent public receipt/eligibility verification is NOT VERIFIED.**

Brain `Governance.execute` creates an execution receipt fingerprint over request ID, actor, company, operation, request hash, and result. `HandoffSubmitter._execute` records `execution_receipt`, the verbatim `brain_response`, and `ACCEPTED` only for an `EXECUTED` result. The public outcome exposes request ID, handoff ID, submission key, execution receipt, approval, attempts, deduplication, error, Brain response, and update time.

The focused internal end-to-end control
`ingress.tests.test_brain_handoff_integration.ControlledHandoffEndToEndTests.test_01_end_to_end_controlled_handoff_is_accepted_by_real_brain`
passed (`Ran 1 test ... OK`). It verifies the real CLI response, execution receipt, audit receipt, evidence read-back, and `evidence_eligibility=ELIGIBLE` through the internal `BrainCliClient` test harness.

Limitations: the public SDK does not expose an independent receipt-verification function or an evidence-eligibility method. Applications can compare the returned receipt with the audit event, but the assessment did not verify an independent cryptographic receipt-verification workflow through only the public facade.

The synthetic example must require a real `brain.cli/v1` `ok:true` response, `result.status=EXECUTED`, a non-empty receipt, and a matching `EXECUTED` audit event; a local `ACCEPTED` label alone is insufficient.

---

## 9. Audit retrieval

**Assessment: IMPLEMENTED for paginated, company-scoped authoritative audit reads; application-level isolation is deployment-dependent (F-03/F-04).**

`SezarIntegrationClient.read_governance_audit` pages with `after_sequence`, enforces page size/budget, and uses the reconciler principal. Brain `Governance.audit_read` filters by company and returns the integrity-chained events; `verify_audit` checks the chain. `HandoffSubmitter._audit_state` also pages and fails closed when pagination cannot advance.

Two targeted isolation controls are important:

- **Shared Brain home, distinct source IDs and journals:** application B saw three application-A request events (`REQUESTED`, `VALIDATED`, `PENDING_APPROVAL`). Brain audit scope is company/deployment, not source/application.
- **Separate Brain homes and journals:** application A finished `ACCEPTED`; application B saw `0` application-A request events and `None` for A's local submission status. This is the positive evidence for the intended independent-deployment topology.

The separate-homes positive control reused fixture principal names in separate homes; it does not prove distinct-credential rotation or revocation across applications. Audit export, retention, and independent auditor verification remain operational requirements, not capabilities demonstrated by this assessment.

**Requirement:** either enforce one Brain home/deployment and one journal per application, with distinct principals and source namespaces, or add an explicitly authorized application-scope audit design. Do not treat company scope as application isolation.

---

## 10. Outcome recording and learning eligibility

**Assessment: durable local outcome recording is IMPLEMENTED for the submission journal; public learning/eligibility, backup/restore, and managed operational recovery APIs are NOT IMPLEMENTED or NOT VERIFIED as stated below.**

`JsonFileSubmissionRegistry` writes atomically with `fsync`, rename, directory `fsync`, owner-only permissions, and sidecar `flock`; `submission_status` reads that local record. The authoritative Brain audit and execution receipt are separate evidence sources. The ingress and preparer registries are process-local, and losing the submission journal prevents `approve_request`/`reconcile` from finding the existing request by request ID. Brain content addressing can prevent duplicate evidence in some cases, but it does not preserve the same governance request ID or reconstruct the local lifecycle; the existing internal test `test_07_brain_content_addressing_blocks_duplicate_evidence_without_registry` documents that behavior and was inspected, not rerun as a full suite.

### F-07 — Operational/API boundary: public learning, evidence-eligibility, backup/restore, and rotation methods are absent

- **Location:** `ingress/integration/client.py::SezarIntegrationClient` public methods; Brain `rc3/independent/store.py::Brain.backup` and `rc3/independent/__main__.py` `backup`/learning dispatch; `ingress/handoff/submit.py::JsonFileSubmissionRegistry`.
- **Evidence:** source inspection and public-surface introspection (`public_client_methods=approve,initialize,provision_governance,read_governance_audit,reconcile,submission_status,submit`; `evidence_eligibility=False`, `learning=False`, `learning_proposal_read=False`, `backup=False`, `restore=False`). The internal Brain evidence-eligibility control in §8 passed.
- **Status:** **NOT IMPLEMENTED** at the public SDK boundary for those named methods; Brain backup/eligibility/learning source paths are **IMPLEMENTED** only to the extent of static inspection. Current backup/restore, hybrid transport, managed rotation/revocation, and learning-lifecycle behavior are **NOT VERIFIED**.
- **Limitations:** this is not a claim that Brain lacks backup, evidence-eligibility, or learning capabilities. It is a claim that an external application cannot obtain them through the accepted public SDK facade without bypassing the contract.

Brain `Brain.backup` is auditor-only, writes a private SQLite backup with database verification, and is dispatched by the official CLI. No explicit restore operation or public SDK backup/restore workflow was verified. On-premises/offline local CLI operation is supported by the local subprocess design and was exercised in NONPROD; remote/hybrid application-to-Brain transport is not implemented by this SDK and must not be inferred from unrelated Brain trust transport code.

### Cross-cutting assessment

| Topic | Assessment at the assessed commit |
|---|---|
| Multi-application isolation | Possible only with independent Brain homes/deployments, separate journals, distinct source/application namespaces, and distinct principals. Shared home/journal configurations are unsafe (F-03/F-04); company scope alone is insufficient. |
| Credential custody | Runtime requester/approver separation and Brain self-approval checks are implemented. Setup uses a combined author/approver client; token mode enforcement and managed rotation/revocation remain gaps. |
| Per-application configuration | Strict v1 configuration is implemented; cross-client path/identity isolation is not validated. |
| Provisioning/rotation | Local initialization and four-eyes provisioning were tested. Rotation is fail-closed on stale hashes but requires reload/recreate; no complete managed rotation/revocation workflow was verified. |
| On-premises/offline/hybrid | Local/offline CLI operation is implemented and tested in NONPROD. Remote/hybrid transport is not implemented or verified by the public SDK. |
| Backup/recovery | Brain has a source-level auditor backup operation; public SDK backup/restore is absent. Durable submission journaling does not make ingress/preparer state or lost-journal recovery complete. |
| Compatibility and SDK upgrades | SDK contract `sezar.integration/v1`, package version 1.0.0, and semver rules are documented; unknown config keys fail closed. Only the current temporary runtime environment was exercised; cross-version Brain/SDK compatibility and upgrade negotiation are not verified. |
| Failure recovery | Execution-timeout reconciliation passed its focused control. Initial-request timeout (F-01) and restart identity (F-02) are blocking defects. |

### Verdict

**NOT READY — CRITICAL GAPS**

The ordinary single-application happy path and the separate-Brain-home positive control work in NONPROD, but they do not offset the reproducible initial-request duplicate/resubmission defect (F-01), restart idempotency violation (F-02), and unsafe shared deployment/journal isolation behavior (F-03/F-04). This is not a production-readiness claim or production authorization.

### Smallest justified next phase

**Phase N0 — NONPROD critical-gap remediation and a two-application synthetic acceptance fixture only.** No production deployment and no UI, ERP/CRM/accounting/transaction system, Gateway, central shared Brain, or autonomous decision execution.

The smallest useful scope is to close F-01 and F-02, enforce or explicitly validate the deployment/journal isolation boundary for F-03/F-04, and prove the minimal public-SDK example below with focused tests. Signed-source support, managed rotation/revocation, hybrid transport, backup/restore automation, and learning APIs must remain explicitly deferred unless separately required and authorized; they must not be silently claimed as complete.

### Requirements and acceptance criteria for the minimal synthetic public-SDK example

**Required example shape:** a synthetic Python caller using only `sezar.integration`, with two independent application configurations (for example distribution/sales and inventory or finance/receivables). Each has its own Brain home/runtime path, source ID, company/profile/owner policy, registry path, requester/approver/reconciler principals and tokens, and setup identities. Use unsigned CSV profiles initially; do not implement the example or any replacement in this assessment.

**Acceptance criteria:**

1. **Public boundary:** the caller imports no Brain internals, opens no Brain database, constructs no `brain.cli/v1` request by hand, and creates no UI, Gateway, or autonomous decision path.
2. **Configuration/isolation:** all per-application paths, source IDs, and principals are distinct; an unsafe shared-home/shared-journal combination is rejected by configuration or prevented by an explicit deployment acceptance control. Application B cannot read, approve, or change application A's submission/audit state.
3. **Initialization/provisioning:** each independent Brain home initializes and provisions through the official CLI; active policy/version and grant evidence are recorded, with independent setup author and approver.
4. **Submission:** valid synthetic batches produce a real `brain.cli/v1` request response and request ID; invalid company/source/schema input creates no governance request.
5. **Approval:** before approval there is no execution; requester self-approval is refused; the independent approver succeeds and the approval identity is recorded.
6. **Execution/results:** execution is requester-owned and approved; `ACCEPTED` requires an `EXECUTED` Brain response and receipt, with a matching authoritative audit event.
7. **Retry/restart:** identical retries are deduplicated without new Brain effects; changed bytes under the same source/batch after client reconstruction are rejected rather than receiving a new handoff/submission identity; lost-journal recovery follows an explicit audited procedure.
8. **Failure injection:** timeouts before and after `governance_request`, lost approval responses, and timeouts after `governance_execute` never permit blind retry. Reconciliation finds the authoritative state, preserves identity, and produces no duplicate governance request or execution. The existing execution-timeout control remains passing.
9. **Credentials/audit:** token files are owner-only, stale-token rotation fails closed, old sessions are retired through a tested runbook, and audit pagination/integrity and independent application isolation are verified.
10. **Explicit deferrals:** signed-source mode, managed revocation, hybrid transport, backup/restore automation, and learning eligibility are either accepted by separate tests or recorded as out of scope. In particular, the example must not claim learning eligibility merely because evidence ingestion returned `ELIGIBLE` in the internal Brain test.
11. **Compatibility record:** the exact SDK package/contract, Brain runtime, Python, SQLite, and required Brain dependencies are recorded; no untested cross-version upgrade claim is made.

The next phase is acceptable only when the blocking criteria 1–9 pass in the synthetic NONPROD fixture and criteria 10–11 have explicit, evidence-backed scope statements.
