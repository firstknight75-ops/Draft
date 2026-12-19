# SUPER SEZAR ingress adapters — NONPROD

**Status:** INSPECTION COMPLETE · IMPLEMENTATION COMPLETE · TESTS PASSED · INTEGRATION NOT YET ACCEPTED

**Scope:** isolated application-layer normalization only. Nothing in `runtime/rc3/independent/` or any frozen package/release manifest was modified. Not production-ready and not an authorization to connect a source.

## 1. Stage A — repository and architecture inspection / gap analysis

The checkout is a NONPROD Brain deliverable with application interfaces and evidence, rather than a separate existing web/API application. The current source tree contains no independent top-level ingress or adapter package. The relevant existing path is:

| Existing component | Current behavior and boundary |
|---|---|
| `SUPER_SEZAR_BRAIN_v0.9_SECURITY_CORRECTED_NONPROD/runtime/rc3/independent/data.py` — `csv_rows`, `intake`, `TYPES`, `stable`, `fingerprint` | CSV header/size/row-shape parsing, canonical evidence-type validation, freshness and business-field checks, row lineage and per-record digests. `csv_rows` works on decoded text; it is not an ingress receipt contract or an Excel parser. |
| `.../runtime/rc3/independent/operations.py` — `ingest_csv` | Requires the operator role, parses CSV through `csv_rows`, then calls `brain.ingest`; returns a transformed export digest. This is an existing CSV route and must not be duplicated or bypassed. |
| `.../runtime/rc3/independent/authority.py` — `ingest_signed` | Existing signature-verified source path; uses the signed export contract and verifies exact CSV content bytes, registered issuer, scope and intake window. It is distinct from the proposed SHA-256 integrity checksum; SHA-256 alone is not authenticity. |
| `.../runtime/rc3/independent/__main__.py` — `invoke` operations `ingest`, `ingest_csv`, `ingest_signed_csv` | The actual Brain application dispatch boundary. It validates the `brain.cli/v1` request before operation dispatch and keeps entitlement/governance/role checks on the existing path. No ingress adapter has been wired into it. |
| `.../runtime/rc3/independent/cli_contract.py` and `.../contracts/brain.cli.v1.schema.json` | Existing fail-closed Brain CLI request contract. Not the external file-batch envelope. |
| `.../runtime/rc3/independent/execution_adapter.py` | Outbound execution outbox publication/recovery and execution request identity. It is not an inbound data adapter and is deliberately unchanged. |
| `.../runtime/rc3/independent/store.py` — `Brain.ingest` / `_ingest` | Applies `intake` validation, checks company scope, and in an `Rc3Database` transaction stores accepted evidence and journal/audit records (and conflict records for applicable cases). This owns Brain evidence writes. Rejected input must never directly write here. |
| `.../runtime/rc3/db.py` | SQLite connection, migration-managed schema, transaction and rollback ownership. The ingress package has no import or connection to this database. |
| `.../contracts/brain.evidence-export.v1.schema.json` | Existing signed CSV evidence contract; not a generic CSV/XLSX envelope. |
| `.../runtime/rc3/edksl/methods.py` — `import_batch_validation_v1` | Pure, closed-allowlist validation for a specific document-line import shape; does not parse external files, authorize sources, retain provenance or admit data. Reuse its business checks where applicable after separate mapping, rather than presenting it as general ingress. |

**Existing capability:** authorized/role-gated CSV imports; validation for configured evidence types; an exact-byte signed CSV route; per-record lineage and content fingerprints; Brain-owned transactional persistence and audit events; other, separately scoped request/event idempotency mechanisms.

**Missing capability confirmed:** a pre-processing application boundary with a versioned common envelope; receipt-vs-business timestamp distinction; deterministic source/batch scoped admission idempotency; explicit source allowlisting; raw-file digest before parse; uniform full-batch rejection/audit; `.xlsx` file support; incomplete-file checks; and a read-only future adapter contract. There is no V1 Excel adapter, nor a source-batch idempotency store or envelope schema in the existing tree.

**Duplication/bypass to avoid:** do not add another Brain CSV validator or direct SQL evidence writer; do not confuse outbound `execution_adapter.py` with inbound adapters; do not replace the signed-export authority flow; do not route around `__main__.invoke`, CLI validation, entitlement, governance, operator role, company scope, or `Brain.ingest` transaction controls. Existing product files stay untouched.

**Interfaces for a later integration change (not performed here):** the application owner should explicitly decide whether an accepted envelope is mapped to existing `ingest_csv` / `ingest_signed_csv` semantics and through which authenticated invocation of `__main__.invoke`. Any such change would need to update the application dispatch/CLI input contract and integration tests, with a documented decision about unsigned-source authorization and business-field mapping. The relevant existing interfaces are exactly `operations.ingest_csv(brain, actor, kind, source, content, mapping, as_of)`, `authority.ingest_signed(...)`, `__main__.invoke(...)`, `cli_contract.validate_request(...)`, and `Brain.ingest(...)`. None is altered by this work.

## 2. V1 design and implemented components

New code lives in top-level `ingress/`, separated from the shipped Brain runtime:

