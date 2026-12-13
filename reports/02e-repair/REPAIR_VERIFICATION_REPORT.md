# 02E CSV Evidence Repair and Verification Report

## Decision

**IR-01 — RESOLVED IN CODE AND VERIFIED IN CI**

The original 02E defect was in `reports/prompt-02e/evidence.py`: `csv_file()` built CSV content in memory but did not persist it. As a result, the two required CSV artifacts were absent and the previous `--check` path did not detect their absence.

## Changes delivered

- `reports/prompt-02e/evidence_artifacts.py`: shared deterministic CSV generation, persistence, missing-file detection, and exact-content verification.
- `reports/prompt-02e/evidence.py`: routes both CSV outputs through the shared helper.
- `reports/prompt-02e/tests/test_evidence_artifacts.py`: regression coverage for persistence, exact check, missing files, changed rows, and empty input.
- `reports/prompt-02e/APPLICABILITY_AND_EVIDENCE_MATRIX.csv`: regenerated and committed.
- `reports/prompt-02e/OPERATIONAL_ENTRYPOINT_INVENTORY.csv`: regenerated and committed.
- `.github/workflows/02e-evidence-validation.yml`: reproducible CI validation, including the full runtime suite.

## Verified CI run

- Workflow: [02E Evidence Persistence Validation](https://github.com/firstknight75-ops/Draft/actions/runs/49124211778)
- Tested commit: `3a8075ae24d147d35ea15b20c971a788dbfec1de`
- Result: **SUCCESS**
- Full runtime regression: **105/105 passed** (110.531 seconds).
- CSV persistence regression: **5/5 passed**.
- Evidence generation: **PASS**.
- Committed evidence pre-check before regeneration: **PASS**.
- Regenerated snapshot `evidence.py --check`: **PASS**.
- Required CSV existence/non-empty checks: **PASS**.
- Uploaded evidence artifact: `prompt-02e-generated-evidence`, artifact ID `16680014505`.

## Reconciled matrix

- Combination rows: 698.
- Aggregate rows: 100.
- Applicable combinations: 658.
- PASS: 59.
- NOT_TESTED: 599.
- N/A: 40.
- FAIL / PARTIAL / NOT_VERIFIED / BLOCKED: 0.
- Consumers: 32 total; 31 applicable; C25 remains all N/A.
- Fully completed consumers: 0/31.
- Consumers with at least one direct PASS: 23/31.

The 02D rows are preserved; three 02E approval-transaction cases are added and evidenced.

## Inventory

The regenerated inventory contains 321 source-derived candidates across 32 runtime Python files:
- INTERNAL_CANDIDATE: 73
- PUBLIC_NAMED_CANDIDATE: 165
- CLI_DECLARED: 55
- DYNAMIC_ACTION: 28

This is deliberately labelled **PARTIAL**. Candidate discovery is not proof that each record is an independent operational consumer or that every route, authority boundary, transaction boundary, or side effect has been resolved.

## Remaining release blockers — unchanged

1. Historical compatibility remains **NOT_TESTED** because authorized original databases are unavailable.
2. Model A acceptance across two independent deployments remains **NOT_VERIFIED**.
3. `Brain.recommend` still creates a new decision and audit record on a repeated successful call; no request identity/idempotency key is implemented.
4. The matrix still contains 599 applicable `NOT_TESTED` combinations; 0/31 applicable consumers are fully complete.
5. Independent review remains pending.

## Scope and safety

No production runtime source was changed by this repair branch. The repair is limited to evidence generation, regression tests, generated evidence, and CI validation. This report does **not** approve production, close Gate A, or unblock Prompt 03.

**Current disposition: 02E CSV evidence defect repaired and CI-verified; overall 02E acceptance remains conditional/partial. Gate A OPEN. Production LOCKED. Prompt 03 BLOCKED.**
