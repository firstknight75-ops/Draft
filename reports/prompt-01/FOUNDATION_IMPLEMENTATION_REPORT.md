# Foundation implementation

Scope: corrected v0.9 existing runtime. No schema, dependency, golden file, contract version, customer data, historical archive or application UI changes.

1. Coalesce equivalent cross-batch evidence within the same authority-receipt scope. An exact replay preserves the original ID and event history. When numeric/string formatting or source mapping changes without changing the canonical observation, the new submission gets a deterministic reconciliation ID and separate audit row and optional response notice. It returns the verified original admitted body. Replaying that submission does not create another audit event. Separate signed receipts are deliberately retained, with their own provenance.
2. Add current-evidence conflict eligibility for performance and forecast. A chosen evidence record cited by an unresolved prior-batch ingestion conflict causes an explicit error. The old analyzed result remains available as a historical version. Other products remain eligible.
3. Add three regression tests that fail against the frozen source and exercise the two corrections after applying the changes.

Existing per-batch duplicate/quality and signed admission machinery reused. Serialized SQLite writer transaction protects admission and duplicate journaling. Changes preserve original archives and source references in main. The unchanged `SHA256SUMS` embedded in the v0.9 subtree is the **original archive inventory**, whose runtime hashes are expected to differ for modified branch files. Use `CHANGE_MANIFEST_SHA256.txt` to verify engineering deltas, not to authenticate or replace any release.

Known limits: no explicit conflict-resolution action, no automatic correction/substitution, no retroactive duplicate rewrite, and no conflict-eligibility coverage asserted for all other consumers. Repeated identical conflicts remain historically useful event records. No service API, portable licensing, release signing or deployment enforcement was implemented.
