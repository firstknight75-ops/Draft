BEGIN IMMEDIATE;
CREATE TABLE enterprise_context_snapshots (
 id TEXT PRIMARY KEY, company TEXT NOT NULL, dimension TEXT NOT NULL,
 entity_type TEXT NOT NULL DEFAULT '', entity_id TEXT NOT NULL DEFAULT '',
 revision INTEGER NOT NULL CHECK(revision>0), valid_from TEXT NOT NULL, valid_to TEXT,
 body TEXT NOT NULL, content_hash TEXT NOT NULL, created_by TEXT NOT NULL, created_at TEXT NOT NULL,
 UNIQUE(company,dimension,entity_type,entity_id,revision), UNIQUE(company,id),
 CHECK(valid_to IS NULL OR valid_to>valid_from)
);
CREATE INDEX enterprise_context_lookup ON enterprise_context_snapshots(company,dimension,entity_type,entity_id,revision);
CREATE TRIGGER enterprise_context_snapshots_no_update BEFORE UPDATE ON enterprise_context_snapshots
 BEGIN SELECT RAISE(ABORT,'enterprise context snapshots are immutable'); END;
CREATE TRIGGER enterprise_context_snapshots_no_delete BEFORE DELETE ON enterprise_context_snapshots
 BEGIN SELECT RAISE(ABORT,'enterprise context snapshots are immutable'); END;
CREATE TABLE enterprise_context_events (
 sequence INTEGER PRIMARY KEY AUTOINCREMENT, company TEXT NOT NULL, snapshot_id TEXT NOT NULL,
 action TEXT NOT NULL CHECK(action IN ('CREATED','APPROVED','PUBLISHED')),
 actor TEXT NOT NULL, expected_revision INTEGER NOT NULL, reason TEXT NOT NULL,
 previous_hash TEXT NOT NULL, event_hash TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL,
 FOREIGN KEY(company,snapshot_id) REFERENCES enterprise_context_snapshots(company,id)
);
CREATE INDEX enterprise_context_events_snapshot ON enterprise_context_events(company,snapshot_id,sequence);
CREATE TRIGGER enterprise_context_events_no_update BEFORE UPDATE ON enterprise_context_events
 BEGIN SELECT RAISE(ABORT,'enterprise context events are immutable'); END;
CREATE TRIGGER enterprise_context_events_no_delete BEFORE DELETE ON enterprise_context_events
 BEGIN SELECT RAISE(ABORT,'enterprise context events are immutable'); END;
CREATE TABLE active_enterprise_context (
 company TEXT NOT NULL, dimension TEXT NOT NULL, entity_type TEXT NOT NULL DEFAULT '',
 entity_id TEXT NOT NULL DEFAULT '', revision INTEGER NOT NULL, snapshot_id TEXT NOT NULL,
 activated_at TEXT NOT NULL, PRIMARY KEY(company,dimension,entity_type,entity_id),
 FOREIGN KEY(company,snapshot_id) REFERENCES enterprise_context_snapshots(company,id)
);
CREATE TABLE source_mapping_profiles (
 id TEXT PRIMARY KEY, company TEXT NOT NULL, source_system TEXT NOT NULL, profile_name TEXT NOT NULL,
 revision INTEGER NOT NULL CHECK(revision>0), mapping TEXT NOT NULL, mapping_hash TEXT NOT NULL,
 created_by TEXT NOT NULL, created_at TEXT NOT NULL,
 UNIQUE(company,source_system,profile_name,revision), UNIQUE(company,id)
);
CREATE TRIGGER source_mapping_profiles_no_update BEFORE UPDATE ON source_mapping_profiles
 BEGIN SELECT RAISE(ABORT,'source mapping profiles are immutable'); END;
CREATE TRIGGER source_mapping_profiles_no_delete BEFORE DELETE ON source_mapping_profiles
 BEGIN SELECT RAISE(ABORT,'source mapping profiles are immutable'); END;
PRAGMA user_version=16;
COMMIT;