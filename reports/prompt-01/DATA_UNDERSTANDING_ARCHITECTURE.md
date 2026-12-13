# Data understanding and provenance

The existing intake normalizes format using explicit field mapping and checks missing, unknown, invalid, stale, and same-batch duplicate/conflicting identity. A source declaration is a label; only the signed export route verifies a configured issuer and the submitted body digest, and neither verifies business truth.

## Lineage and maturity

For each admitted observation: input kind and field mapping → declared source/physical row/column and raw row digest → normalized fields and date/cutoff → admitted content hash and optional signed export ID → audited ingestion → consuming versioned snapshot/evidence IDs → approval, execution, measurement and learning histories where present. A coalesced submission retains its own field lineage and digest in its audit event and optional response notice, pointing to the existing admitted ID. It does not overwrite earlier provenance. A rejected conflicting submission reports a conflict snapshot where company/schema support it, and its prior evidence IDs are already logged.

`VALIDATED` means structural admission. `INSUFFICIENT` explicitly excludes rows from admission. Signed provenance and business truth are separate, as are validated input, scenario/forecast maturity, approval and observed result. No AI or confidence score overrides missing evidence. Current performance and forecast selection can reject an unresolved cross-batch conflict associated with the chosen input in the instance journal. A failed run has no new analytical snapshot/model; historical replay continues through the pinned record.

A single continuously enforced lineage/impact model for all engines remains incomplete. Outstanding: typed entity registry and alias mapping, source priority, temporal supersession, auditable conflict closure, impact measurement across all consumers, retrospective duplicate consolidation if needed, and explicit source confidence/maturity contract. Do not overwrite archival observations to resolve corrections.
