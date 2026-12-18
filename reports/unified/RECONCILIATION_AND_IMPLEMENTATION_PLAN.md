# SUPER SEZAR BRAIN v0.9 — Unified Reconciliation and Implementation Plan

**Status:** ACTIVE — implementation plan derived from source-level comparison
**Working branch:** `release/super-sezar-brain-v0.9-unified-nonprod` (tracked in this session as `arena/50c0e895-draft`, HEAD `5608462`, based on F01 `b5f546f5ecbcf168f6a213aad1f970ac5db45971`)
**Environment:** NONPROD
**Reference baseline:** F01 `b5f546f5ecbcf168f6a213aad1f970ac5db45971`

This document is not an acceptance record. It records the source-level reconciliation
performed against the refreshed branch tips and the implementation plan that follows.

---

## 1. Session and repository verification

| Field | Value |
|---|---|
| Repository | `firstknight75-ops/Draft` (remote `origin`) |
| Current branch (session) | `arena/50c0e895-draft`, HEAD `5608462af313672cfc7cd745344e5e0f77821d66` |
| Branch note base commit | `5608462af313672cfc7cd745344e5e0f77821d66` |
| Expected F01 baseline present | YES — `b5f546f5ecbcf168f6a213aad1f970ac5db45971` is the parent of HEAD |
| Initial unification-ledger commit present | YES — `5608462 docs: start unified Brain v0.9 reconciliation ledger` adds `reports/unified/UNIFICATION_LEDGER.md` only |
| Working tree before work | clean |
| Protected refs (`main`) | untouched: `7188913dfff8f46ccea22638438c4fbc016d7fa1` |

**Note on branch name.** The execution instruction for this session fixes the working
branch as `arena/50c0e895-draft` and states that it must not be renamed or switched.
That branch carries the exact tree and commit expected for
`release/super-sezar-brain-v0.9-unified-nonprod` (`5608462`) and is the only branch this
session commits to. The unification ledger's stated branch name is retained as the
logical delivery branch name; no other branch was created, switched to, pushed to,
deleted, or force-updated.

## 2. Runtime environment capability

| Item | Value |
|---|---|
| Python (sandbox system) | 3.11.2 (CPython, Debian) |
| `sqlite3.sqlite_version` (system Python module) | 3.40.1 |
| cryptography | 50.0.0 (installed to match the pinned lock) |
| jsonschema | 4.26.0 (installed to match the pinned lock) |
| pysqlite3-binary (test-only shim) | 0.5.4.post2, bundled SQLite 3.51.1 |

**Environment defect reproduced.** On SQLite 3.40.1, `PRAGMA trusted_schema = OFF`
combined with `json_extract()` in schema DDL (`CREATE TABLE ... CHECK`,
`CREATE INDEX ... json_extract(...)`) raises
`sqlite3.OperationalError: unsafe use of json_extract()`. This affects every
`Brain(..., initialize=True)` call in this sandbox and is an
**environment-specific SQLite defect**, not an implementation defect: the JSON
functions were mis-flagged as non-innocuous in SQLite 3.37–3.40 and fixed afterwards.
The recorded supported runtime target used in prior F01 evidence is
SQLite 3.54.1 with CPython 3.11.2/3.12 (`docs/SQLITE_RUNTIME_REQUIREMENTS.md`,
`evidence/f01-implementation/00-environment-setup.log`).

**Mitigation used for verification in this sandbox (test environment only, not
committed to the product):** a `sqlite3` shim placed first on `PYTHONPATH` that
re-exports `pysqlite3` (bundled SQLite 3.51.1). Every test result in this build is
recorded together with the interpreter/SQLite identity actually used.

## 3. Refreshed branch inventory versus F01

Tips refreshed with `git fetch origin <branch>` before comparison. Containment tested
with `git merge-base --is-ancestor`.

