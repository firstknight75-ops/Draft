# `sezar.integration` — SUPER SEZAR External Application Integration Package

**Version 1.0.0 · contract `sezar.integration/v1` · NONPROD**

The canonical public import is `sezar.integration`; `ingress.integration` remains
available as a compatibility alias for existing NONPROD callers. The wheel
distribution is `sezar-integration==1.0.0` and includes the SDK implementation
and JSON contracts, but not the Brain runtime.

The only package an external application imports. It provides a stable, typed
facade over the accepted Ingress → mapping → preparation → controlled-handoff
pipeline; every Brain-side effect is produced by the official Brain CLI
(`python -m rc3.independent`) with real token authentication and governance.
No Brain internals, no database access, no bypass paths.

- Public contract and compatibility rules: [`docs/EXTERNAL_INTEGRATION_CONTRACT_v1.md`](../../docs/EXTERNAL_INTEGRATION_CONTRACT_v1.md)
- Minimal working example: [`examples/external_app_client/`](../../examples/external_app_client/)
- Readiness report (findings F1–F4, verification matrix): [`docs/EXTERNAL_INTEGRATION_READINESS_REPORT.md`](../../docs/EXTERNAL_INTEGRATION_READINESS_REPORT.md)
- N0 remediation report: [`PHASE_N0_REMEDIATION_REPORT.md`](../../PHASE_N0_REMEDIATION_REPORT.md)

## N0 remediation addendum (NONPROD)

The public SDK accepts an optional explicit, immutable `application_id`. Omission
is backward-compatible with existing v1 configurations and derives a stable
identity from the existing deployment/source/policy/principal binding; distinct
explicit IDs are recommended for independent applications sharing a journal or
deployment namespace. The resolved ID and configuration binding are stored with
all durable ingress, handoff, submission, approval, inspection, and reconciliation
records. A shared JSON journal is namespaced by application and is **not** a
shared Brain or authorization domain.

The SDK writes a durable pre-request invocation marker before the first
`governance_request`. It never resends that request after a lost response,
retry, restart, or interrupted invocation. Recovery reads the authoritative
Brain audit by the prepared correlation ID, including when the local record has
no request ID. Missing, corrupt, incompatible, or deleted initialized state
fails closed. `SIGNED_REQUIRED` is explicitly rejected during public client
initialization with `SIGNED_REQUIRED_UNSUPPORTED`; the internal injected-
verifier preparation tests are not a claim of public signed-export support.

Token files must be regular, non-symlink files with exactly POSIX mode `0600`.
Unsafe modes are rejected without chmodding them. Non-POSIX token custody is
rejected explicitly because this SDK does not assume a Windows ACL is
equivalent to `0600`. Credential hashes are pinned at configuration load and
rechecked on reconstruction; there is no automatic rotation or revocation.

## 1. NONPROD setup and prerequisites (acceptance finding F4)

Runtime prerequisites and verification status (NONPROD). The earlier CPython 3.12.12 /
bundled SQLite 3.51.1 wording is historical/target context only, not fresh verification.

| Requirement | Value / notes |
|---|---|
| Python | **Fresh NONPROD startup-shim verification:** CPython 3.11.2 with `pysqlite3==0.6.2` / SQLite 3.54.1; normal `.pth` activation, the Brain JSON probe, `Rc3Database._validate_runtime`, and the official CLI path passed. **CPython 3.12 wheel availability:** checked for `pysqlite3==0.6.2`; this is platform-specific wheel availability, not a CPython 3.12 runtime test. No CPython 3.12 runtime verification is claimed. |
| SQLite | **Brain source floor:** SQLite ≥ 3.31.0, plus the Brain JSON feature probe; `Rc3Database` sets `PRAGMA trusted_schema=OFF`. **Operational recommendation/guard:** SQLite ≥ 3.41, based on the observed system SQLite 3.40.1 schema-DDL failure (`unsafe use of json_extract()`); this is not a source-enforced minimum. For hosts below the operational recommendation, install `pysqlite3==0.6.2` into the environment used by `brain.python_executable` and activate the exact environment-local shim below. The old schema path can fail with `unsafe use of json_extract()` — fix the runtime, never the code. |
| Python deps (Brain CLI) | `jsonschema`, `cryptography` (Brain runtime `requirements.txt`) |
| Official CLI | `SUPER_SEZAR_BRAIN_v0.9_SECURITY_CORRECTED_NONPROD/runtime` must be importable as `rc3` from `brain.runtime_path` (the CLI runs with that directory as its cwd) |
| Brain home (`brain.home`) | Private directory (`0700`, own account) containing `principals.json` and `deployment.json`; the Brain trust boundary refuses non-private storage (`TrustBoundaryError`) |
| Token files | One file per principal, mode `0600`, containing only the token (≥ 32 chars, trailing newline tolerated); the SHA-256 must match `principals.json` |
| Mode | `NONPROD` only. This package makes no production-readiness claim. |

