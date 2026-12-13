BEGIN IMMEDIATE;
CREATE TABLE IF NOT EXISTS active_credit_policy (
    company TEXT PRIMARY KEY, proposal TEXT NOT NULL REFERENCES proposals(id)
);
CREATE TABLE IF NOT EXISTS management_cases (
    id TEXT PRIMARY KEY,
    decision_id TEXT NOT NULL UNIQUE REFERENCES decisions(id),
    owner TEXT NOT NULL,
    department TEXT NOT NULL,
    due_day TEXT NOT NULL,
    target TEXT NOT NULL,
    objective TEXT NOT NULL CHECK(objective IN ('MINIMUM','MAXIMUM')),
    state TEXT NOT NULL CHECK(state IN ('ASSIGNED','APPROVED','REJECTED','MEASURED','CLOSED')),
    reviewer TEXT,
    outcome_id TEXT REFERENCES evidence(id)
);
CREATE INDEX IF NOT EXISTS evidence_kind_company_day ON evidence (
    kind, json_extract(body,'$.data.company'), json_extract(body,'$.data.day')
);
PRAGMA user_version = 2;
COMMIT;
