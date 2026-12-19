# POST-FREEZE ACCEPTANCE COMPLETION REPORT — SUPER SEZAR BRAIN v0.9 UNIFIED NONPROD

**Date:** 2026-12-19 (UTC)
**Task:** identify and close the remaining genuine acceptance gaps toward FULLY ACCEPTED — NONPROD
**Reference freeze (unchanged):** `arena/50c0e895-draft` @ `d38814a75df539d39387d853f42ba7777b9d33d3`
**Working branch:** `engineering/super-sezar-brain-v0.9-acceptance-completion` (isolated; HEAD = frozen commit)
**Production:** **LOCKED** — no production deployment, no production-readiness claim

---

## 1. Executive status

**Outcome: CONDITIONALLY ACCEPTED — NONPROD (unchanged). FULLY ACCEPTED — NONPROD is not achieved.**

One genuine gap was closed by verification (gap B — runtime compatibility on the pinned
CPython 3.12 target with the exact hash-pinned dependency lock: **PASS**). Two gaps remain open
because the required historical artifacts are **not present** in the repository or any reachable
source (gap A — authentic A–L fixture; gap C — the RC3 v3 overlay archive), and one gap fails on a
pinned historical script whose expectations are stale relative to the current runtime (gap C — V4
script; the archive itself is authentic and was verified). Gap D (independent review of the
post-closure changes) was performed as a builder-side, evidence-backed review and **does not
constitute an independent acceptance verdict**.

No product source, schema, contract, or test was modified in this task. No behaviour changed.
All new output is under `reports/acceptance_completion/` on the isolated working branch.

---

## 2. Frozen reference identity (verified, unchanged)

| Item | Value |
|---|---|
| Repository | `firstknight75-ops/Draft` |
| Reference branch | `arena/50c0e895-draft` |
| Frozen commit | `d38814a75df539d39387d853f42ba7777b9d33d3` |
| Parent | `67afc2ec8429ec8f0ec8e2731a98c94e72bc6bdb` |
| Reference package | `SUPER_SEZAR_BRAIN_v0.9_UNIFIED_NONPROD.zip` |
| Package SHA-256 | `638d81ade9677f374939989d0d4ab3ccf29a843a8fff643d94c6f324e035bf0f` (observed equal on the work branch) |
| `SHA256SUMS` digest | `0b2050d3df5c1d4f3234a4e72bc4f73f13cbe488054f5e664b7b4c2d39179eaa` (183/183 OK) |
| F01 base ancestry | `b5f546f5` → `d38814a` (ancestor check PASS) |
| Origin equality | `refs/heads/arena/50c0e895-draft` == `d38814a…` (git ls-remote) |

Not modified, committed to, rebased, reset, merged, or deleted: the frozen branch, `main`
(`7188913`, unchanged), PR #18 (OPEN, head `943ec387…`, unchanged).

---

## 3. Working branch identity

| Item | Value |
|---|---|
| Branch | `engineering/super-sezar-brain-v0.9-acceptance-completion` |
| Created from | `d38814a75df539d39387d853f42ba7777b9d33d3` (exact frozen commit) |
| HEAD | the report+evidence commit that is the direct child of `d38814a` on this branch (`git rev-parse HEAD`; commit message: "docs: post-freeze acceptance completion report and CPython 3.12 verification evidence") |
| Base commit | `d38814a75df539d39387d853f42ba7777b9d33d3` (frozen reference commit; unchanged) |
| Clean tree at start | Yes — only `reports/acceptance_completion/` added by this task |
| Ancestry | Branch was created at the frozen commit; the frozen commit `d38814a` is an ancestor of (and initially equal to) this branch's HEAD; only `reports/acceptance_completion/` is added on top |
| Isolation | Local-only branch; no push required for this task; `main` and PR #18 untouched |

---

## 4. Gap assessment matrix

