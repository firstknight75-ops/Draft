# Mapping & controlled handoff — implementation report (NONPROD)

**Maximum status:** MAPPING & HANDOFF IMPLEMENTATION COMPLETE — NONPROD

**Integration status:** NOT SUBMITTED / NOT INTEGRATION-ACCEPTED

**Production readiness:** NOT CLAIMED

## 1. Repository state and ancestry

Verified before this turn's edits:

- Branch: `arena/4653c788-draft`
- Starting and ending HEAD SHA: `82b56809ca2f614f4331aeb701cdd37be284cf1d` (no commit was made)
- The branch note says it was branched from that same SHA. This checkout is shallow/grafted: the commit object lists no parent commits. `git merge-base HEAD 82b568...` resolves to HEAD.
- Requested consolidated commit `b029e83286c7c01cdd736e6c0ef69eb0d76c6adc` is absent from the local object database (`git cat-file -e ...^{commit}` exited 128); ancestry or divergence against it cannot be proven in this checkout. No merge/rebase was attempted.
- Existing ingress implementation and its prior architecture document were already untracked (`?? ingress/`, `?? docs/`). They were retained. This work only added mapping/handoff files and inspection/report documents; no `runtime/rc3/independent/`, Brain schema, release manifest, or pinned evidence file was modified.

## 2. Stage A findings

The detailed compatibility matrix is in `docs/MAPPING_HANDOFF_COMPATIBILITY.md`. The exact inspected interfaces were:

- `operations.ingest_csv(brain, actor, kind, source, content, mapping, as_of)`
- `authority.ingest_signed(brain, actor, manifest, signature, content)`
- `__main__.invoke(brain, actor, operation, data, *, _governed=False, mfa_verified=False, entitlement_check=None)`
- `cli_contract.validate_request(request, path=None)`
- `Brain.ingest(self, actor, kind, source, rows, mapping, as_of)` and internal transactional `Brain._ingest(...)`
- `data.TYPES`, `data.entity_fields`, `data.intake(...)`, `data.csv_rows(...)`
- `contracts/brain.cli.v1.schema.json` and `contracts/brain.evidence-export.v1.schema.json`

The existing CLI handler's generic input object is permissive at the JSON Schema level, but operation-specific Python handlers require exact keyword sets. `ingest_csv` and `ingest_signed_csv` are in `Governance.PROTECTED_OPERATIONS`. Therefore the prepared request is wrapped as a `governance_request`; it is not a direct `ingest_csv`/`ingest_signed_csv` request and does not create an approval, execute an operation, or claim authorization. `Governance.request` currently limits its nested input to 200,000 UTF-8 bytes; preparation rejects larger requests.

Key incompatibilities are explicit in the matrix: Brain has no evidence fields for batch ID, ingress envelope version, raw digest, mapping version, or business-period object; the existing signed route is CSV/text-byte specific; `performance` and `inventory` have no quantity UOM field; Brain `as_of` is a calendar date, unlike ingress `as_of_timestamp`; and application mapping cannot provide signed-source authenticity based on an allowlisted `source_id` or hash alone.

## 3. Implemented

### Versioned mapping

- `ingress/mapping/profiles.v1.json` defines mapping contract `sezar.business-mapping/v1`, mapping version `1.0.0`, field-level source/target/transformation/required/validation/default/rejection policies, and five explicit profiles: sales metric, sales performance inputs, inventory, receivables, and cost/performance inputs.
- `ingress/mapping/mapping-contract.v1.schema.json` describes the profile document.
- `ingress/mapping/engine.py` does deterministic identity transforms only, calculates a profile-specific `mapping_sha256`, rejects unknown/missing fields and unsupported targets, validates company scope, business-period bounds, dates, exact nonnegative decimal inputs, currencies, overdue-to-balance consistency, duplicates, row completeness, and explicit unit context for targets without a UOM field. It returns all-or-nothing mapped rows with source-row/field lineage. It imports no Brain runtime code and does not persist or submit.
- No default values are fabricated. Missing cost inputs reject the cost profile. Performance inputs explicitly carry `NO_GROSS_OR_NET_PROFITABILITY_CLAIM`. Inventory/performance UOM context remains application metadata because no corresponding Brain target exists; it does not establish a Brain-side unit contract.

