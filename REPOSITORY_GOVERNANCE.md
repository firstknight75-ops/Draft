# SUPER SEZAR BRAIN — Repository Governance & Delivery Operating Model

**Policy:** 1.1 (proposed for review on `dev`)  
**Repository:** `firstknight75-ops/Draft`  
**Operating mode:** NONPROD only  
**Supersedes:** No prior decision. This document consolidates and supplements `BRANCHING.md` v1.0, `ACCEPTANCE_LOG.md`, and the product/technical decisions already recorded in the repository.

## 1. Purpose and governing principle

This document is the single navigation point for development flow, decision preservation, workstream status, verification boundaries, and branch cleanup. It does not silently replace detailed specifications, ADRs, test plans, acceptance records, or historical evidence. Those remain authoritative in their own domains and are linked from the relevant registers.

**No-loss rule:** no idea, requirement, decision, rejected alternative, risk, test case, defect, migration note, or historical implementation may be discarded merely because it is not in the current implementation branch. Every material item must be (a) linked to an authoritative record, (b) migrated with provenance, or (c) explicitly dispositioned with rationale and owner approval.

## 2. Product boundary — fixed

Product identity remains **SUPER SEZAR — The Executive Management Intelligence System / العقل الإداري التنفيذي للشركة**. Its core operating loop is:

`DATA → UNDERSTANDING → ANALYSIS → ISSUE → DECISION → RESPONSIBILITY → EXECUTION → OUTCOME → LEARNING`

The Brain is developed independently of application presentation. It is not an ERP, CRM, or BI dashboard. Do not reopen the closed product identity/scope decisions through routine implementation PRs. Any proposed change to a closed product decision requires a separate owner-approved decision record.

## 3. Permanent branches and flow

| Branch | Sole role | Allowed direction |
|---|---|---|
| `dev` | Active development and integration | Work branches → `dev` |
| `verify` | Independent verification of an immutable candidate | `dev` → `verify` |
| `main` | Accepted stable baseline | `verify` → `main`, with explicit owner approval |

Normal flow: `work/* → dev → verify → main`.

- Work branches are short-lived and created from current `dev`.
- A work branch must have one coherent objective and a traceable PR.
- `verify` is not a development branch. Verification findings return to `dev`; fixes are not committed directly to `verify`.
- `main` is not a deployment authorization.
- No direct promotion from a legacy/topic branch to `verify` or `main`.
- PR-source restrictions and branch protection must be technically enforced and read back. Until enforcement is proven, treat the policy as documented but not technically enforced.
- Existing PR #13 remains a separate migration candidate; do not mix it into this governance PR or merge it automatically.

The detailed rules in `BRANCHING.md` v1.0 remain in force unless formally revised.

## 4. Delivery stages and exit gates

The project is managed by stage gates, not by commit count or file count.

| Stage | Work | Exit evidence |
|---|---|---|
| A — Source & dependency baseline | Identify source of truth, provenance, dependency inventory, branch lineage, licences and runtime prerequisites | Reconciled source map; no unexplained competing baseline; dependencies/licences recorded |
| B — Data understanding & reconciliation | Data identity, source authority, mapping, duplicates, conflicts, time/value semantics and lineage | Deterministic, auditable reconciliation contracts and negative-case coverage |
| C — Contracts & control boundaries | Event, API/CLI, ownership, authorization, evidence, transaction and audit contracts | Versioned contracts, handler semantics, tenant/security boundaries and compatibility rules |
| D — Component/dependency approval | Review component suitability, licensing, security, deployment and operational prerequisites | Explicit decisions and recorded approvals; unresolved items remain blockers |
| E — Brain completion | Complete required engines and end-to-end decision/execution/learning lifecycle | Requirements-to-engine traceability; all mandatory capabilities implemented; no UI/application-layer scope creep |
| F — Independent verification | Execute authorized test suites, adversarial cases, migration/compatibility/security checks | Reproducible evidence against fixed SHA; independent review; all blockers dispositioned |
| G — Unified Brain release | Package and identify the accepted Brain build | Immutable version/tag, manifest, release notes, acceptance record and reproducible package |
| H — Multi-application integration | Integrate the same Brain through stable contracts with separate applications | At least two integration proofs, tenant/security isolation, compatibility and failure/recovery evidence |

A stage may be marked COMPLETE only when its exit evidence is linked and reviewed. Otherwise use IN_PROGRESS, BLOCKED, or NOT_STARTED. Never infer stage completion from a partial implementation.

## 5. Brain workstreams

Implementation is decomposed by capability, not by arbitrary branch naming. Maintain a workstream register with owner, scope, dependencies, source paths, requirement IDs, tests authored, tests run, evidence, status and blockers.

Required capability families to track explicitly:
1. Data ingestion, source authority, validation, mapping and reconciliation.
2. Context, entity identity, temporal/value semantics and knowledge representation.
3. Detection, performance understanding, causal analysis and issue formation.
4. Forecasting, scenarios, uncertainty and deviation monitoring.
5. Decision quality, MCDA, strategic alignment, conflicts, dependencies, priorities and opportunity cost.
6. Decision portfolio and resource/capacity scheduling.
7. Governance, approvals, accountability, responsibility and execution workflow.
8. Execution adapters, transactional outbox, receipts, retries, recovery and external consumer contract.
9. Outcome measurement, independent verification, learning, policy adoption and rollback.
10. Evidence, explainability, confidence/data sufficiency, audit and tamper-evident records.
11. API/CLI contracts, security, licensing, on-prem deployment, packaging and operations.