| Gap | Requirement | Evidence available | Verification performed | Result | Remaining action | Blocks FULLY ACCEPTED — NONPROD? |
|---|---|---|---|---|---|---|
| **A** | Authentic R2-IR A–L scenarios executed from the original fixture | No authentic fixture in any ref/release/history; original harness files and ZIP/bundle hashes are recorded in a branch report but the artifacts themselves are absent; branch-local R2/R3 report CSVs exist as records only | Full search: all 44 origin heads, all-ref tree listing, added-file history, GitHub releases/issues API; inspected branch reports and logs | **NOT TESTED** | Obtain the original R2-IR review bundle (`upload/prompt-02i-ir-reports.zip` sha256 `5f4c75a1…`, or `upload/02i-ir-review.bundle` sha256 `7e269bf5…`) and/or the three harness files (`review_harness.py` `9059236c…`, `extra_probes.py` `f124989c…`, `mutation_check.py` `cfae2ce6…`), plus the 02I-R2 instruction text defining A–L; then run the authentic A–L executable | **YES** |
| **B** | Pinned CPython 3.12 target, exact locked dependency versions incl. `pycparser`, isolated env, tests | CPython 3.12.16 (upstream archive sha256 `ed82eead…` verified against the GitHub release digest); SQLite 3.54.1 native; venv created; all 9 lock entries hash-verified from the audit lock | Full suite **440/440 OK**, 2 shards, exit 0; 7 verifiers + CLI parity (120 ops) exit 0; `test_release_security` 22 OK; schema check 7/7; mutation 13/13 behavioural; focused modules 139 OK | **PASS** | None for the locked CPython 3.12 / SQLite 3.54.1 / glibc 2.36 linux-x86_64 environment; target hosts still record their own measured environment | No (closed) |
| **C1** | Historical V4 upgrade verification from the exact pinned V4 archive | V4 archive present at `origin/acceptance/v4-evidence-verification` (ebd5752), sha256 `f4df64c3…` = script pin | `verify_v4_upgrade.py /tmp/v4.zip --from-schema 4` → **FAIL** (`assert after["schema"] == 10`); same failure on the F01 baseline tree; script unchanged since F01; manual flow: schema 4→21, historical replay equal `true`, prior backup recovery equal `true`, repeat recommend checksum differs deterministically because schema ≥ 11 adds `confidence_assessment` to the trace (D08) | **FAIL (script stale; not a product regression)** | The pinned script's two assertions are schema-10-era (`schema==10`, repeat checksum equal to v4). Fixing it is a product-doc/verification change requiring a decision and an isolated change with a reproduced defect; not made in this read-only-scope task | **YES** (until resolved or dispositioned) |
| **C2** | RC3 overlay verification against `SUPER_SEZAR_RC3_PHASE1_2026-12-12_NONPROD_v3.zip` (sha256 `2ff5c711…`) | Archive absent from every ref and from all history | `verify_overlay.sh` with no argument prints usage (exit 2); archive not found in any ref/history | **NOT TESTED** | Obtain the exact RC3 v3 archive (sha256 `2ff5c711…`) and run `verify_overlay.sh <archive>` | **YES** |
| **D** | Independent review of post-closure changes (`67afc2e..d38814a`, 11 product paths, especially `reconciliation.py`) | All closure artifacts in the frozen commit | Builder-side review of the 11-path diff and F1–F6 evidence: F6 confirmed (the `transitions` parameter was unread at `67afc2e`, single caller, signature now 2-arg, no behaviour change); F1 re-run under 3.12 reproduced 13/13 behavioural with identical per-mutation fail/error counts; F2/F3/F4/F5 claims checked against the committed files; no test weakening (assertions unchanged apart from docstrings/a rename); mutation harness has no product-side effects | **PASS (builder-side review only)** | A genuinely independent reviewer must confirm before any promotion decision; this report is **not** an independent acceptance verdict | No (advisory), but independence is still required |
| **E** (CI) | CI execution evidence | No workflow run for `d38814a` (0 runs); workflow branch filters do not include the frozen branch | GitHub Actions API checked | **BLOCKED / NOT TESTED** | CI was unavailable for this branch, as recorded previously; not closed by this task | No (environment; recorded) |

Supporting machine-readable evidence: `reports/acceptance_completion/evidence/`.

---

## 5. Evidence and test execution record

All executions below were **freshly executed in this task** on the isolated branch at the frozen
commit, using the pinned CPython 3.12 environment (§6). Python 3.11.2 / SQLite 3.51.1 shim runs
from the frozen evidence are historical and are **not** re-used here.

