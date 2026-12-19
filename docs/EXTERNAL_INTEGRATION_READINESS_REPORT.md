# SUPER SEZAR — External Application Integration Readiness Report

**Historical repository/base:** `firstknight75-ops/Draft` · `0fbfcab4f877e9c0aa26ff0ae9b8431d8b23c194`
**Historical environment/branch:** NONPROD · `arena/89ba8875-draft`
**Historical verdict:** Integration capability delivered and demonstrated in NONPROD — **no production-readiness claim**.

**Current remediation (PR #19):** branch `arena/0ec63324-draft`; starting HEAD `278c56e6f50422ce0f740844b185b2174992c84a`; status **REMEDIATION COMPLETE — NONPROD — AWAITING FINAL INDEPENDENT ACCEPTANCE REVIEW**.
**Current evidence boundary:** F-01/F-02/F-03 results below are historical unless explicitly marked current. Current F-04 startup-shim and CLI evidence is in `ingress/integration/README.md` §1 and the current PR verification record. Final HEAD and wheel identity are recorded in the PR description. No production authorization is granted.

**Historical-report note:** the results below are the earlier report's evidence, not a fresh remediation run. The current remediation branch supersedes the thread-based F3 evidence with independent-OS-process tests; see the current PR for fresh commands and counts.

---

## 0. Scope, method and deviations

Integration-platform task: prepare the accepted SUPER SEZAR Brain + Ingress
implementation for integration with multiple independent external applications.
No application code was written; no architecture decision was reopened.

**Branch deviation (documented, as in the discovery task):** the platform
forbids creating or switching branches in this session (work must stay on the
session branch). At task start the session branch tip **was** the exact base
commit `0fbfcab…`, so all work was committed directly on top of it:
`0fbfcab` is preserved as an unmodified ancestor, and every prior acceptance
artifact remains intact. Nothing was pushed — the remote accepted integration
branch `arena/89ba8875-draft` still points at exactly `0fbfcab` (verified via
`git ls-remote`), `main` remains `7188913d…`, and
`transfer/ingress-mapping-handoff` remains `80753c3…`. No merge, no PR, no
force operations.

**Exact commits (local, in order):**

| Commit | Message | Files |
|---|---|---|
| `0fbfcab4f877e9c0aa26ff0ae9b8431d8b23c194` | *(base — accepted controlled handoff, unchanged)* | 29 |
| `95d0e12` | `fix(ingress): paginate audit reads, separate approver custody, lock journal (F1-F3)` | 2 — `ingress/handoff/submit.py`, `ingress/handoff/provision.py` |
| `07767fa` | `feat(integration): public external application integration package v1` | 9 — `ingress/integration/{__init__,config,client,errors}.py`, `ingress/integration/README.md`, `ingress/tests/test_external_integration_readiness.py`, `examples/external_app_client/{synthetic_external_app.py,integration.config.example.json}`, `docs/EXTERNAL_INTEGRATION_CONTRACT_v1.md` |
| *(this file)* | `docs(integration): external application integration readiness report` | 1 — `docs/EXTERNAL_INTEGRATION_READINESS_REPORT.md` |

**Total delta vs base:** 12 files, +2,316 / −38 lines. Brain source
(`SUPER_SEZAR_BRAIN_v0.9_SECURITY_CORRECTED_NONPROD/**`), `main`, the accepted
report `docs/CONTROLLED_HANDOFF_INTEGRATION_REPORT.md`, the transfer ZIP and
all audit artifacts were **not modified**.

---

## 1. Public integration contract (work item 1)

Delivered: **`docs/EXTERNAL_INTEGRATION_CONTRACT_v1.md`** — contract
`sezar.integration/v1`, package version 1.0.0, covering all nine required areas:

1. **Source registration/identification** — `source_id` + `batch_id` identity,
   authorized source/type/schema registration via configuration (§3).
2. **Company & business-period binding** — three-way fail-closed binding:
   config↔`deployment.json`, payload rows↔config owner policy↔(source,company),
   ordered `business_period` with in-period row days (§4).
3. **Data submission & validation** — the accepted all-or-nothing
   ingress→mapping→preparation pipeline, no Brain effect before governance (§5).
4. **Mapping profiles** — checked-in catalog, profile existence fail-fast,
   mapping version/digest folded into the submission fingerprint (§6).
5. **Preparation & approval lifecycle** — `PREPARED → AUTHORIZED → SUBMITTED →
   ACCEPTED|REJECTED|FAILED|RECONCILIATION_REQUIRED`, `awaiting_approval`
   contract, independent `approve()` (§7).
6. **Submission & reconciliation** — requester-only execution, fail-closed
   `OutcomeUnknownError`, `reconcile()` state folding, terminal `REJECTED` (§8).
7. **Idempotency & duplicate prevention** — the four stacked accepted layers
   (ingress / preparation / submission journal / Brain governance) (§9).
8. **Response & error contracts** — `sezar.integration.submission/v1` outcome
   shape and the stable error taxonomy with retry guidance (§10).
9. **Evidence & audit references** — `request_id`, `execution_receipt`,
   `read_governance_audit()`, integrity-chained events (§11).

**Public vs internal** is explicit (§1): applications import only
`sezar.integration` (with `ingress.integration` retained as a compatibility alias); `ingress/service|mapping|handoff|…`, `rc3.*`, Brain
storage and all internal record shapes are internal and may change without a
contract bump. **Versioning/compatibility rules** are defined in contract §2
(semver MAJOR/MINOR/PATCH semantics, additive-only MINOR, unknown config keys
rejected, `code`-not-message branching).

## 2. External integration method (work item 2)

Evaluated in contract §12:

- **Python SDK/library — chosen.** The accepted implementation is already a
  library behind an official-CLI subprocess; smallest surface, typed errors, no
  daemon, no listening socket, no new attack surface.
- **Command-line integration — rejected as a public interface** (strictly
  weaker: untyped, shell/parse burden, harder credential handling; the SDK is
  itself the CLI wrapper). CLI remains the internal transport only.
- **HTTP API/gateway — not justified for v1.** No cross-language consumer, no
  scale requirement; an HTTP server adds network auth/session/deployment surface
  that would itself need re-governance. Re-evaluate only on a demonstrated
  non-Python need; any future gateway must call this package, never re-implement
  governance.

**Recommendation shipped:** the Python SDK (`sezar.integration`) is the sole
public integration method for v1 — the smallest safe and maintainable release.

## 3. Acceptance findings F1–F4 (work item 3)

The F-01–F-03 entries below are **historical remediation evidence**, not current
F-04 acceptance evidence. No governance or authorization control was weakened.
Current F-04 status is stated separately in F-04-R2; no blanket F1–F4 closure is
claimed.

### F1 — pagination in `_audit_state` and reconciliation correctness — **HISTORICAL RESULT**

- `HandoffSubmitter._audit_state` now pages forward with `after_sequence`
  (page_size 1000, budget 10 000 pages) until the request's events are found or
  the chain head is reached; it **fails closed** (`BrainCliError`) if a page
  cannot advance or the budget is exhausted, instead of silently concluding from
  a truncated first page. Reconciliation, resume-after-crash and
  confirm-after-error probes all flow through this read.
- Same defect class fixed in `provision.audit_events` (grant/policy lookups)
  with identical pagination + fail-closed guards.
- **Evidence:** `test_09` drives a 7-event audit with `page_size=3` (3 CLI
  reads, latest `EXECUTED` on page 3 found) and the non-advancing-pagination
  guard.

### F2 — separate custody of requester and approver credentials — **HISTORICAL RESULT**

- `HandoffSubmitter` accepts `approver_client`: approval is issued through a
  client that **must hold only the approver's credential** (fail-fast
  `ValueError` if the approver token is missing or the requester token is
  present), and `approver == requester` is refused outright. The approval path
  was extracted into `approve_request()` (used by `submit(approval_reason=…)`
  and by the public `client.approve()`), so there is exactly one approval code
  path.