- `ingress/contracts.py`, `ingress/contracts/canonical-input-envelope.v1.schema.json`: canonical envelope and fail-closed required-field/timestamp checks.
- `ingress/adapters/csv_adapter.py`: strict UTF-8 CSV parsing, unique non-empty headers, non-ragged/non-empty rows, maximum 5 MB / 10,000 records.
- `ingress/adapters/excel_adapter.py`: standard-library, read-only XLSX parsing; one visible sheet, size/expanded-archive bounds, no formulas, macros, external links, encrypted input or legacy `.xls`.
- `ingress/adapters/base.py`: parsing and read-only ERP/BI/database adapter protocols plus stable-file reader.
- `ingress/service.py`: source allowlist, schema gate, exact-byte digest, validation, envelope creation, idempotent retry/conflict handling and rejection records. It has no Brain, database, decision-engine, execution or learning dependency.
- `ingress/idempotency.py`: source/batch scoped deterministic key and thread-safe in-memory reference implementation of a replaceable registry interface.
- `ingress/integrity.py`: SHA-256 helper and hash-chained in-memory / append-only mode-0600 JSONL audit sink.
- `ingress/tests/test_ingress.py`: isolated temporary files and SQLite fixture tests; it does not modify application state.

### Canonical envelope v1

The JSON schema at `ingress/contracts/canonical-input-envelope.v1.schema.json` is authoritative for the accepted shape:

- `contract`: `sezar.ingress-envelope/v1`
- `batch_id`, `source_id`, `source_type`, `schema_version` (`1.0` currently supported)
- `as_of_timestamp`: source/business time, normalized to UTC
- `received_at`: actual ingress receipt time, taken before file parsing and normalized to UTC
- `sha256`: lower-case SHA-256 of the exact submitted bytes, computed before transformation
- `idempotency_key`: SHA-256 over canonical JSON containing contract version, `source_id`, and `batch_id`
- `payload`: original header names and string-valued row objects
- `validation_status`: `ACCEPTED`; `rejection_reason`: `null`

A rejected attempt is recorded separately in the audit stream with `validation_status: REJECTED` and stable reason code. Rejection records preserve source/batch/type, available raw digest and deterministic key; they do not masquerade as accepted envelopes.

### Admission, idempotency and rejection

The source registry is explicit configuration (`SourcePolicy`); an unknown source or source type fails closed. Only `1.0` is implemented. The batch key is deterministic for source + batch identity; the idempotency fingerprint additionally binds exact content digest, source type, schema version and normalized business timestamp. A byte-identical, metadata-identical retry returns the first envelope (including its original receipt time). Reuse of the same source/batch identity with different bytes or request metadata is rejected as `DUPLICATE_BATCH`. A caller-provided expected digest mismatch is `HASH_MISMATCH`.

The complete payload is parsed and checked before an envelope is returned: empty rows, missing required columns/values, malformed or ragged files, invalid timestamps, unsupported schemas, unregistered sources and partial/temp uploads all reject the whole batch. CSV/XLSX adapters return in-memory values only; no row is delivered downstream on its own. The application has not been connected to a downstream processing callback.

`JsonlAuditLog` writes to an ingress-owned file and fsyncs each hash-chained record; it does not use or share the Brain database. Hash chaining detects alterations relative to retained prior entries, but does not authenticate a privileged replacement of both the journal and chain. The default in-memory audit and idempotency implementations are convenient NONPROD defaults, not durable service infrastructure. The JSONL sink serializes writers within one process but does not provide cross-process locking, protected remote retention, or signed audit checkpoints; those require deployment design.

### Security and trust boundaries

- SHA-256 establishes byte consistency only, not source authenticity, authorization, completeness of business facts or truth. Continue using the existing signed-export verification for sources that require cryptographic origin authentication.
- Source authorization is currently an explicitly configured source-ID allowlist, not an identity provider or a new governed provisioning workflow. Deployment must protect source policy and the audit path.
- The ingress package does not open a database, write Brain storage, invoke the Brain CLI, make decisions, create issues, execute work or learn. Accepted envelopes still require a separately reviewed handoff through existing authorization/governance/application controls.
- For filesystem input, V1 rejects temporary-name patterns and symlinks and checks file identity/size/mtime before and after the read. This detects common partial-write cases, not every possible in-place write race or semantically truncated-but-valid file. Producers should use atomic rename/publication into a controlled directory.
- No autonomous behavior or write-capable ERP/BI/database connection is implemented.

## 3. Implemented vs designed-only

**Implemented:** standalone CSV and XLSX adapters; schema 1.0 envelope; raw-byte hashing; required-field and timestamp validation; configured source allowlist; source/batch idempotency behavior; stable-file guard; auditable rejection; read-only future-adapter protocol; tests.

**Designed but not implemented:** controlled directory scanner/scheduler; ERP, BI, or database connectors; persisted idempotency registry; operational source authorization/provisioning; full business-field validation/mapping to Brain's existing `TYPES` and mappings; accepted-envelope handoff into the Brain CLI; governed evidence signature policy; tenant/service deployment, key custody, audit export/retention, monitoring and recovery. No future integration connects or writes to an external source.

## 4. Verification evidence

Run from the repository root:

```sh
python -m unittest discover -s ingress/tests -t . -v
```

Expected/observed in this NONPROD sandbox: **15 tests, 0 failures**, using Python 3.11.2 (CPython) and SQLite 3.40.1 for the isolated no-mutation fixture. The package uses the standard library only. The tests cover the 14 requested categories (with multiple assertions in incomplete-batch and audit cases) and a separate durable JSONL audit mode check. Rejection-before-mutation evidence is `IngressTests.test_12_rejection_does_not_mutate_database`; non-invocation evidence is `test_13_rejection_never_invokes_decision_engine` plus the absence of any decision/Brain dependency in `ingress/service.py`. The latter is an architectural isolation test, not proof of an integrated deployment path: no such path exists yet.

No baseline Brain suite is claimed as passing from these adapter tests. A separate integration review must decide and test the application-to-Brain handoff before integration acceptance. All work is NONPROD; no production readiness or authorization is implied.
