BEGIN IMMEDIATE;
ALTER TABLE management_effectiveness_snapshots RENAME TO management_effectiveness_snapshots_v13;
DROP TRIGGER management_effectiveness_no_update;
DROP TRIGGER management_effectiveness_no_delete;
DROP INDEX management_effectiveness_period;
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
    CHECK(period_start <= as_of)
);
INSERT INTO management_effectiveness_snapshots
SELECT id,company,request_id,request_hash,period_start,period_end,as_of,context_version,policy_version,body,created_at
FROM management_effectiveness_snapshots_v13;
DROP TABLE management_effectiveness_snapshots_v13;
CREATE INDEX management_effectiveness_period
ON management_effectiveness_snapshots(company, period_start, period_end, created_at);
CREATE TRIGGER management_effectiveness_no_update
BEFORE UPDATE ON management_effectiveness_snapshots
BEGIN SELECT RAISE(ABORT, 'management effectiveness snapshots are immutable'); END;
CREATE TRIGGER management_effectiveness_no_delete
BEFORE DELETE ON management_effectiveness_snapshots
BEGIN SELECT RAISE(ABORT, 'management effectiveness snapshots are immutable'); END;
PRAGMA user_version=14;
COMMIT;