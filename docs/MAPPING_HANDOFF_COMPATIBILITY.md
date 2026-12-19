# Mapping & handoff compatibility inspection — NONPROD

## Repository/branch verification before changes in this turn

- Repository checkout: `/home/user/Draft`; branch `arena/4653c788-draft`.
- HEAD before this turn's changes: `82b56809ca2f614f4331aeb701cdd37be284cf1d`.
- The branch note identifies this as branched from the same SHA. This checkout is a shallow/grafted snapshot: `git show` reports no parent objects for HEAD. `git merge-base HEAD 82b568...` returns HEAD; the advertised consolidated reference `b029e83286c7c01cdd736e6c0ef69eb0d76c6adc` is not present (`git cat-file` exit 128), so ancestry/divergence relative to that commit cannot be established locally. No merge or rebase was attempted.
- The pre-existing ingress implementation and `docs/INGRESS_ARCHITECTURE.md` are untracked worktree files (not committed at HEAD). They were retained in place; no reset, overwrite, or cleanup was performed. At inspection, `git status --short` showed `?? docs/` and `?? ingress/` only.

## Actual interfaces inspected

| Interface | Repository signature / observed contract |
|---|---|
| Brain CSV app adapter | `operations.ingest_csv(brain, actor, kind, source, content, mapping, as_of)`: checks `operator`, calls `csv_rows(content, mapping)`, then `brain.ingest(...)`. |
| Brain signed CSV adapter | `authority.ingest_signed(brain, actor, manifest, signature, content)`: checks `operator`, company-bound deployment, registered issuer/company/kind and pinned Ed25519 key; verifies signature over `stable(manifest)`, validity window, and the exact `content.encode('utf-8')` digest; finally invokes private `_ingest` with a signed receipt in its transaction. This function remains the authoritative authenticity check. |
| Brain dispatcher | `__main__.invoke(brain, actor, operation, data, *, _governed=False, mfa_verified=False, entitlement_check=None)`. Its dispatch routes `ingest`, `ingest_signed_csv`, and `ingest_csv`; the normal process entrypoint validates the public request and applies entitlement/authentication. This mapping work must only construct a request for that boundary. |
| Request validation | `cli_contract.validate_request(request, path=None)`. It validates the versioned `brain.cli/v1` top-level `contract`, `operation`, and `input`, using `contracts/brain.cli.v1.schema.json`. The schema uses a generic input object for these intake operations, so actual operation keyword sets are also constrained by the Python handlers below. |
| Brain store public entry | `Brain.ingest(self, actor, kind, source, rows, mapping, as_of)`: refuses unsigned intake when signed evidence is required, then calls `_ingest`. |
| Brain internal write implementation | `Brain._ingest(self, actor, kind, source, rows, mapping, as_of, signed_export=None)`: validates through `data.intake`, checks company scope and, within the Brain database transaction, stores eligible evidence and journal/audit entries. It can also stage conflicts. It is not an integration API and is not called by this layer. |
| Pure tabular contract | `data.intake(kind, source, rows, mapping, as_of, max_age_days=30)` and `data.csv_rows(content, mapping)`. `TYPES` are the source of truth for existing target fields. Invalid field values may yield per-record `INSUFFICIENT` results rather than aborting the entire batch, so the new pre-handoff validator must reject the whole batch before request preparation. |
| Existing business import check | `edksl.methods.import_batch_validation_v1(inputs: dict)` checks a specific document/line/quantity/date batch. It is not a general data adapter or company evidence contract. |
| Existing schemas | `contracts/brain.cli.v1.schema.json` (public request), `contracts/brain.evidence-export.v1.schema.json` (signed CSV manifest/signature/content), and existing CLI handlers. Signed manifest target `kind` enum comes from existing evidence types; it has `as_of` as a date and mapping of Brain fields to CSV headers. |

The current ingress envelope contains parsed string rows and a digest, **not the original raw bytes**. The signed Brain endpoint hashes exact UTF-8 content bytes. Re-serializing rows (including XLSX parsing, CSV newline normalization, or a BOM conversion) cannot preserve an original signature. A signed handoff therefore needs the original signed CSV content and original manifest/signature kept alongside the envelope; XLSX has no existing signed route.

## Compatibility matrix

`Brain.data.TYPES` and `entity_fields` were read from the checked-out runtime. “Conditional” means only an explicit contract/profile can assert a source column and semantics; this report does not map fields based on name similarity. All unsigned rows require a separate owner-approved authorization policy. The existing Brain deployment may require signed evidence, so a prepared `ingest_csv` request cannot be represented as authorized until that deployment policy is known.