- The public package builds **two sessions**: requester/reconciler client and
  approver client. Configuration load enforces custody before any Brain call:
  distinct requester/approver principals (`CUSTODY_REQUESTER_IS_APPROVER`),
  reconciler≠approver (`CUSTODY_RECONCILER_IS_APPROVER`), no shared token values
  (`CUSTODY_SHARED_TOKEN`), and per-file SHA-256 pinning against
  `principals.json` (`CREDENTIAL_MISMATCH`, re-checked at every client build).
- Unchanged (strengthened by isolation only): the Brain's native
  `requester cannot approve their own request`, approver-role, grant, freshness
  and fingerprint checks.
- **Evidence:** `test_04` (a) same-principal config refused before any Brain
  call; (b) the requester's raw `governance_approve` attempt is refused by the
  real Brain with `PermissionError`, after which the separate-custody approver
  succeeds.

### F3 — durable registry and concurrent-writer protection — **HISTORICAL RESULT; CURRENT PROCESS-BOUNDARY TESTS SUPERSEDED THREAD EVIDENCE**

- Durability already existed (atomic `fsync` + `os.replace`, `0600`); added:
  **advisory `flock` on a sidecar lock file** (`LOCK_EX` for writes, `LOCK_SH`
  for reads) so concurrent writers in separate processes serialize their
  read-modify-write cycles, plus a directory `fsync` after rename so a crash
  cannot lose the committed record.
