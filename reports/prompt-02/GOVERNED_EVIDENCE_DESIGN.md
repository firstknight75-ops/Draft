# Prompt 02 governed evidence

Base: `c0ff7e2948e5dbe07612b88ff94eb67aa6ba6f5f`, tree `1dfd95a2201d6a9ec1047b547ca49445ba44c795`, parent `ad444cd3378f4f349fbf699ef21a98f5937bed99`. The recovered corrected-v0.9 archive SHA-256 is `9b433ae55128a6700393f338b6f3f2c86ae4feddd5eef8a22a97f7cee86a2993`. After applying the four Prompt 01 files, all 93 subtree Git blobs matched the exact remote commit. The local recovery commit served only to track edits. The final branch starts from the exact remote base. The previously interrupted session's claims are not used as delivery verification.

- Contradictory valid submissions retain candidate body, source, raw digest, field lineage, original evidence IDs and signed export reference when present. Exact replay does not duplicate the governed submission. A new candidate can extend an open conflict; a distinctly new submission after closure creates a new episode. An as-yet unadmitted identity with open competing submissions stays staged.
- `DETECTED → UNDER_REVIEW → RESOLVED / REJECTED / WITHDRAWN / SUPERSEDED`. An operator submits, a reviewer records the reviewed set, and an independent auditor records the explicit disposition with approval reference and rationale. Added submissions make an older review stale. IDs, expected revisions and request digests protect replay. Terminal states are not reopened.
- An approved precedence policy records an explicit issuer order per company and kind. An independently authorized resolver explicitly selects the policy and a ranked signed candidate. No timestamp, filename or declared unsigned label confers priority. The reference to external approval is recorded, and determining business truth remains the authorized actor's responsibility.
- Supersession creates a new immutable evidence ID. Withdrawal retains the original but removes current eligibility at the specified effective time. Recorded and effective cutoffs are distinct. Re-admission after withdrawal is staged and cannot predate the recorded retirement. Future-effective scheduling is outside this contract. Existing earlier events can retain second-granularity timestamps.
- Correction, admitted replacement, request receipt, journal chain and impact records commit in the same transaction. No SQLite migration was required. Reconciliation requires a company-bound audited schema v9. Legacy conflict reports can be adjudicated without inventing missing candidate bodies. Existing SQLite schemas and archive manifests remain unchanged.
- Current and historical reads have separate paths. Existing CLI capabilities are retained, with new `evidence_*` commands and historical `forecast_read`. Eligibility supplies temporal/adjudication status; source-authority verification remains an additional check where required by current consumers. Historical trusted-issuer registries are not independently time-versioned.
- Impact traverses exact known IDs in the existing persisted tables. It preserves old outputs, flags recalculation, distinguishes human decision reconsideration and retains execution history. Retain/reject records a disposition-only assessment. A reviewer can request recalculation, acknowledge, or record a scoped new output that consumes the replacement. No automatic recalculation, reversal, dispatch or update of historic outcomes. Traversal is conservative for opaque ID reuse and cannot cover transient CLI results or external app state. Benchmarking at production scale remains open.

New typed definitions are in `contracts/brain.reconciliation.v1.schema.json`; CLI continues at v1 with additive operations. Operational entitlements must authorize new command names under previously configured policy. No external service, package, user interface, cross-instance storage or synchronization was introduced. Gate A and Model A deployment acceptance are outside these local results.

## Follow-up — forecast recalculation scope

A recalculation receipt must preserve the original forecast's ordered forecast
dates as well as the existing subject, series kind, training end, window and
model. The scoped replacement must still use the authorized replacement
evidence. A forecast at a different horizon remains a valid distinct output,
but is ineligible as the recorded replacement for that impact request. Scope
validation happens before the two audit events are appended in the same
transaction. Existing evidence and forecasts are not mutated. No migration
or contract version change is required.

This document is the authoritative correction specification, temporal model
and impact dependency design. The separate authority CSV maps responsibilities
to operations. `CONSUMER_ELIGIBILITY_MATRIX.csv` retains the existing consumer
inventory. `VERIFICATION_REPORT.md` carries the implementation, compatibility,
cross-consumer and replay results.
