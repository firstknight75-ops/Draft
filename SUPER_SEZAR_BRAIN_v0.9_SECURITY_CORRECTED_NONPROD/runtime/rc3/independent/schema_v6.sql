BEGIN IMMEDIATE;
CREATE TABLE decision_workflows (
    id TEXT PRIMARY KEY,
    owner TEXT NOT NULL,
    evidence_id TEXT NOT NULL REFERENCES evidence(id),
    kind TEXT NOT NULL CHECK(kind IN ('inventory', 'credit')),
    state TEXT NOT NULL CHECK(state IN (
        'DRAFT', 'EVALUATED', 'RECOMMENDED', 'APPROVED', 'REJECTED',
        'SUPERSEDED', 'EXECUTED', 'OUTCOME_EVALUATED'
    )),
    revision INTEGER NOT NULL CHECK(revision >= 1),
    decision_id TEXT UNIQUE REFERENCES decisions(id),
    execution_ref TEXT UNIQUE,
    case_id TEXT UNIQUE REFERENCES management_cases(id),
    replacement_id TEXT REFERENCES decision_workflows(id)
);
CREATE TABLE decision_workflow_events (
    id TEXT PRIMARY KEY,
    workflow_id TEXT NOT NULL REFERENCES decision_workflows(id),
    revision INTEGER NOT NULL,
    fingerprint TEXT NOT NULL,
    receipt TEXT NOT NULL,
    UNIQUE(workflow_id, revision)
);
PRAGMA user_version=6;
COMMIT;