| # | Command (cwd = package unless noted) | Result | Log |
|---|---|---|---|
| 1 | `SHARDS=2 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<pkg>/runtime:<pkg>/runtime/tests /tmp/venv312/bin/python reports/unified/run_tests.py reports/acceptance_completion/evidence/runtime-312/full` | **PASS — 440 tests, 220 + 220, both `OK`, exit 0**, 1050.4 s | `evidence/runtime-312/full/shard-{0,1}.log`, `summary.json` |
| 2 | Focused (cwd = package): `/tmp/venv312/bin/python -m unittest tests.test_sqlite_runtime_requirements tests.test_f01_precision_policy tests.test_event_contracts tests.test_02i_unified_lineage_projection tests.test_02i_r_exact_inputs tests.test_02i_recalculation_ordering tests.test_02i_recalculation_lineage_r3` | **PASS — 139 tests OK, exit 0** | `evidence/runtime-312/focused/focused-modules.log` |
| 3 | Focused closure tests: `…UnifiedLineageProjectionTests.test_malformed_same_company_review_event_fails_closed_without_calculations` and `…test_malformed_foreign_company_review_event_is_ignored` | **PASS — 2 tests OK, exit 0** | `evidence/runtime-312/focused/focused-closure-tests.log` |
| 4 | `python reports/unified/mutation_validation.py reports/acceptance_completion/evidence/runtime-312/mutation` | **PASS — 13/13 behavioural DETECTED**, exit 0; per-mutation fail/error counts identical to frozen CSV | `evidence/runtime-312/mutation/*` |
| 5 | 7 standalone `verification/verify_*.py` | **PASS — all exit 0** | `evidence/runtime-312/verifiers/*.log` |
| 6 | `verification/check_cli_contract.py` | **PASS — 120 operations** | `evidence/runtime-312/verifiers/check_cli_contract.log` |
| 7 | `verification/test_release_security.py` | **PASS — 22 tests OK, exit 0**, 171.3 s | `evidence/runtime-312/verifiers/test_release_security.log` |
| 8 | `Draft202012Validator.check_schema` on 7 `contracts/*.schema.json` | **PASS — 7/7** | `evidence/runtime-312/verifiers/schema_validation.log` |
| 9 | `sha256sum --strict -c SHA256SUMS` (package) | **PASS — 183/183 OK**; `SHA256SUMS` digest `0b2050d3…` | console record; §2 |
| 10 | `sha256sum SUPER_SEZAR_BRAIN_v0.9_UNIFIED_NONPROD.zip` | **`638d81ad…bf0f`** (matches frozen reference) | console record; §2 |
| 11 | `verify_v4_upgrade.py /tmp/v4.zip --from-schema 4` | **FAIL** at `assert after["schema"] == 10` (stale script; same on F01) | `evidence/v4_upgrade_script_run.log` |
| 12 | Manual V4 flow (same steps, no stale assertion) | schema 4→21; historical replay equal `true`; backup recovery equal `true`; repeat checksum differs deterministically (D08 confidence assessment) | `evidence/v4_upgrade_manual_flow.json` |
| 13 | `verify_overlay.sh` (no archive present) | **NOT TESTED** — usage printed, exit 2; archive absent | §4 C2 |

Historical evidence and newly executed evidence are kept separate: everything in
`reports/unified/**` and the frozen package `evidence/**` is historical and unchanged; everything
in `reports/acceptance_completion/**` is newly produced by this task.

---

## 6. Runtime and dependency compatibility results

**Target pinned environment (verified):**

| Item | Value |
|---|---|
| Python | CPython **3.12.16** (`main, Dec 1 2026`) from `python-build-standalone` release `20261201`; archive sha256 `ed82eead6b80ced86c75b6c7ecaa204e2dc4cb5b780eea0475f68414595afe55` = GitHub release digest (size 68,214,832 B) |
| Acquisition | GitHub release-asset host (`objects.githubusercontent.com`) was not reachable; the identical archive (hash-verified) was obtained from npm `@souther1/cpython-runtime-linux-x64@3.12.16` and the digest checked against the upstream release metadata before use |
| SQLite | **3.54.1** (native, bundled with the CPython build); no shim, no substitution; the host system SQLite 3.40.1 was not used |
| Platform | Linux x86_64, glibc 2.36 (Debian 12) |
| Virtual env | `/tmp/venv312` (outside the repository; not committed) |
| Installed packages (installed with `--require-hashes` from `verification/audit-test-requirements.lock.txt`) | exact 9 lock entries: `cryptography 50.0.0`, `cffi 2.1.1`, **`pycparser 3.0`**, `jsonschema 4.26.0`, `attrs 26.1.0`, `jsonschema-specifications 2025.9.1`, `referencing 0.37.0`, `rpds-py 2026.9.1`, `typing_extensions 4.16.0` |
| Lock resolution | All 9 lock `--hash=sha256:` values matched the exact PyPI files for CPython 3.12 linux-x86_64 (`evidence/lock_hash_resolution.json`); `cryptography` resolves to the `cp311-abi3-manylinux_2_34_x86_64` wheel (glibc ≥ 2.34 required — host glibc 2.36 satisfies it) |
| System Python | `/usr/bin/python3` → 3.11.2, untouched; nothing installed into it |
| pycparser | **`3.0`** (the lock pin), unlike the earlier 3.11 environment which had `pycparser 3.12` |

