BEGIN IMMEDIATE;
CREATE TABLE IF NOT EXISTS evidence (
    id TEXT PRIMARY KEY, kind TEXT NOT NULL, body TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS decisions (
    id TEXT PRIMARY KEY, trace TEXT NOT NULL, checksum TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS proposals (
    id TEXT PRIMARY KEY, company TEXT NOT NULL, owner TEXT NOT NULL,
    artifact TEXT NOT NULL, artifact_hash TEXT NOT NULL, state TEXT NOT NULL,
    predecessor TEXT REFERENCES proposals(id), regression TEXT
);
CREATE TABLE IF NOT EXISTS active_policy (
    company TEXT PRIMARY KEY, proposal TEXT NOT NULL REFERENCES proposals(id)
);
CREATE TABLE IF NOT EXISTS journal (
    sequence INTEGER PRIMARY KEY, actor TEXT NOT NULL, action TEXT NOT NULL,
    reference TEXT NOT NULL, details TEXT NOT NULL, recorded_at TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS journal_no_change BEFORE UPDATE ON journal
BEGIN SELECT RAISE(ABORT, 'append-only journal'); END;
CREATE TRIGGER IF NOT EXISTS journal_no_delete BEFORE DELETE ON journal
BEGIN SELECT RAISE(ABORT, 'append-only journal'); END;
CREATE TABLE IF NOT EXISTS trust_requests (
    id TEXT PRIMARY KEY, actor TEXT NOT NULL, tokens TEXT NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('encoded','sent','restored','failed'))
);
PRAGMA user_version = 1;
COMMIT;
