# SUPER SEZAR — External Application Integration Readiness Report

**Repository:** `firstknight75-ops/Draft` · **Base commit:** `0fbfcab4f877e9c0aa26ff0ae9b8431d8b23c194`
**Environment:** NONPROD · **Session branch:** `arena/89ba8875-draft`
**Verdict:** Integration capability delivered and demonstrated in NONPROD — **no production-readiness claim**.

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

No governance or authorization control was weakened; all four findings were
closed by strengthening.

### F1 — pagination in `_audit_state` and reconciliation correctness — **RESOLVED**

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

### F2 — separate custody of requester and approver credentials — **RESOLVED**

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

### F3 — durable registry and concurrent-writer protection — **RESOLVED**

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

### F-04-R1 — SQLite runtime prerequisite and deployment documentation — **REMEDIATED (NONPROD; awaiting independent re-review)**

- `ingress/integration/README.md` §1 now distinguishes:
  - **Brain source floor:** SQLite ≥ 3.31.0, plus the Brain JSON feature probe and `PRAGMA trusted_schema=OFF`;
  - **Operational deployment guard:** SQLite ≥ 3.41;
  - **Fresh NONPROD fallback verification:** CPython 3.11.2 with `pysqlite3==0.6.2` / SQLite 3.54.1, including the documented alias shim and Brain JSON probe;
  - **CPython 3.12 wheel availability:** checked for `pysqlite3==0.6.2`; no CPython 3.12 runtime verification is claimed for this remediation;
  - **Historical/target wording:** the earlier CPython 3.12.12 / bundled SQLite 3.51.1 statement is preserved only as historical/target context, not as fresh verification.
  The fallback for hosts below the operational guard uses the `zz_sezar_sqlite_shim.pth` / `sezar_sqlite_shim.py` alias shim for the interpreter used by `brain.python_executable`; no Brain code change is involved. Pinned Brain deps (`jsonschema`, `cryptography`); official CLI
  `runtime_path` requirement; **private `0700` brain home** (the Brain trust
  boundary rejects non-private storage with `TrustBoundaryError` — discovered
  and documented during this verification); `0600` token files with SHA-256
  pinning; NONPROD-only statement.
- The same prerequisites are enforced fail-fast by `IntegrationConfig`
  (home/runtime existence, principals/deployment readability, token hashes) so
  a mis-provisioned environment fails at configuration load, not mid-flight.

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

| # | Required check | Test | Result |
|---|---|---|---|
| 1 | Submission reaches the official Brain CLI | `test_01` — verbatim `brain.cli/v1` response with `ok:true`, `status: EXECUTED`, audit `REQUESTED/APPROVED/EXECUTED` | **PASS** |
| 2 | Invalid company context rejected | `test_02` — (a) config vs deployment → `BRAIN_COMPANY_MISMATCH`; (b) foreign payload rows → `COMPANY_SCOPE_MISMATCH` with **zero** governance requests created | **PASS** |
| 3 | Unauthorized requests rejected | `test_03` — principal without `evidence.ingest` grant → `FAILED`/`PermissionError`, no request id, no receipt, no response | **PASS** |
| 4 | Requester cannot approve own request | `test_04` — (a) custody config refusal; (b) real Brain `PermissionError` on self-approval, independent approver then succeeds | **PASS** |
| 5 | Approved submissions execute correctly | `test_05` — `ACCEPTED`, `APPROVED`, approver `reviewer1`, receipt present, ≥2 attempts | **PASS** |
| 6 | Retries do not duplicate execution | `test_06` — second identical submit `deduplicated:true`, identical attempts, exactly **1** `EXECUTED` audit event | **PASS** |
| 7 | Reconciliation handles uncertain outcomes safely | `test_07` — lost reply *after* real execution → `OutcomeUnknownError` (key attached), blind retry refused, `reconcile()` → `ACCEPTED`, still exactly 1 `EXECUTED`, later submit deduplicated | **PASS** |
| 8 | Audit evidence identifies the execution | `test_08` — `EXECUTED` event receipt equals the outcome's `execution_receipt`; `APPROVAL_RECORDED` by `reviewer1`; `REQUESTED` by `operator1` | **PASS** |
| + | F1 pagination + guard | `test_09` | **PASS** |
| + | F3 journal concurrency | historical thread check superseded; current `test_10` + `test_10b` use independent OS processes | **SEE CURRENT PR** |
| + | No-Brain-internals import rule | `test_11` | **PASS** |
| + | Durable record readback | `test_12` | **PASS** |

**Historical test results (not rerun for the current remediation):**

| Scope | Command (repo root) | Result |
|---|---|---|
| New readiness suite | `PYTHONPATH=. python -m unittest ingress.tests.test_external_integration_readiness -v` | **12/12 OK, 26.9 s** |
| Whole ingress suite (accepted baseline + new) | `PYTHONPATH=. python -m unittest discover -s ingress/tests -t .` | **70/70 OK, 56.5 s** (58 accepted + 12 new) |

**Baseline preserved, not repeated (with reason):** the acceptance baselines
(ingress 58/58, focused Brain 96/96, full Brain suite 448 OK / 1 skipped) stand
unchanged. The full 31-minute Brain regression was **not** repeated because no
Brain source file was modified in this task — the Brain was instead exercised
live through dozens of real CLI invocations inside the 12 new end-to-end tests
(and the 9 accepted handoff tests re-ran green within the 70). No test result
above is claimed from logs of this task's earlier phases; all were produced by
the commands shown.

## 6. Safety-boundary compliance

- Isolated work from the exact base commit `0fbfcab…` (branch deviation §0,
  platform-imposed; base preserved as unmodified ancestor, nothing pushed).
- `main` untouched (`7188913d…` verified), accepted integration branch
  untouched remotely (`0fbfcab…` verified), transfer branch untouched
  (`80753c3…` verified); no merge, no PR, no force.
- No production-readiness claim; NONPROD throughout.
- Existing acceptance evidence preserved: `docs/CONTROLLED_HANDOFF_INTEGRATION_REPORT.md`
  unmodified; Brain suite log `/tmp/brain_full_suite.log` unmodified; all
  earlier audit/import artifacts untouched.
- No governance, authorization or approval control weakened; F1–F4 closed by
  strengthening (fail-closed pagination, split credential custody, journal
  locking with current independent-process verification, enforced deployment
  prerequisites).
- Blocked items: none. No architectural decision or prerequisite prevented
  implementation; no workaround was invented.

## 7. Known NONPROD limitations (carried forward, not new)

- The submission journal's cross-process lock is POSIX `flock` (Linux/macOS);
  a Windows deployment would need an equivalent locking strategy.
- F5/F6 from the acceptance review (informational: silent AWAITING when
  `approval_reason` is absent by design; lost-registry → `UNKNOWN_SUBMISSION`)
  remain as documented behavior; the public API now converts the former into an
  explicit `awaiting_approval` outcome and the latter into a typed
  `UNKNOWN_SUBMISSION` error.
- The HTTP gateway question stays closed until a demonstrated non-Python
  consumer exists (contract §12).
