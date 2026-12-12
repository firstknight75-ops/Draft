# CHANGELOG — completion artifact (v2)

Baseline: `sezar-brain-independent-engineering-v1` (60 files, 10 tests, 538 statements,
80.48 % line coverage). Every entry below is implemented, tested, and traceable to a report.

## Added

**Engines and stores**
- `knowledge.py` — governed knowledge library: 9 kinds, versioning, four-eyes approval,
  contextual applicability, expiry, conflict detection, mandatory provenance.
- `confidence.py` — evidence sufficiency and derived confidence with auditable components and a
  `CORROBORATED` authority ceiling.
- `forecast.py` — 4 deterministic methods, walk-forward backtest, AUTO selection by lowest MAE,
  MAE/RMSE/bias/MAPE, separate forecast-actual table.
- `cases.py` — case lifecycle OPEN→TRIAGED→ACTIONED→RESOLVED→CLOSED with append-only history.
- `effectiveness.py` — objectives, KPI measures, outcome assessment without false attribution.
- `admin.py` — typed configuration, audited changes, operational health snapshot.
- `security.py` — offline HMAC license verification, RFC 6238 TOTP.
- `audit.py` — per-row hash-chained append-only journal.
- `migrate.py` + `schema_v2.sql` — additive v1→v2 migration (9 new tables), idempotent.

**Contract**
- 21 new CLI operations (33 total), stable error codes with human messages, optional license
  reporting in every response.

**Tests**
- `tests/test_brain_completion.py` — 55 tests. Total suite 10 → **65**, all passing.

**Evidence**
- `evidence/completion/` — executed test log, inventory, coverage config/report/JSON.
- 17 reports rewritten for v2, including an explicit acceptance verdict.

## Fixed

| Defect | Effect before | Now |
|---|---|---|
| Unknown ingest `kind` returned `ok: true` with zero records | silent data loss on a typo | `INVALID_REQUEST` naming the valid kinds |
| Rows older than 30 days silently dropped at ingest | silent data loss on any backfill | preserved as `INSUFFICIENT` with `{"day":"STALE"}`; decision-time gate refuses |
| `on_hand ≤ reorder_point` compared in binary floats | 42/189 sampled inputs inverted at the boundary | exact `Decimal` at `prec=50`, skill cross-checked, disagreement raises |
| Replay recomputed with whatever skill was deployed | silent disagreement, generic error | skill version+digest recorded; `SKILL_VERSION_DRIFT` names both |
| Regression gate accepted self-declared expectations | a no-op proposal could adopt | gate executes baseline+candidate; `NO_BEHAVIOURAL_EFFECT` blocks adoption |
| Duplicate ingest journalled an event it did not perform | audit trail inflated by retries | `ingest` only on real insert, `ingest_duplicate` otherwise |
| `--initialize` did not create the directory | README quickstart failed | directory created; actionable errors for missing registry/DB |
| Malformed `principals.json` raised `TypeError`/`KeyError` | looked like a crash | named validation error per field |
| Errors reported as bare class names | unusable for integrators | stable code + message |
| v1 schema blocked any non-empty database | new tables unreachable in a live deployment | in-place idempotent migration |
| `health` guessed MFA posture | always reported every role unenrolled | true posture from the validated registry |
| `assess()` raised on staleness | callers had to catch to learn "insufficient" | staleness is a reported outcome with band `INSUFFICIENT` |
| Knowledge effect shape differed between write and read | approved knowledge never applied | `{"policy": {...}}` preserved end to end |

## Not done — deliberately

Legacy 664-test regression (baseline archive absent), `LOCALIZATION_COVERAGE.md` freeze
reconciliation (owner decision), asymmetric release signing, mandatory MFA for all deployments,
signed skill packages, Trust mapping crash-window sweep, machine-readable per-operation JSON
Schema, Python 3.12 re-verification, application integration.

## Unchanged

`rc3/db.py`, `rc3/util.py`, `rc3/edksl/methods.py`, `rc3/independent/analytics.py` (behaviour),
`rc3/independent/trust.py`, `rc3/independent/schema.sql` (byte-identical), and
`tests/test_phase1_independent_brain.py` (byte-identical).
