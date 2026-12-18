# SQLite Runtime Requirements

The independent RC3 runtime uses SQLite for transactional state, immutable audit
records, and JSON-backed evidence and dependency queries. A client deployment
must satisfy both the version floor and the runtime feature probe.

## Minimum version

SQLite **3.31.0 or newer** is required. The database layer sets
`PRAGMA trusted_schema = OFF`; this setting is part of the runtime security
baseline and must not be silently ignored by an older SQLite library.

## Durable execution outbox

Schema 19 introduces a database-backed execution outbox. The approved request
intent is committed in SQLite before the immutable exchange file is published.
The publisher uses a bounded lease and retries expired claims; publication is
idempotent by request ID and exact file bytes. External consumers must still
deduplicate side effects by request ID because a crash can occur after the
file becomes visible but before SQLite records the publication receipt.

## Required JSON functions

The runtime requires the JSON1 functions `json_valid`, `json_extract`, and
`json_each`. These are used by evidence eligibility, conflict lookup, and
dependency traversal. A version number alone is not treated as proof that the
functions are available: custom or vendor-built SQLite libraries may omit JSON1.

Every new database connection performs a feature probe. Startup fails with a
specific `RuntimeError` if the SQLite version is below the floor, any required
JSON function is unavailable, or the probe returns an unexpected result. Do not
disable this check or fall back to substring-based JSON parsing.

## Deployment acceptance evidence

Before accepting an on-premise installation, record:

- Python version and `sqlite3.sqlite_version` from the exact service runtime.
- The successful startup feature probe on the target host.
- The SQLite library/package provenance and patch level.
- A migration and recovery rehearsal against a disposable copy of the client's
  database, after explicit authorization to execute those checks.

The source-level guard and its regression tests are authored on the migration
branch. They have **not** been executed. This document does not establish
compatibility with any specific customer host or production readiness.

## Unified NONPROD environment note (measured)

The unified NONPROD build was exercised in the Arena sandbox on CPython 3.11.2
with a system SQLite of **3.40.1**. That library satisfies the 3.31.0 version
floor and exposes the JSON1 functions, but it rejects JSON expressions inside
schema DDL while `PRAGMA trusted_schema = OFF` is active:

```
sqlite3.OperationalError: unsafe use of json_extract()
```

The failure occurs during `store._apply_schema` on unmodified F01/F01-derived
schema files. It is a known SQLite 3.37–3.40 defect in JSON-function
innocuousness classification, fixed in later releases, and is **not** a product
defect in the Brain runtime. The runtime probe correctly refused an SQLite build
it could not safely run, which is the intended fail-closed behavior.

Workaround used for verification only (no product file changed):
`pysqlite3-binary==0.5.4.post2`, which bundles SQLite 3.51.1, exposed through a
temporary `sqlite3` compatibility shim on `PYTHONPATH`. `pysqlite3-binary`
0.5.0–0.5.3 bundle SQLite 3.40.1 and do not resolve the defect. The F01
evidence environment used SQLite 3.54.1. Production/deployment hosts continue
to be responsible for their own measured SQLite version and probe result.

## Unified NONPROD lock deviation (measured)

`requirements.lock.txt` and `verification/audit-test-requirements.lock.txt` are
pinned for "CPython 3.12" and require `pycparser==3.0` (hash-pinned in the audit
lock). In the Arena verification environment the installed distribution is
`pycparser 3.12`, and the interpreter is CPython 3.11.2. The other pins match
(`cryptography 50.0.0`, `cffi 2.1.1`, `jsonschema 4.26.0`, `attrs 26.1.0`,
`referencing 0.37.0`, `jsonschema-specifications 2025.9.1`, `rpds-py 2026.9.1`,
`typing_extensions 4.16.0`). No dependency was installed, upgraded or downgraded
for the unified verification runs, so the lock-exact CPython 3.12 environment was
**NOT TESTED**. This document does not claim exact lockfile reproducibility or
CPython 3.12 compatibility in this environment.

