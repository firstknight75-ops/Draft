# C-02 only — External artifact identity and evidence reconciliation

**Reviewed on 13 December 2026.** Repository `firstknight75-ops/Draft`, exact base `3bc9f7c6ce2c53da66fdc608f73887428766bc09`, documentation branch `docs/model-a-c02-evidence-reconciliation`.

## Artifact identity and access

| Field | Directly retrieved evidence |
|---|---|
| Exact filename | `PHASE_A_OPEN_DISCREPANCIES.md` |
| Library ID | `libfile_04f58379082c819181a2731beb46394b` |
| Backing file ID | `file_000000003888820aabdc1b53bb3ad0ef` |
| Location | [Native Library record](https://chatgpt.com/library?file_id=libfile_04f58379082c819181a2731beb46394b&account_id=personal) |
| Full text retrieval | Library full read against the exact ID returned the filename, lines 1–14 of 14, `has_more=false`, and all eight IDs. |
| Exact bytes | Materialized by paired Library/backing IDs and filename. Read the complete 3,901-byte file and recalculated SHA-256 `89db14cba3343957efd5c819bc14679aee5943e982554a37ff8d64d99656be11`. It matches the transfer binding. |
| Portable evidence | Appendix contains the complete byte-equivalent UTF-8 Markdown source. To reproduce its digest, copy the bytes strictly between the opening fence's terminating newline and the first character of the closing fence, retaining the source's final LF. |

The authenticated Library retrieval establishes accessibility for this review. Access under the independent reviewer's account was not verified. The appendix lets the reviewer inspect the retrieved text without relying on the Library connection. The base correction record describes the standalone artifact as absent from the inspected repository trees. This branch preserves the evidence inside this report rather than adding a standalone copy at the old referenced path.

The distinct title `SUPER_SEZAR_BRAIN_GATE_A_FINAL_RECONCILIATION_REPORT.md` came from the independent review. Exact-title and broader Library searches plus an indexed repository search did not return that alternate report in this session. Its accessibility to the reviewer, bytes and A-01–A-08 definitions were not independently checked here. Its identifiers belong to a separate, unmapped reference set. This comparison uses only the directly retrieved `PHASE_A_OPEN_DISCREPANCIES.md` and the pinned Model A references.

## A-01 through A-08 comparison

Primary comparison: `reports/model-a/corrections/MISSING_EVIDENCE_REGISTER.csv` ME-01 through ME-08 at the base commit. Cross-checks: `MODEL_A_ARCHITECTURE_CONFIRMATION.md`, `UPDATED_PHASE_PLAN.md`, the original and corrected preservation registers, `API_AND_RELEASE_READINESS_GAPS.md`, and the C-02 traceability row. Source line numbers refer to the exact appendix.

| ID and line | Retrieved definition and historical status | Model A reference and comparison |
|---|---|---|
| A-01, L5 | Missing full `repository.bundle` in private review, with expected digest recorded in `CUSTODY.json`. The source-only bundle is separate. UNVERIFIED. | ME-01 and both preservation registers match full historical Git custody. The shortened rows omit the digest and separate bundle distinction; no conflicting definition. |
| A-02, L6 | Corrected v0.9 exact-lock equivalence. `rpds-py` pinned at 2026.9.1 and installed at 2026.6.3. Artifact hashes are absent from the v0.9 lockfiles. FAILED for equivalence. | ME-02 matches exact-lock reproducibility. Its OPEN / NOT VERIFIED describes this correction's execution scope; the source records a historical failed equivalence check. |
| A-03, L7 | Candidate and native dependency provenance, licenses, exact artifacts, platform compatibility and maintenance review. PARTIALLY_VERIFIED. | ME-03 matches supplier and license closure, with narrower wording. The correction does not revalidate historical partial evidence or establish Windows compatibility. |
| A-04, L8 | V4 freeze differs on `baseline_verification.json`, `results.json`, `worker_golden.json` in both candidates. FAILED. | ME-04 and the preservation registers' candidate row align. ME-04 compresses the three paths into one finding. The historical FAILED result and the correction's unverified disposition are separate. |
| A-05, L9 | Ten old text-manifest mismatches in each candidate. CLEANED omits 114 delivery-listed `var/verification/` files retained by the original. FAILED for text equivalence; VERIFIED for the documented CLEANED difference. | ME-05 and both preservation registers match manifest equivalence and preservation disposition. Their open status does not erase the verified historical packaging difference. |
| A-06, L10 | Fresh V4/V6/V7/V8 migration, RC3 overlay and standalone security replay remain untested in that audit. It reports earlier R2 migration results and historical legacy failure/timeout. | ME-06 aligns on fresh migration/legacy reproduction and names both scripts. Its summary does not name the standalone harness; that remains part of A-06. |
| A-07, L11 | R2 is a separately tested candidate with a five-path delta. Baseline promotion and independent publisher authority remain unresolved. PARTIALLY_VERIFIED for promotion. | ME-07, both preservation registers, architecture confirmation and API/release Publisher identity align. Their wording does not imply R2 is promoted or publisher identity is verified. |
| A-08, L12 | User-side Windows extraction, full historical refs and broader UIA candidate universe outside checked snapshot scope. UNVERIFIED. | ME-08 matches Windows extraction and full-history limits. The broader candidate-package scope is preserved in the source definition. |

All eight IDs are present in ME-01–ME-08. No conflicting scope or ID reassignment was found in the compared Model A records. The differences are summary omissions and the distinction between historical source statuses and current correction-level verification status. This closes C-02 for artifact identity, evidence availability and cross-reference reconciliation only. The underlying discrepancies, the alternate report's definitions, and the reviewer's native Library access remain unverified here. No tests or engineering phase were run.

## Appendix — complete retrieved Markdown source

````markdown
# Phase A unresolved discrepancies

| ID | Exact scope | Evidence and finding | Verification status | Closure condition |
|---|---|---|---|---|
| A-01 | Private review outer `SHA256SUMS.txt` entry `repository.bundle` | Archive available; named file absent. Expected SHA-256 in CUSTODY.json `3dc3da36ddf17d9a0ec56a082de2372f4251aebe159d1970aa324b2a1bc716ff`. Historical source bundle is separate. | UNVERIFIED | Obtain and hash full custody bundle, then reconcile historical refs and retention. |
| A-02 | Corrected v0.9 `verification/audit-test-requirements.lock.txt:9` and identical candidate declarations | rpds-py pinned 2026.9.1; installed 2026.6.3. Evidence in dependency CSV and test report. v0.9 lockfiles pin versions without artifact hashes. | FAILED for equivalence | Reproduce in an isolated platform-specific environment with the exact verified distributions. |
| A-03 | All candidate declarations in dependency CSV and runtime/native dependencies | Installed package metadata/license files inventoried where present. Multiple candidate pins differ from the host or are absent. Matching a host package name does not verify historical wheel lineage, bundled native notices, Windows compatibility or redistributability. Cryptography and native extension dependencies are security-sensitive. Maintenance/advisory status was not established. | PARTIALLY_VERIFIED | Obtain exact artifacts and notices, verify against trusted supplier and platform hashes, and finish maintenance/advisory and license review. |
| A-04 | Final Blocker Closure `phase1_docs/PHASE1_BASELINE_FREEZE_V4.json` | Three mismatches in both archives: `verification/phase9/baseline_verification.json`, `verification/phase9/results.json`, `verification/phase9/worker_golden.json`. Exact expected/actual hashes in CSV. | FAILED | Reconcile evidence ownership and approve a disposition for each mismatch. |
| A-05 | Final Blocker Closure `FILE_MANIFEST_SHA256.txt` and `phase1_docs/FINAL_BLOCKER_CLOSURE_MANIFEST.json` | Ten text-manifest mismatches in each archive. CLEANED omits 114 files declared by the delivery JSON, all under `var/verification/`; the original retains them. | FAILED for text-manifest equivalence, VERIFIED for documented CLEANED differences | Preserve original as custody evidence and resolve which historical manifests govern each comparison. |
| A-06 | `verification/verify_v4_upgrade.py`, `verification/verify_overlay.sh` and standalone test harness | Prior R2 results claim four successful migrations; historical legacy localization baseline failed and overlay timed out. Current audit reproduced units and six verifiers per candidate. | NOT_TESTED for fresh migration/legacy/standalone replay | Bind the exact migration archives and unchanged legacy baseline inputs and preserve clean logs. |
| A-07 | `SUPER_SEZAR_BRAIN_v0.9_SECURITY_R2_NONPROD.zip` | Verified separate candidate and local 48/48, with 5-path delta from corrected v0.9. Current main and explicit assignment identify first correction. | PARTIALLY_VERIFIED for promotion | Record explicit change of baseline if R2 is chosen. Establish publisher identity independently of the historical self-issued signature. |
| A-08 | User-side Windows extraction; broader historical candidate universe | Main subtree fully matched at the pinned commit. User-side user checkout, all historical refs and all UIA-mentioned candidate packages were outside the checked snapshot set. | UNVERIFIED | Provide the specific checkout, full custody history or remaining exact candidate identities when they are required for closure. |

**Exit decision: PARTIAL.** Source identity and unit/representative verifier reproduction are established for the selected corrected v0.9. Exact dependency/license closure, complete history and the unresolved manifest discrepancies prevent closure. **Phase B authorization: absent.** No Phase B or Phase E work was started.
````
