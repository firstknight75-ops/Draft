# Demonstrated defects

## 02B-01 — Unsigned inventory admitted into a strict workflow draft

The new test drives DecisionWorkflow.apply with action draft against the
published 02A runtime materialization. Before the change, it received a draft
instead of PermissionError under require_signed_evidence. See workflow-before.log.
The existing source-authorization gate is now applied after evidence and company
validation, before the workflow insert, event receipt, and journal write.
The same test then checks an unchanged workflow/event/decision/review/snapshot
state, an unchanged audit checkpoint, and admission of unrelated signed inventory
through the same strict Brain. The fixture uses a temporary Ed25519 issuer;
it makes no claim about a live publisher. See focused.log.

This change is confined to the draft entry point. No migration, schema change,
historical rewrite, or production deployment was part of the fix.
