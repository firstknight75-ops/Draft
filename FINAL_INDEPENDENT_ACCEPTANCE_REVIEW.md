# FINAL INDEPENDENT ACCEPTANCE REVIEW — SUPER SEZAR BRAIN v0.9

**Review type:** Final independent acceptance review (acceptance decision, not development)
**Date:** 2026-12-19 (UTC)
**Reviewer:** Independent acceptance reviewer (Arena Agent Mode), acting separately from the builder
**Evidence root added by this review:** `reports/final_independent_acceptance/` (this report + `evidence/`)

---

## 1. Executive verdict

# **VERDICT: CONDITIONALLY ACCEPTED — NONPROD**

**The product did NOT achieve FULLY ACCEPTED — NONPROD.** Production authorization remains
**LOCKED** and outside the scope of this review.

Mandatory NONPROD acceptance requirements remain unresolved and none of them has been waived
by an authorized decision-maker:

1. **Authentic R2-IR A–L scenarios: NOT TESTED** — the authentic fixture does not exist in any
   reachable repository object, ref, PR ref, release, or tag (independently re-searched).
2. **Reconstructed coverage for scenarios F, G, H, K: NOT TESTED** — no test in the reviewed
   tree exercises these four scenarios even in reconstructed form.
3. **`verify_v4_upgrade.py` prescribed execution: FAIL** — reproduced failing at
   `assert after["schema"] == 10`. The failure is demonstrably a **stale verification contract
   (verification-tool defect), not a product defect**, but no owner disposition exists and the
   package README still claims the script "proves migration, replay and recovery".
4. **RC3 v3 overlay verification: NOT TESTED** — the exact pinned archive
   (`sha256 2ff5c711…`) cannot be established; the archive present in the repository history
   hashes to `ae084ffd…` and is rejected by the script's own hash gate (reproduced).

Everything else mandatory for NONPROD acceptance that this reviewer could test was
**independently verified**, including a from-scratch reconstruction of the CPython 3.12.16 /
SQLite 3.54.1 / lock-exact environment with a full 440-test regression, all seven verifiers,
CLI parity (120 operations), release security (22 tests), seven JSON schemas, package
integrity, and the 13/13 behavioral mutation campaign. The verdict would flip to
**FULLY ACCEPTED — NONPROD** only after the four owner decisions in §11 are made (and, for
items 1–2, either evidence is supplied or explicit owner waivers are granted).

---

## 2. Exact repository, branch, and commit identities (independently verified)

| Item | Value | Verification |
|---|---|---|
| Repository | `firstknight75-ops/Draft` | `git remote -v` → `https://github.com/firstknight75-ops/Draft.git` |
| Review target (HEAD under review) | `82b56809ca2f614f4331aeb701cdd37be284cf1d` | `git rev-parse` == `refs/heads/engineering/super-sezar-brain-v0.9-acceptance-completion` on origin (`git ls-remote`) |
| Review-target commit message | `docs: post-freeze acceptance completion report and CPython 3.12 verification evidence` | `git log` |
| Review-target parent | `d38814a75df539d39387d853f42ba7777b9d33d3` (= frozen reference) | `git cat-file -p 82b5680…` |
| Frozen product reference | `arena/50c0e895-draft` @ `d38814a75df539d39387d853f42ba7777b9d33d3` | equals `refs/heads/arena/50c0e895-draft` on origin (`git ls-remote`) |
| Frozen parent | `67afc2ec8429ec8f0ec8e2731a98c94e72bc6bdb` | `git cat-file -p d38814a…` |
| Ancestry | `d38814a` → `82b5680` (1 commit); `67afc2e` → `d38814a` (1 commit); `b5f546f` (F01) ancestor of target (`b5f546f..d38814a` = 6 commits) | `git merge-base --is-ancestor`, `git log` — **after** `git fetch --unshallow` (see below) |
| `main` | `7188913dfff8f46ccea22638438c4fbc016d7fa1`, unchanged | `git ls-remote`, untouched by this review |
| PR #18 | OPEN, head `943ec387705a185221aff31d7bca37d958cb7406` (`arena/86a561cd-draft`) | `gh pr view 18` — **not closed or modified** |
| Tags / releases | none (0 tags, 0 releases) | `git ls-remote 'refs/tags/*'`, `gh api /releases` |
| Review branch (this report) | `arena/2efeef3f-draft` — session branch, **branched from the exact review target `82b5680…`** | see §3 branch-control disclosure |

