# Controlled ingress-to-Brain handoff — integration report (NONPROD)

**Status:** IMPLEMENTED · TESTED · VERIFIED end-to-end against a real NONPROD Brain
**Environment:** CPython 3.11.2 (venv) · SQLite 3.51.1 (pysqlite3 shim) · `jsonschema==4.26.0` · `cryptography==50.0.0`
**Repository branch:** `arena/89ba8875-draft` (HEAD `80753c3c260654cff83ddb34be09c1a48e13fad7`) — no commits made
**Scope rule honored:** Intelligence proposes, management decides, system follows and measures.

## 1. What was built (all inside the `ingress/handoff/` boundary)

| Module | Purpose |
|---|---|
| `ingress/handoff/submit.py` | `BrainCliClient` spawns the **official Brain CLI** (`python -m rc3.independent --directory … --actor …`) with real per-actor `SEZAR_BRAIN_TOKEN` authentication; the CLI performs token check → `brain.cli/v1` contract validation → entitlement → governance, then dispatches through `rc3.independent.__main__.invoke`. `HandoffSubmitter` drives request → independent approval → governed execution, captures the actual Brain reply, and records the lifecycle `PREPARED → AUTHORIZED → SUBMITTED → ACCEPTED / REJECTED / FAILED / RECONCILIATION_REQUIRED`. Registries: `MemorySubmissionRegistry` and restart-safe `JsonFileSubmissionRegistry` (atomic, 0600). |
| `ingress/handoff/provision.py` | Idempotent governance bootstrap through the same CLI: ACTIVE `ingest_csv` policy (four-eyes: auditor authors, second auditor approves) and `evidence.ingest` grants for requester and approver. |
| `ingress/handoff/__init__.py` | Extended exports (only imported payload file touched; original exports preserved). |
| `ingress/tests/test_brain_handoff_integration.py` | 9 tests: 7 end-to-end scenarios + 2 boundary checks. |

No Brain runtime, contract, schema, `main`, or frozen BRAIN reference file was modified (`git diff` empty). No Brain database is opened anywhere in `ingress/` — all effects go through the official CLI entry point.

## 2. Defects found and resolved

1. **Environment — SQLite too old for the Brain's `trusted_schema=OFF`.** The Brain's `Rc3Database` sets `PRAGMA trusted_schema = OFF`; on the system SQLite 3.40.1 the schema's expression indexes (`json_extract(...)` in `schema_v2.sql`, `schema_v4.sql`) fail with `unsafe use of json_extract()`, blocking Brain initialization. Resolved **without touching Brain code** via an environment shim: `pysqlite3-binary` (SQLite 3.51.1, where the JSON functions are innocuous) is aliased as `sqlite3` through a `sitecustomize`-style `.pth` hook inside the test venv only (`/tmp/sezar_venv`). System Python is unaffected.
2. **Environment — missing pinned dependencies.** `jsonschema==4.26.0`, `cryptography==50.0.0` (plus `cffi`, `pycparser`) installed into the venv, matching `requirements.lock.txt`.
3. **Implementation — audit `details` are JSON strings.** `governance_audit_read` returns `details` as a string; the submitter and provisioning helpers parse them (`_event_details`, `find_active_grant`) instead of assuming objects.
4. **Implementation — write-ahead + probe design.** An interrupted `governance_execute` could otherwise be retried blindly; the submitter persists `SUBMITTED` before transmission and resumes only through an authoritative `governance_audit_read` probe (`EXECUTED`/`EXECUTION_FAILED`/`APPROVED`/…), keeping automatic retry prohibited while the outcome is unknown.

## 3. The verified end-to-end flow (test_01 … test_07)