### Prepared-only governed handoff

- `ingress/handoff/handoff-request.v1.schema.json` defines `sezar.handoff/v1` and required identifiers, company/period, raw and mapping hashes, authorization context, submission idempotency key, preparation timestamp, status, request digest and lineage.
- `ingress/handoff/prepare.py` builds only an outer `brain.cli/v1` `governance_request` containing the exact inner `ingest_csv` or `ingest_signed_csv` arguments. It checks the checked-in CLI request schema shape and the operation-specific Python argument contract. Brain's actual entrypoint will still perform its own authoritative request validation, authentication, entitlement, company-scope and governance checks. The artifact/audit records a required `requested_by` value supplied by the caller; it is a claimed initiator, not an authenticated principal. Downstream CLI authentication remains authoritative.
- New artifacts remain `PREPARED`; Brain governance is `NOT_REQUESTED`. There is no submit client, process spawn, Brain import, SQLite connection, internal storage call, decision engine, execution path or learning path.
- Owner authorization is an injected policy snapshot scoped by source/company/evidence type. No policies, source identities, keys, or grants are shipped. Unsigned preparation fails without an explicit owner-approved policy. The policy object itself is not an identity or configuration-signature system.
- Signed preparation requires original CSV bytes matching the ingress digest, the existing manifest shape, allowlisted issuer, and an injected `SignatureVerifier` protocol that attests the exact manifest/content pair. There is **no production verifier implementation or key store in this task**. Test verifier is a fake double only. The existing Brain `authority.ingest_signed` remains authoritative and will reverify on an actual future governed execution. Signed XLSX is explicitly rejected because Brain has no signed-XLSX route.
- `ingress/handoff/registry.py` supplies a replaceable registry interface and an in-memory reference implementation. Same source/batch and identical request returns the same prepared artifact; changed content, company scope or mapping fingerprint conflicts within that registry. It is not restart-safe.
- `ingress/handoff/lifecycle.py` defines the required status vocabulary and classifies observed timeout/unknown outcomes as `RECONCILIATION_REQUIRED` with automatic retry disabled. It does not persist outcome transitions. Since this implementation never submits, `SUBMITTED`/`ACCEPTED` are never assigned by the preparer.

### Lifecycle transitions

| Transition | Evidence required | Status in this implementation |
|---|---|---|
| `RECEIVED → VALIDATED → MAPPED → PREPARED` | Accepted v1 envelope, whole-batch business validation, pinned mapping profile digest, owner-policy snapshot, request/schema checks | Implemented as one preparation operation; artifact records final `PREPARED`, and lineage/audit retain intermediate facts. Intermediate states are not persisted. |
| `PREPARED → AUTHORIZED` | Actual Brain governance policy result/approval receipt | Design only; not emitted here. |
| `AUTHORIZED → SUBMITTED` | Authenticated successful request transmission observation | Not implemented; there is no submit client. |
| `SUBMITTED → ACCEPTED` / `REJECTED` | Authenticated Brain response and request/receipt correlation | Not implemented; no downstream response recorder. |
| `SUBMITTED → RECONCILIATION_REQUIRED` | Unknown/timeout response with a recorded attempt id and request digest | Classification helper only; not durable or stored on the artifact. Automatic retry is prohibited. |
| Any pre-submit failure → `REJECTED` / `FAILED` | Stage error and stable reason code | Rejection audit is implemented; no persisted terminal handoff record is emitted. |
- Handoff audit events contain identifiers, digests, policy reference, stage and stable reason code, not row content or credentials. Hash-chain integrity is not proof against an administrator who replaces the journal and chain.

## 4. Design-only / not implemented / blocked

