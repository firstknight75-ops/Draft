BEGIN IMMEDIATE;
CREATE TABLE audit_identity (singleton INTEGER PRIMARY KEY CHECK(singleton=1), identity TEXT NOT NULL);
CREATE TABLE audit_links (
 sequence INTEGER PRIMARY KEY REFERENCES journal(sequence),
 previous_hash TEXT NOT NULL,
 entry_hash TEXT NOT NULL UNIQUE
);
CREATE TRIGGER audit_link_no_change BEFORE UPDATE ON audit_links
BEGIN SELECT RAISE(ABORT,'append-only audit link'); END;
CREATE TRIGGER audit_link_no_delete BEFORE DELETE ON audit_links
BEGIN SELECT RAISE(ABORT,'append-only audit link'); END;

CREATE TABLE detection_policies (
 id TEXT PRIMARY KEY, company TEXT NOT NULL, threshold TEXT NOT NULL,
 escalation TEXT NOT NULL, reviewer TEXT NOT NULL
);
CREATE TABLE active_detection_policy (company TEXT PRIMARY KEY, id TEXT NOT NULL REFERENCES detection_policies(id));
CREATE TABLE detection_events (
 sequence INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT NOT NULL UNIQUE,
 company TEXT NOT NULL, actor TEXT NOT NULL, snapshot_id TEXT NOT NULL REFERENCES intelligence_snapshots(id),
 policy_id TEXT NOT NULL REFERENCES detection_policies(id), state TEXT NOT NULL
 CHECK(state IN ('QUEUED','COMPLETED','DEAD')), reason TEXT
);
CREATE TABLE detected_findings (
 id TEXT PRIMARY KEY, company TEXT NOT NULL, scope TEXT NOT NULL,
 event_id TEXT NOT NULL REFERENCES detection_events(id), advice TEXT NOT NULL
);
CREATE TABLE issue_candidates (
 id TEXT PRIMARY KEY, company TEXT NOT NULL, current_finding TEXT NOT NULL REFERENCES detected_findings(id),
 revision INTEGER NOT NULL, state TEXT NOT NULL CHECK(state IN ('PENDING','CONFIRMED','REJECTED')),
 issue_id TEXT REFERENCES management_issues(id)
);
PRAGMA user_version=9;
COMMIT;
