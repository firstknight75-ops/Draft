# SUPER SEZAR ingress adapters — NONPROD

**Status:** HISTORICAL INGRESS DESIGN + CURRENT NONPROD INTEGRATION · PRODUCTION NOT ACCEPTED

**Scope:** the historical adapter design is retained for provenance. The current tree also contains the integrated NONPROD Ingress → mapping → preparation → official Brain CLI handoff and the `sezar.integration` SDK. No Brain runtime source or frozen release manifest was modified by the remediation. This is not production-ready and is not an authorization to connect a source.

## 1. Historical Stage A — repository and architecture inspection / gap analysis

The checkout is a NONPROD Brain deliverable with application interfaces and evidence, rather than a separate existing web/API application. **At the historical inspection point**, there was no independent top-level ingress or adapter package. The table below describes that pre-integration baseline, not the current tree; the current tree contains top-level `ingress/` and `sezar/` packages. The relevant existing Brain path is:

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

**Historical existing capability:** authorized/role-gated CSV imports; validation for configured evidence types; an exact-byte signed CSV route; per-record lineage and content fingerprints; Brain-owned transactional persistence and audit events; other, separately scoped request/event idempotency mechanisms.

**Historical missing capability:** a pre-processing application boundary with a versioned common envelope; receipt-vs-business timestamp distinction; deterministic source/batch scoped admission idempotency; explicit source allowlisting; raw-file digest before parse; uniform full-batch rejection/audit; `.xlsx` file support; incomplete-file checks; and a read-only future adapter contract. Those gaps were subsequently addressed in NONPROD by the top-level ingress, mapping and handoff implementation; this paragraph is not a statement of current absence.

**Duplication/bypass to avoid:** do not add another Brain CSV validator or direct SQL evidence writer; do not confuse outbound `execution_adapter.py` with inbound adapters; do not replace the signed-export authority flow; do not route around `__main__.invoke`, CLI validation, entitlement, governance, operator role, company scope, or `Brain.ingest` transaction controls. Existing product files stay untouched.

**Historical interfaces for a later integration change:** the application owner had to decide whether an accepted envelope is mapped to existing `ingest_csv` / `ingest_signed_csv` semantics and through which authenticated invocation of `__main__.invoke`. The current NONPROD implementation makes that decision through `HandoffPreparer` and `BrainCliClient`: it prepares a governed request and invokes the official CLI subprocess. It does not import `rc3`, open Brain storage, or alter the Brain dispatch/CLI input contract. The relevant existing interfaces remain `operations.ingest_csv(brain, actor, kind, source, content, mapping, as_of)`, `authority.ingest_signed(...)`, `__main__.invoke(...)`, `cli_contract.validate_request(...)`, and `Brain.ingest(...)`.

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

The current integrated NONPROD layer adds `ingress/handoff/`, `ingress/integration/`, and the public `sezar/integration/` facade. `SezarIntegrationClient` composes acceptance, mapping, owner-policy preparation, authenticated official-CLI submission, independent approval, reconciliation and the durable submission journal. The wheel includes the SDK implementation and its JSON contracts, but not the Brain runtime or `rc3` modules.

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

`JsonlAuditLog` writes to an ingress-owned file and fsyncs each hash-chained record; it does not use or share the Brain database. Hash chaining detects alterations relative to retained prior entries, but does not authenticate a privileged replacement of both the journal and chain. The default in-memory audit and idempotency implementations are convenient NONPROD defaults, not durable service infrastructure. **This limitation is specific to the JSONL audit sink:** it serializes writers within one process and does not provide cross-process locking, protected remote retention, or signed audit checkpoints. The separate `JsonFileSubmissionRegistry` submission journal uses a sidecar `flock` and atomic replacement; independent-OS-process tests cover that journal, not the JSONL audit sink.

### Security and trust boundaries

- SHA-256 establishes byte consistency only, not source authenticity, authorization, completeness of business facts or truth. Continue using the existing signed-export verification for sources that require cryptographic origin authentication.
- Source authorization is currently an explicitly configured source-ID allowlist, not an identity provider or a new governed provisioning workflow. Deployment must protect source policy and the audit path.
- The core `ingress` adapter/service layer does not open a database or write Brain storage. The current NONPROD `ingress.handoff` / `sezar.integration` layer invokes the official Brain CLI through `BrainCliClient` for the separately reviewed handoff; it does not bypass CLI validation, entitlement, governance, operator-role, company-scope, or `Brain.ingest` transaction controls. No production acceptance is implied.
- For filesystem input, V1 rejects temporary-name patterns and symlinks and checks file identity/size/mtime before and after the read. This detects common partial-write cases, not every possible in-place write race or semantically truncated-but-valid file. Producers should use atomic rename/publication into a controlled directory.
- No autonomous behavior or write-capable ERP/BI/database connection is implemented.

## 3. Implemented vs designed-only

**Implemented in NONPROD:** standalone CSV and XLSX adapters; schema 1.0 envelope; raw-byte hashing; required-field and timestamp validation; configured source allowlist; source/batch idempotency behavior; stable-file guard; auditable rejection; read-only future-adapter protocol; checked-in mapping profiles and owner-policy preparation; authenticated handoff through the official Brain CLI with independent approval, execution, reconciliation and durable idempotency recording; the public `sezar.integration` SDK and strict recursive configuration validation; and independent-process journal tests.

**Remaining designed-only or deployment work:** controlled directory scanner/scheduler; ERP, BI, or database connectors; a durable general-purpose ingress idempotency registry; operational source authorization/provisioning; mapping coverage beyond the checked-in profiles and their explicit business rules; governed evidence signature policy; tenant/service deployment, key custody, audit export/retention, monitoring and recovery. The current controlled handoff is implemented, but it does not authorize production use or connect an external source automatically.

## 4. Verification evidence

### Historical adapter-only evidence

The earlier **15 tests, 0 failures** result used Python 3.11.2 and SQLite 3.40.1 for the isolated no-mutation fixture. It covered the adapter categories and a durable JSONL audit mode check; it did **not** exercise an integrated deployment path. Rejection-before-mutation evidence was `IngressTests.test_12_rejection_does_not_mutate_database`, and non-invocation evidence was `test_13_rejection_never_invokes_decision_engine` plus the absence of a decision/Brain dependency in `ingress/service.py`. That historical result is not a current integrated-suite count.

### Current integrated NONPROD verification

With the Brain runtime prerequisites documented in `ingress/integration/README.md`, run from the repository root:

```sh
PYTHONPATH=. python -m unittest discover -s ingress/tests -t . -v
```

The current suite includes the nested configuration tests and the independent-OS-process journal tests. Fresh wheel, clean-install and test counts are recorded in the remediation PR rather than inferred from the historical numbers. The full historical 448-test Brain regression is not implied or repeated without a Brain-source change.

No baseline Brain suite is claimed as passing from adapter tests alone. Integration acceptance remains a separate review gate. All work is NONPROD; no production readiness or authorization is implied.