**Results:** full suite 440/440, all verifiers, CLI parity 120 ops, release-security 22, schema 7/7,
mutation 13/13 behavioural — **all PASS** in this locked environment. This closes the previously
open "CPython 3.12 / lock-exact environment NOT TESTED" and "pycparser pin deviation" findings.

**Residual environment limitation:** one host only (this sandbox); other target hosts must still
record their own measured Python/SQLite/dependency versions and probe result. No CI run exists for
the frozen branch.

---

## 7. Historical evidence availability

| Artifact | Expected identity | Available? | Notes |
|---|---|---|---|
| R2-IR authentic review bundle | `upload/prompt-02i-ir-reports.zip` sha256 `5f4c75a1caa1fd07280c9abd3da75fe347c79ccbca6a8877a5114ca5dbaee76b` (or `upload/02i-ir-review.bundle` sha256 `7e269bf5d621be84b2cacfaf638ccaa68085e9dd49af99e6ae212cea84eded91`) | **No** | Referenced by branch report `reports/prompt-02i-r3/R3_REMEDIATION_REPORT.md`; not in any ref, release, or object store |
| R2-IR harness `review_harness.py` / `extra_probes.py` / `mutation_check.py` | `9059236c…` / `f124989c…` / `cfae2ce6…` | **No** | Same source report; absent |
| R2/R3 branch-local report records | `reports/prompt-02i-r3/A_L_SCENARIO_VALIDATION.csv` @ `e7171c0`, `reports/prompt-02i-r2/MULTI_CORRECTION_ADVERSARIAL_MATRIX.csv` @ `f3f22cf`, probe JSONs, `focused.log` | **Yes (branch records)** | Owner-authored branch records; **not** the authentic independently hashed fixture and not authentic execution of the original A–L scenarios. R3 report itself states "No independently hashed R2-IR A–L executable was recovered" and "NOT_TESTED — AUTHENTIC HISTORICAL FIXTURE UNAVAILABLE". Conflicting statuses across the two CSVs (e.g. E/I NOT TESTED in R3; B/E/F/G/H/I NOT_TESTED in R2) |
| V4 historical archive | `SUPER_SEZAR_BRAIN_NONPROD_ENGINEERING_V4.zip` sha256 `f4df64c3…` | **Yes** (at `origin/acceptance/v4-evidence-verification` ebd5752) | Identity matched; script run failed on stale assertions (§4 C1) |
| RC3 v3 overlay archive | `SUPER_SEZAR_RC3_PHASE1_2026-12-12_NONPROD_v3.zip` sha256 `2ff5c711…` | **No** | Absent from every ref and history |

Exact evidence required to close gap A (also in `evidence/gap_a_authentic_al_search.json`):
the original R2-IR bundle or the three harness files with the hashes above, plus the 02I-R2
instruction text that defines A–L. No artifact was recovered from an unverified source, and no
substitute was labelled as original.

---

## 8. Independent review of post-closure changes (gap D — builder-side, evidence-backed)

Scope: `67afc2e..d38814a`, 11 product-subtree paths + report/evidence changes.