| Branch | Tip | Relation to F01 |
|---|---|---|
| `engineering/prompt-02i-r2-correction-lineage` | `f3f22cf32b953a416071ababa66bf02c9efd38c9` | diverged; 66 ahead / 218 behind |
| `engineering/prompt-02i-r3-design-and-test-closure` | `e7171c027e4cb3edbd85c3a5e3c0ef06b8f848d4` | diverged; 67 ahead / 218 behind (contains R2) |
| `engineering/prompt-02i-recalculation-ordering` | `f044e27a99ca956df336a5d94b8a6806d07d4ac1` | diverged; 69 ahead / 218 behind |
| `engineering/prompt-02i-recalculation-ordering-closure` | `de29cac50d9e4eba819c6841cb695df4397c7425` | diverged; 63 ahead / 218 behind |
| `engineering/cli-contract-runtime-enforcement` | `76efab778f3abd17ab53fcbe7f0f7162b9fdfa83` | **contained in F01** |
| `brain/d06-explanation-trace-binding` | `613da77de388a2a0b90269c5bbc04bef01969821` | **contained in F01** |
| `brain/d08-confidence-governance-fix` | `1d2025595b3ed3f3da849557ab49389e4fd5eff4` | **contained in F01** |
| `brain-only/completion` | `b835b44b6d921176b8d7cd06511f8bc46ad7c848` | diverged; 284 ahead / 217 behind; **no unique files and no unique file content** relative to F01 for `runtime/` and `contracts/` (its ahead commits are an earlier parallel line whose final source blobs all exist in F01 history) |
| `reconciliation/exact-input-lineage-port-v1` | `d4481c67cdafaf2f75bd443385245e8a9b91db8a` | **contained in F01** |
| `migration/02e-02i-reconciliation` | `b045d08780070133908d655fce27548813abb3ec` | **contained in F01** |
| `acceptance/nonprod-integration` | `943ec387705a185221aff31d7bca37d958cb7406` | **contained in F01** |
| Additional checked: `acceptance/v4-evidence-verification` | 1 ahead | archive/evidence only (adds a ZIP) |
| Additional checked: `arena/rc3-historical-replay`, `evidence/rc3-historical-replay` | 1–2 ahead | evidence only |
| Additional checked: `dev`, `verify`, `governance/repository-operating-model-v1-1`, `engineering/uia02-uia03-acceptance`, `reconciliation/historical-branch-audit-v1`, `ci/validate-v16-86d8f67`, `engineering/baseline-v16-repair`, `docs/model-a-*` | older/parallel | superseded by F01; content of `runtime/`/`contracts/` is an earlier state of the same files (present in F01 history) |
| Additional checked: `engineering/prompt-02f-recommendation-idempotency`, `-02g-`, `-02h-`, `-02i-r-exact-input-integrity`, `fix/02e-csv-evidence-persistence` | divergent ancestors | prerequisites already folded into F01 (F01 contains the 02F–02I chain plus later hardening) |

**Containment conclusion.** `engineering/cli-contract-runtime-enforcement`,
`brain/d06-explanation-trace-binding`, `brain/d08-confidence-governance-fix`,
`reconciliation/exact-input-lineage-port-v1`, `migration/02e-02i-reconciliation` and
`acceptance/nonprod-integration` are ancestors of F01; nothing from them can be
missing from F01.

## 4. Source-level R2/R3 reconciliation (function level)

### 4.1 `reconciliation.py`

F01's `reconciliation.py` is 1262 lines; R3's is 839. Comparing definitions:

- **No function present in R3 is absent from F01.** R3 function names ⊂ F01 function names.
- **F01 adds 10 functions** not present in R3:
  `_calculation_company`, `_foreign_impact_review_event`, `_has_recalculation_generation`,
  `_lineage_evidence`, `_lineage_evidence_any_company`, `_recalculation_eligible`,
  `_recalculation_generation_event`, `_recalculation_request_details`,
  `_recalculation_review_details`, `_snapshot_recalculation_supported`.
- **R3 functions that survive in F01, with F01 being strictly more defensive:**
  `_effective_lineage` (adds `pending_correction`, per-company attribution, malformed
  journal/impact validation, `_lineage_evidence` identity+company verification,
  `disposition` tracking and withdrawal rejection), `_affected_calculations`
  (company-scoped edges, `_calculation_company`, `lineage_review_required` for
  unsupported snapshot contracts, missing-row failure), `_expected_inputs`
  (lineage-terminal validation, snapshot-contract restricted coalescence,
  `duplicate expected forecast evidence reference`, sorted performance/market
  collections), `_manifest_matches` (predecessor sortedness, lineage_version,
  replacement binding), `attest_recalculation` (per-object latest-request projection,
  malformed-event validation, manifest digest binding), `_correct` (typed
  `RECALCULATION_REQUIRED` vs `HUMAN_RECONSIDERATION` vs `REVIEW_REQUIRED`
  classification, snapshot identity re-verification, `_recalculation_eligible` gates),
  `_impact` (validated `history` filtering, validated `calculation_transitions`),
  `_latest_recalculation_request` (company-scoped, validated), `review_impact`
  (full exact-manifest, generation-receipt, single-receipt, dependency checks).