- **Design-only:** authoritative runtime loading/provisioning of owner authorization policies; durable handoff/idempotency registry and restart-safe reconciliation; verified Brain response recorder; lifecycle persistence after actual submission; downstream exactly-once guarantees.
- **Not implemented:** live `governance_request`, approval, `governance_execute`, direct CLI invocation, ERP/BI/database connector, directory poller, Brain DB access, or actual Brain submission.
- **Blocked for a real signed handoff:** the isolated checkout has no owner-provisioned issuer policy/key material and no production `SignatureVerifier` implementation. The test proves verifier delegation and rejection of a verifier-denied signature; it does not cryptographically verify a real issuer or signature. The existing Brain signed route remains the authoritative later check.
- **Schema limitation:** `inventory` and `performance` target contracts do not store units of measure. `unit_context` is required in prepared metadata, but it is not silently added to Brain evidence. A target schema/business owner must resolve comparability before a live handoff can be accepted.
- **Idempotency limitation:** memory registries lose prepared/attempt/outcome state on restart. A restarted process deterministically recreates a request ID but cannot know whether any external request occurred. Because no submit path exists here, no duplicate Brain effect is possible from this code; that is not a durable exactly-once design.
- **Unknown response:** timeout classification is implemented and tested, but persisting `RECONCILIATION_REQUIRED` after a real request awaits an authenticated response-recording component and durable registry.
- **Governance input ceiling:** large exports over Brain's 200 KB governed nested-input cap cannot be prepared for this protected route even though ingress accepts larger files. This requires a separately approved chunking/contract design; no Brain contract change is included.

## 5. Test evidence

From repository root:

```sh
python -m unittest discover -s ingress/tests -t . -v
```

**Observed:** exit code 0; **49 tests passed, 0 failures/errors**. This combines the prior 15 ingress tests with 34 mapping/handoff tests. The signed-source tests use an explicit fake verifier and are not a cryptographic security certification. No Brain package tests are claimed as passing in this turn. The existing runtime suite was previously attempted in this sandbox and failed due environment mismatch (CPython 3.11.2 / SQLite 3.40.1, missing `cryptography` and JSON Schema dependencies, plus SQLite `unsafe use of json_extract()` errors); it was not rerun as evidence for this mapping change.

Coverage includes all four requested data-domain profiles, unknown/unmapped fields, missing cost, unsupported evidence type/version, invalid company/date/period/numeric/currency/UOM, duplicates and partial rows; owner-authorized unsigned and verifier-delegated signed preparation, unknown issuer/verifier rejection, CLI request preparation errors, isolated no-mutation and no-Brain/no-decision checks, duplicate/changed-content/company/mapping identity conflicts, restart limitations and timeout reconciliation/no-retry classification.

## 6. Added files in this turn

- `docs/MAPPING_HANDOFF_COMPATIBILITY.md`
- `docs/MAPPING_HANDOFF_IMPLEMENTATION_REPORT.md`
- `ingress/mapping/__init__.py`
- `ingress/mapping/engine.py`
- `ingress/mapping/profiles.v1.json`
- `ingress/mapping/mapping-contract.v1.schema.json`
- `ingress/handoff/__init__.py`
- `ingress/handoff/prepare.py`
- `ingress/handoff/registry.py`
- `ingress/handoff/lifecycle.py`
- `ingress/handoff/handoff-request.v1.schema.json`
- `ingress/tests/test_mapping_handoff.py`

Pre-existing ingress files and `docs/INGRESS_ARCHITECTURE.md` remain intact. No Brain runtime, CLI contract, frozen release package, pinned hash, branch, or PR was modified.

**Final classification:** IMPLEMENTED (mapping, validation, prepared handoff) · TESTED (49 focused NONPROD tests) · DESIGN ONLY (durable reconciliation and downstream outcome recording) · NOT IMPLEMENTED (live submission and production verifier) · BLOCKED (owner policies, real issuer verifier, UOM target semantics, restart-safe persistence).
