# Exact Input Integrity & Correction Lineage — Current-Line Port Design

**Repository:** `firstknight75-ops/Draft`  
**Design branch:** `reconciliation/historical-branch-audit-v1`  
**Implementation target:** `migration/02e-02i-reconciliation` (PR #13; OPEN / DRAFT / unmerged)  
**Design basis:** captured legacy Exact Input, R2 and R3 source/test snapshots compared with the migration source.  
**Status:** DESIGN BASELINE — NOT IMPLEMENTED — NOT ACCEPTED  
**Execution controls:** no tests, CI, generators, `--check`, migrations, merges, rebases or branch cleanup.

## 1. Decision

Port the Exact Input / Correction Lineage capability selectively into the current migration architecture. Do not merge the legacy branches and do not replace current migration files with legacy versions.

The target design preserves:
- current migration schema ordering (including schema 18 recommendation idempotency and schema 19 execution outbox);
- the current `Rc3Database` SQLite runtime validation, security PRAGMAs, re-entrant locking and nested savepoint behavior;
- current migration's stricter calculation-scope validation and recalculation journal-event parsing;
- Exact Input's typed path manifest and exact substitution check;
- R2/R3 correction-chain resolution, intermediate-version lineage, controlled multi-predecessor coalescence and transaction-failure recovery.

No new database schema version is proposed at this design stage. The current event journal is the persistence boundary for the request manifest and generation/receipt attestations. If implementation proves that the journal cannot safely carry the required bounded manifest, stop and submit a separate schema design rather than silently adding a migration.

## 2. Current-line facts established from source

### 2.1 Migration implementation

At the captured migration head:
- `independent/reconciliation.py` has calculation-scope validation and journal request parsing.
- `attest_recalculation` checks scope and dependency reachability, but does not build or verify an exact typed input manifest.
- recalculation requests persist replacement ID and scope, but no `input_manifest`, `input_manifest_sha256`, or `lineage_version`.
- `review_impact(..., record_recalculation)` validates scope, output identity, replacement dependency, and a generation receipt, but cannot prove that only the specifically authorized input paths changed.
- generation events do not bind a manifest digest.
- the migration test tree has no `test_02i_r_exact_inputs.py` file.

### 2.2 Exact Input / R2 / R3 legacy additions

The legacy follow-up source contains:
- `_calculation_inputs`, `_evidence_locations`, `_input_manifest`, `_expected_inputs`, `_manifest_matches`, and `_manifest_dependencies`;
- R2/R3 `_effective_lineage` and `_affected_calculations`;
- `lineage_version=1` manifests containing company, correction, object, calculation kind, original inputs, predecessor set, replacement, all typed references and per-path substitutions with correction edges;
- R3's separate nine-case ordering/lineage/transaction suite;
- Exact Input's eight-case adversarial manifest suite.

These legacy files were developed against an older schema-10 code line and cannot be transplanted as a complete module replacement.

### 2.3 Database wrapper conflict

The current migration `Rc3Database` has:
- minimum SQLite version enforcement;
- JSON1 capability probing;
- `trusted_schema=OFF`, `secure_delete=ON`, `temp_store=MEMORY`;
- an `RLock` and nested savepoint handling.

The R3 wrapper adds guarded COMMIT and connection-disposal recovery, but lacks those current-line controls and nested savepoint handling. Its whole-file replacement is prohibited.

## 3. Normative manifest contract — version 1

A recalculation request must persist an immutable manifest with the following logical fields:

| Field | Required meaning |
|---|---|
| `lineage_version` | Exact integer version 1; unknown versions fail closed |
| `company` | Tenant/company from the persisted impact and current authenticated Brain scope |
| `correction_id` | The exact governed correction event being reviewed |
| `object_id` | Original snapshot/forecast content identity |
| `kind` | Exactly `snapshot` or `forecast` |
| `inputs` | Canonical immutable calculation inputs captured from the original object |
| `predecessors` | Sorted unique predecessor IDs from the impact record |
| `replacement` | The exact replacement evidence ID from that impact |
| `references` | Every evidence reference found at a typed path, with original path and ID |
| `substitutions` | Only paths whose effective correction lineage requires replacement; each stores original ID, terminal ID and the complete ordered correction edge chain |

The journal event stores `input_manifest_sha256 = fingerprint(input_manifest)`. The fingerprint must be computed from the canonical persisted manifest, not a separately normalized display object.

A request is not valid merely because the digest is well-formed. On every attestation and final receipt, the implementation must recompute the expected manifest from the original calculation object and current authoritative correction history and require exact canonical equality.

### 3.1 Typed reference extraction

- Snapshot references are discovered only in schema-defined evidence fields (`evidence_id` and `evidence_ids`) at recursively enumerated JSON paths. Arbitrary strings, substrings, labels and free text are never interpreted as evidence references.
- Each path is a sequence of object keys and list indices. The path is identity-bearing: moving an ID to another path is a different input.
- `evidence_ids` must be a list of valid non-empty bounded IDs; duplicate IDs within a field are rejected unless that specific schema field is explicitly declared set-valued and canonicalized before manifest creation.
- Forecast `history` is a dedicated ordered list; every position is recorded and duplicates are rejected.
- Non-evidence inputs remain byte-for-byte equivalent at the canonical data level: quantities, dates, model, model publication, window, series kind, company, subject, temporal basis, units, and other fields cannot be changed under an evidence correction.
- Unknown typed fields or malformed nested containers fail closed; do not silently omit references.

### 3.2 Exact expected-input reconstruction

The expected recalculation input is reconstructed from the manifest's original `inputs` by applying only its listed substitutions at their exact paths.

Validation must reject:
- missing, extra, repeated or overlapping substitution paths;
- path traversal through missing keys, scalar values, or out-of-range list indices;
- a path whose current value is not the declared original ID;
- a replacement that differs from the terminal of its declared lineage chain;
- a substitution that is not backed by the impact's exact correction event;
- changed non-evidence fields;
- added evidence, omitted evidence, changed order or changed multiplicity outside the one documented coalescence rule below.

The reconstructed object must equal the actual generated calculation input under the existing canonical serializer. Do not compare a reduced scope projection as a substitute for this full-input comparison.

### 3.3 Set-valued performance evidence

The existing performance calculation persists one `performance/v1` evidence collection as a sorted set. Preserve this explicit canonicalization only for that declared field. All other lists remain ordered and multiplicity-sensitive. Do not generalize sorting/deduplication to arbitrary lists.

## 4. Correction lineage contract

### 4.1 Authoritative edges

Lineage is derived only from persisted `evidence_correction` journal events and their corresponding evidence records. For each edge, validate:
- correction event structure and required field types;
- correction record's company against the active company and impact;
- predecessor IDs and replacement ID against the persisted correction/impact;
- predecessor and replacement evidence records exist, pass content-identity checks and belong to the same company;
- recorded/effective timestamps are valid and the edge is effective at the request's defined evaluation point;
- the edge is not withdrawn, superseded, rejected, or otherwise terminal without an active replacement;
- the correction event is not malformed, duplicated, cyclic or ambiguous.

A missing or malformed edge is not equivalent to “no correction”; it is an integrity failure. Never select an edge by row order when multiple valid outgoing edges exist.

### 4.2 Chain resolution

For each original evidence reference, resolve the complete ordered chain:
`original → correction edge → replacement → next correction edge → … → active terminal`.

The chain is recorded in the manifest at the exact original path. The terminal evidence must be current and eligible for the same company. A cycle, missing terminal, foreign-company record, conflicting branch, withdrawn replacement, or invalid effective-time ordering blocks the recalculation.

A later correction invalidates any request manifest that no longer resolves to the same complete chain. A new request and new calculation are required.

### 4.3 Multiple predecessors and controlled coalescence

When one correction replaces multiple predecessors with one replacement, multiple original references may resolve to the same terminal. This is not permission to collapse arbitrary duplicates.

Coalescence is allowed only when all of the following hold:
1. the original references occupy distinct typed paths within the same declared collection;
2. each reference has a valid chain that reaches the same terminal;
3. the final edge for each coalesced reference is the same correction identity;
4. that correction explicitly lists the relevant predecessors and the common replacement;
5. the collection's schema permits set semantics (not a general ordered/multiplicity-bearing list);
6. the manifest retains every original path and every original-to-terminal lineage chain even if the calculated set contains one terminal ID.

If any condition is false, reject rather than silently deduplicate.

### 4.4 Historical calculation impact

Affected calculations must be found from typed dependency references and validated content identities. Preserve:
- original calculation IDs;
- each intermediate recalculation output;
- the exact evidence paths and lineage edges that connect them;
- transition events and request/receipt sequence references.

Do not rewrite or mutate historical calculation bodies. A later correction adds a new edge and a new recalculation; it does not rewrite prior lineage.

## 5. Request, generation and receipt state contract

### 5.1 Request

A `request_recalculation` event must be written transactionally with:
- correction ID, object ID, output kind, replacement evidence ID;
- exact immutable input manifest and its SHA-256 fingerprint;
- lineage version;
- actor, authorization reference, recorded timestamp and journal sequence.

Legacy requests without a complete manifest are unbound. They must not be upgraded in place or accepted for recording. The reviewer must issue a new request and calculate after that request.

### 5.2 Latest request wins per calculation object

Resolve the newest valid recalculation request for an original calculation object across all correction IDs, not merely the newest request within one correction. A newer request invalidates generation/receipt attempts associated with an earlier request, even if the newer request later fails or remains pending. The earlier request cannot become current again by falling back.

Malformed newer request history must fail closed; do not skip it and silently accept an older request.

### 5.3 Generation attestation

A generated-output journal event must bind:
- request sequence;
- correction ID;
- original object ID;
- replacement evidence ID;
- output kind / output identity;
- exact `input_manifest_sha256`.

It is emitted only after the persisted output is created within the same transaction and its complete inputs match the manifest. It cannot be synthesized retroactively for an already existing output. Event parsing must validate every required field and identity relationship before using it.

### 5.4 Final receipt

`record_recalculation` must verify, in one transaction:
1. the request is the latest request for that object;
2. the request manifest hash is correct and its complete lineage remains current;
3. the new output exists, its content hashes to its ID, and it is distinct from the original;
4. full calculation inputs equal the reconstructed expected inputs;
5. output dependency traversal proves use of every required terminal evidence ID;
6. a matching generation event exists after the request sequence and binds the same request, correction, object, replacement and manifest digest;
7. no receipt has already been recorded for that request sequence;
8. all records are company-scoped and current/eligible.

The request, generation attestation and final receipt are distinct lifecycle facts. A recommendation or successful calculation alone is not a recorded recalculation receipt.

## 6. Current-line integration map

| Legacy capability | Current-line target | Port strategy | Risk |
|---|---|---|---|
| `_calculation_inputs` | `independent/reconciliation.py` | Adapt to current validated snapshot/forecast shapes; preserve strict `calculation_scope` | Medium |
| `_evidence_locations` | Same module | Port typed-path traversal with strict malformed/duplicate handling | High |
| `_input_manifest` / `_expected_inputs` | Same module | Port as pure deterministic helpers; add explicit schema-aware set semantics | High |
| `_effective_lineage` | Same module | Rebuild against current journal and company/impact invariants; do not copy naïve event traversal unchanged | Very high |
| `_affected_calculations` | Same module | Port after lineage resolver; preserve immutable history and typed references | High |
| `_manifest_matches` | Same module | Recompute from original persisted body and authoritative current correction chain | Very high |
| `_manifest_dependencies` | Same module | Require exact expected terminal dependencies and correct output kind/company | High |
| generation event | `attest_recalculation` and journal helpers | Add manifest digest and strict event parser | High |
| final receipt | `Reconciliation.review_impact` | Validate latest request globally per object and all identity/hash/sequence bindings | Very high |
| R3 transaction cleanup | `runtime/rc3/db.py` | Targeted transaction-manager correction; preserve current PRAGMAs and savepoints | Very high |

### 6.1 Transaction manager port

Do not replace `db.py`. Preserve current runtime probes and PRAGMAs, `RLock`, and nested savepoints.

Required change:
- bring outer COMMIT under the same guarded failure path as the transaction body;
- on outer COMMIT failure, attempt rollback if still in a transaction;
- if rollback fails, detach and dispose the connection defensively, with direct-handle fallback if wrapper close fails;
- always restore transaction depth and release the lock;
- retain correct nested SAVEPOINT / ROLLBACK TO / RELEASE behavior;
- define and test the cleanup path when nested RELEASE or rollback-to-savepoint fails;
- never mask the original transaction failure with a cleanup exception; attach cleanup diagnostics where supported.

This is a targeted behavioral correction, not permission to simplify or remove the current security initialization.

## 7. Required current-line regression matrix — authored only, not run

| ID | Scenario | Expected result |
|---|---|---|
| EI-01 | unrelated extra evidence added | reject; no generation/receipt |
| EI-02 | evidence moved to another nested path | reject |
| EI-03 | evidence list order changed | reject except explicitly set-valued field |
| EI-04 | duplicate evidence inserted | reject unless the exact schema-defined coalescence case applies |
| EI-05 | one authorized evidence path replaced | accept only if manifest and lineage match |
| EI-06 | non-evidence parameter changed | reject |
| EI-07 | legacy request has no manifest | require reissue and fresh calculation |
| EI-08 | manifest/receipt write failure | transaction rollback; request key remains safely retryable |
| EI-09 | two concurrent identical registrations | at most one accepted receipt; deterministic replay |
| EI-10 | competing manifests for same object | latest request wins; older cannot be revived |
| LIN-01 | three successive corrections | preserve complete original/intermediate/terminal chain |
| LIN-02 | two predecessors converge under one correction in a set-valued field | coalesce only under the six conditions in §4.3 |
| LIN-03 | two predecessors converge in an ordered list | reject coalescence; preserve multiplicity semantics |
| LIN-04 | forecast corrected twice | preserve all calendar, model and temporal inputs |
| LIN-05 | future-effective or not-yet-recorded edge | do not apply early |
| LIN-06 | malformed, cyclic, withdrawn or ambiguous edge | fail closed |
| LIN-07 | foreign-company evidence or correction event | fail closed |
| LIN-08 | later correction after request | old manifest invalid; new request required |
| LIN-09 | missing intermediate evidence identity | fail closed; do not skip lineage node |
| GEN-01 | precomputed output predates request | cannot be retroactively attested |
| GEN-02 | generation digest differs from request manifest | reject |
| GEN-03 | newer request arrives after older generation | older generation cannot satisfy receipt |
| TX-01 | outer COMMIT failure | rollback/discard connection; lock released |
| TX-02 | rollback failure | connection detached and disposal fallback attempted |
| TX-03 | close wrapper fails | direct connection close attempted |
| TX-04 | nested savepoint success/failure | parent transaction semantics preserved |
| TX-05 | nested RELEASE failure | fail closed; no leaked transaction depth/lock |

No case in this matrix has been executed in this design phase.

## 8. Port sequence and gates

1. **Contract/helper layer:** implement typed-path extraction, canonical manifest construction, exact expected-input reconstruction and strict journal payload validation. No schema migration.
2. **Lineage layer:** implement validated company-scoped correction-edge loading, chain resolution, cycle/ambiguity handling, controlled coalescence and affected-calculation tracing.
3. **Request/generation/receipt integration:** bind request, generated event and final receipt to one manifest hash and latest-request sequence.
4. **Transaction manager:** separately correct COMMIT/rollback/connection disposal while preserving current runtime protections and savepoints.
5. **Authored tests:** port and combine Exact Input, R2 and R3 tests with migration's malformed-event and scope tests. Do not run without explicit user authorization.
6. **Static review:** inspect changed diff, API compatibility, historical journal compatibility and failure paths. This is source review only, not execution.
7. **Explicit test authorization:** only after implementation and review, ask for authorization to run targeted tests; do not infer permission from “continue”.

Each port step should be a separate commit with a narrow diff. No legacy branch merge or cherry-pick is required. The source branches and PR stack remain preserved.

## 9. Stop conditions

Stop implementation and report a design conflict if:
- current snapshot/forecast payloads do not match the legacy manifest assumptions;
- a correction event cannot be authoritatively tied to its company and impact record;
- schema-defined set semantics cannot be established for a proposed coalescence;
- journal event size or canonical serialization makes the manifest unsafe;
- the current event lifecycle cannot atomically persist output and generation receipt;
- transaction cleanup cannot preserve nested transaction behavior and current SQLite controls.

Do not work around any stop condition by weakening exact-input checks, skipping an unknown field, selecting an arbitrary correction edge, or treating missing history as an empty lineage.

## 10. Status

- Design document: **CREATED** on the audit branch.
- Runtime implementation: **NOT MODIFIED**.
- Tests: **NOT RUN**.
- CI / generators / `--check`: **NOT RUN**.
- Migrations: **NOT RUN**; no migration proposed.
- PRs merged/closed/retargeted: **NONE**.
- Branches deleted/archived/renamed: **NONE**.
- Independent acceptance: **NOT PERFORMED**.

This design is a controlled port specification. It does not claim that Exact Input Integrity or Correction Lineage has been implemented or accepted in the current migration branch.
