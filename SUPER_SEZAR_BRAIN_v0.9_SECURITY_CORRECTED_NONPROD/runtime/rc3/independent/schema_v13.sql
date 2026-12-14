BEGIN IMMEDIATE;
CREATE TABLE management_effectiveness_snapshots (
    id TEXT PRIMARY KEY,
    company TEXT NOT NULL,
    request_id TEXT NOT NULL,
    request_hash TEXT NOT NULL,
    period_start TEXT NOT NULL,
    period_end TEXT NOT NULL,
    as_of TEXT NOT NULL,
    context_version TEXT NOT NULL,
    policy_version TEXT NOT NULL,
    body TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(company, request_id),
    CHECK(period_start <= period_end),
    CHECK(period_end <= as_of)
);
CREATE INDEX management_effectiveness_period
ON management_effectiveness_snapshots(company, period_start, period_end, created_at);
PRAGMA user_version=13;
COMMIT;
