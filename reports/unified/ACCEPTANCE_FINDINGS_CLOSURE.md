# ACCEPTANCE FINDINGS CLOSURE — SUPER SEZAR BRAIN v0.9 UNIFIED NONPROD

**Branch:** `arena/50c0e895-draft`
**Reviewed commit (first build):** `67afc2ec8429ec8f0ec8e2731a98c94e72bc6bdb`
**Independent review:** `/home/user/INDEPENDENT_ACCEPTANCE_REVIEW.md` (external to this
repository, not committed, unmodified by this closure) — verdict
**CONDITIONALLY ACCEPTED — NONPROD**, production **LOCKED**, conditions 1–6, defects D1–D8.
**Closure date:** 2026-12-18 (UTC)
**Status:** findings closure complete — **verdict remains CONDITIONALLY ACCEPTED — NONPROD;
PRODUCTION REMAINS LOCKED**. This document is a build record, not an independent sign-off,
and it does not start or replace an independent acceptance review.

> Scope: a bounded closure of the acceptance findings F1–F6 only. No new development
> cycle. No promotion to production. No product behaviour was changed except the
> dead-parameter removal in F6 and one test-fixture correction recorded in §7.

---

## 1. Finding-by-finding disposition

| ID | Acceptance finding (source) | Action taken | Result |
|---|---|---|---|
| **F1** | Mutation claim "13/13 DETECTED" not supportable (D1): M13 replacement `IndentationError` (0 tests ran); M06 `raise SystemExit(0)` artifact; M09 70-error cascade; harness counted `DETECTED` on `exit_code != 0` alone | Harness rewritten: compile-check each mutated module, separate `behavioral` from `INVALID` / `ARTIFACT`, exclude the structural selector test, enumerate FAIL/ERROR ids and expected-test hits; M06/M09/M13 replacement definitions corrected; deterministic M10 test added | **CLOSED** — 13/13 **behavioural** DETECTED, each with its `expected_detected_by` test hit; see §3 |
| **F2** | A–L scenario grouping (D3) contradicted the historical R2/R3 branch records; authentic evidence missing | Corrected statements everywhere: authentic A–L is NOT TESTED for all letters; reconstructed coverage exists for **A, B, C, D, E, I, J, L** only; **F, G, H, K** have no reconstructed coverage; historical branch records are not authentic execution | **CLOSED (documentation)** — limitation preserved; no authentic closure claimed |
| **F3** | Two undocumented behavioural differences of `impacts()` vs F01 (D4): (a) malformed same-company review event with no calculation objects now raises; (b) malformed foreign-company review event with calculation objects is now ignored | Documented in `docs/RECALCULATION_SCOPE.md` and builder report §5; two tests added | **CLOSED** — `test_malformed_same_company_review_event_fails_closed_without_calculations`, `test_malformed_foreign_company_review_event_is_ignored` |
| **F4** | Test module counts wrong in four places (D2): README/COMPLETION_REPORT/LEDGER said 41 modules, report §6 said 40 (F01); manifest `contracts: 9` label ambiguity (D7) | Corrected to **440 tests / 40 modules** (F01 **417 / 39**) in `README.md`, `COMPLETION_REPORT.md`, `UNIFICATION_LEDGER.md`, `RECONCILIATION_AND_IMPLEMENTATION_PLAN.md`, builder report §6/§7/§9, ledger; manifest refreshed; `contracts_breakdown` added (7 JSON Schemas + 2 Markdown public contracts) | **CLOSED** |
| **F5** | Lock-pin deviation (D5): locks pin `pycparser==3.0` for CPython 3.12; environment has `pycparser 3.12` on CPython 3.11.2; CPython 3.12 / lock-exact NOT TESTED | Recorded in a new "Unified NONPROD lock deviation (measured)" section of `docs/SQLITE_RUNTIME_REQUIREMENTS.md`, plus pointers in `README.md`, `docs/OPERATING_V09.md`, `docs/RECOMMENDATION_IDEMPOTENCY.md`, `docs/SECURITY_CORRECTION_V09.md`, builder report §8/§13, manifest `tests.environment.lock_deviation`; no package installed or changed | **CLOSED (recorded limitation)** — CPython 3.12 remains **NOT TESTED**; no exact lockfile-reproducibility claim is made |
| **F6** | Dead `transitions` parameter on `_latest_active_projection(conn, report, transitions)` (D6) | Parameter removed; signature is now `_latest_active_projection(conn, report)`; the single caller and the docstring's validation-scope paragraph updated | **CLOSED** — no behaviour change (the parameter was provably unread) |