- `find_by_request_id()` added to both registries (used by `approve_request` to
  fold approvals into the durable record).
- **Historical evidence (not cross-process proof):** the earlier `test_10`
  used 4 threads across 2 registry handles. The current remediation replaces
  that check with `test_10` using independent OS processes and independent
  journal handles, plus `test_10b`, which proves a writer blocks while another
  process holds the sidecar exclusive lock. The current tests also reject lost,
  duplicate, truncated or corrupted records and verify `0600` permissions.

### F-04-R1 — SQLite runtime prerequisite and deployment documentation — **HISTORICAL / SUPERSEDED**

- This earlier entry is retained as history only. Its “awaiting independent
  re-review” label is not the current PR status and is not acceptance evidence.
- The earlier report distinguished a Brain source floor of SQLite ≥ 3.31.0 plus
  the JSON feature probe and `PRAGMA trusted_schema=OFF` from an operational
  deployment recommendation/guard of SQLite ≥ 3.41. The latter was motivated by
  an observed SQLite 3.40.1 schema-DDL failure; it is not a source-enforced
  minimum unless the Brain code explicitly enforces it.
- The historical CPython 3.12.12 / bundled SQLite 3.51.1 statement remains only
  as historical/target context. It is not fresh runtime verification.
- The historical fallback used `zz_sezar_sqlite_shim.pth` /
  `sezar_sqlite_shim.py` for the interpreter named by `brain.python_executable`;
  no Brain source change was involved. Pinned Brain dependencies were
  `jsonschema==4.26.0` and `cryptography==50.0.0`; the official CLI `runtime_path`
  requirement, a private `0700` brain home, `0600` token files with SHA-256
  pinning, and NONPROD-only operation remain relevant.
- The same configuration prerequisites were described as fail-fast checks by
  `IntegrationConfig` (home/runtime existence, principals/deployment readability,
  token hashes), so a mis-provisioned environment fails at configuration load,
  not mid-flight.

### F-04-R2 — current startup-shim and configured-CLI evidence — **VERIFIED IN NONPROD**

The current remediation uses a clean CPython 3.11.2 environment with
`pysqlite3==0.6.2` (SQLite 3.54.1), `jsonschema==4.26.0`, and
`cryptography==50.0.0`. Exact shim contents, installation location, commands,
and output are recorded in `ingress/integration/README.md` §1. Normal Python
startup/.pth processing was used; the shim was not manually imported or
executed. A fresh interpreter probe verified that `import sqlite3` resolves to
`pysqlite3`, the Brain JSON probe returned `[1, 1, 1]`, and
`Rc3Database._validate_runtime` passed.

The real Brain integration test and the public configured-SDK/CLI probe both
returned NONPROD health with `database: "ok"` and `schema: 21` using
`brain.python_executable=/tmp/sezar-final-shim-venv/bin/python`. The current
focused readiness result is **1/1 OK**; the real-Brain integration result is
**1/1 OK**. These are current NONPROD results, not production authorization or
a claim about the unrun 448-test Brain suite.

