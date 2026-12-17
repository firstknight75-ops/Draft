BEGIN IMMEDIATE;
CREATE TABLE decision_interest_declarations (
 id TEXT PRIMARY KEY,
 company TEXT NOT NULL,
 decision_id TEXT NOT NULL REFERENCES decisions(id),
 decision_checksum TEXT NOT NULL,
 principal TEXT NOT NULL,
 revision INTEGER NOT NULL CHECK(revision>0),
 declaration TEXT NOT NULL CHECK(declaration IN ('NO_CONFLICT','INTEREST_DISCLOSED')),
 interest_type TEXT,
 description TEXT NOT NULL,
 evidence_ids TEXT NOT NULL,
 created_at TEXT NOT NULL,
 UNIQUE(decision_id,principal,revision),
 CHECK(
   (declaration='NO_CONFLICT' AND interest_type IS NULL AND evidence_ids='[]')
   OR
   (declaration='INTEREST_DISCLOSED' AND interest_type IS NOT NULL AND evidence_ids<>'[]')
 )
);
CREATE INDEX decision_interest_company ON decision_interest_declarations(company,decision_id);
CREATE TRIGGER decision_interest_no_update BEFORE UPDATE ON decision_interest_declarations
 BEGIN SELECT RAISE(ABORT,'decision interest declarations are immutable'); END;
CREATE TRIGGER decision_interest_no_delete BEFORE DELETE ON decision_interest_declarations
 BEGIN SELECT RAISE(ABORT,'decision interest declarations are immutable'); END;
PRAGMA user_version=17;
COMMIT;