Also dispositioned from the review's defect list:

| Defect | Disposition |
|---|---|
| D8 — builder `test_release_security` log predated final commits | Re-run in the closure on the final tree: **22 tests OK, exit 0**; log refreshed (`reports/unified/evidence/verifiers/test_release_security.log`) |
| D1–D7 | Addressed by F1–F6 above; every claim corrected in place with the measured numbers |

**Independent review preserved.** `/home/user/INDEPENDENT_ACCEPTANCE_REVIEW.md` was not
edited, moved, deleted, or recommitted. Its original verdict, defects, and evidence stand
as written. A separate full independent review was **not** started (not authorised here).

---

## 2. What changed since the reviewed commit

All changes are on `arena/50c0e895-draft`, applied as a single closure commit on top of
`67afc2e`. No commit was rewritten; no other branch or PR was touched; `main` untouched.

| File | Change | Reason |
|---|---|---|
| `…/runtime/rc3/independent/reconciliation.py` | `_latest_active_projection(conn, report)` — unused `transitions` parameter removed, caller updated, docstring aligned | F6 (D6) |
| `…/runtime/tests/test_02i_unified_lineage_projection.py` | +3 tests (2 `impacts()` F01-difference tests, 1 deterministic M10 test); M13 test rewritten to the discriminating two-requests-before-calculation form; authentic→reconstructed rename with module docstring disclosure; concurrency test fixture ordering fix (§7) | F1, F3, F2 labelling, §7 |
| `…/README.md`, `…/COMPLETION_REPORT.md` | counts 440/40, 23 tests, F3 differences, F5 caveat | F4, F5 |
| `…/docs/RECALCULATION_SCOPE.md` | helper-signature note; "Deliberate `impacts()` differences from F01" (2 items + covering test names) | F3, F6 |
| `…/docs/SQLITE_RUNTIME_REQUIREMENTS.md` | new "Unified NONPROD lock deviation (measured)" section | F5 |
| `…/docs/OPERATING_V09.md`, `…/docs/RECOMMENDATION_IDEMPOTENCY.md`, `…/docs/SECURITY_CORRECTION_V09.md` | F5 lock-deviation pointer | F5 |
| `…/SHA256SUMS`, `…/provenance/UNIFIED_DELIVERY_MANIFEST.json` | regenerated (440/40, `unified_added: 23`, `f01_baseline`, contracts breakdown, acceptance note, mutation detail, lock deviation) | F4, F5, F1 |
| `reports/unified/mutation_validation.py` | rewritten harness (compile gate, behavioural classification, expected-test hits, corrected M06/M09/M13) | F1 |
| `reports/unified/evidence/mutation/{mutation_results.csv,mutation_summary.json}`, `evidence/mutation_run.log` | regenerated | F1 |
| `reports/unified/evidence/unified-full/*` | post-closure full regression (440 tests, 2 shards, OK); `unified-full-attempt1/` preserves the first post-closure run and its one concurrency fixture error | §4, §7 |
| `reports/unified/evidence/matrix/*` | focused items re-run; item 02 merged (440), item 06 corrected, item 16 re-run on the new `SHA256SUMS` | §4 |
| `reports/unified/evidence/verifiers/*` | 7 verifiers, CLI contract, `test_release_security.py` re-run on the closure tree | §4, D8 |
| `reports/unified/{UNIFIED_BUILD_ACCEPTANCE_REPORT.md,UNIFICATION_LEDGER.md,RECONCILIATION_AND_IMPLEMENTATION_PLAN.md}` | findings closed in place; stale counts, mutation wording, A–L wording, signature, F-03 row corrected | F1–F6 |
| `reports/unified/refresh_manifests.py` | counts (440/40, `unified_added: 23`), `f01_baseline`, `contracts_breakdown`, acceptance note, mutation `detection_kind`, lock deviation | F4, F5, F1 |
| `SUPER_SEZAR_BRAIN_v0.9_UNIFIED_NONPROD.zip` + `reports/unified/evidence/zip_integrity.json` | rebuilt because tracked delivery content changed (product docs, `reconciliation.py`, test module, `SHA256SUMS`, manifest) | strictly necessary repack |
| `reports/unified/ACCEPTANCE_FINDINGS_CLOSURE.md` | this record | deliverable |

