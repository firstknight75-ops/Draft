# Prompt 02F — Recommendation Idempotency Closure

## Disposition

**IMPLEMENTED — CI VERIFIED — REVIEW REQUIRED BEFORE MERGE**

The duplicate successful `Brain.recommend` behavior is addressed for callers that supply an `idempotency_key`. The key is optional to preserve compatibility with existing callers; calls that omit it retain the previous behavior and may create distinct decisions.

## Contract delivered

- Optional `idempotency_key`: nonblank string, maximum 128 characters.
- Scope: authenticated actor + evidence company + caller key.
- Stored value: cryptographic digest of the key; the raw key is not persisted.
- Request fingerprint binds the key to `recommend`, evidence ID, and evidence kind.
- Same key + same request: return the original decision ID, checksum, and trace; do not create another decision or audit event.
- Same key + different request: reject before writes.
- Replay remains stable if the evidence later becomes conflicted; it returns the original historical receipt and does not authorize a new execution.
- Receipt is immutable and checked against both the stored decision checksum and the hash-linked journal event.
- Decision, recommendation audit event, and request receipt are committed in one SQLite write transaction.
- Separate Brain instances are covered by a concurrent duplicate-request test.
- Schema 9 upgrades additively to schema 10.

## Files changed

- `runtime/rc3/independent/store.py`
- `runtime/rc3/independent/schema_v10.sql`
- `runtime/tests/test_02f_recommendation_idempotency.py`
- Schema-version expectations in existing runtime and verification tests.
- `README.md`, `COMPLETION_REPORT.md`, `docs/OPERATING_V09.md`, and new `docs/RECOMMENDATION_IDEMPOTENCY.md`.
- `SHA256SUMS`: updated changed files, added new files, and reconciled ten previously stale entries.
- 02E operational inventory regenerated to reflect current source locations.

## Verification

Workflow: [02E Evidence Persistence Validation — run 15](https://github.com/firstknight75-ops/Draft/actions/runs/49124062984)

Validated source commit: `fc770417f0a1bd9769879d9fc60201521a6da025`.

- Full runtime suite: **115/115 passed** (91.922 seconds).
- CSV persistence regression: **5/5 passed**.
- Deterministic CLI verification scripts: **3/3 passed** (`verify_forecast_cli.py`, `verify_signed_source_cli.py`, `verify_workflow_cli.py`).
- Committed 02E evidence pre-check: **PASS**.
- Evidence generation and subsequent `evidence.py --check`: **PASS**.
- Both required CSV artifacts: **present and non-empty**.
- Package `SHA256SUMS`: **all 95 manifest entries verified**.
- Workflow result: **SUCCESS**.

The merge commit `cdfae13613e070a00257c2602d72d637d7f91b7d` has the same validated tree as the tested source commit; it adds the updated 02E branch as the first parent for a clean stacked review.

## Remaining limitations

1. Idempotency is caller-keyed. Integrating clients must generate one stable key per logical request and reuse it after timeout or ambiguous transport failure. Calls without a key intentionally preserve legacy non-idempotent behavior.
2. Historical compatibility remains **NOT_TESTED** because authorized original databases are unavailable.
3. Model A acceptance across two independent deployments remains **NOT_VERIFIED**.
4. The 02E matrix remains at 59 PASS, 599 NOT_TESTED, and 40 N/A across 658 applicable combinations. The 02E inventory remains a partial candidate inventory, not proof of complete operational entry-point coverage.
5. Independent review remains pending.

This work does not close Gate A, authorize production, or unblock Prompt 03.

**Current status: recommendation idempotency implemented and CI-verified; overall Brain acceptance remains partial. Gate A OPEN. Production LOCKED. Prompt 03 BLOCKED.**
