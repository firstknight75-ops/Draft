BEGIN IMMEDIATE;
CREATE TABLE recommendation_requests (
    request_key TEXT PRIMARY KEY,
    scope TEXT NOT NULL,
    actor TEXT NOT NULL,
    request_fingerprint TEXT NOT NULL,
    decision_id TEXT NOT NULL REFERENCES decisions(id),
    created_at TEXT NOT NULL
);
CREATE INDEX recommendation_requests_by_decision
    ON recommendation_requests(decision_id);
CREATE TRIGGER recommendation_requests_no_change
BEFORE UPDATE ON recommendation_requests
BEGIN SELECT RAISE(ABORT, 'immutable recommendation request receipt'); END;
CREATE TRIGGER recommendation_requests_no_delete
BEFORE DELETE ON recommendation_requests
BEGIN SELECT RAISE(ABORT, 'immutable recommendation request receipt'); END;
PRAGMA user_version=10;
COMMIT;
