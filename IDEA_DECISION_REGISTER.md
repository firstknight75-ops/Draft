# Idea & Decision Register

**Register status:** Initial structure; entries require source-document reconciliation.  
**Rule:** Never delete rejected, deferred, superseded, or unresolved ideas. Append decisions; do not rewrite history.

## Decision states
- PROPOSED — awaiting owner decision.
- ACCEPTED — explicitly approved; cite the decision source.
- REJECTED — declined; preserve rationale.
- DEFERRED — intentionally postponed; record trigger/revisit condition.
- SUPERSEDED — replaced by a later decision; link both records.
- UNRESOLVED — conflicting or insufficient evidence.

## Initial decision anchors

| ID | Subject | Current recorded direction | State | Evidence / source reconciliation |
|---|---|---|---|---|
| PROD-001 | Product identity | SUPER SEZAR — The Executive Management Intelligence System / العقل الإداري التنفيذي للشركة | ACCEPTED — do not reopen in routine engineering | Link the canonical product-definition record and decision history |
| PROD-002 | Core lifecycle | DATA → UNDERSTANDING → ANALYSIS → ISSUE → DECISION → RESPONSIBILITY → EXECUTION → OUTCOME → LEARNING | ACCEPTED | Link lifecycle specification and domain contracts |
| ARCH-001 | Brain/application separation | Build and verify Brain independently; integrate through stable contracts with multiple applications | ACCEPTED direction | Link architecture specification and API/CLI contracts |
| ARCH-002 | Deployment/data boundary | Client on-premise deployment; customer data remains under customer control | ACCEPTED direction | Link deployment, security and licensing specifications |
| ARCH-003 | Core reasoning approach | Deterministic calculation, explicit rules/knowledge and auditable decision logic; AI is not the core decision authority | ACCEPTED direction | Link current Brain architecture decision; reconcile any older AI proposals as historical/superseded, not delete |
| SCOPE-001 | Product category boundary | Not an ERP, CRM, or BI dashboard | ACCEPTED | Link product boundary decision |
| GOV-001 | Permanent branches | `dev`, `verify`, `main` with one-way promotion | ACCEPTED policy v1.0 on `verify`; technical enforcement pending | `BRANCHING.md`, PR #12, `ACCEPTANCE_LOG.md` |
| GOV-002 | Unified operating model | Policy v1.1 proposal | PROPOSED | PR #14; do not treat as adopted until merged by owner-approved process |

## Entry template

### [DECISION-ID] — [Short title]
- **Origin / date:**
- **Problem or opportunity:**
- **Proposal:**
- **Alternatives considered:**
- **Decision:** PROPOSED / ACCEPTED / REJECTED / DEFERRED / SUPERSEDED / UNRESOLVED
- **Rationale and trade-offs:**
- **Owner / approval evidence:**
- **Affected requirements, engines, contracts and branches:**
- **Risks / dependencies:**
- **Supersedes / superseded by:**
- **Revisit trigger (if deferred):**
- **Canonical source links:**

Do not promote the initial anchors to stronger approval status without locating and linking their authoritative records. If a conflict is found, add an UNRESOLVED entry rather than silently reconciling it.
