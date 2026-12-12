-- Additive migration v1 -> v2.  Every statement is idempotent.
BEGIN IMMEDIATE;

-- Tamper-evident audit chain (columns added by migrate.py when absent).
-- Managed knowledge library.
CREATE TABLE IF NOT EXISTS knowledge (
    id TEXT PRIMARY KEY,
    doc_id TEXT NOT NULL,
    version TEXT NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN (
        'RULE','PRINCIPLE','INDUSTRY','BUSINESS_CASE','CASE_STUDY','LESSON',
        'DECISION_PATTERN','BEST_PRACTICE','FAILURE_PATTERN')),
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    applicability TEXT NOT NULL,
    effect TEXT NOT NULL,
    provenance TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('DRAFT','APPROVED','RETIRED')),
    effective_from TEXT NOT NULL,
    effective_to TEXT,
    owner TEXT NOT NULL,
    approved_by TEXT,
    approved_at TEXT,
    created_at TEXT NOT NULL,
    UNIQUE(doc_id, version)
);
CREATE INDEX IF NOT EXISTS knowledge_lookup ON knowledge(status, doc_id);

-- Cases and issues.
CREATE TABLE IF NOT EXISTS cases (
    id TEXT PRIMARY KEY,
    company TEXT NOT NULL,
    product TEXT,
    category TEXT NOT NULL,
    severity TEXT NOT NULL CHECK(severity IN ('LOW','MEDIUM','HIGH','CRITICAL')),
    priority INTEGER NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('OPEN','TRIAGED','ACTIONED','RESOLVED','CLOSED')),
    summary TEXT NOT NULL,
    expected TEXT NOT NULL,
    actual TEXT,
    owner TEXT NOT NULL,
    evidence_ids TEXT NOT NULL,
    resolution TEXT,
    decision_id TEXT,
    opened_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS case_events (
    seq INTEGER PRIMARY KEY,
    case_id TEXT NOT NULL REFERENCES cases(id),
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    details TEXT NOT NULL,
    recorded_at TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS case_events_no_change BEFORE UPDATE ON case_events
BEGIN SELECT RAISE(ABORT, 'append-only case history'); END;
CREATE TRIGGER IF NOT EXISTS case_events_no_delete BEFORE DELETE ON case_events
BEGIN SELECT RAISE(ABORT, 'append-only case history'); END;

-- Forecasts and actualisation (forecast != actual, enforced by separate tables).
CREATE TABLE IF NOT EXISTS forecasts (
    id TEXT PRIMARY KEY,
    company TEXT NOT NULL,
    product TEXT NOT NULL,
    method TEXT NOT NULL,
    horizon_days INTEGER NOT NULL,
    assumptions TEXT NOT NULL,
    points TEXT NOT NULL,
    metrics TEXT NOT NULL,
    backtest TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('FORECAST','ACTUALIZED','CLOSED')),
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS forecast_actuals (
    forecast_id TEXT NOT NULL REFERENCES forecasts(id),
    day TEXT NOT NULL,
    actual TEXT NOT NULL,
    recorded_by TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    PRIMARY KEY (forecast_id, day)
);

-- Management objectives and KPI measures.
CREATE TABLE IF NOT EXISTS objectives (
    id TEXT PRIMARY KEY,
    company TEXT NOT NULL,
    name TEXT NOT NULL,
    kpi TEXT NOT NULL,
    unit TEXT NOT NULL,
    target TEXT NOT NULL,
    direction TEXT NOT NULL CHECK(direction IN ('HIGHER_IS_BETTER','LOWER_IS_BETTER')),
    period_start TEXT NOT NULL,
    period_end TEXT NOT NULL,
    owner TEXT NOT NULL,
    context_evidence TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS objective_measures (
    seq INTEGER PRIMARY KEY,
    objective_id TEXT NOT NULL REFERENCES objectives(id),
    day TEXT NOT NULL,
    value TEXT NOT NULL,
    evidence_id TEXT,
    recorded_by TEXT NOT NULL,
    recorded_at TEXT NOT NULL
);

-- Governed configuration and offline licenses.
CREATE TABLE IF NOT EXISTS config (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    updated_by TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS licenses (
    id TEXT PRIMARY KEY,
    payload TEXT NOT NULL,
    signature TEXT NOT NULL,
    verified INTEGER NOT NULL,
    loaded_at TEXT NOT NULL
);

PRAGMA user_version = 2;
COMMIT;
