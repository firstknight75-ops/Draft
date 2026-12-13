BEGIN IMMEDIATE;
CREATE TABLE data_requirements (
    requirement_id TEXT PRIMARY KEY,
    company TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    evidence_kind TEXT NOT NULL,
    details TEXT,
    requested_by TEXT NOT NULL,
    requested_at TEXT NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('OPEN','FULFILLED','CANCELLED')),
    evidence_id TEXT
);
CREATE INDEX data_requirements_open ON data_requirements(company,state,entity_type,entity_id);
PRAGMA user_version=12;
COMMIT;