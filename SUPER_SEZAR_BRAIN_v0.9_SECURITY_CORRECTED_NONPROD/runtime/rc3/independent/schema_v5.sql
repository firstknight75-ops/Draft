BEGIN IMMEDIATE;
CREATE TABLE IF NOT EXISTS signed_exports (
    id TEXT PRIMARY KEY,
    company TEXT NOT NULL,
    kind TEXT NOT NULL,
    manifest TEXT NOT NULL,
    signature TEXT NOT NULL,
    issuer_key_sha256 TEXT NOT NULL,
    accepted_at TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS signed_export_company BEFORE INSERT ON signed_exports
WHEN EXISTS (SELECT 1 FROM deployment_scope WHERE company != NEW.company)
BEGIN SELECT RAISE(ABORT, 'signed export company boundary'); END;
CREATE TRIGGER IF NOT EXISTS signed_export_no_update BEFORE UPDATE ON signed_exports
BEGIN SELECT RAISE(ABORT, 'signed export immutable'); END;
CREATE TRIGGER IF NOT EXISTS signed_export_no_delete BEFORE DELETE ON signed_exports
BEGIN SELECT RAISE(ABORT, 'signed export immutable'); END;
PRAGMA user_version = 5;
COMMIT;