Product code touched: only `reconciliation.py` (F6 dead parameter; no behaviour change).
All other product-file edits are tests and documentation.

---

## 3. F1 — mutation validation, corrected campaign

Harness: `reports/unified/mutation_validation.py`. For each of M01–M13 it confirms the
recovered selector occurs exactly once in the unified source, applies the replacement in
an isolated copy of `runtime/` + `contracts/`, **compiles the mutated module**
(`py_compile`), and runs the focused regression set.

Classification (`detection_kind`):
- `behavioral` — at least one non-structural test FAILs/ERRORs on an assertion in the
  mutation's `expected_detected_by` set;
- `INVALID` — mutated module fails to compile (syntax error); no tests run;
- `ARTIFACT` — collection failure, import error, or process exit masking tests;
- the structural selector-presence test
  (`test_m01_m02_m06_m07_m09_m10_selectors_exist_in_unified_source`) is excluded from
  behavioural classification.

Result: **13/13 `behavioral` DETECTED**, exit 0. Machine-readable:
`reports/unified/evidence/mutation/mutation_summary.json`,
`reports/unified/evidence/mutation/mutation_results.csv` (columns include
`detection_kind`, `expected_detected_by`, `detection_detail`, `detail`),
full console capture `reports/unified/evidence/mutation_run.log`.

| ID | Status | Kind | Expected detecting test | FAIL/ERROR |
|---|---|---|---|---|
| M01_receipt_exact_compare | DETECTED | behavioral | `test_multiple_corrections_require_a_fresh_complete_manifest` (+ `test_additional_evidence_rejected_without_attestation_or_receipt` hit) | 5F / 0E |
| M02_generation_exact_compare | DETECTED | behavioral | `test_additional_evidence_rejected_without_attestation_or_receipt` | 9F / 0E |
| M03_manifest_sha_in_proof | DETECTED | behavioral | `test_generation_receipt_rejects_manifest_mismatch_and_duplicates` | 2F / 0E |
| M04_manifest_self_hash | DETECTED | behavioral | `test_m04_manifest_digest_field_must_match_its_manifest` | 1F / 0E |
| M05_manifest_identity_binding | DETECTED | behavioral | `test_m05_manifest_object_binding_must_match_request` | 1F / 0E |
| M06_legacy_guard | DETECTED | behavioral | `test_legacy_request_requires_reissue_and_recalculation` | 0F / 1E |
| M07_proof_request_sequence | DETECTED | behavioral | `test_m07_generation_receipt_is_bound_to_the_named_request_sequence` | 1F / 0E |
| M08_single_receipt | DETECTED | behavioral | `test_precomputed_output_cannot_be_retroactively_recorded_as_recalculation` | 3F / 0E |
| M09_commit_inside_try | DETECTED | behavioral | `test_commit_failure_rolls_back_manifest_and_releases_connection` (+ `test_failed_commit_and_rollback_discard_connection_and_release_lock`) | 1F / 1E |
| M10_performance_sort | DETECTED | behavioral | `test_m10_expected_inputs_normalizes_evidence_order` | 1F / 1E |
| M11_manifest_duplicate_refs | DETECTED | behavioral | `test_m11_duplicate_calculation_evidence_reference_is_rejected` | 1F / 0E |
| M12_original_content_identity | DETECTED | behavioral | `test_m12_tampered_stored_calculation_body_is_rejected` | 1F / 0E |
| M13_attest_latest_request_only | DETECTED | behavioral | `test_m13_attestation_is_bound_to_latest_request_per_object` | 1F / 9E |

**Corrected definitions (first-build → closure):**
- **M13**: first-build `latest[object_id] = row["sequence"]` alone caused an
  `IndentationError` (invalid). Closure replacement drops the `if object_id not in latest:`
  guard so every request overwrites `latest[object_id]` while still appending to
  `requests`: `latest[object_id] = row["sequence"]; requests.append((row, details))`.
  Detected by the rewritten two-requests-before-calculation test asserting the receipt
  binds `request_sequence` to the latest request.
- **M06**: first-build `raise SystemExit(0)` was an artifact. Closure replacement disables
  the legacy-manifest guard with `if False:` (the `raise` body kept) — a faithful guard
  mutation, detected by `test_legacy_request_requires_reissue_and_recalculation`.
