BEGIN IMMEDIATE;
CREATE TABLE management_issues (
    id TEXT PRIMARY KEY,
    company TEXT NOT NULL,
    snapshot_id TEXT NOT NULL REFERENCES intelligence_snapshots(id),
    opened_by TEXT NOT NULL,
    revision INTEGER NOT NULL,
    stage TEXT NOT NULL,
    body TEXT NOT NULL,
    body_hash TEXT NOT NULL,
    decision_id TEXT REFERENCES decisions(id)
);
CREATE TABLE general_decision_revisions (
    id TEXT PRIMARY KEY REFERENCES decisions(id),
    issue_id TEXT NOT NULL REFERENCES management_issues(id),
    issue_revision INTEGER NOT NULL,
    proposer TEXT NOT NULL,
    UNIQUE(issue_id, issue_revision)
);
CREATE TABLE general_artifacts (
    id TEXT PRIMARY KEY,
    issue_id TEXT NOT NULL REFERENCES management_issues(id),
    decision_id TEXT REFERENCES decisions(id),
    kind TEXT NOT NULL,
    body TEXT NOT NULL
);
CREATE TABLE management_execution (
    request_id TEXT PRIMARY KEY REFERENCES general_artifacts(id),
    issue_id TEXT NOT NULL UNIQUE REFERENCES management_issues(id),
    sent_at TEXT,
    acknowledgement_id TEXT REFERENCES general_artifacts(id),
    claim_id TEXT REFERENCES general_artifacts(id),
    corroboration_id TEXT REFERENCES general_artifacts(id)
);
CREATE TABLE active_issue_lessons (
    company TEXT NOT NULL,
    classification TEXT NOT NULL,
    lesson_id TEXT NOT NULL REFERENCES general_artifacts(id),
    PRIMARY KEY(company, classification)
);
CREATE TABLE governance_events (
    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
    id TEXT NOT NULL UNIQUE,
    company TEXT NOT NULL,
    issue_id TEXT NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    expected_revision INTEGER NOT NULL,
    predecessor_id TEXT REFERENCES governance_events(id),
    digest TEXT NOT NULL,
    payload TEXT NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('QUEUED','RETRY','COMPLETED','DEAD','BLOCKED')),
    attempts INTEGER NOT NULL DEFAULT 0,
    result TEXT,
    reason TEXT
);
CREATE INDEX governance_ready ON governance_events(company,state,sequence);
PRAGMA user_version=8;
COMMIT;
