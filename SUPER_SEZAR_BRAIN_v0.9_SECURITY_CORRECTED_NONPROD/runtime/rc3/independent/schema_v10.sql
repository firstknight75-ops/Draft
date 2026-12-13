BEGIN IMMEDIATE;
ALTER TABLE workflow_inbox RENAME TO workflow_inbox_v9;
CREATE TABLE workflow_inbox (
    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id TEXT UNIQUE NOT NULL,
    actor TEXT NOT NULL,
    company TEXT NOT NULL,
    predecessor_id TEXT,
    priority INTEGER NOT NULL,
    request TEXT NOT NULL,
    digest TEXT NOT NULL,
    state TEXT NOT NULL CHECK(state IN (
        'QUEUED','RUNNING','WAITING_FOR_EVIDENCE','WAITING_FOR_DEPENDENCY',
        'BLOCKED','COMPLETED','FAILED','CANCELLED'
    )),
    receipt TEXT,
    reason TEXT,
    event_type TEXT NOT NULL DEFAULT 'DecisionWorkflowAction',
    schema_version INTEGER NOT NULL DEFAULT 1 CHECK(schema_version > 0),
    idempotency_key TEXT UNIQUE NOT NULL,
    correlation_id TEXT,
    causation_id TEXT,
    created_at TEXT NOT NULL,
    started_at TEXT,
    processed_at TEXT,
    attempts INTEGER NOT NULL DEFAULT 0 CHECK(attempts >= 0)
);
INSERT INTO workflow_inbox(
    sequence,event_id,actor,company,predecessor_id,priority,request,digest,state,receipt,reason,
    event_type,schema_version,idempotency_key,correlation_id,causation_id,created_at,attempts
)
SELECT sequence,event_id,actor,company,predecessor_id,priority,request,digest,state,receipt,reason,
       'DecisionWorkflowAction',1,event_id,NULL,predecessor_id,'legacy-migrated',0
FROM workflow_inbox_v9;
DROP TABLE workflow_inbox_v9;
CREATE INDEX workflow_inbox_ready ON workflow_inbox(company,state,priority,sequence);
PRAGMA user_version=10;
COMMIT;