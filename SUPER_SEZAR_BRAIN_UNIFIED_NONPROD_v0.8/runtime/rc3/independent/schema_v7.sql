BEGIN IMMEDIATE;
CREATE TABLE intelligence_snapshots (
    id TEXT PRIMARY KEY,
    company TEXT NOT NULL,
    kind TEXT NOT NULL,
    body TEXT NOT NULL
);
CREATE TABLE decision_quality_reviews (
    decision_id TEXT PRIMARY KEY REFERENCES decisions(id),
    snapshot_id TEXT NOT NULL REFERENCES intelligence_snapshots(id)
);
ALTER TABLE decision_workflows ADD COLUMN execution_evidence_id TEXT REFERENCES evidence(id);
CREATE TABLE workflow_inbox (
    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id TEXT UNIQUE NOT NULL,
    actor TEXT NOT NULL,
    company TEXT NOT NULL,
    predecessor_id TEXT,
    priority INTEGER NOT NULL,
    request TEXT NOT NULL,
    digest TEXT NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('QUEUED','COMPLETED','BLOCKED','FAILED')),
    receipt TEXT,
    reason TEXT
);
CREATE INDEX workflow_inbox_ready ON workflow_inbox(state,priority,sequence);
CREATE TABLE forecast_model_proposals (
    id TEXT PRIMARY KEY,
    owner TEXT NOT NULL,
    scope TEXT NOT NULL,
    supersedes TEXT REFERENCES forecast_model_proposals(id),
    artifact TEXT NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('PROPOSED','APPROVED','ACTIVE','ROLLED_BACK')),
    reviewer TEXT
);
CREATE TABLE active_forecast_models (
    scope TEXT PRIMARY KEY,
    proposal_id TEXT NOT NULL REFERENCES forecast_model_proposals(id)
);
PRAGMA user_version=7;
COMMIT;
