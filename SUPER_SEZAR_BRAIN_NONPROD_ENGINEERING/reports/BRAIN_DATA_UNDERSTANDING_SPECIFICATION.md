# BRAIN_DATA_UNDERSTANDING_SPECIFICATION

## Canonical kinds

| Kind | Fields |
|---|---|
| inventory | company, product, day, on_hand, average_daily_demand, demand_sd_daily, lead_time_days |
| market | company, product, day, competitor, price, currency |
| outcome | company, product, day, expected, actual |

Unknown kinds are **rejected** (`validation_error`), never treated as an empty success.

## Distinctions the engine actually makes

| Condition | Representation | Where enforced |
|---|---|---|
| missing | `issues[field] = "MISSING"` | `intake` |
| explicitly unknown | `issues[field] = "UNKNOWN"` | `intake` |
| invalid | `issues[field] = "INVALID"` | `intake` |
| stale | `issues["day"] = "STALE"` | `intake` (record), `confidence.assess` (gate) |
| duplicated | `issues["entity"] = "DUPLICATED"` | `intake` (identical rows) |
| conflicting | `issues["entity"] = "CONFLICTING"` | `intake` (same key, differing values) |
| insufficient | `status = "INSUFFICIENT"` | `intake` |
| verified | **never produced** | confidence ceiling is `CORROBORATED` |

Values are never coerced to a default. A numeric field accepts an exact decimal string or an
integer; `"UNKNOWN"` stays unknown and is not replaced by zero.

## Lineage and freshness

Every record carries `lineage[field] = {source, row, column}` and a `source_digest`. `as_of`
is stored on the record so a later assessment can compute age without trusting a clock.

Freshness is evaluated twice, deliberately:

- **at ingest** the row is flagged `STALE` and preserved as `INSUFFICIENT` (not discarded);
- **at decision time** `confidence.assess` re-evaluates against `EVIDENCE_MAX_AGE_DAYS = 30`
  and refuses the recommendation.

Test: `test_insufficient_rows_are_reported_and_preserved_as_evidence_of_gap` distinguishes a
stale row (`{"day": "STALE"}`) from a malformed one (`{"on_hand": "INVALID"}`).

## Known gap

Insufficient rows are returned to the caller but **not written to `evidence`**, so the gap is
not retained in the audit record. Recorded in the limitations, not silently fixed by changing
behaviour.
