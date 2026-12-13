# 02I-R — Exact input integrity

Starting commit de29cac50d9e4eba819c6841cb695df4397c7425; its parent is
3c759a7bdf0f5924c2a6ee9a76edc61c623bef4f. The dedicated branch started
from a clean checkout. Runtime schema remains v10; no migration or
production configuration change. Independent review remains pending.

## Defect and model

The red audit case calculated an affected performance snapshot with the
authorized replacement and an unrelated input. The original implementation
accepted it because scope removed evidence references and the lineage check
required presence of replacement evidence only. See logs/before.log.

Request creation verifies the immutable original calculation content ID.
It journals the company, correction, original object, normalized calculation
structure, evidence references at typed JSON paths, predecessor/replacement
relationship, exact substitutions and canonical SHA-256 fingerprint.
Forecast manifests include ordered training evidence and 02H forecast scope.
Only the authorized paths can change. The existing performance route
canonically sorts its top-level evidence collection; other collections retain
their order and nesting. Duplicate/ambiguous substitutions and calculations
without a directly expressible predecessor manifest fail closed.

Illustration: original alternatives A [E1,E2] and B [E1] become exactly
A [R1,E2] and B [R1]. A [R1,E2,E4], A [E2,R1], or moving E2 into B fails.
Generation checks the expected inputs before attesting. Receipt recording
checks again, requires the manifest fingerprint in the matching latest
generation event, and retains the existing lineage, scope and eligibility
checks. Wrong-input standalone calculations can still return their own
snapshot; they cannot attest or record a recalculation for this request.

Old successful receipts remain replayable via the unchanged idempotency
path. Pending legacy requests require reissuance and actual recomputation
even when the immutable content ID repeats. There is no retroactive binding.

## Concurrency, rollback and test evidence

See ADVERSARIAL_INPUT_MATRIX.csv and logs/. SQLite immediate writer
transactions serialize registration and generations. Tests race conflicting
manifests and duplicate calculations, verify one successful simultaneous
registration, and rerun writer ordering from 02I. Failure injection covers
request manifest, comparison, generation, receipt write, and deferred
constraint failure at commit. The last case reproduced a baseline open
transaction; db.py now places COMMIT inside the existing rollback handler.

The new suite uses public calculation and review APIs. Its legacy fixture
writes one legacy-format journal event in a temporary database. The public-route tests also reject a different replacement at every slot.
No historical archive or production deployment compatibility is claimed.

## Change inventory

- reconciliation.py: journal manifest and exact input/attestation validation.
- db.py: rollback on failure in COMMIT.
- test_02i_r_exact_inputs.py: adversarial and persistence tests.
- SHA256SUMS: rehash modified files and include the new test.
- Existing 02E/02G generators refresh their deterministic evidence.
- Existing CI workflow: add the dedicated remediation branch.
- This report, matrix, results, reproduction commands and captured logs.

The commit containing the runtime changes and its CI receipt are identified
in the delivery. See VALIDATION_RESULTS.json for local results. Gate A OPEN,
production LOCKED, Model A NOT_VERIFIED, historical compatibility
NOT_TESTED, Prompt 03 BLOCKED.