**R3-only deltas not carried into F01 (all classified as obsolete or superseded):**

| R3 delta | Disposition | Reason |
|---|---|---|
| `if len(set(old)) != len(old): raise ValueError("duplicate predecessor evidence reference")` in `_correct` | **INCORPORATED — labelled defensive fix (revised).** Initially classified obsolete on the assumption `existing_evidence` can only come from `identity_ids` distinct rows. Empirical probe disproved that: `Reconciliation.read()` accepts a legacy/hand-seeded `ingest_conflict` journal event whose details carry `existing_evidence: [eid, eid]` (state DETECTED, revision 0, duplicate list preserved), so `_correct` can be reached with a duplicate predecessor list. F01 did not guard this path. Ported verbatim with an explanatory comment; covered by `test_02i_unified_lineage_projection` duplicate-predecessor regression. Observable behaviour changes only for the previously unguarded legacy record. |
| R3 `_correct` `affected = {obj["object_id"]: obj for obj in dependencies(conn, old)}` (no company filter); `recalc = kind in {"snapshot","forecast"}` | **SUPERSEDED by F01** | F01 filters `snapshot`/`forecast` by `_calculation_company` and computes eligibility via `_recalculation_eligible` (requires direct typed lineage and no affected snapshot parent, and forces `HUMAN_RECONSIDERATION` on withdrawn evidence). R3's unconditional `RECALCULATION_REQUIRED` is the defect F01's later commits fixed. |
| R3 `_effective_lineage` 2-tuple `(reference, replacement)` edges without disposition/validation | **SUPERSEDED by F01** | R3 rejects withdrawn lineage only via `not options[0][1]`; F01 distinguishes dispositions and validates malformed impact/journal records. |
| R3 `_latest_recalculation_request(conn, object_id)` SQL-only, no company scope | **SUPERSEDED by F01** | F01 scopes by company (`_foreign_impact_review_event`) — fixes cross-tenant leakage. |
| R3 `_manifest_matches` identity binding without predecessor ordering | **SUPERSEDED by F01**. |

### 4.2 `store.py`

F01 `store.py` vs R3 `store.py`: R3-only lines found in seven functions are earlier
implementations of the same logic; F01 is strictly larger and adds the F01 precision
preflight, `schema_v21` chain, outbox, and the `_evaluate` signature with
`verify_signature` removed (F01 removes the caller-selectable bypass). No R3 function
is absent from F01.

### 4.3 `forecast.py`

F01 `forecast._score` performs the same checks as R3 plus `require_objects_current`;
F01 `_create` validates the model registry in the same place. No functional loss.

### 4.4 `db.py`

R3 and F01 share the transaction cleanup structure; F01 adds savepoint nesting
(`SAVEPOINT`/`RELEASE`), `_discard_connection`, `transaction_broken` poisoning and
`_rollback_or_discard`. R3's native-close fallback is present in F01
(`_discard_connection` calls `connection.close()` in the handler). The R3 test
`test_close_wrapper_failure_falls_back_to_closing_sqlite_handle` and
`test_failed_commit_and_rollback_discard_connection_and_release_lock` exist in F01
byte-identical.

### 4.5 Tests

Every R3 test method in `test_02i_recalculation_ordering.py` exists in F01 with an
identical body (one differs only by the trailing `if __name__ == "__main__"` block):

| R3 test | F01 location | Body |
|---|---|---|
| `test_three_successive_corrections_trace_original_and_accepted_versions` | `test_02i_recalculation_lineage_r3.py` | identical |
| `test_public_multi_predecessor_strategy_correction_coalesces_exactly` | same | identical |
| `test_two_forecast_corrections_preserve_all_calendar_inputs` | same | identical |
| `test_multiple_corrections_require_a_fresh_complete_manifest` | same | identical |
| `test_close_wrapper_failure_falls_back_to_closing_sqlite_handle` | same | identical |
| `test_failed_commit_and_rollback_discard_connection_and_release_lock` | same | identical |
| `test_newer_concurrent_request_invalidates_earlier_calculation` | same + ordering module | identical |
| `test_precomputed_output_cannot_be_retroactively_recorded_as_recalculation` | same + ordering module | identical |
| `test_generation_failure_rolls_back_output_and_allows_retry` | same + ordering module | identical except `__main__` block |

