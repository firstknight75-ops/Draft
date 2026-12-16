# Learning Lifecycle — Permanent Artifact Sequence Migration Design

**Date:** 2026-12-16  
**Target:** RC3 independent schema 21 (design only; no migration or tests executed)  
**Status:** DESIGN BASELINE — IMPLEMENTATION NOT STARTED

## 1. Source findings and correction to the earlier review

The current branch already contains `schema_v20.sql`, which creates `general_artifact_sequence`, backfills it with:

```sql
INSERT INTO general_artifact_sequence (artifact_id)
SELECT id FROM general_artifacts ORDER BY rowid;
```

and adds an AFTER INSERT trigger plus no-update/no-delete triggers. `store.py` migrates schema 19 to 20 and requires schema 20 to open the runtime.

This is an important partial foundation. The defect is not that no sequence table exists. The defect is that application readers still ignore it:
- `Management._active` orders lifecycle events by `a.rowid`;
- `Management._latest` selects latest artifacts by `rowid DESC`;
- management artifact history and execution-result selection also use `rowid`.

Thus schema 20 records a sequence but does not yet make it authoritative. This document supersedes the earlier statement that the sequence table itself still needed to be introduced.

## 2. Canonical storage and invariants

Use the existing `general_artifact_sequence` table as the sole ordering authority for `general_artifacts`; do not add a second competing sequence.

Current intended shape:

- `sequence INTEGER PRIMARY KEY AUTOINCREMENT`
- `artifact_id TEXT NOT NULL UNIQUE REFERENCES general_artifacts(id)`

Required invariants:
1. Every `general_artifacts.id` has exactly one sequence row.
2. Every sequence row references exactly one existing artifact.
3. Sequence values are unique and strictly increasing in read order. Do not require gap-free values; monotonicity and uniqueness are the contract.
4. The sequence row is immutable. Existing no-update/no-delete triggers remain mandatory.
5. An artifact insert and its AFTER INSERT sequence allocation occur in the same SQLite transaction. Failure to allocate the sequence must fail the artifact insert/transaction.
6. Artifact identity, issue, decision, kind and body remain immutable under the existing artifact contract. The sequence orders artifacts; it does not replace artifact content hashes.
7. No runtime path may infer artifact chronology from `rowid`, timestamps, lexical IDs, hash order, or filesystem order.

The global artifact sequence is deliberately broader than learning events. `_latest` and artifact history operate over all artifact kinds, so one table-level sequence avoids separate, incomparable per-kind clocks.

## 3. Schema 21 migration boundary

Schema 20 already created the sequence. Schema 21 must therefore **adopt, validate and use** it, not rebuild it.

Schema 21 responsibilities:
- Add an immutable migration-attestation record (or equivalent migration metadata) containing schema transition, artifact count, ordered-artifact digest, learning-ledger digest, active-pointer digest, and attestation format version.
- Add immutable insert/update/delete protection for that attestation record.
- Keep the existing sequence table and triggers; do not renumber existing sequence values.
- Verify the sequence/artifact bijection before accepting the schema transition.
- Advance `PRAGMA user_version` to 21 only inside the same outer `BEGIN IMMEDIATE` transaction that performs validation and writes the attestation.

The Python migration runner must perform the data-dependent validation and digest calculation while the same write transaction is held. SQL-only DDL is insufficient to prove semantic equivalence.

## 4. Migration algorithm

### 4.1 Databases migrating from schema 19 or earlier

For the 19 → 20 → 21 path, inside the existing outer write transaction:

1. Before applying schema 20, capture the legacy artifact stream ordered by `general_artifacts.rowid`. Capture the full ordered identity/content tuple:
   `(id, issue_id, decision_id, kind, body)`.
2. Capture the learning lifecycle projection for each `(company, classification)`: ordered publication/rollback event identities and bodies, plus the currently stored active lesson pointer.
3. Apply schema 20. Its backfill creates the sequence from that same legacy rowid order; its insert trigger handles later artifacts.
4. Compare the captured artifact identity/content stream with the sequence-ordered stream. Require exact element-for-element equality, not merely equal counts or equal final active pointers.
5. Reconstruct every learning chain from the new sequence and compare its ordered event stream and expected active pointer with the pre-migration projection.
6. Verify all active index rows and all company/classification pairs represented by proposals/publications/rollbacks. A missing index row is equivalent to a null pointer and must be compared as such.
7. Persist the migration attestation and only then advance to schema 21.

Any mismatch, malformed event, broken predecessor link, cross-company proposal, unsupported lesson track, duplicate/missing sequence row, or active-index drift aborts the whole migration. No partial schema upgrade is accepted.

### 4.2 Databases already at schema 20

A schema-20 database already has a persisted sequence created by the schema-20 migration. Do not regenerate it from current rowids: current rowids may have changed after a later `VACUUM` or rebuild, while the sequence is the preserved chronology.

