# Recommendation request idempotency — schema 18

## Purpose

Prevent duplicate recommendation decisions when a caller retries the same request after a timeout, connection loss, or uncertain response.

## Request contract

The `recommend` operation accepts optional `idempotency_key`:
- string, nonblank after trimming, maximum 128 characters;
- scoped by authenticated actor and the company attached to the evidence;
- request fingerprint binds operation, evidence ID, and evidence kind;
- the key is not a substitute for authorization or evidence validation.

## Semantics

1. A request without a key preserves legacy behavior.
2. The first valid keyed request creates one decision, one recommendation journal event, and one immutable request receipt in the same SQLite transaction.
3. Repeating the same key for the same actor, company, evidence ID, and kind returns the original decision receipt.
4. Reusing the key for a different evidence ID or kind is rejected without writes.
5. Replay validates the stored decision checksum and the corresponding journal details.
6. A keyed replay remains stable if the evidence later becomes conflicted; it replays the historical receipt and does not authorize a new decision or execution.
7. Database uniqueness and transaction boundaries serialize concurrent attempts; regression coverage includes independent Brain instances.

## Migration

The UIA development line already uses schema versions 10–17 for other capabilities. The old Prompt 02F schema-v10 file therefore cannot be imported. The idempotency table and immutability triggers are introduced by **schema 18** and are applied after schema 17.

Existing records are not rewritten by schema 18. Existing schema 1–17 databases migrate through the ordered migration chain when initialized for migration.

## Verification status

Regression tests have been added for CLI replay, persistence after reopen, mismatched-key rejection, distinct keys, concurrent requests, transaction rollback/retry, replay after evidence conflict, invalid keys, receipt immutability, and schema-17-to-18 migration.

**Status: PASS in the unified NONPROD environment.** `test_02f_recommendation_idempotency` and the full runtime suite passed on CPython 3.11.2 with the pysqlite3-binary 0.5.4.post2 SQLite shim; see `reports/unified/UNIFIED_BUILD_ACCEPTANCE_REPORT.md`. The environment has a measured lock-pin deviation (`pycparser 3.12` installed versus `pycparser==3.0` pinned for CPython 3.12; no install was performed; see `docs/SQLITE_RUNTIME_REQUIREMENTS.md`), so lock-exact CPython 3.12 is NOT TESTED. The original R2/R3-era NOT RUN note is retained as history. Production acceptance remains LOCKED.