F01 additionally carries 18 R2/R3-adjacent lineage tests absent from R3 (direct
lineage gating, transitive ineligible evidence, withdrawn evidence human-review
routing, typed evidence-location contract coverage, multi-predecessor alias
coalescence per typed set, company-bound calculation owner binding, foreign review
history attribution, receipt invalidation after later correction, market
intelligence exact-input attestation, forecast business/entity series, and three
quality-correction guard tests).

**Conclusion: R2/R3 unique test coverage is a strict subset of F01's test coverage.**

## 5. Findings reconciliation (F01–F07, N01–N03)

Baseline for the findings is the R3 closure matrix
(`reports/prompt-02i-r3/ORIGINAL_FINDINGS_CLOSURE_MATRIX.csv`), which was
PARTIAL/NOT TESTED in the source branches. The implementation-level status in F01,
verified against F01 source and (below) by execution:

| Finding | R3 status | Unified status after this build | Basis |
|---|---|---|---|
| F-01 correction lineage / multi-predecessor / exact manifest | PARTIAL | see Acceptance Report (RUN) | implemented + tested in F01 source; re-executed here |
| F-02 transaction rollback / connection recovery | PARTIAL | see Acceptance Report (RUN) | implemented in `db.py`; rollback/close tests re-executed |
| F-03 mutation validation M01–M13 | PARTIAL | 13/13 behavioural detections (closure-corrected) | re-run with reconstructed selectors for the unified source; M06/M09/M13 replacement definitions corrected in closure F1; M04/M05/M07/M11/M12 detected only by the new `MutationSurvivorTests` |
| F-04 scoped business-key / reserved-name probes | PARTIAL | see Acceptance Report | original probes are not present in the repository; a reconstructed equivalent is added and labeled as reconstructed |
| F-05 manifest/proof identity binding | PARTIAL | see Acceptance Report | F01 `_manifest_matches` binds identity; new negative tests added for tampered manifest/identity |
| F-06 immutable replay after newer request | PASS (R3) | re-executed in this build | `test_receipt_replay_remains_idempotent_after_newer_request` |
| F-07 exact-input test-count discrepancy | PASS (R3) | re-counted in this build | counts recorded in the Acceptance Report |
| N-01 authentic historical fixture | NOT TESTED | **NOT TESTED** | the authentic historical fixture/evidence package is unavailable in this checkout; preserved as an explicit limitation |
| N-02 multi-predecessor public interface | PARTIAL | see Acceptance Report | public strategy flow executed; synthetic earlier-admission precondition retained |
| N-03 CI evidence / independent review | PARTIAL | **BLOCKED / NOT RUN** | no CI execution is available from this sandbox; independent review is not performed by the author |

### 5.1 Open issues the R3 report flagged, and their disposition in this build

| Open item | Disposition |
|---|---|
| Explicit latest-active-version projection | **IMPLEMENTED IN THIS BUILD** — see §6.1 |
| M03/M04 previously NOT DETECTED | **M03 addressed in source design** (proof binds `input_manifest_sha256`); **new tests added** to make M03 and M04 detectable. See §6.2 |
| M01/M02 selector not unique | **RECOVERED** for the F01 source shape; re-run in this build |
| Missing original A–L scenario evidence | Reconstructed scenarios added and labeled reconstructed (A, B, C, D, E, I, J, L only); **F, G, H, K have no reconstructed coverage**; authentic original A–L evidence remains **NOT AVAILABLE**; historical R2/R3 branch records are not authentic execution of the original scenarios (closure F2) |
| Untested native SQLite close failure | Attempted via a controlled wrapper that raises on native close; **separately reported** (see Acceptance Report) |
| Mutation campaign survivors | Addressed with new targeted mutation tests; full re-campaign executed in this build |

## 6. Implementation plan (ordered by dependency and risk)

### 6.1 P1 — latest-active-version projection (`reconciliation.py`, `contracts/`)

Add a deterministic, read-only projection of the **latest active calculation version**
for any affected object across a correction chain, computed from existing journal and
table state (no schema change, no new table).