## 4. Reusable integration package (work item 4)

**`ingress/integration/`** (version 1.0.0) — importable without any Brain
internals (`test_11` enforces that no `rc3`/`brain`/`sqlite3` import appears in
the package or the example):

| Deliverable | Location |
|---|---|
| Public API documentation | `ingress/integration/README.md` §3 + contract §1/§3–§11 |
| Configuration & credential requirements | README §2 (full `sezar.integration-config/v1` reference, custody rules) + `examples/external_app_client/integration.config.example.json` |
| Minimal working integration example | `examples/external_app_client/synthetic_external_app.py` (imports only `sezar.integration`; runnable as a script) |
| Versioning & compatibility rules | contract §2 + README §5 |
| Error handling & retry/reconciliation guidance | contract §10 + README §4 (per-error-class decision guide, including the never-auto-retry rule for `OutcomeUnknownError`) |
| NONPROD setup & test instructions | README §1 (setup sequence) and §6 (exact test commands) |

Public surface (`sezar.integration`; legacy `ingress.integration` alias retained):
`IntegrationConfig` (fail-closed loader) and
`SezarIntegrationClient` with `submit`, `approve`, `reconcile`,
`submission_status`, `read_governance_audit`, `initialize`,
`provision_governance`, plus the eight-class error taxonomy with stable codes.

## 5. Verification with a synthetic external application (work item 5)

**Suite:** `ingress/tests/test_external_integration_readiness.py` — the
synthetic app (`examples/external_app_client/synthetic_external_app.py`) drives
the public package only, against a real NONPROD Brain home provisioned through
the real CLI (`initialize` + four-eyes `provision_governance`). Nothing mocked.

**Earlier acceptance-report checklist (historical; not current remediation evidence):**

| # | Required check | Test | Historical report entry |
|---|---|---|---|
| 1 | Submission reaches the official Brain CLI | `test_01` — verbatim `brain.cli/v1` response with `ok:true`, `status: EXECUTED`, audit `REQUESTED/APPROVED/EXECUTED` | Historical PASS; not rerun as a current result |
| 2 | Invalid company context rejected | `test_02` — (a) config vs deployment → `BRAIN_COMPANY_MISMATCH`; (b) foreign payload rows → `COMPANY_SCOPE_MISMATCH` with **zero** governance requests created | Historical PASS; not rerun as a current result |
| 3 | Unauthorized requests rejected | `test_03` — principal without `evidence.ingest` grant → `FAILED`/`PermissionError`, no request id, no receipt, no response | Historical PASS; not rerun as a current result |
| 4 | Requester cannot approve own request | `test_04` — (a) custody config refusal; (b) real Brain `PermissionError` on self-approval, independent approver then succeeds | Historical PASS; not rerun as a current result |
| 5 | Approved submissions execute correctly | `test_05` — `ACCEPTED`, `APPROVED`, approver `reviewer1`, receipt present, ≥2 attempts | Historical PASS; not rerun as a current result |
| 6 | Retries do not duplicate execution | `test_06` — second identical submit `deduplicated:true`, identical attempts, exactly **1** `EXECUTED` audit event | Historical PASS; not rerun as a current result |
| 7 | Reconciliation handles uncertain outcomes safely | `test_07` — lost reply *after* real execution → `OutcomeUnknownError` (key attached), blind retry refused, `reconcile()` → `ACCEPTED`, still exactly 1 `EXECUTED`, later submit deduplicated | **Earlier run aborted during this test; no final passing count** |
| 8 | Audit evidence identifies the execution | `test_08` — `EXECUTED` event receipt equals the outcome's `execution_receipt`; `APPROVAL_RECORDED` by `reviewer1`; `REQUESTED` by `operator1` | Historical PASS; not rerun as a current result |
| + | F1 pagination + guard | `test_09` | Historical PASS; not rerun as a current result |
| + | F3 journal concurrency | historical thread check superseded; current `test_10` + `test_10b` use independent OS processes | **SEE CURRENT PR** |
| + | No-Brain-internals import rule | `test_11` | Historical PASS; not rerun as a current result |
| + | Durable record readback | `test_12` | Historical PASS; not rerun as a current result |

