BEGIN IMMEDIATE;

CREATE TRIGGER general_artifact_sequence_no_replace
BEFORE INSERT ON general_artifact_sequence
WHEN EXISTS (
    SELECT 1 FROM general_artifact_sequence WHERE artifact_id=NEW.artifact_id
) OR (
    NEW.sequence > 0 AND EXISTS (
        SELECT 1 FROM general_artifact_sequence WHERE sequence=NEW.sequence
    )
)
BEGIN
    SELECT RAISE(ABORT, 'general artifact sequence cannot be replaced');
END;

CREATE TABLE general_artifact_sequence_attestation (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    from_schema INTEGER NOT NULL CHECK (from_schema IN (19,20)),
    artifact_count INTEGER NOT NULL CHECK (artifact_count >= 0),
    last_sequence INTEGER NOT NULL CHECK (last_sequence >= 0),
    artifact_digest TEXT NOT NULL CHECK (length(artifact_digest) = 64),
    learning_digest TEXT NOT NULL CHECK (length(learning_digest) = 64),
    created_at TEXT NOT NULL
);

CREATE TRIGGER general_artifact_sequence_attestation_no_replace
BEFORE INSERT ON general_artifact_sequence_attestation
WHEN EXISTS (
    SELECT 1 FROM general_artifact_sequence_attestation WHERE id=NEW.id
)
BEGIN
    SELECT RAISE(ABORT, 'artifact sequence attestation cannot be replaced');
END;

CREATE TRIGGER general_artifact_sequence_attestation_no_update
BEFORE UPDATE ON general_artifact_sequence_attestation
BEGIN
    SELECT RAISE(ABORT, 'artifact sequence attestation is immutable');
END;

CREATE TRIGGER general_artifact_sequence_attestation_no_delete
BEFORE DELETE ON general_artifact_sequence_attestation
BEGIN
    SELECT RAISE(ABORT, 'artifact sequence attestation is immutable');
END;

PRAGMA user_version=21;
COMMIT;