**Shallow-clone disclosure:** the session clone started shallow (roots `7188913`, `82b5680`),
which masked parent links and produced spurious `is-ancestor` failures. The reviewer ran
`git fetch --unshallow` (and then fetched all 44 heads plus `refs/pull/1..18`) **before**
performing any ancestry or object-store verification. All ancestry results above are
post-unshallow. Machine-readable record: `reports/final_independent_acceptance/evidence/identity_and_integrity.json`.

---

## 3. Independence and methodology statement

**How this review was conducted:**

- The reviewer did **not** rely on the builder's conclusions, the acceptance-completion
  report's verdict, the prior conditional verdict, or the recorded mutation results as the
  basis for the decision. Each acceptance-relevant claim was re-derived from git objects,
  source, package bytes, or fresh execution.
- **Environment rebuilt from scratch:** the reviewer independently downloaded the pinned
  CPython 3.12.16 archive (npm source, SHA-256 `ed82eead…` verified equal to the GitHub
  release digest fetched from `api.github.com`), created a new venv (`/tmp/venv312rev`,
  distinct from the builder's recorded `/tmp/venv312`, which did not exist), and installed
  all nine lock entries with `pip --require-hashes` (hash-enforced against PyPI).
- **Fresh executions by the reviewer** (logs under `reports/final_independent_acceptance/evidence/`):
  full 440-test regression (2 shards, both OK); seven standalone verifiers; CLI contract
  parity; release-security suite; schema validation; mutation campaign M01–M13;
  `sha256sum --strict -c SHA256SUMS`; ZIP byte-integrity vs git; the packaged V4 script
  (expected-fail reproduction); a reviewer-authored V4 manual-flow harness (does not modify
  the packaged script or product); and `verify_overlay.sh` against the historical archive
  copy (expected hash-gate rejection).
- **Evidence review vs reproduction is labelled explicitly** in §4–§9 with the tags:
  **[IV]** independently verified · **[ER]** evidence reviewed, not re-executed by reviewer ·
  **[BA]** builder assertion · **[H]** historical record · **[M]** missing · **[RC]** reviewer conclusion.

**Independence limitations (disclosed):**

1. The prior external report `INDEPENDENT_ACCEPTANCE_REVIEW.md` (conditions 1–6, defects
   D1–D8) is referenced throughout the repository but is **not present in the repository or
   this environment** [M]. Its exact text could not be reviewed; its verdict is treated as
   historical [H]. This review defines its own criteria matrix (§10).
2. The builder and this reviewer executed on the **same sandbox host image** (single-host
   limitation, also acknowledged by the builder). The reviewer mitigated this by rebuilding
   the interpreter, venv, and dependency set from upstream sources rather than reusing any
   builder-provided environment (none existed).
3. Git objects and the working checkout are necessarily shared (content-addressed store);
   the reviewer verified object identities against origin refs rather than trusting the local state.
4. The requested review branch name could not be created: the session's branch-isolation
   rule prohibits this session from creating or pushing branches other than its assigned
   session branch `arena/2efeef3f-draft`. That session branch **is** based on the exact
   review target (`82b5680…`), so the review commit sits on an exact-descendant line of the
   review target with no other content. To materialize the requested name from this commit:
   `git branch review/super-sezar-brain-v0.9-final-independent-acceptance <report-sha> && git push origin review/super-sezar-brain-v0.9-final-independent-acceptance`
   (not executed by this session).

**Change control honored by this review:** no product source, tests, contracts, schemas,
frozen-reference content, or acceptance-completion content was modified; only
`reports/final_independent_acceptance/` was added. No merge to `main` or any branch, no PR
action (PR #18 remains OPEN), no branch deletion or rewrite, no production authorization.

---

## 4. Product integrity findings — **PASS**

1. **Exact frozen reference identity** [IV]: `d38814a75df539d39387d853f42ba7777b9d33d3`
   equals origin `refs/heads/arena/50c0e895-draft`; parent `67afc2e…` as claimed.
2. **Acceptance-completion branch ancestry** [IV]: exactly **one** commit separates the
   frozen reference from the review target: `82b5680…` whose only parent is `d38814a…`.
3. **No product/contract/schema/test modification after the freeze** [IV]:
   `git diff --name-only d38814a..82b5680` contains **27 files, all under
   `reports/acceptance_completion/`**; zero files outside that directory. The delivery ZIP
   blob is byte-identical between the two commits (`831342c9b084a375adc41e5399307269576b33ec`).
4. **Post-closure change scope (67afc2e..d38814a)** [IV]: 52 changed paths total = **exactly
   11 product-subtree paths** (report/docs/manifest/SHA256SUMS/`reconciliation.py`/
   one test module) + the rebuilt ZIP + 40 report/evidence paths. This matches the builder's
   "11 product paths" characterization exactly.
5. **Final package identity** [IV]:
   - `SUPER_SEZAR_BRAIN_v0.9_UNIFIED_NONPROD.zip` SHA-256 =
     `638d81ade9677f374939989d0d4ab3ccf29a843a8fff643d94c6f324e035bf0f` (recomputed).
   - `SHA256SUMS` digest = `0b2050d3df5c1d4f3234a4e72bc4f73f13cbe488054f5e664b7b4c2d39179eaa`;
     `sha256sum --strict -c` → **183/183 OK, exit 0** (recomputed).
   - ZIP: 184 members; names == `git ls-files` of the package; every member byte-identical
     to the worktree; zero forbidden artifacts (recomputed).
6. **F01 baseline ancestry** [IV]: `b5f546f5ecbcf168f6a213aad1f970ac5db45971` is an ancestor
   of the review target.

**Nothing in this section is unverified. No product modification by the reviewer.**

---

## 5. Runtime compatibility findings (Gap B) — **PASS — gap genuinely closed**

| Element | Requirement | Independent verification |
|---|---|---|
| CPython 3.12.16 | exact pinned interpreter | **[IV]** Archive from npm `@souther1/cpython-runtime-linux-x64@3.12.16`, inner tarball 68,214,832 B, SHA-256 `ed82eead6b80ced86c75b6c7ecaa204e2dc4cb5b780eea0475f68414595afe55` = GitHub release digest independently fetched from `api.github.com`. Interpreter banner `3.12.16 (main, Dec  1 2026, 15:53:36) [Clang 23.1.3 ]` — byte-identical to the builder's recorded banner. |
| SQLite 3.54.1 | native, no shim | **[IV]** `sqlite3.sqlite_version == 3.54.1` inside the rebuilt interpreter; no shim on `sys.path`. |
| Locked dependencies (9) | exact versions, hash-verified | **[IV]** `pip install --require-hashes` against `verification/audit-test-requirements.lock.txt` succeeded for all 9 entries (pip verifies each artifact hash against the lock and PyPI). Installed set exactly: `cryptography 50.0.0, cffi 2.1.1, pycparser 3.0, jsonschema 4.26.0, attrs 26.1.0, jsonschema-specifications 2025.9.1, referencing 0.37.0, rpds-py 2026.9.1, typing_extensions 4.16.0`. `pycparser==3.0` pin confirmed — the F5 lock-deviation gap is genuinely closed. |
| Full regression | 440 tests | **[IV]** Fresh run on the rebuilt env: `reports/final_independent_acceptance/evidence/runtime312-repro/full/` — 220 + 220, both `OK`, exit codes 0/0, 0 failures/errors, 989.3 s. Static count also confirms 40 modules / 440 `def test_`. |
| Seven standalone verifiers | all exit 0 | **[IV]** All seven exit 0 (logs in `evidence/runtime312-repro/verifiers/`). Methodology note: the reviewer's first invocation of `verify_runtime.py` and `test_release_security.py` failed only because the reviewer omitted `PYTHONPATH` (ModuleNotFoundError for `rc3`/`verification`); both passed with the documented package paths. No product file changed. |
| CLI parity | 120 operations | **[IV]** `brain.cli/v1 contract parity: PASS (120 operations)`, exit 0. |
| Release security | 22 tests | **[IV]** `Ran 22 tests … OK`, 171.5 s, exit 0. |
| JSON schemas | 7 schemas | **[IV]** `validated 7 JSON Schemas with jsonschema 4.26.0 on Python 3.12.16`. |
| Mutation campaign | 13/13 behavioral | **[IV]** `13/13 DETECTED, detection_kind=behavioral, exit 0`; every row's status/kind/failures/errors/expected-detector **identical** to `reports/acceptance_completion/evidence/runtime-312/mutation/mutation_results.csv`. |
| Acceptance-completion evidence integrity | hashes valid | **[IV]** All 26 files re-hashed against `reports/acceptance_completion/evidence_index.json`: 0 mismatches. Builder logs [ER] are consistent with the reviewer's reproductions in every observed field. |

**Unverified [ER/M]:** execution on any other target host; CI execution (§10 R17). The
single-host residual limitation stands and is disclosed. **Conclusion [RC]: Gap B is
genuinely closed for the pinned environment.**

---

## 6. Authentic A–L findings — **NOT TESTED (mandatory, unresolved)**

- **Requirement:** execute the authentic historical R2-IR A–L scenarios from the original
  independently hashed fixture/harness.
- **Independent search [IV]:** after unshallowing and fetching all 44 heads **and all
  `refs/pull/1..18` refs** (8,498 objects), path/pattern searches found **none** of:
  `upload/prompt-02i-ir-reports.zip` (`5f4c75a1…`), `upload/02i-ir-review.bundle`
  (`7e269bf5…`), `review_harness.py` (`9059236c…`), `extra_probes.py` (`f124989c…`),
  `mutation_check.py` (`cfae2ce6…`). Releases: 0; tags: none. The only match was the
  owner-authored branch record `reports/prompt-02i-r3/A_L_SCENARIO_VALIDATION.csv`.
  Record: `evidence/gap_a_authentic_al_search.json`. The builder's gap-A search [BA] is
  **corroborated** — no contradiction found.
- **Branch records [H]:** both CSVs and the R3 report quotes were independently re-read with
  `git show` at `e7171c0` / `f3f22cf`, confirming: *"No independently hashed R2-IR A–L
  executable was recovered"* and *"NOT_TESTED — AUTHENTIC HISTORICAL FIXTURE UNAVAILABLE"*.
- **Reconstructed coverage [IV]:** the reviewed tree labels reconstructed coverage honestly
  (module docstring, renamed tests) and covers **A, B, C, D, E, I, J, L**; **F, G, H, K have
  no coverage in any form** [IV — 440-test run contains no F/G/H/K-mapped tests].
- **No fabrication or relabeling found** [IV].
- **Mandatory for FULLY ACCEPTED?** Yes, *unless* the product owner explicitly waives it.
  Absence of a recoverable historical artifact is **not automatically** a product defect, and
  this reviewer classifies authentic A–L as a **waivable historical-evidence limitation** —
  but no waiver has been granted, and the reviewer will not grant one on the owner's behalf.
  The F/G/H/K coverage hole is stronger: it is a present-day functional-testing gap that
  should be covered or explicitly accepted.
- **Classification: NOT TESTED — mandatory, unresolved (owner decision required, §11 D1/D2).**

---

## 7. V4 findings — script **FAIL** (reproduced) · migration/replay/recovery properties **PASS** (independently reproduced)

- **Archive identity [IV]:** `SUPER_SEZAR_BRAIN_NONPROD_ENGINEERING_V4.zip` extracted from
  origin `acceptance/v4-evidence-verification` (`ebd5752…`) hashes to
  `f4df64c37399671a5ebbf962218aa7572d610d0ae5e6edd45d487dee78881a02` = expected pin = the
  script's own `V4_SHA256`.
- **Script history [IV]:** `git log` shows `verification/verify_v4_upgrade.py` unchanged from
  `b5f546f` (F01) through the review target; the historical record of the script class shows
  it was maintained for schema expectations in earlier eras (`04f55b9 Update remaining
  verification schema expectations for v10`) [H].
- **Prescribed execution [IV]:** `/tmp/venv312rev/bin/python verification/verify_v4_upgrade.py
  /tmp/v4.zip --from-schema 4` → **FAIL, exit 1**, `AssertionError` at line 69
  (`assert after["schema"] == 10`). Log: `evidence/v4/verify_v4_upgrade_script_run.log`.
  Identical failure mode to the builder's `v4_upgrade_script_run.log` [ER], and the builder
  reports the same failure on the F01 baseline [BA].
- **Staleness demonstrated [IV]:** the runtime ships migrations through `schema_v21.sql`;
  `health --initialize` on the V4 database returns **schema 21** (reviewer-observed). The
  script also expects `repeat checksum == v4 checksum`, which the current engine
  (`engine.py`: unconditional `trace["confidence_assessment"] = assess_record(...)`, D08)
  can never reproduce for a v4-era decision. The packaged historical log
  `evidence/verify_v4_upgrade.log` shows the script passing in the **schema-7 era** [H].
- **Manual flow independently reproduced [IV]:** reviewer-authored harness
  `reports/final_independent_acceptance/v4_manual_flow_review.py` (packaged script and
  product untouched) ran the full flow under CPython 3.12.16: schema **4 → 21**; historical
  replay **equal**; current-runtime repeat recommendations **deterministic**; prior-backup
  recovery at schema 4 with replay **equal**; cross-version checksum difference root-caused
  to `confidence_assessment` (present in current trace, absent in v4). Both checksums are
  **byte-identical** to the builder's `v4_upgrade_manual_flow.json` values
  (`e7fdb7b5…`, `ed5473b3…`) — deterministic independent reproduction.
  Log: `evidence/v4/manual_flow_review.json`.
- **Answers to the four mandated questions [RC]:**
  1. The script is **demonstrably stale** (schema-10-era assertions; unchanged since F01;
     fails identically at F01; runtime intentionally at schema 21 with D08 behavior).
  2. The manual flow **does establish** the intended migration, historical-replay, and
     backup-recovery properties — now independently, not only on builder evidence.
  3. A **corrected verification contract is required before acceptance**: the shipped script
     currently fails as prescribed, and `README.md:186` claims the script "proves migration,
     replay and recovery" — a claim that cannot currently be executed. Fixing either is a
     change-controlled product change this review is forbidden to make, and no owner
     disposition exists.
  4. This is a **verification-tool defect, not a product defect.**
- **Classification: script FAIL (mandatory, unresolved — §11 D3); properties PASS.**

---

## 8. RC3 overlay findings — **NOT TESTED** (builder evidence corrected)

- **Pin [IV]:** `verification/verify_overlay.sh:10` and
  `provenance/BRAIN_V5_DELIVERY_MANIFEST.json` (`legacy_reference_sha256`) both pin
  `SUPER_SEZAR_RC3_PHASE1_2026-12-12_NONPROD_v3.zip` to
  `2ff5c711c986af010e79de51d63ac707f5150301deba39ba957d51f9cb20bdf9`.
- **Independent discovery contradicting the builder's evidence [IV]:** the archive with the
  exact required filename **is present in repository history and at two ref tips** —
  blob `03d074641f77c3982726129a0f9101e43bef0113`, added by `765709e` (2026-12-12), deleted
  by `b790e0c`, re-added by `59dbc96`; it is in the tip trees of
  `origin/arena/rc3-historical-replay` and `origin/evidence/rc3-historical-replay`.
  The builder's `gap_c_historical_archives.json` claim — *"absent from every ref and from
  all history" / "present_in_any_ref: false"* — is **factually incorrect** as to history
  and those two refs [RC]. (All other builder gap-hash claims checked were accurate.)
- **Identity still not established [IV]:** the available copy hashes to
  `ae084ffdfd5977a522f4351d64ab72b6b39f05828d5d8310e9932b27960ce188` (12,233,799 bytes) —
  **≠ the pin**. Running `sh verification/verify_overlay.sh /tmp/rc3_v3.zip` reproduces the
  script's own gate: exit 2, *"The RC3 v3 SHA-256 does not match."*
  Log: `evidence/rc3/overlay_hash_gate_run.log`.
- **Overlay verification itself [M]:** never executed — substituting a non-pinned archive is
  forbidden, and no archive hashing to `2ff5c711…` exists in any reachable ref/PR ref/release.
  No recorded overlay PASS exists anywhere in the repository [IV].
- **Mandatory?** Yes for FULLY ACCEPTED as currently defined by the shipped package: the
  overlay is a documented README verification step (README.md:123) whose prescribed input is
  unavailable; it fails closed and has never passed in current evidence. It is closable by
  owner decision (supply the pinned bytes, or authenticate the historical copy and authorize
  a pin change). It is not, on this reviewer's evidence, an actual product defect.
- **Classification: NOT TESTED — mandatory, unresolved (§11 D4).**
- Evidence: `evidence/gap_c_v4_and_rc3_findings.json`.

---

## 9. Post-closure F1–F6 findings (67afc2e → d38814a) — **PASS**, plus acceptance-completion additions reviewed

Full record: `evidence/post_closure_f1_f6_review.json`.

| Item | Independent finding | Status |
|---|---|---|
| **F6** dead `transitions` parameter | AST of `67afc2e` tree: `_latest_active_projection(conn, report, transitions)` — `transitions` never loaded in the body; exactly one caller with 3 positional args; at `d38814a`: 2-arg signature, one 2-arg caller | **PASS** — provably behaviour-neutral |
| **F1** mutation harness correction | Harness reviewed: isolated `copytree` execution (no product-side effects), `py_compile` gate, behavioural-vs-artifact classification, structural-test exclusion. Reviewer re-ran it: 13/13 behavioral, field-identical to frozen CSV | **PASS** |
| **F2** A–L labelling | Authentic=NOT TESTED stated everywhere; renamed test body assertion-identical; reconstructed set (A,B,C,D,E,I,J,L) matches the tree; F/G/H/K absent as stated | **PASS** (gap itself remains open → §6) |
| **F3** two `impacts()` differences | Both covering tests present and passed in the reviewer's 440 run | **PASS** |
| **F4** counts 440/40 (F01 417/39) | Static count 40 modules / 440 test methods; dynamic 440 discovered/440 OK; README/COMPLETION_REPORT/manifest all agree | **PASS** |
| **F5** lock deviation | Superseded by this review's lock-exact CPython 3.12 install (`pycparser 3.0`); lock file unchanged (in `SHA256SUMS`, verified) | **PASS** |
| **Test integrity / no weakening** | Test module 20 → 23 methods (net +3 additions, zero deletions); the only removed assertion is replaced by a **stronger** two-request M13 assertion; `authentic→reconstructed` rename is body-identical; concurrency test change is fixture-only (Barrier) with assertions unchanged and verified present | **PASS** |
| Docs/manifest/ZIP consistency | `SHA256SUMS` 183/183; manifest counts consistent; ZIP rebuilt and independently verified (§4). Note: manifest `tests.environment.lock_deviation` still records the closure-era 3.11 measurement — a layered historical record, superseded by the completion report, not a contradiction | **PASS** (with note) |
| Acceptance-completion additions `d38814a..82b5680` | 27 files, reports/evidence only; all 26 indexed hashes re-verified | **PASS** — except the RC3 "absent from history" factual error (§8), whose material outcome is unchanged | **PASS with correction** |

**No test weakening, no test deletion, no product behaviour change beyond the F6 dead-parameter
removal was found. The builder's review conclusions were re-derived, not endorsed.**

---

## 10. Mandatory acceptance criteria matrix

Classification key: **PASS · FAIL · NOT TESTED · BLOCKED · ACCEPTED BY EXPLICIT OWNER WAIVER**
(no requirement below is currently in the waiver class — no waivers exist).

| # | Requirement | Class | Mandatory for FULLY ACCEPTED — NONPROD? | Reason for classification |
|---|---|---|---|---|
| R1 | Repository/branch/commit identity & ancestry of the review target | **PASS** | Yes | Origin equality, parent links, ancestry independently verified post-unshallow |
| R2 | Product integrity: freeze identity; no product/contract/schema/test change after freeze; closure scope = 11 product paths + reports | **PASS** | Yes | Diff evidence: 0 non-report files post-freeze; exactly 11 product paths in closure |
| R3 | Final package identity: ZIP `638d81ad…`, `SHA256SUMS` `0b2050d3…` (183/183), 184 members byte-equal to git | **PASS** | Yes | Recomputed end-to-end |
| R4 | CPython 3.12.16 + native SQLite 3.54.1 execution environment | **PASS** | Yes | Rebuilt from independently hash-verified upstream archive; banner identical |
| R5 | Exact 9 locked dependencies, hash-verified (`pycparser 3.0` incl.) | **PASS** | Yes | `pip --require-hashes` success validates every lock hash against PyPI |
| R6 | Full 440-test regression on the pinned environment | **PASS** | Yes | Fresh run: 440/440 OK, 0 failures/errors |
| R7 | Seven standalone verifiers + CLI parity (120 operations) | **PASS** | Yes | All reproduced exit 0; parity PASS |
| R8 | Release security (22 tests) + 7 JSON schema validation | **PASS** | Yes | Both reproduced |
| R9 | Mutation campaign M01–M13 = 13/13 behavioural (F1) | **PASS** | Yes | Re-executed; field-identical to frozen evidence |
| R10 | Authentic R2-IR A–L scenario execution | **NOT TESTED** | Yes, absent an owner waiver | Fixture absent from all reachable objects/refs/PR refs/releases (independent search). Waivable historical-evidence limitation, but **no waiver granted** |
| R11 | Scenario coverage for F, G, H, K (any accepted form) | **NOT TESTED** | Yes | No tests map to these scenarios in the reviewed tree; present-day coverage gap |
| R12 | `verify_v4_upgrade.py` passes as prescribed | **FAIL** | Yes | Reproduced failing (line 69); stale verification contract; README claim currently unsatisfiable; no owner disposition |
| R13 | V4 migration (4→21) / historical replay / backup recovery properties | **PASS** | Yes (substance of R12) | Independently reproduced by reviewer harness; checksums byte-identical to builder evidence |
| R14 | RC3 v3 overlay verification with pinned archive (`2ff5c711…`) | **NOT TESTED** | Yes | Pinned bytes unavailable; only copy (`ae084ffd…`) rejected by the script's own gate (reproduced); substitution forbidden |
| R15 | Independent review of post-closure changes `67afc2e..d38814a` (F1–F6, 11 paths, `reconciliation.py`) | **PASS** | Yes | This review (§9); AST proof, harness review, integrity diff review |
| R16 | Acceptance-completion evidence integrity (hashes, logs, claims) | **PASS (with correction)** | Yes (material claims) | 26/26 hashes valid; claims corroborated except the RC3 "absent from history" statement, corrected in §8 without changing its material outcome |
| R17 | CI workflow run for the frozen/review branch | **NOT TESTED (BLOCKED)** | **No** (single-host NONPROD acceptance) | Workflow branch filters exclude these branches; no run exists (independently confirmed via Actions API). Substance reproduced by full local regression; recorded as environment limitation |
| R18 | Independence of this acceptance review | **PASS (with disclosed limitations)** | Yes | See §3: prior external report unavailable; shared host image; environment rebuilt from scratch |
| R19 | Production authorization remains LOCKED | **PASS** | Yes | No production claim, deployment, or PR/main action taken by builder additions or this review (PR #18 OPEN, `main` unchanged) |
| R20 | Change control of this review (report-only additions; no merges; no branch rewrites) | **PASS** | Yes | Only `reports/final_independent_acceptance/` added on the session branch |

**Summary: 15 PASS · 1 FAIL · 3 NOT TESTED (2 BLOCKED-context) · 0 OWNER-WAIVED.
Four mandatory requirements unresolved: R10, R11, R12, R14.**

---

## 11. Explicit owner decisions required

This review **stops short of granting any of the following**. Each is an explicit
product-owner decision; the verdict cannot reach FULLY ACCEPTED — NONPROD until each is
recorded:

- **D1 — Authentic A–L (R10):** either (a) supply the original R2-IR artifacts —
  `upload/prompt-02i-ir-reports.zip` (`5f4c75a1…`) or `upload/02i-ir-review.bundle`
  (`7e269bf5…`), the three harness files (`9059236c…`, `f124989c…`, `cfae2ce6…`), and the
  02I-R2 instruction text defining A–L — so the authentic run can be executed; **or (b)
  grant an explicit waiver** accepting authentic A–L as a permanently NOT-TESTED
  historical-evidence limitation for NONPROD.
- **D2 — F/G/H/K coverage (R11):** either commission reconstructed coverage for scenarios
  F, G, H, K, or explicitly accept their non-coverage for NONPROD in a recorded decision.
- **D3 — V4 verification contract (R12):** authorize a change-controlled correction of
  `verification/verify_v4_upgrade.py` (and the README.md:186 claim) to current expectations
  — or formally supersede the script with the manual-flow contract (now independently
  evidenced) and retire the stale claim. Until then the script remains **FAIL** and must not
  be reported as PASS.
- **D4 — RC3 overlay (R14):** supply the archive bytes hashing to
  `2ff5c711c986af010e79de51d63ac707f5150301deba39ba957d51f9cb20bdf9`; **or** authenticate
  the historical copy (`ae084ffd…`, at `refs` `arena/rc3-historical-replay` /
  `evidence/rc3-historical-replay`) and authorize a pin change in a change-controlled
  update, after which `verify_overlay.sh` must be executed and must pass.

Non-blocking recommendation: extend workflow branch filters to run CI on release/acceptance
branches (R17), and correct the "absent from all history" statement in
`reports/acceptance_completion/evidence/gap_c_historical_archives.json` in a future evidence
update (R16).

---

## 12. Final acceptance recommendation

**Issue: CONDITIONALLY ACCEPTED — NONPROD. PRODUCTION: LOCKED.**

Why: the candidate is integrity-clean, byte-verified, and — for the first time in this
campaign — **independently reproduced** on the exact pinned runtime (CPython 3.12.16 /
SQLite 3.54.1 / lock-exact dependencies): 440/440 tests, all verifiers, CLI parity, release
security, schema validation, and the corrected 13/13 behavioural mutation campaign. The
post-closure F1–F6 changes are independently verified as sound and non-weakening, and the
V4 product properties (migration, replay, recovery) are independently demonstrated.

However, **FULLY ACCEPTED — NONPROD cannot be declared** while four mandatory requirements
remain unresolved and unwaived: authentic A–L execution (R10), F/G/H/K scenario coverage
(R11), the failing shipped V4 verification contract (R12), and the RC3 overlay against the
pinned archive (R14). None can be closed by this reviewer: the first two need artifacts or
owner waivers, the last two need owner-authorized change control or authentic bytes.

Recommended sequence: D3 and D4 are cheapest (both are dispositions/decisions, and D4's
candidate bytes already exist in history pending authentication); D1/D2 need the owner's
historical artifacts or an explicit acceptance of the historical limitation.

Production authorization, PR #18 disposition, and any merge remain **outside this review's
scope and LOCKED**. No branches were merged, closed, deleted, or rewritten.

---

*Review evidence index: `reports/final_independent_acceptance/evidence/` —
`identity_and_integrity.json`, `gap_b_runtime_reproduction.json`,
`gap_a_authentic_al_search.json`, `gap_c_v4_and_rc3_findings.json`,
`post_closure_f1_f6_review.json`, `runtime312-repro/{full,verifiers,mutation}/`,
`v4/{verify_v4_upgrade_script_run.log,manual_flow_review.json}`,
`rc3/overlay_hash_gate_run.log`.
Reviewer harness: `reports/final_independent_acceptance/v4_manual_flow_review.py`.*