- **M09**: first-build 70-error blast. Closure replacement is the faithful
  "COMMIT moved out of the `try` into `else:`" `db.transaction()` restructure, detected
  by the commit-failure rollback assertion.
- **M10**: detection was non-deterministic until the new
  `test_m10_expected_inputs_normalizes_evidence_order` was added; `EXPECTED_TESTS["M10_performance_sort"]`
  now points at it.

**Labelling retained:** the *recovered* selectors are reconstructed for the unified
source shape and are **not** the original literal R2/R3 selectors; reconstructed
selectors do not establish the authenticity of the original R2/R3 mutation definitions.
M04/M05/M07/M11/M12 are detected only by the newly authored `MutationSurvivorTests`.
The original R3 branch record (M01/M02/M06/M07/M09/M13 NOT EXECUTED;
M03/M04/M05/M11/M12 NOT DETECTED) is a historical branch record and was not re-run.

---

## 4. Verification re-runs on the closure tree (freshly executed)

Environment unchanged: CPython 3.11.2, SQLite 3.51.1 through
`pysqlite3-binary==0.5.4.post2` and the temporary `sqlite3` shim on `PYTHONPATH`;
no dependency installed. Commands and environment match the builder report §9.

| Check | Result | Evidence |
|---|---|---|
| Full runtime regression, 2 shards | **PASS — 440 tests (220 + 220), both `OK`, exit 0**, 1201.5 s | `reports/unified/evidence/unified-full/shard-{0,1}.log`, `summary.json` |
| First post-closure run (preserved) | 440 tests, shard-0 OK, shard-1 **1 ERROR** (concurrency fixture race, §7) | `reports/unified/evidence/unified-full-attempt1/` + `README.txt` |
| Mutation validation M01–M13 | **PASS — 13/13 behavioural DETECTED**, exit 0 | §3 |
| Focused matrix items 01,03–05,07–15 | **PASS**, exit 0 (14, 27, 18, 8, 10, 7, 11, 11, 7, 58, 7, 4, 29 tests) | `reports/unified/evidence/matrix/` |
| Matrix item 02 (merged) | **PASS — 440** | `matrix/summary.json` |
| Matrix item 06 | **PASS — 13/13 behavioural** | `matrix/summary.json` |
| Matrix item 16 — `sha256sum --strict -c SHA256SUMS` | **PASS — 183 entries**, exit 0 | `matrix/16_package_manifest_integrity.log` |
| Matrix overall | **16/16 PASS** | `reports/unified/evidence/matrix/summary.json` |
| Standalone verifiers (7) | **PASS — all exit 0** | `reports/unified/evidence/verifiers/verify_*.log` |
| CLI contract parity | **PASS — 120 operations** | `reports/unified/evidence/verifiers/check_cli_contract.log` |
| Release-security test | **PASS — 22 tests OK, exit 0**, 214 s | `reports/unified/evidence/verifiers/test_release_security.log` |

---

## 5. Package rebuild (strictly necessary repack)

The tracked delivery changed (product docs, `reconciliation.py`, test module,
`SHA256SUMS`, manifest), so the delivery ZIP was rebuilt with the existing deterministic
builder (`reports/unified/package_delivery.py`).

| Field | First build (`67afc2e`) | Closure |
|---|---|---|
| Size | 538,743 bytes | **541,910 bytes** |
| SHA-256 | `48ce7540…8420` | `638d81ade9677f374939989d0d4ab3ccf29a843a8fff643d94c6f324e035bf0f` |
| `manifest_sha256` | `0abf2142…3d1e3` | `0b2050d3df5c1d4f3234a4e72bc4f73f13cbe488054f5e664b7b4c2d39179eaa` |
| Members | 184 | 184 |

Verification (freshly executed on the closure ZIP):
- `zipfile.testzip()` → `None`; member names == `git ls-files` of the package (184 == 184);
  no `__pycache__`/`.pyc`/`.DS_Store` members; every member byte-identical to the tracked
  file it names (0 mismatches).
- Extracted ZIP: `sha256sum --strict -c SHA256SUMS` → 183 `: OK`, exit 0.
- **Reproducible:** a second rebuild produced the same SHA-256 `638d81ad…`.
- Record: `reports/unified/evidence/zip_integrity.json`.

The ZIP digest stays outside the package (no self-referential digest cycle), as before.

---

## 6. Claims corrected (D1–D8)

