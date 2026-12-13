# General lifecycle implementation inventory

| Component | Source | Durable data |
|---|---|---|
| Data intake, signed evidence and unresolved conflicts | `runtime/rc3/independent/store.py`, `authority.py`, `intelligence.py` | Existing `evidence`, `signed_exports` and `intelligence_snapshots`; unresolved input conflicts become reviewable analytical snapshots without admitting rejected records as facts. |
| Issues and governed decisions | `runtime/rc3/independent/management.py`, `store.py` | `management_issues` references `intelligence_snapshots`. `general_decision_revisions` references existing `decisions` on one side and issue on the other. General trace references proposal, source and strategy; legacy trace formats remain readable. |
| Approval, assignment and exchange | `runtime/rc3/independent/management.py`, `execution_adapter.py` | `general_artifacts`, `management_execution`, immutable files in execution-outbox. Pinned executor and distinct observer signatures, expiry and chronology, request/decision binding, external reference matching. |
| Outcome and advisory knowledge | `runtime/rc3/independent/management.py` | `general_artifacts`, `active_issue_lessons`. Frozen measurement target and distinct values, closed-result proposal, review, versioned publish, rollback and pinned issue adoption. |
| Queue and replay | `runtime/rc3/independent/governance_queue.py`, `management.py`, `store.py` | `governance_events` with company, actor, sequence, revision, parent, hash, attempts and result. Existing append-only local journal. |
| Versioning | `runtime/rc3/independent/schema_v8.sql`, `contracts/brain.management.v1.schema.json`, `contracts/brain.cli.v1.schema.json` | Additive schema migration. JSON schemas for snapshot, issue, proposal, revision, approval, responsibility, request, receipt, outcome, learning and governance command/event. |

The file adapter does not dispatch to a live ERP on its own. A crash between
publishing a file and committing its DB dispatch state may leave a visible
envelope while the state is pending. Retrying publishes the same identifier and
bytes, or detects a conflicting file. A deployment must deduplicate downstream
actions by request ID and reconcile expired, partially processed exchanges.

The queue is an explicit auditor-driven local worker on a single SQLite
instance, with no wall-clock backoff or cluster authority. Its durable
sequencing governs general management stages. Legacy workflow events still
use their original queue. The exercise does not implement a generic distributed
event bus or automatic observation-driven issue triggering.