| Ingress/business field | Brain target field | Mapping rule | Validation | Status |
|---|---|---|---|---|
| Source identity (`source_id`) | `source` argument and record lineage `source` | Preserve as source provenance only; never treat allowlisting as a signature | Exact configured source policy; separate owner authorization | Compatible as provenance, not authenticity |
| `batch_id`, envelope version, mapping version, raw SHA-256 | No corresponding evidence fields in Brain `TYPES` | Preserve in application handoff/audit metadata; do not inject into evidence fields | Required and immutable in handoff artifact | No Brain equivalent |
| `company_id` | `company` target field | Map a named source column; every row must equal the authorized company scope | Required; Brain also rechecks configured company scope | Compatible with explicit authorization |
| Business row date | `day` | Identity only; no implicit timezone/day conversion | ISO calendar date, inside declared period, not after explicit Brain `as_of` | Compatible when explicit |
| Business period | No dedicated Brain field; `as_of` parameter anchors `data.intake` freshness | Preserve period on handoff; derive Brain `as_of` only from an explicit date supplied in the mapping request, never from envelope receipt time | Start/end, dates and rows must agree | Partial; period needs application metadata |
| Sales metric | `business_actual`: `company, product, day, metric, unit, units` | One source metric and declared unit per row; no inference of revenue/quantity semantics | Exact identifiers, ISO date, non-empty metric/unit, nonnegative decimal; no duplicate `entity_fields` | Conditionally compatible; profile may preserve named metric and unit |
| Sales financial performance | `performance`: `company, product, day, site, channel, currency, units, planned_units, revenue, planned_revenue, cost, planned_cost` | Explicit one-to-one mapping only; all target fields supplied (no fabricated zero/default) | Exact decimal fields, currency code, explicit product/site/channel and business period | Compatible only with complete data; Brain target has no quantity UOM |
| Inventory | `inventory`: `company, product, day, on_hand, average_daily_demand, demand_sd_daily, lead_time_days` | Explicit identity mapping; no inferred conversions | Nonnegative exact decimals, identifiers/date, duplicate identity rejected | Partial: target has no unit-of-measure or currency field; incompatible UOM columns must be rejected/held |
| Receivables | `credit`: `company, customer, day, currency, balance, overdue, credit_limit` | Explicit identity mapping | Currency code, decimals; Brain rejects overdue greater than balance; company/customer/date required | Compatible when complete |
| Cost and profitability inputs | `performance` cost/revenue inputs and planned equivalents | Preserve supplied revenue/cost/planned values only; never create a profit field or claim net profitability | Complete `performance` target, positive currency consistency, decimal validation | Inputs can be compatible; net/gross profit claim has no direct target and is not produced |
| External currency | `currency` on `performance`/`credit`/`market`; no `currency` field on `inventory` or `business_actual` | Exact ISO code only; no exchange-rate conversion | All rows in a batch/profile must be consistently denominated | Conditional; incompatible targets reject currency rather than discard it |
| Unit / quantity UOM | `unit` on `business_actual`; no UOM target for `inventory`/`performance` | Explicit unit field only where target has one; no implicit conversion | Values compared only under declared unit semantics | Partial; inventory/performance UOM needs owner/master-data contract |
| Site/channel | `site`, `channel` on `performance` | Direct named source fields | Required non-empty identifiers | Compatible only for performance |
| Customer identity | `customer` on `credit` / `credit_outcome` | Direct named source field; no customer lookup or pseudonym generation | Required and company-authorized | Compatible as supplied identifier |
| File-level extras/unknown columns | No generic Brain field | Reject unless a mapping contract explicitly assigns every field a target or metadata disposition | Unknown/ambiguous fields are mapping errors; no silent drop | Not compatible by default |
| XLSX workbook bytes / formulas | No Brain equivalent; Brain import routes accept CSV text | XLSX can be normalized for unsigned preparation only after explicit field mapping; signed exact-byte semantics do not apply | Formula/macro/external-link restrictions remain from ingress parser | No direct Brain interface |

### Domain conclusions

- **Sales:** `business_actual` can preserve explicit metric/unit/value records. A `performance` profile can be prepared only when every field (including costs, plan values, currency, site and channel) is provided. There is no automatic interpretation of a column named merely “sales”.
- **Inventory:** target schema lacks UOM; the mapping layer must reject an input UOM it cannot represent. No unit conversion/default is allowed. A complete explicit target set can be prepared, but UOM comparability remains a blocker for cross-source aggregation.
- **Receivables:** explicit `credit` mapping is feasible; existing Brain validation additionally enforces overdue ≤ balance.
- **Cost/profitability:** `performance` stores cost/revenue inputs but does not justify a net-profitability statement. Missing cost or planned-cost fields reject the whole profile; no zeros or estimates may be synthesized.
- **Periods:** Brain row `day` and `as_of` are calendar dates; envelope `as_of_timestamp` is an instant. Mapping must carry an explicitly supplied business period and an explicit Brain `as_of` date; it may not substitute `received_at` or infer a period from the timestamp.

## Integration gaps / future change proposal only

1. A mapping and business-validation layer is missing, including company/period authorization, domain profiles, whole-batch validation, and explicit rejection of unrepresentable fields.
2. A prepared-handoff artifact must carry application-only lineage because Brain evidence has no fields for batch ID, raw-byte digest, mapping version, or full handoff status.
3. The public Brain CLI schema is generic for these operations but preserves operation-specific input shapes: unsigned `ingest_csv` requires `kind, source, content, mapping, as_of`; signed `ingest_signed_csv` requires `manifest, signature, content`. The signed evidence schema further requires the signed manifest fields. These exact shapes will be constructed and validated without invoking Brain.
4. Signed authenticity cannot be proved by the ingress allowlist or raw SHA. Keep the signature and original CSV content; mark signature verification as pending the authoritative `ingest_signed_csv` route. No signed request will be labelled accepted/authorized by the preparation layer. XLSX signed handoff is unsupported by the existing Brain boundary.
5. There is no current owner-provisioned source/company/evidence authorization grant available in this isolated repository. The handoff preparer will require explicit injected policy data and default to no unsigned submission permission; no real issuer/source identities or credentials will be invented.
6. Idempotency is currently in-memory. A durable interface and restart/uncertain-outcome semantics can be specified and tested with isolated implementations, but durable exactly-once Brain effects are impossible to claim without an approved transactional downstream receipt design.

No change to the Brain runtime, contracts, package manifests, or release hashes is required for request preparation. If future operation-level CLI constraints are insufficient, any Brain CLI contract version change must be separately proposed and approved; it is not part of this application-layer work.