For schema 20 → 21:
1. Validate the sequence/artifact bijection and monotonic ordering.
2. Treat the existing sequence as the chronology source.
3. Reconstruct every learning lifecycle chain using that sequence.
4. Require each reconstructed active pointer to equal `active_issue_lessons`.
5. Persist an adoption attestation over the existing ordered stream and reconstructed lifecycle state.
6. Abort if any invariant fails.

**Evidence limitation:** for a database already at schema 20 that has no separately retained pre-migration export or attestation, the new migration cannot independently recreate an external pre-schema-20 snapshot. It can prove the integrity and internal consistency of the sequence that schema 20 persisted, and verify that the current active index agrees with it. The migration report must state this distinction; it must not claim a fresh independent before/after comparison where no pre-migration baseline exists.

## 5. Reader cutover (same release as schema 21)

All chronology-sensitive readers must use an explicit join to `general_artifact_sequence`:

- `Management._active`: join on artifact ID and `ORDER BY sequence ASC`.
- `Management._latest`: join and `ORDER BY sequence DESC LIMIT 1`.
- `Management.snapshot` artifact history: join and `ORDER BY sequence ASC`.
- Execution result report/verification selection: join and `ORDER BY sequence DESC`.
- Any other query selecting latest/history from `general_artifacts`: convert to the same sequence source.

The cutover must be complete. Leaving even one chronology-sensitive `rowid` reader would preserve a split-brain ordering model. A repository-wide source inventory must confirm there are no remaining `general_artifacts ... ORDER BY rowid` or `a.rowid` ordering paths.

The AFTER INSERT trigger is the only allocator for ordinary artifact writes. Do not manually insert sequence rows in application code. Existing artifact creation remains inside the caller's transaction.

## 6. Conflict and failure rules

Fail closed; do not repair automatically:

| Condition | Required behavior |
|---|---|
| Artifact has no sequence row | Abort migration/open; report missing sequence |
| Sequence references absent artifact | Abort; report orphan |
| Duplicate artifact mapping or duplicate sequence | Abort |
| Sequence value is non-increasing in ordered read | Abort |
| Existing sequence triggers missing or altered | Abort |
| Active pointer differs from sequence-reconstructed ledger | Abort; do not rewrite pointer |
| Publication predecessor does not equal prior reconstructed active lesson | Abort |
| Rollback does not target current active publication | Abort |
| Rollback restores a non-immediate predecessor | Abort |
| Proposal/publication crosses company or classification | Abort |
| Malformed lifecycle JSON or unsupported track in a lifecycle event | Abort |
| Sequence digest differs from stored migration attestation | Abort |
| A legacy database has ambiguous or inconsistent lifecycle order | Quarantine/require explicit operator resolution; never guess from timestamps or IDs |

A failed migration must leave the prior schema version and all pre-existing rows unchanged. The application must not open a partially upgraded database.

## 7. How equivalence is proven

The proof has two layers.

### 7.1 Exact artifact-stream equivalence

Compute a canonical digest over the ordered list of:
`[ordinal, id, issue_id, decision_id, kind, body]`.

For a live 19 → 20 migration, compute the baseline from legacy rowid order before schema 20, then compute the post-backfill stream from `general_artifact_sequence`. Require:
- identical item count;
- identical ordered artifact IDs;
- identical issue/decision/kind/body for every item;
- identical canonical digest.

This proves that the migration changes the ordering representation, not the artifact history.

### 7.2 Learning-state equivalence

For every company/classification pair, compute a canonical projection containing:
- the ordered publication/rollback artifact IDs and bodies;
- each publication's proposal ID and predecessor;
- each rollback's target, restored predecessor and restore status;
- the reconstructed final active lesson ID (or null);
- the actual `active_issue_lessons` pointer (or null).

Compare the pre-migration projection with the sequence-based post-migration projection exactly. Require both reconstructed and stored active pointers to agree. The comparison must cover every pair discoverable from the active index, learning proposals, publications and rollbacks—not just currently active pairs.

The migration attestation stores the resulting canonical digests and counts. Runtime verification recomputes them, checks the sequence bijection, then validates active pointers. A digest is an integrity witness for a known projection; it is not a substitute for replaying and validating the lifecycle rules.

For an already schema-20 database, the attestation proves the integrity of the persisted sequence and current learning projection, subject to the evidence limitation in §4.2.

## 8. Required regression suite (author only; execute only with explicit permission)

1. Schema 19 → 20 → 21: legacy artifacts are assigned the exact prior rowid order; full stream and lifecycle projection match exactly.
2. Schema 20 → 21: existing sequence values are preserved byte-for-byte; no renumbering occurs.
3. Multiple companies/classifications with long publish → publish → rollback → publish → rollback chains preserve every event and final pointer.
4. Immediate predecessor becomes stale: rollback leaves pointer empty and never skips to an older ancestor.
5. Missing, duplicate, orphaned or non-monotonic sequence mappings fail closed.
6. Active-index drift fails migration/open and is never silently repaired.
7. Sequence update/delete and attestation update/delete are rejected by triggers.
8. New artifact insert allocates exactly one sequence row in the same transaction; forced trigger failure rolls back the artifact.
9. Concurrent writers serialize artifact and sequence allocation without duplicate or inverted sequence values.
10. Backup/restore preserves sequence rows and attestation; post-restore verification reconstructs identical learning projections.
11. Run `VACUUM` and a controlled table-rebuild simulation after migration, then prove sequence order and reconstructed learning state remain unchanged even if rowids change.
12. Verify all chronology-sensitive readers use the sequence and no `general_artifacts` rowid ordering remains.