This list is a tracking taxonomy, not permission to invent scope. Each capability must trace to the existing approved product requirements and detailed specifications. Preserve existing engine identifiers (including E1–E8 where already used) and map them to this taxonomy rather than renaming them casually.

## 6. Idea, requirement and decision preservation

Use these durable records:
- `IDEA_DECISION_REGISTER.md`: proposals, accepted/rejected decisions, rationale, alternatives, owner and date.
- `REQUIREMENTS_TRACEABILITY.md`: requirement ID → source decision/spec → engine/module → contract → tests → acceptance evidence.
- `WORKSTREAM_STATUS.md`: current status, dependencies, blockers and next concrete action for each capability family.
- `ACCEPTANCE_LOG.md`: immutable candidate acceptance and promotion records.
- `LEGACY_BRANCH_INVENTORY.md` plus dated current snapshots: historical refs and their disposition.
- Detailed domain docs and ADRs remain authoritative for their specific technical subject.

Rules:
1. Do not replace a detailed record with a short summary.
2. Every implementation PR links affected requirement/decision IDs.
3. Every new idea is captured before it is accepted, rejected, deferred or superseded.
4. Rejected ideas remain recorded with rationale; do not delete them.
5. Superseding a decision creates a new record and links the prior one.
6. Contradictions are raised as explicit decision items; do not silently choose one source.
7. A PR description and a conversation are not permanent requirements records until captured in the repository.

## 7. Change and review protocol

Every PR must state:
- objective and non-goals;
- requirement/decision IDs;
- affected engines, contracts, schemas and persisted records;
- dependencies and ordering constraints;
- authorization, tenant isolation, evidence and audit implications;
- deterministic behavior, units, time windows and value basis;
- migration, rollback, replay and legacy compatibility;
- tests authored versus tests executed;
- known limitations, unresolved decisions and evidence links.

Prefer small, reviewable PRs. Do not combine unrelated engine changes. Generated artifacts are updated only after source inputs are settled and the owner authorizes generation where required.

## 8. Verification and execution authorization

The standing owner instruction remains: **do not run tests, CI, generators, migrations, or `--check` unless the owner explicitly authorizes execution.** Authoring tests and documenting expected results is permitted.

Report these states separately:
- SOURCE_IMPLEMENTED
- TESTS_AUTHORED_NOT_RUN
- TESTS_RUN_PASS / TESTS_RUN_FAIL
- INDEPENDENT_ACCEPTANCE_PASS / FAIL / PENDING
- RELEASED / NOT_RELEASED

No claim of pass, acceptance, production readiness, or exact-once delivery without corresponding evidence. `NOT_RUN` is never a pass.

## 9. Migration and branch preservation

All legacy branches remain preserved until the complete migration protocol is satisfied:
1. refresh the branch and PR inventory;
2. record each branch's exact head SHA and open/closed/merged PR relationships;
3. compare every branch with the selected `dev` baseline and inspect unique commits and material file changes;
4. classify each unique change as integrated, superseded with rationale, intentionally retained as historical, or unresolved;
5. identify stacked PR dependencies and resolve them without losing provenance;
6. create immutable backup tags/refs for every branch approved for retirement and verify each tag resolves to the exact recorded SHA;
7. review the complete cleanup batch and obtain owner approval;
8. only then remove redundant branch refs; preserve inventory, tags and PR history.

GitHub does not provide a per-branch "archive" state. In this repository, archival means preserving the exact commit with a verified immutable tag/ref and retaining the migration record before deleting the redundant branch ref. Do not delete any branch in the current migration batch yet.

## 10. Current known repository state (2026-12-16 snapshot)

- Permanent branch names `dev`, `verify`, and `main` exist.
- The three branches are not protected at the latest branch-list read (`protected=false` for each).
- PR #12 (governance policy v1.0) is merged from `dev` to `verify`; it adopted the governance documents on `verify`, not the product baseline on `main`.
- PR #13 (02E–02I reconciliation) remains OPEN / DRAFT from `migration/02e-02i-reconciliation` to `dev`; it is not merged.
- PRs #6–#10 remain OPEN / DRAFT as a stacked historical chain. Their branches must not be removed or independently merged without reconciliation.
- PR #11 is closed without merge; its branch `brain-only/completion` remains present and requires disposition.
- 28 branches were visible in the 2026-12-16 inventory snapshot. See `BRANCH_INVENTORY_CURRENT.md`.
- Branch cleanup is NOT AUTHORIZED / NOT PERFORMED. No branch has been deleted or archived by this change.

This snapshot is informational and must be refreshed before any promotion or cleanup action.

## 11. Current operating priorities

1. Complete governance documentation and reconcile policy records across `dev` and `verify`.
2. Preserve and reconcile the open Prompt 02F–02I stacked PR history against the current UIA development line; PR #13 is the active reviewed migration candidate.
3. Continue the Outbox concurrency/filesystem/consumer-receipt review and close the complete execution lifecycle.
4. Reconcile the remaining Brain capability requirements against the actual source and record exact gaps before expanding implementation.
5. Complete implementation before requesting test execution and independent acceptance.
6. Promote only through `dev → verify → main` after evidence and explicit approval.

## 12. Policy change control

This document is proposed as policy v1.1 on a dedicated governance branch. It becomes effective on `dev` only after its PR is reviewed and merged. Changes to permanent branch roles, promotion direction, product identity, acceptance authority or no-loss rules require explicit owner approval and a recorded revision.
