# BRAIN_VERSIONED INTEGRATION CONTRACTS

Four versioned contracts. All are exercised by `CliOperationTests` /
`CliContractTests` as subprocesses.

## `brain.cli/v1`

Request on stdin (UTF-8 JSON): `{"contract": "brain.cli/v1", "operation": "...", "input": {...}}`

Success on stdout, exit 0:
```json
{"contract": "brain.cli/v1", "ok": true, "result": {...}, "license": {"status": "UNLICENSED"}}
```

Failure on stdout, exit 1 — **stable code plus message** (RC3-BRAIN-19):
```json
{"contract": "brain.cli/v1", "ok": false, "error": "PERMISSION_DENIED",
 "message": "authentication failed", "exception": "PermissionError"}
```

Error codes: `PERMISSION_DENIED`, `TRUST_BLOCKED`, `LICENSE_INVALID`, `MFA_REQUIRED`,
`SKILL_VERSION_DRIFT`, `KNOWLEDGE_INVALID`, `FORECAST_INVALID`, `CASE_INVALID`,
`OBJECTIVE_INVALID`, `STORAGE_ERROR`, `STORAGE_UNAVAILABLE`, `INVALID_REQUEST`,
`INTERNAL_ERROR`.

### Operations (20)

`health, ingest, recommend, replay, explain, propose, learning, monitor, backup, compare,
scenarios, trust, knowledge_register, knowledge_approve, knowledge_retire, knowledge_library,
knowledge_applicable, knowledge_conflicts, forecast, forecast_actualize, case_open, case_triage,
case_action, case_resolve, case_close, case_get, case_board, objective_define,
objective_measure, objective_assess, config_set, config_get, config_effective, audit_verify`

An unrecognised operation returns `INVALID_REQUEST`, and an unrecognised contract version is
refused with a message naming the version.

## `brain.replenishment/v1`

Decision trace: `engine`, `skill`, `skill_version`, `skill_digest`, `policy_version`, `policy`,
`base_policy`, `policy_sources`, `knowledge`, `sufficiency`, `evidence_digest`, `evidence`,
`skill_inputs`, `calculation` (with `exact_decimal` and `arithmetic`), `recommended`,
`approval_status`, `execution`, `confidence`.

## `brain.trust/v1`

Outbound: `{"contract": "brain.trust/v1", "records": [...]}`. Inbound:
`{"action": "REVIEW"|"NO_ACTION", "records": [...]}` with byte-identical rows. No redirects, HTTPS
only, 256 KiB cap.

## `brain.license/v1`

`{"contract": "brain.license/v1", "payload": "<canonical JSON>", "signature": "<hex HMAC-SHA256>"}`.
Verified offline; expiry, issued-at and customer binding enforced.

## Schema note

`contracts/brain.cli.v1.schema.json` still describes only the envelope. Per-operation input
schemas are documented in the README table and enforced in code, but are **not** machine-readable
in the JSON Schema. That gap remains open (RC3-BRAIN-23 candidate).
