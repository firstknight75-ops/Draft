BEGIN IMMEDIATE;
CREATE TABLE governance_policies (
    policy_id TEXT NOT NULL,
    version TEXT NOT NULL,
    company TEXT NOT NULL,
    operation TEXT NOT NULL,
    body TEXT NOT NULL,
    policy_hash TEXT NOT NULL,
    previous_hash TEXT,
    created_by TEXT NOT NULL,
    reason TEXT NOT NULL,
    effective_from TEXT,
    expires_at TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    PRIMARY KEY(company,policy_id,version),
    UNIQUE(company,operation,policy_id,version)
);
CREATE INDEX governance_policy_operation ON governance_policies(company,operation,created_at);
CREATE TRIGGER governance_policies_no_update BEFORE UPDATE ON governance_policies
BEGIN SELECT RAISE(ABORT,'governance policy versions are immutable'); END;
CREATE TRIGGER governance_policies_no_delete BEFORE DELETE ON governance_policies
BEGIN SELECT RAISE(ABORT,'governance policy versions are immutable'); END;
CREATE TABLE governance_authorization_events (
    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
    company TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    state TEXT NOT NULL,
    actor TEXT NOT NULL,
    details TEXT NOT NULL,
    previous_hash TEXT NOT NULL,
    event_hash TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL
);
CREATE INDEX governance_event_entity ON governance_authorization_events(company,entity_type,entity_id,sequence);
CREATE TRIGGER governance_authorization_events_no_update BEFORE UPDATE ON governance_authorization_events
BEGIN SELECT RAISE(ABORT,'governance events are immutable'); END;
CREATE TRIGGER governance_authorization_events_no_delete BEFORE DELETE ON governance_authorization_events
BEGIN SELECT RAISE(ABORT,'governance events are immutable'); END;
CREATE TABLE governance_grants (
    id TEXT PRIMARY KEY,
    actor TEXT NOT NULL,
    company TEXT NOT NULL,
    permission TEXT NOT NULL,
    resource_scope TEXT,
    valid_from TEXT NOT NULL,
    expires_at TEXT,
    created_by TEXT NOT NULL,
    reason TEXT NOT NULL
);
CREATE INDEX governance_grant_lookup ON governance_grants(company,actor,permission,valid_from,expires_at);
CREATE TRIGGER governance_grants_no_update BEFORE UPDATE ON governance_grants
BEGIN SELECT RAISE(ABORT,'governance grants are immutable; revoke by event'); END;
CREATE TRIGGER governance_grants_no_delete BEFORE DELETE ON governance_grants
BEGIN SELECT RAISE(ABORT,'governance grants are immutable'); END;
CREATE TABLE governance_requests (
    id TEXT PRIMARY KEY,
    company TEXT NOT NULL,
    actor TEXT NOT NULL,
    operation TEXT NOT NULL,
    resource TEXT NOT NULL,
    input TEXT NOT NULL,
    request_hash TEXT NOT NULL,
    policy_id TEXT NOT NULL,
    policy_version TEXT NOT NULL,
    correlation_id TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX governance_request_company ON governance_requests(company,created_at);
CREATE TRIGGER governance_requests_no_update BEFORE UPDATE ON governance_requests
BEGIN SELECT RAISE(ABORT,'governance requests are immutable'); END;
CREATE TRIGGER governance_requests_no_delete BEFORE DELETE ON governance_requests
BEGIN SELECT RAISE(ABORT,'governance requests are immutable'); END;
CREATE TABLE governance_approvals (
    id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL REFERENCES governance_requests(id),
    actor TEXT NOT NULL,
    request_hash TEXT NOT NULL,
    policy_hash TEXT NOT NULL,
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(request_id,actor)
);
CREATE TRIGGER governance_approvals_no_update BEFORE UPDATE ON governance_approvals
BEGIN SELECT RAISE(ABORT,'governance approvals are immutable'); END;
CREATE TRIGGER governance_approvals_no_delete BEFORE DELETE ON governance_approvals
BEGIN SELECT RAISE(ABORT,'governance approvals are immutable'); END;
CREATE TABLE governance_execution_receipts (
    request_id TEXT PRIMARY KEY REFERENCES governance_requests(id),
    actor TEXT NOT NULL,
    request_hash TEXT NOT NULL,
    receipt_hash TEXT NOT NULL UNIQUE,
    result TEXT NOT NULL,
    executed_at TEXT NOT NULL
);
CREATE TRIGGER governance_receipts_no_update BEFORE UPDATE ON governance_execution_receipts
BEGIN SELECT RAISE(ABORT,'governance execution receipts are immutable'); END;
CREATE TRIGGER governance_receipts_no_delete BEFORE DELETE ON governance_execution_receipts
BEGIN SELECT RAISE(ABORT,'governance execution receipts are immutable'); END;
PRAGMA user_version=15;
COMMIT;