- New helper `_latest_active_projection(conn, report)` producing
  `latest_active_versions: [{object_id, kind, active_version_id, superseded_versions,
  correction_id, request_sequence, receipt_sequence}]`:
  1. Seed `active[object_id] = object_id` for every `REVIEW_REQUIRED` object in the
     impact report.
  2. Walk `evidence_impact_review` journal events (`record_recalculation`) in
     `sequence` order **for the same company** and apply
     `active[original_id] = replacement_output_id` only when both the original and
     the replacement are objects in the same impact report and the record is valid
     (`_recalculation_review_details`). Invalid/foreign records are skipped *or*
     raise if they are structurally attributable — reuse the existing
     `_foreign_impact_review_event` / `_recalculation_review_details` helpers so
     behavior matches the rest of the module.
  3. Report the terminal active version per object, plus the ordered chain of
     superseded versions.
- Expose it from `Reconciliation.impacts()` as an additional key so existing
  `review_history`/`objects` consumers are unaffected.
- Extend `contracts/brain.reconciliation.v1.schema.json`'s `impact` definition with
  the new optional properties (`calculation_transitions`, `latest_active_versions`)
  and the `consumerDependency` definition with `lineage_references` and
  `lineage_review_required` — these are already emitted by F01 and currently violate
  the contract (`additionalProperties: false`). This repairs a real contract drift.
- Tests: new tests in `test_02i_recalculation_lineage_r3.py` (or a new
  `test_02i_unified_projection.py`) covering:
  - projection with 0, 1, and 3 successive record_recalculation receipts;
  - projection ignores receipts for other objects/companies;
  - projection is read-only (checkpoint unchanged) and deterministic;
  - schema conformance of the full `impacts()` payload.

### 6.2 P2 — mutation survivor closure (tests only)

- M03 (`input_manifest_sha256` in proof): test that a receipt whose stored
  `input_manifest_sha256` differs from the manifest digest is rejected and leaves no
  event.
- M04 (manifest self-hash): test that a request whose `input_manifest` does not hash
  to `input_manifest_sha256` is rejected.
- M11 (duplicate references): test that a manifest referencing the same evidence
  twice raises `duplicate calculation evidence reference`.
- M12 (original content identity): test that a tampered stored calculation body is
  rejected before manifest construction.
- M05/M07/M13 (F01 shapes): add equivalent tests to the extent the F01 code path
  permits (M05 identity binding: manifest with wrong correction_id/object_id
  rejected; M13: attestation only for the latest request per object — already partly
  covered, add explicit superseded-request assertion).
- M01/M02/M06/M09/M10: re-run the original mutation harness against the F01 source
  with recovered selectors; record DETECTED/NOT EXECUTED with exact reasons.
- Closure F1 (post-review): corrected the harness to compile mutated modules and
  separate behavioural detections from syntax/process/collection artifacts; replaced
  the invalid M13 and artifact-prone M06/M09 definitions; added a deterministic M10
  test.

### 6.3 P3 — reconstructed A–L scenarios and negative paths (tests only)

Add a reconstructed scenario matrix test (explicitly labeled *reconstructed, not
authentic*). Actual reconstructed coverage after the unified build: **A, B, C, D, E,
I, J and L only**. **F, G, H and K are NOT TESTED** and have no reconstructed
coverage. Authentic original A–L evidence is unavailable, and historical R2/R3 branch
records are not authentic execution of the original scenarios (closure F2).

### 6.4 P4 — contract/schema documentation updates

- Update `contracts/brain.reconciliation.v1.schema.json` (P1).
- Update `docs/RECALCULATION_SCOPE.md` to describe the projection and state the
  actual verified status.
- Update `docs/OPERATING_V09.md` (schema references, verified environment).
- Regenerate/update `SHA256SUMS` for the package.

### 6.5 P5 — packaging and evidence

- Run the full suite (sharded) with the SQLite shim, record commands/versions/counts/exit codes.
- Re-run standalone verifiers and `check_cli_contract.py`.
- Regenerate manifests and produce a fresh delivery ZIP with HTTP-free deterministic
  ordering, then verify its integrity, file count, and SHA-256.
- Write `reports/unified/UNIFIED_BUILD_ACCEPTANCE_REPORT.md` and update the ledger.

## 7. Out of scope / not authorized in this session

- Any change to `main`, merging into `main`, closing or merging PR #18 — not performed.
- Deleting branches, rewriting history, force-pushing — not performed.
- Production authorization or promotion — production remains LOCKED.