### Exact SQLite startup-shim reproduction (NONPROD)

The shim is environment-local setup tooling, not Brain runtime code and not part
of the SDK wheel. Install both files into the `purelib` directory of the
interpreter named by `brain.python_executable`. In the verified environment the
location was `/tmp/sezar-final-shim-venv/lib/python3.11/site-packages`.

```bash
python3.11 -m venv /tmp/sezar-final-shim-venv
/tmp/sezar-final-shim-venv/bin/python -m pip install \
  pysqlite3==0.6.2 jsonschema==4.26.0 cryptography==50.0.0
SITE="$(/tmp/sezar-final-shim-venv/bin/python -c \
  'import sysconfig; print(sysconfig.get_path("purelib"))')"
cat >"$SITE/zz_sezar_sqlite_shim.pth" <<'EOF'
import sezar_sqlite_shim
EOF
cat >"$SITE/sezar_sqlite_shim.py" <<'EOF'
"""Alias sqlite3 to pysqlite3 during normal Python startup."""
import sys

import pysqlite3

sys.modules["sqlite3"] = pysqlite3
EOF
```

The exact file contents are therefore:

`zz_sezar_sqlite_shim.pth`:

```text
import sezar_sqlite_shim
```

`sezar_sqlite_shim.py`:

```python
"""Alias sqlite3 to pysqlite3 during normal Python startup."""
import sys

import pysqlite3

sys.modules["sqlite3"] = pysqlite3
```

Start a **fresh** interpreter through normal Python startup; do not manually
import or execute the shim in the probe:

```bash
cd SUPER_SEZAR_BRAIN_v0.9_SECURITY_CORRECTED_NONPROD/runtime
env -u PYTHONPATH /tmp/sezar-final-shim-venv/bin/python -B - <<'PY'
import importlib.metadata
import json
import sqlite3
import sys

print("interpreter=" + sys.version.replace("\n", " "))
print("executable=" + sys.executable)
print("pysqlite3_distribution=" + importlib.metadata.version("pysqlite3"))
print("sqlite3_module=" + sqlite3.__name__)
print("sqlite3_file=" + str(sqlite3.__file__))
print("sqlite_version=" + sqlite3.sqlite_version)
print("sqlite_version_info=" + repr(sqlite3.sqlite_version_info))
print("alias_is_pysqlite3=" + str(sqlite3 is sys.modules["pysqlite3"]))
assert sqlite3 is sys.modules["pysqlite3"]
assert sqlite3.sqlite_version_info >= (3, 31, 0)
connection = sqlite3.connect(":memory:")
connection.execute("PRAGMA trusted_schema = OFF")
row = connection.execute(
    "SELECT json_valid('{}'), json_extract('[1]', '$[0]'), "
    "(SELECT value FROM json_each('[1]'))"
).fetchone()
print("brain_json_probe=" + json.dumps(row))
assert tuple(row) == (1, 1, 1)
from rc3.db import Rc3Database
Rc3Database._validate_runtime(connection)
print("Rc3Database._validate_runtime=PASS")
connection.close()
PY
```

Observed output (CPython 3.11.2, `pysqlite3==0.6.2`, SQLite 3.54.1):