**Current remediation evidence (NONPROD; commands and logs are in the PR
verification record and `ingress/integration/README.md` §1):**

| Scope | Result |
|---|---|
| F-02 configuration validation | **8/8 OK**: omitted `setup` remains valid; explicit `"setup": null` fails early with `CONFIG_INVALID` |
| Fresh startup-shim probe | **PASS**: CPython 3.11.2, `pysqlite3==0.6.2`, SQLite 3.54.1, `sqlite3_module=pysqlite3`, Brain JSON probe `[1, 1, 1]`, `Rc3Database._validate_runtime=PASS` |
| Focused Brain SQLite requirements | **3/3 OK** from the Brain runtime directory; no Brain source change |
| Public configured SDK/CLI probe | `ok: true`, NONPROD, database `ok`, schema `21` |
| Focused public readiness test | **1/1 OK, 9.143 s** |
| Real-Brain controlled-handoff integration | **1/1 OK, 11.836 s** |
| Full Ingress suite | **79/79 OK, 60.168 s**; rerun for the shared configuration-loader change, including the new F-02 regression |

The **historical 70/70 and 12/12 results below are retained only as earlier
acceptance-report evidence**. They are not the current remediation counts and
must not be quoted as such:

| Historical scope | Historical command (repo root) | Historical result |
|---|---|---|
| Earlier new readiness suite | `PYTHONPATH=. python -m unittest ingress.tests.test_external_integration_readiness -v` | **12/12 OK, 26.9 s** |
| Earlier whole Ingress suite | `PYTHONPATH=. python -m unittest discover -s ingress/tests -t .` | **70/70 OK, 56.5 s** (58 accepted + 12 new) |

**Baseline preserved, not repeated (with reason):** the historical acceptance
baselines (Ingress 58/58, focused Brain 96/96, full Brain suite 448 OK / 1
skipped) were not used as current evidence. The full 448-test Brain regression
was **not** rerun because no Brain source file was modified in this remediation.
The earlier report's statement that dozens of CLI invocations occurred inside
12 end-to-end tests is historical narrative, not a current test count.

## 6. Safety-boundary compliance

- Isolated work from the exact base commit `0fbfcab…` (branch deviation §0,
  platform-imposed; base preserved as unmodified ancestor, nothing pushed).
- `main` untouched (`7188913d…` verified), accepted integration branch
  untouched remotely (`0fbfcab…` verified), transfer branch untouched
  (`80753c3…` verified); no merge, no PR, no force.
- No production-readiness claim; NONPROD throughout.
- Historical acceptance evidence is retained with explicit historical labels;
  `docs/CONTROLLED_HANDOFF_INTEGRATION_REPORT.md` now carries a note qualifying
  its old SQLite wording. Brain suite log `/tmp/brain_full_suite.log` and earlier
  audit/import artifacts were not used as current remediation evidence.
- No governance, authorization or approval control was weakened. F-01–F-03 are
  historical results; F-04-R2 has current NONPROD startup-shim and configured-CLI
  evidence, but final independent acceptance remains pending.
- Current blocked items: **none for the NONPROD remediation implementation**.
  Final independent acceptance review is still required; this is not a production
  authorization or a production-readiness claim.

## 7. Known NONPROD limitations (carried forward, not new)

- No production authorization or production-readiness claim is made; final
  independent acceptance review is still required.
- The ingress JSONL audit sink is process-local and serializes writers only
  within one process. It is separate from the sidecar-`flock` submission
  journal; independent-process tests cover the journal, not cross-process
  locking of the JSONL audit sink.
- The submission journal's cross-process lock is POSIX `flock` (Linux/macOS);
  a Windows deployment would need an equivalent locking strategy.
- F5/F6 from the acceptance review (informational: silent AWAITING when
  `approval_reason` is absent by design; lost-registry → `UNKNOWN_SUBMISSION`)
  remain as documented behavior; the public API now converts the former into an
  explicit `awaiting_approval` outcome and the latter into a typed
  `UNKNOWN_SUBMISSION` error.
- The HTTP gateway question stays closed until a demonstrated non-Python
  consumer exists (contract §12).