1. `IngressService.accept` validates and normalizes the raw CSV into the canonical `sezar.ingress-envelope/v1` envelope (source policy, required fields, SHA-256, idempotency key, hash-chained audit).
2. `HandoffPreparer.prepare` applies mapping profile `sales_metric` (company scope, business period, exact decimals, lineage, mapping digest) under an owner authorization policy and emits a **PREPARED** `brain.cli/v1` `governance_request` wrapping the exact `ingest_csv` arguments (validated against the checked-in CLI contract).
3. `HandoffSubmitter.submit` files the request through the official CLI as `operator1` (real token). Brain governance policy `ingest-csv-governance:v1` requires an independent approval.
4. **Management decides:** `reviewer1` (distinct principal, real token, permission grant) approves; Brain enforces four-eyes — requester self-approval and non-owner execution are refused with `PermissionError` (verified).
5. **System follows:** `governance_execute` runs the ingest through `__main__.invoke`; the submitter captures the actual response (`status: EXECUTED`, `execution_receipt`, ingest report with VALIDATED records and evidence ids).
6. **System measures:** lifecycle transitions, approval receipt, policy id/version and the Brain response are persisted in the submission registry; the in-process handoff audit chain verifies; `evidence_eligibility` read-back confirms the stored evidence (`ELIGIBLE`); `governance_audit_read` shows the single `EXECUTED` event with the matching receipt and a verified audit chain.

**Duplicate-effect protection (three layers, all tested):**
- Registry dedupe: retries after `ACCEPTED` return the recorded outcome with **zero** Brain calls (test_03, test_04 — incl. process restart over the JSON journal).
- Unknown outcome: a lost response after transmission yields `RECONCILIATION_REQUIRED`; further submits are refused until `reconcile()` observes the definitive audit state; exactly one `EXECUTED` event remains (test_06).
- Brain content addressing: even with the registry lost, identical content maps to identical evidence ids and `INSERT OR IGNORE` cannot create a second evidence record (test_07).

## 4. Test results (actual)

| Suite | Command (cwd) | Result |
|---|---|---|
| Ingress incl. new integration | `python -m unittest discover -s ingress/tests -t .` (repo root) | **58/58 OK** (49 pre-existing + 9 new) |
| Brain focused regression | `python -m unittest tests.test_cli_contract tests.test_governance tests.test_governed_evidence tests.test_sqlite_runtime_requirements` (runtime/) | **50/50 OK** |
| Brain auth/core regression | `python -m unittest tests.test_phase1_independent_brain tests.test_d14_trust_security tests.test_governance_migration` (runtime/) | **46/46 OK** |
| Brain full suite | `PYTHONPATH=..:. python -m unittest discover -s tests` (runtime/, README invocation) | **448 tests OK (1 skipped), 0 failures — 31.6 min** |

Integration tests use only real principals/tokens/policies/approvals and the real Brain runtime; no mocked authorization or mocked acceptance is involved anywhere.

## 5. Full-suite status and environmental notes

- **Full Brain suite (README-canonical invocation): `PYTHONPATH=..:. python -m unittest discover -s tests` (cwd `runtime/`) → `Ran 448 tests in 1897.677s — OK (skipped=1)`** — 447 passed, 1 skipped, 0 failures, 0 errors (log: `/tmp/brain_full_suite.log`).
- Non-canonical invocations (`discover -t .`) fail 9 modules with `ModuleNotFoundError` for flat sibling imports — an invocation-convention issue that predates this work, not a code regression; the README invocation above is authoritative.
- Historical reproduction used a venv with `jsonschema==4.26.0`, `cryptography==50.0.0`, `pysqlite3-binary`, and the `.pth` sqlite shim (documented in §1/§2). The historical system SQLite 3.40.1 schema-DDL failure motivated an **operational recommendation** of SQLite ≥ 3.41; it is not a source-enforced minimum. The Brain source floor is SQLite ≥ 3.31.0 plus the JSON feature probe. Current exact startup-shim instructions and fresh evidence are in `ingress/integration/README.md` §1.

## 6. Restrictions observed

NONPROD only · no `main`/frozen-BRAIN modification · no commit, push, merge, rebase, or branch switch · no scope expansion · no archive/hash/path audit repeats · imported code executed only through the official Brain CLI and the unittest runner, never as an uncontrolled script.