```text
interpreter=3.11.2 (main, Apr  8 2026, 01:58:00) [GCC 12.2.0]
executable=/tmp/sezar-final-shim-venv/bin/python
pysqlite3_distribution=0.6.2
sqlite3_module=pysqlite3
sqlite3_file=/tmp/sezar-final-shim-venv/lib/python3.11/site-packages/pysqlite3/__init__.py
sqlite_version=3.54.1
sqlite_version_info=(3, 54, 1)
alias_is_pysqlite3=True
brain_json_probe=[1, 1, 1]
Rc3Database._validate_runtime=PASS
```

Exercise the real CLI with the configured interpreter through the existing
NONPROD readiness fixture (its configuration uses `sys.executable`, and its
setup calls the public client's real `initialize()` and governance bootstrap):

```bash
cd /path/to/repository
PYTHONDONTWRITEBYTECODE=1 /tmp/sezar-final-shim-venv/bin/python -B -m unittest \
  ingress.tests.test_external_integration_readiness.ExternalIntegrationReadinessTests.test_01_submission_reaches_the_official_brain_cli -v
```

Observed result: **1 test, 9.143 s, OK**. A separate public-configuration probe
also printed `configured_brain_python_executable=/tmp/sezar-final-shim-venv/bin/python`
and `cli_response={"contract": "brain.cli/v1", "ok": true, "result":
{"database": "ok", "mode": "NONPROD", "schema": 21}}`.

Setup sequence for a fresh NONPROD environment:

1. Create the brain home with `principals.json` (principal → `role`, `company`,
   `token_sha256`) and `deployment.json` (`{"company": "<company>"}`), both
   `0600`, directory `0700`.
2. Write the credential files (`credentials/*.token`, `0600`).
3. Copy `examples/external_app_client/integration.config.example.json` to
   `integration.config.json` and fill in the paths.
4. One-time initialization and governance bootstrap (real CLI, four-eyes):

```python
from sezar.integration import IntegrationConfig, SezarIntegrationClient

config = IntegrationConfig.from_file("integration.config.json")
client = SezarIntegrationClient(config)
client.initialize()            # official CLI --initialize (auditor)
client.provision_governance()  # ACTIVE ingest_csv policy + evidence.ingest grants
```

5. Run the verification suite (below) before integrating real data flows.

## 2. Configuration reference (`sezar.integration-config/v1`)

```jsonc
{
  "contract": "sezar.integration-config/v1",
  "application_id": "external-app-erp-a",
  "brain": {
    "home": "/path/to/brain-home",              // principals.json + deployment.json
    "runtime_path": ".../SUPER_SEZAR_BRAIN_v0.9_SECURITY_CORRECTED_NONPROD/runtime",
    "python_executable": "python3",             // Brain deps + operational SQLite recommendation >= 3.41
    "timeout_seconds": 120                      // per-CLI-call deadline
  },
  "source": {
    "source_id": "erp-a",                       // registered application source
    "source_types": ["csv"], "schema_versions": ["1.0"],
    "required_fields": ["company", "day"]
  },
  "binding": {
    "company_id": "ACME",                       // must match deployment.json company
    "profile_name": "sales_metric",             // must exist in mapping/profiles.v1.json
    "owner_policy": {                           // owner-approved source/company authorization
      "policy_id": "owner-erp-a-acme", "mode": "OWNER_APPROVED_UNSIGNED",
      "authorized_by": "application-owner", "approval_reference": "…",
      "expires_at": "2027-01-01T00:00:00Z", "evidence_types": ["business_actual"]
    },
    "requested_by": "external-app-erp-a"        // provenance label (≤128 chars)
  },
  "credentials": {                              // separate custody — enforced at load
    "requester":  { "principal": "operator1", "token_file": "…/operator1.token" },
    "approver":   { "principal": "reviewer1", "token_file": "…/reviewer1.token" },
    "reconciler": { "principal": "auditor1",  "token_file": "…/auditor1.token" }  // auditor/reviewer
  },
  "setup": {                                    // optional, one-time NONPROD bootstrap
    "author":   { "principal": "auditor1", "token_file": "…" },
    "approver": { "principal": "auditor2", "token_file": "…" },
    "reason": "…", "grantees": ["operator1", "reviewer1"]
  },
  "registry_path": "state/submissions.json"     // durable submission journal (0600)
}
```

Validation (fail-closed, before any Brain call): contract match, recursive
unknown-key rejection and nested type/required-field checks for every
configuration section, optional non-empty `application_id` (explicit `null` is
invalid), brain home/runtime existence, company ↔ `deployment.json`, principal
↔ `principals.json` + token SHA-256 match, profile existence, and **custody
rules**. The derived `application_binding` pins the resolved application ID,
canonical Brain home, source, company, owner policy, and runtime principals;
changing those values cannot
silently inherit an initialized journal. An omitted optional `setup` section
remains valid; an explicitly present `"setup": null` is rejected with
`CONFIG_INVALID` during shape validation, before filesystem or Brain validation —

- `CUSTODY_REQUESTER_IS_APPROVER` — requester and approver principals differ;
- `CUSTODY_RECONCILER_IS_APPROVER` — approver token never lives in the
  requester/reconciler session;
- `CUSTODY_SHARED_TOKEN` — no two runtime sessions may carry the same token
  value (catches duplicated token files even when hashes were misconfigured);
- token files are inspected with `lstat` as regular non-symlink files and must have
  exactly mode `0600` on POSIX. Unsafe modes and symlinks are rejected before
  credential use; the SDK never changes their permissions. Non-POSIX token
  custody fails with `TOKEN_FILE_PERMISSIONS_UNSUPPORTED` rather than assuming
  an ACL is equivalent;
- token SHA-256 values are pinned at configuration load and rechecked whenever a
  binding is read. An existing client retains the tokens loaded at construction;
  changing a file does **not** rotate it. Deliberate rotation requires a new
  configuration/client reconstruction and fails with `CREDENTIAL_MISMATCH` if
  the pinned hash is stale. No automatic rotation or revocation is implemented.

The durable journal and its per-application identity sidecar are owner-only
state. The sidecar name is stable for the application ID, not for a particular
configuration binding. A sidecar without its journal, malformed JSON, duplicate
keys, an incompatible contract, or a changed application binding fails closed.
An omitted-ID client can migrate one recognized legacy submission journal and
then reconstruct with the same derived identity. Mixed, unrecognized, or
ambiguous legacy shared journals are rejected for explicit audited migration;
they are never silently assigned to an application. Relative paths resolve
against the configuration file's directory.

## 3. API reference

```python
client = SezarIntegrationClient(IntegrationConfig.from_file(path))
```

| Method | Purpose |
|---|---|
| `submit(*, raw, batch_id, as_of_timestamp, business_period, source_type=None, schema_version=None, requested_by=None, approval_reason=None)` | accept → validate → map → prepare → governed submission. Returns `sezar.integration.submission/v1`. With `approval_reason` (and an approver configured) the independent approval is recorded in the same call, then execution proceeds. |
| `approve(request_id, *, reason)` | Record the independent management approval (approver session only). Returns the updated submission outcome. Idempotent when already approved. |
| `reconcile(*, raw, batch_id, as_of_timestamp, business_period, …, request_id=None)` | Resolve an uncertain submission against the governance audit. **Same arguments as `submit`** (the artifact is deterministic). Optional `request_id` explicitly checks ownership before recovery; another application's ID is denied. Returns the outcome; `status` may still be `RECONCILIATION_REQUIRED` if the audit is unreachable. |
| `submission_status(submission_idempotency_key)` | Durable local record (or `None`). |
| `read_governance_audit(*, page_size=1000, max_pages=10000)` | Full authoritative audit events (reconciler principal must be auditor/reviewer). |
| `initialize()` | One-time official CLI NONPROD initialization. |
| `provision_governance()` | One-time four-eyes policy + grant bootstrap (requires `setup`). |

Advanced properties (transport inspection/testing, still public):
`client.requester_client`, `client.approver_client`, `client.registry`.

Outcome dict (`sezar.integration.submission/v1`):
`status`, `governance_status`, `awaiting_approval`, `request_id`,
`handoff_id`, `submission_idempotency_key`, `application_id`, `execution_receipt`,
`approval`, `attempts`, `deduplicated`, `error`, `brain_response`, `updated_at`.

### Typical lifecycle

```python
outcome = client.submit(raw=csv, batch_id="erp-a-001",
                        as_of_timestamp="2026-01-31T23:59:00Z",
                        business_period={"start": "2026-01-01",
                                         "end": "2026-01-31", "as_of": "2026-01-31"})
if outcome["awaiting_approval"]:
    client.approve(outcome["request_id"], reason="management reviewed batch 001")
    outcome = client.submit(raw=csv, batch_id="erp-a-001", …)   # identical args → executes
# outcome["status"] == "ACCEPTED"; persist outcome["execution_receipt"] as evidence
```

## 4. Error handling, retry and reconciliation guidance

Branch on `error.code`, never on message text (full taxonomy in contract §10):

```
ConfigurationError      → fix configuration; no Brain call was made
ValidationError         → fix payload/mapping; identical retries stay idempotent
AuthorizationError      → do not retry unchanged; authorization must change
ApprovalError           → route to a valid independent approver (self-approval is refused
                          by the Brain and by configuration custody)
RejectedError           → terminal for this key; corrected new batch only
OutcomeUnknownError     → NEVER auto-retry. Call reconcile() with the identical
                          arguments, then branch on the returned status:
                            ACCEPTED            → done (deduplicated afterwards)
                            RECONCILIATION_REQUIRED → audit still unreachable; retry
                                                       reconcile() later, still no submit()
                            PREPARED/AUTHORIZED → governance progressed; continue with
                                                       submit(approval_reason=…) or approve()
                            FAILED/REJECTED     → terminal, inspect error/audit
BrainUnavailableError   → transport/availability. If an invocation marker exists
                          or the outcome is uncertain, do not blindly retry;
                          call `reconcile()` and follow its definite state.
```

Duplicate safety: every retry reuses the same application-scoped
`submission_idempotency_key` and correlation ID. The durable pre-request marker
is written before the first Brain call, so a lost response, identical retry,
process restart, or repeated retry cannot create a second authoritative
`governance_request`. Reconciliation recovers the request ID from the Brain
audit's correlation ID even when the local request ID is absent. An `ACCEPTED`
submission returns `deduplicated: true` without contacting the Brain, and the
governance audit proves exactly one `EXECUTED` event per request. A definite
refusal remains `FAILED`/`REJECTED`; it is never rewritten as an uncertain
outcome by an empty later audit probe.

## 5. Versioning and compatibility

See contract §2. Summary: `sezar.integration/v1` + semver package version;
MINOR = additive, MAJOR = breaking; unknown config keys rejected; `code`
strings stable within a MAJOR. N0 keeps omitted-`application_id` configurations
loadable through deterministic legacy-derived identities and a constrained
legacy-journal migration. Distinct explicit IDs remain the recommended boundary
for independent applications; ambiguous legacy shared journals are not migrated
automatically.

## 6. NONPROD test instructions

```bash
# from the repository root, with an interpreter meeting §1 prerequisites
PYTHONPATH=. python -m unittest ingress.tests.test_integration_config_validation -v
PYTHONPATH=. python -m unittest discover -s ingress/tests -t .        # whole ingress suite
PYTHONPATH=. python -m unittest ingress.tests.test_external_integration_readiness -v
```

The readiness suite drives a synthetic external application
(`examples/external_app_client/synthetic_external_app.py`) end to end against a
real NONPROD Brain: CLI reachability, company rejection, unauthorized rejection,
self-approval refusal, approved execution, duplicate-free retries, safe
reconciliation, audit evidence, F1 pagination, F3 independent-OS-process journal
locking (`test_10` and `test_10b`), and the no-Brain-internals import rule.

The N0 suite additionally runs
`examples/external_app_client/two_application_fixture.py`: two independent Brain
homes and explicit application identities, including negative shared-journal
approval, inspection, and reconciliation coverage, restart recovery, changed
payload rejection, concurrency, and invalid-state/credential checks.

```bash
PYTHONDONTWRITEBYTECODE=1 /tmp/sezar-final-shim-venv/bin/python -B \
  -m unittest ingress.tests.test_n0_remediation -v
PYTHONDONTWRITEBYTECODE=1 /tmp/sezar-final-shim-venv/bin/python -B \
  examples/external_app_client/two_application_fixture.py
```

Runnable example (after §1 setup):

```bash
python examples/external_app_client/synthetic_external_app.py integration.config.json
```
