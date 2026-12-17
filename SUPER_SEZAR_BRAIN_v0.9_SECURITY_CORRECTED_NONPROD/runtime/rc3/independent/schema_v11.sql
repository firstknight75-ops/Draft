BEGIN IMMEDIATE;
ALTER TABLE workflow_inbox ADD COLUMN worker_id TEXT;
ALTER TABLE workflow_inbox ADD COLUMN attempt_id TEXT;
ALTER TABLE workflow_inbox ADD COLUMN lease_token TEXT;
ALTER TABLE workflow_inbox ADD COLUMN lease_expires_at TEXT;
ALTER TABLE workflow_inbox ADD COLUMN max_attempts INTEGER NOT NULL DEFAULT 5 CHECK(max_attempts > 0);
ALTER TABLE workflow_inbox ADD COLUMN execution_key TEXT;
CREATE INDEX workflow_inbox_lease ON workflow_inbox(company,state,lease_expires_at);
CREATE TABLE context_revisions (
    company TEXT NOT NULL,
    dimension TEXT NOT NULL,
    entity_type TEXT NOT NULL DEFAULT '',
    entity_id TEXT NOT NULL DEFAULT '',
    revision INTEGER NOT NULL CHECK(revision > 0),
    event_id TEXT NOT NULL,
    reason TEXT,
    created_at TEXT NOT NULL,
    PRIMARY KEY(company,dimension,entity_type,entity_id,revision),
    UNIQUE(company,dimension,entity_type,entity_id,event_id)
);
CREATE TABLE event_dependencies (
    event_id TEXT NOT NULL REFERENCES workflow_inbox(event_id),
    dependency_id TEXT NOT NULL REFERENCES workflow_inbox(event_id),
    company TEXT NOT NULL,
    required_state TEXT NOT NULL DEFAULT 'COMPLETED',
    created_at TEXT NOT NULL,
    PRIMARY KEY(event_id,dependency_id),
    CHECK(event_id != dependency_id)
);
CREATE INDEX event_dependencies_ready ON event_dependencies(company,event_id);
CREATE TABLE event_effects (
    execution_key TEXT PRIMARY KEY,
    event_id TEXT NOT NULL REFERENCES workflow_inbox(event_id),
    company TEXT NOT NULL,
    effect_type TEXT NOT NULL,
    effect_digest TEXT NOT NULL,
    receipt TEXT NOT NULL,
    created_at TEXT NOT NULL
);
PRAGMA user_version=11;
COMMIT;