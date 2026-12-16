BEGIN IMMEDIATE;

-- Preserve the currently observed legacy artifact order exactly once, then
-- move all future ordering to an explicit AUTOINCREMENT ledger.
CREATE TABLE general_artifact_sequence (
    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
    artifact_id TEXT NOT NULL UNIQUE REFERENCES general_artifacts(id)
);

INSERT INTO general_artifact_sequence (artifact_id)
SELECT id FROM general_artifacts ORDER BY rowid;

CREATE TRIGGER general_artifact_sequence_append
AFTER INSERT ON general_artifacts
BEGIN
    INSERT INTO general_artifact_sequence (artifact_id) VALUES (NEW.id);
END;

CREATE TRIGGER general_artifact_sequence_no_update
BEFORE UPDATE ON general_artifact_sequence
BEGIN
    SELECT RAISE(ABORT, 'general artifact sequence is immutable');
END;

CREATE TRIGGER general_artifact_sequence_no_delete
BEFORE DELETE ON general_artifact_sequence
BEGIN
    SELECT RAISE(ABORT, 'general artifact sequence is immutable');
END;

PRAGMA user_version=20;
COMMIT;