| Claim (first build) | Corrected statement |
|---|---|
| "13/13 DETECTED" from exit-code alone (M13 invalid, M06/M09 artefacts) | "13/13 **behavioural** DETECTED" with the rewritten harness; M06/M09/M13 definitions valid; behavioural assertion required; reconstructed selectors labelled |
| "437 tests across 41 test modules" (README, COMPLETION_REPORT, LEDGER); "417 across 40 modules" (report §6) | **440 tests across 40 modules**; F01 **417 across 39** |
| A–L "reconstructed A,B,C,D,E,I,J,L / F,G,H,K NOT TESTED" presented without the branch-record contradiction | Authentic A–L **NOT TESTED for all letters**; reconstructed coverage **A,B,C,D,E,I,J,L** only; **F,G,H,K** no coverage; historical branch records are not authentic execution |
| `impacts()` differences vs F01 undocumented | Documented (2 items) in `docs/RECALCULATION_SCOPE.md` and report §5, each with a covering test |
| Lock pin `pycparser==3.0` for CPython 3.12 unmentioned | Measured deviation recorded; CPython 3.12 / lock-exact **NOT TESTED**; no dependency changed |
| `_latest_active_projection(conn, report, transitions)` dead parameter | Removed; signature `_latest_active_projection(conn, report)` |
| manifest `contracts: 9` implied 9 schemas | `contracts_breakdown`: 7 JSON Schemas + 2 Markdown public contracts (`contracts_note`) |
| `test_release_security` log predated final commits | Re-run on closure tree: 22 OK, exit 0; log refreshed |

---

## 7. Post-closure regression finding (recorded, fixed in test fixture only)

The first post-closure full regression had **1 ERROR** (shard-1, preserved under
`reports/unified/evidence/unified-full-attempt1/`):
`test_concurrent_same_request_key_accepts_once` raised
`ValueError: audit chain has orphaned links` inside `Brain.__init__` →
`verify_database()` → `audit_integrity.verify()`.

Root cause (reproduced deterministically): `audit_integrity.verify()` reads `journal`
and `COUNT(*) FROM audit_links` as two separate autocommit statements on a connection
not inside a read transaction. When a concurrent writer commits between the two
statements, the count no longer matches the scanned journal rows and the verifier
raises. In this test the writer committed while the *other* worker was still opening its
`Brain` (construction runs `verify_database()`), so the race was in fixture setup, not in
receipt recording.

Correction: the test now opens both `Brain` instances first and synchronises the two
workers on a `threading.Barrier(2)` before racing `review_impact`; the assertions are
unchanged (both calls return identical receipts; exactly one `record_recalculation`
receipt recorded). Re-verified: 15/15 isolated repeats OK, module 23/23 OK, full suite
440/440 OK. No product code was changed for this; the verification-read concurrency
characteristic is an observation recorded here, not altered.

---

## 8. Limitations that remain in force (unchanged by closure)

1. **Verdict unchanged:** CONDITIONALLY ACCEPTED — NONPROD. **Production LOCKED.** No
   production promotion; no production-scale data, real provider integration, second
   database, or physical two-node deployment is claimed.
2. **Authentic R2-IR A–L evidence unavailable.** Authentic scenarios NOT TESTED; only
   reconstructed coverage A, B, C, D, E, I, J, L exists; F, G, H, K none.
3. **CPython 3.12 / lock-exact environment NOT TESTED.** Runs used CPython 3.11.2 with
   SQLite 3.51.1 via the shim and `pycparser 3.12` versus pin `3.0`.
4. **Mutation selectors reconstructed**; they do not establish the authenticity of the
   original R2/R3 mutation definitions.
5. **`verify_v4_upgrade.py` and `verify_overlay.sh` NOT RUN** (pinned historical ZIP
   artifacts absent; both fail closed) — consistent with F01 and the review.
6. **No CI** (N-03 BLOCKED).
7. **No second independent review** was performed; this closure is a build record.

---

## 9. Verdict statement

This closure addresses every condition attached to the independent NONPROD acceptance
(conditions 1–6) and every defect D1–D8 in disposition, with freshly executed evidence
recorded under `reports/unified/evidence/`. It does **not** alter the independent
review's verdict or evidence, does not promote to production, and does not claim
authentic historical A–L evidence or CPython 3.12 / lock-exact compatibility.

**Final status: CONDITIONALLY ACCEPTED — NONPROD. PRODUCTION: LOCKED.**
