# BRAIN_INDEPENDENT_RUNTIME_AND_ISOLATION_REPORT

## Isolation verified

| Requirement | Result | Evidence |
|---|---|---|
| Independent runtime | PASS | `python3 -m rc3.independent` with stdlib only |
| Independent configuration | PASS | `principals.json` + `config` table, no application config |
| Independent storage | PASS | one `brain.sqlite`, 0700 dir / 0600 file enforced |
| Independent security | PASS | own token registry, own MFA, own license |
| Independent secrets | PASS | `SEZAR_BRAIN_TOKEN`, `SEZAR_BRAIN_MFA_CODE`, `SEZAR_LICENSE_SECRET`, `SEZAR_TRUST_*` |
| Independent logs | PARTIAL | JSON on stdout + hash-chained journal; no file logging sink |
| Independent health | PASS | `health` operation (DB, schema, chain, counts, MFA posture) |
| Independent backup/recovery | PASS | `backup` + restore test |
| Independent tests | PASS | 65 tests, no application fixtures |
| No undocumented application imports | PASS | `IsolationTests.test_no_application_imports_in_the_independent_layer` |
| No hidden application DB | PASS | single SQLite file, no ATTACH, no remote connection |
| No application UI | PASS | JSON only |
| No application service dependency | PASS | no HTTP client except the optional Trust endpoint |

Import audit: `rc3/` imports only `__future__, argparse, base64, contextlib, datetime, decimal,
hashlib, hmac, inspect, json, math, os, pathlib, re, sqlite3, struct, sys, threading, time,
typing, urllib, uuid` plus intra-package modules. No `numpy`, `scipy`, `pyomo`, `requests`,
`flask`, or application package.

## Install, run, restart, backup, recover — executed

```
1. mkdir -m700 /abs/private/brain-data
2. write principals.json (0600) with per-role token_sha256
3. echo '{"contract":"brain.cli/v1","operation":"health"}' \
     | SEZAR_BRAIN_TOKEN=… python3 -m rc3.independent \
       --directory /abs/private/brain-data --actor auditor --initialize
   → {"ok": true, "result": {"database": "ok", "schema_version": 2, ...}}
4. restart without --initialize → same directory, history intact
5. backup → <name>.sqlite in private storage, integrity_check = ok
6. recover → new 0700 dir + 0600 snapshot named brain.sqlite + principals.json
7. replay a known decision → identical trace
```

`--initialize` now **creates** the private directory (RC3-BRAIN-21). A missing registry or an
un-initialised database produces an actionable message instead of a bare traceback.

## Migration

A v1 database opens, is upgraded to v2 in place, has its existing journal rows chained, and is
idempotent on a second open (`SchemaMigrationTests`). An unknown future version is rejected.

## What isolation does *not* prove

There is no SUPER SEZAR application in this repository, so "isolated from the application" is
demonstrated only in the negative sense: no such dependency exists. The original RC3 tree
(`api/`, `access/`, `host/`, `interfaces/`) is **not present** here, so its isolation is neither
verified nor claimed.
