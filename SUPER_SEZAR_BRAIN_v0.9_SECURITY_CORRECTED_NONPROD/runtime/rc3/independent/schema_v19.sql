BEGIN IMMEDIATE;
CREATE TABLE execution_outbox (
    request_id TEXT PRIMARY KEY REFERENCES management_execution(request_id),
    company TEXT NOT NULL,
    issue_id TEXT NOT NULL REFERENCES management_issues(id),
    envelope TEXT NOT NULL,
    envelope_digest TEXT NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('PENDING','PUBLISHING','PUBLISHED','FAILED')),
    attempts INTEGER NOT NULL DEFAULT 0 CHECK(attempts>=0),
    lease_token TEXT,
    lease_expires_at TEXT,
    published_at TEXT,
    last_error TEXT,
    created_at TEXT NOT NULL,
    CHECK(
        (state='PUBLISHING' AND lease_token IS NOT NULL AND lease_expires_at IS NOT NULL)
        OR
        (state!='PUBLISHING' AND lease_token IS NULL AND lease_expires_at IS NULL)
    ),
    CHECK((state='PUBLISHED' AND published_at IS NOT NULL)
          OR (state!='PUBLISHED' AND published_at IS NULL))
);
CREATE INDEX execution_outbox_ready
ON execution_outbox(company,state,lease_expires_at,created_at);
CREATE TRIGGER execution_outbox_request_immutable
BEFORE UPDATE OF request_id,company,issue_id,envelope,envelope_digest,created_at
ON execution_outbox
BEGIN SELECT RAISE(ABORT,'execution outbox request is immutable'); END;
CREATE TRIGGER execution_outbox_no_delete
BEFORE DELETE ON execution_outbox
BEGIN SELECT RAISE(ABORT,'execution outbox history is immutable'); END;
CREATE TRIGGER execution_outbox_state_transition
BEFORE UPDATE OF state ON execution_outbox
WHEN NOT (
    (OLD.state='PENDING' AND NEW.state='PUBLISHING')
    OR (OLD.state='PUBLISHING' AND NEW.state IN ('PENDING','PUBLISHING','PUBLISHED','FAILED'))
    OR (OLD.state='FAILED' AND NEW.state='PENDING')
)
BEGIN SELECT RAISE(ABORT,'invalid execution outbox state transition'); END;
CREATE TRIGGER execution_outbox_published_immutable
BEFORE UPDATE ON execution_outbox
WHEN OLD.state='PUBLISHED'
BEGIN SELECT RAISE(ABORT,'published execution outbox receipt is immutable'); END;
PRAGMA user_version=19;
COMMIT;