| Closure item | Claim | Independent check | Conclusion |
|---|---|---|---|
| F6 | Unused `transitions` parameter removed from internal `_latest_active_projection` | AST check of `67afc2e`: 3-arg definition, `transitions` never referenced in the body, one 3-arg caller; at `d38814a`: 2-arg definition, one 2-arg caller; docstring paragraph added | **Supported — no behaviour change** |
| F1 | Harness corrected; 13/13 behavioural DETECTED | Re-executed under CPython 3.12.16: all 13 `DETECTED` / `behavioral`, per-mutation fail/error counts identical to the frozen CSV; the structural selector test is not in any `expected_detected_by`; M06/M09/M13 replacements are syntactically valid behavioural mutations | **Supported** |
| F2 | Authentic A–L NOT TESTED; reconstructed A,B,C,D,E,I,J,L only; F,G,H,K none | Files re-read; branch records confirm they are records, not the authentic fixture; R3 report confirms the fixture was never recovered | **Supported (gap remains open — gap A)** |
| F3 | Two `impacts()` differences documented and tested | Both tests present and pass under 3.12; docs updated | **Supported** |
| F4 | 440 tests / 40 modules; 417 / 39 F01; contracts 7+2 | Recollected on disk: 440 tests / 40 modules; `contracts/` 9 = 7 schemas + 2 markdown; README/completion/ledger/report consistent | **Supported** |
| F5 | pycparser lock deviation recorded; no install change | Lock unchanged; deviation note present; this task now verifies the lock exact (pycparser 3.0) on 3.12 | **Supported; superseded by the PASS in §6** |
| Test integrity | No test weakening or deletion | Diff of the test module: removed lines are only docstring edits, a `state`→`latest` variable refactor inside the M13 test, and a test rename (`authentic`→`reconstructed`); the renamed test body is assertion-identical | **Supported** |

**Distinctions stated explicitly:** this is *implementation verification* and *regression testing*
by the builder using independently re-executed evidence; it is **not** an independent acceptance.
No new independent acceptance verdict is claimed. A genuinely independent reviewer remains required
before any promotion consideration.

---

## 9. Remaining blockers

1. **Gap A — authentic R2-IR A–L fixture unavailable (NOT TESTED).** Requires the artifacts listed
   in §7. Not recoverable from repository history or GitHub.
2. **Gap C1 — `verify_v4_upgrade.py` fails against the authentic V4 archive** because two assertions
   are stale (`schema == 10`; repeat checksum equal to v4 checksum). Pre-existing since F01 and
   unchanged by the unified/closure work. Migration (4→21), historical replay, and prior-backup
   recovery all succeed in a manual reproduction of the same flow. Requires an owner decision and a
   minimal, defect-justified change to the script (and possibly the README wording) — not made
   here, since no silent behaviour change or speculative fix was authorised.
3. **Gap C2 — RC3 v3 overlay archive absent (NOT TESTED).** Requires `2ff5c711…`.
4. **CI — no workflow run for the frozen branch (BLOCKED / NOT TESTED).** Workflow branch filters do
   not include `arena/50c0e895-draft` or the work branch; no CI result exists.
5. **Independent acceptance after closure** has not been performed by an independent party.
6. **Production remains LOCKED**; no production readiness is claimed.

Not blockers, now closed: CPython 3.12 target environment; exact locked dependency versions incl.
`pycparser 3.0`; lock hash resolution; full regression and verifier runs on 3.12.

---

## 10. Final recommendation

- **Status remains: CONDITIONALLY ACCEPTED — NONPROD. PRODUCTION — LOCKED.**
- The product code and tests are unchanged and remain verified: 440/440 tests pass on the pinned
  CPython 3.12.16 / SQLite 3.54.1 environment with the exact hash-pinned dependency lock, plus all
  verifiers, CLI parity, release-security (22), schema validation (7/7), and mutation validation
  (13/13 behavioural).
- **FULLY ACCEPTED — NONPROD cannot be claimed** while gap A (authentic A–L) and gap C (V4 script
  disposition; RC3 overlay archive) remain open, and while no independent acceptance of the
  post-closure changes exists. Recommended next actions, in order:
  1. Obtain the original R2-IR bundle/harness (hashes in §7) from the owner and execute the
     authentic A–L scenario run.
  2. Decide the disposition of the stale `verify_v4_upgrade.py` assertions (update with a
     reproduced-defect justification, or formally retire the script from the README claim).
  3. Supply the RC3 v3 overlay archive or formally record the overlay check as not applicable.
  4. Run CI on the branch and commission an independent review of `67afc2e..HEAD`.
- No merge to `main`, no PR action, no branch deletion, no production authorisation was performed.

---

*Evidence root: `reports/acceptance_completion/evidence/` — `python312_environment.json`,
`runtime312_archive_identity.json`, `lock_hash_resolution.json`, `runtime-312/{full,focused,mutation,verifiers}/`,
`v4_upgrade_script_run.log`, `v4_upgrade_manual_flow.json`, `gap_a_authentic_al_search.json`,
`gap_c_historical_archives.json`.*
