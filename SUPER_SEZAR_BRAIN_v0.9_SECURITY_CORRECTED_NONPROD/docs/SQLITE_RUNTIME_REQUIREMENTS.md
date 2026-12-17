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