Tests must assert both the ordered artifact stream and semantic lifecycle projection. A test that checks only the final active pointer is insufficient.

## 9. Rollout and acceptance gates

1. Source inventory and schema-20 provenance review.
2. Implement schema-21 attestation/validation and Python migration hooks.
3. Convert all chronology-sensitive readers in the same branch/release.
4. Author the regressions above; do not execute them without explicit authorization.
5. Review migration atomicity, rollback behavior, and supported SQLite versions.
6. Obtain explicit permission to run migration/regressions on disposable fixtures.
7. Only after fixture evidence, request approval for representative historical database replay.
8. Independent acceptance must verify the migration attestation, source query inventory, lifecycle replay, backup/restore, and post-`VACUUM` behavior.

Until these gates pass, learning lifecycle ordering remains **NOT ACCEPTED**. No schema change, migration, test, `VACUUM`, database rebuild, or production database operation is authorized by this design document.


## 10. Implementation amendment — schema 21 migration-prefix attestation

Implementation work has clarified one important runtime requirement: a migration attestation must not compare the migration-time digest with the entire live artifact table forever, because normal operation appends new artifacts.

Schema 21 therefore records `last_sequence` in the immutable attestation. The attested artifact count and digest cover the exact sequence prefix through that ordinal. Runtime verification recomputes that prefix and confirms it is unchanged; later artifacts are permitted only as append-only rows with larger sequence values. Current learning publication/rollback chains and active pointers are independently replayed and validated on every database verification. The migration-time learning digest is retained as historical evidence, not incorrectly compared with the changing live learning state.

Implemented source changes on the working branch:
- Added `schema_v21.sql` with immutable migration-attestation storage and triggers.
- Added the Python migration path 20 → 21 and a one-time 19 → 20 legacy stream comparison.
- Legacy comparison hashes the complete ordered artifact identity/content stream and separately compares the active learning index before and after the schema-20 backfill.
- Existing schema-20 sequence values are adopted, not regenerated.
- Runtime verification checks sequence/artifact bijection, the immutable migration prefix, trigger presence/definitions, and current learning ledger/index consistency.
- Management history, latest-artifact selection, execution-result selection, and learning ledger replay now join to `general_artifact_sequence`.
- Added authored regression cases for legacy backfill equivalence, physical table rebuild with reversed rowid order, VACUUM, backup/restore, append-after-attestation, sequence/attestation immutability, and missing-trigger detection.

**Execution boundary:** implementation and test authoring only. No tests, CI, schema migration against an existing database, VACUUM, or restore operation has been executed. All authored regressions remain unrun.


### 10.1 Additional source inventory and schema hardening

The repository-wide inventory of all 39 independent runtime Python modules found chronology readers in `management_effectiveness.py` and `portfolio.py` in addition to `management.py`. Both were converted to the durable sequence. The only remaining runtime `general_artifacts` rowid ordering is the one-time schema-19 legacy capture required to prove the schema-20 backfill.

Schema 21 adds a `BEFORE INSERT` no-replacement guard for existing sequence mappings. Runtime verification validates the AUTOINCREMENT table DDL and exact trigger definitions. A schema-20 adoption regression preserves existing non-contiguous ordinals rather than renumbering them.


### 10.2 Migration entry-path coverage

Authored regressions cover both schema migration entry paths: schema 19 legacy backfill (exact rowid-ordered identity/content comparison) and schema 20 adoption (preserving existing non-contiguous sequence ordinals without renumbering). The schema-19 fixture also verifies that post-migration append-only artifacts do not alter the attested migration prefix.


The migration writer validates the sequence table DDL and the exact allocator/no-replace/immutability trigger contracts before persisting the attestation, inside the same outer migration transaction. Missing or altered schema-20 sequence protection therefore aborts the migration instead of leaving a committed but unusable schema-21 database.


### 10.3 Final immutable-attestation hardening

The migration attestation now has a dedicated `BEFORE INSERT` no-replacement guard in addition to update/delete guards. Runtime verification compares normalized complete SQL definitions—not merely required fragments—for both sequence tables and all seven allocator, replacement, and immutability triggers. This rejects a trigger whose expected body is present but whose additional condition changes when it executes.

Authored regressions cover attestation `INSERT OR REPLACE` and a weakened allocator trigger. These tests have not been executed. Runtime acceptance remains pending explicit authorization to run the regression suite.
