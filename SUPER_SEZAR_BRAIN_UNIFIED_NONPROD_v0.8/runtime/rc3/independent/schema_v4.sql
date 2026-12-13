BEGIN IMMEDIATE;
CREATE TABLE IF NOT EXISTS catalog_entries (
    id TEXT PRIMARY KEY,
    category TEXT NOT NULL CHECK(category IN ('knowledge', 'skill')),
    company TEXT NOT NULL,
    kind TEXT NOT NULL,
    owner TEXT NOT NULL,
    body TEXT NOT NULL,
    checksum TEXT NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('DRAFT','APPROVED','PUBLISHED','RETIRED'))
);
CREATE UNIQUE INDEX IF NOT EXISTS unique_skill_version
ON catalog_entries(company,kind,json_extract(body,'$.manifest.version')) WHERE category='skill';
CREATE TABLE IF NOT EXISTS active_skills (
    company TEXT NOT NULL,
    kind TEXT NOT NULL,
    entry_id TEXT NOT NULL REFERENCES catalog_entries(id),
    PRIMARY KEY(company,kind)
);
CREATE TABLE IF NOT EXISTS deployment_scope (
    singleton INTEGER PRIMARY KEY CHECK(singleton=1),
    company TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS mfa_counters (
    actor TEXT PRIMARY KEY, last_counter INTEGER NOT NULL
);
CREATE TRIGGER IF NOT EXISTS evidence_company_guard BEFORE INSERT ON evidence
WHEN EXISTS (SELECT 1 FROM deployment_scope WHERE company IS NOT json_extract(NEW.body,'$.data.company'))
BEGIN SELECT RAISE(ABORT, 'company boundary'); END;
CREATE TRIGGER IF NOT EXISTS evidence_company_update_guard BEFORE UPDATE ON evidence
WHEN EXISTS (SELECT 1 FROM deployment_scope WHERE company IS NOT json_extract(NEW.body,'$.data.company'))
BEGIN SELECT RAISE(ABORT, 'company boundary'); END;
CREATE TRIGGER IF NOT EXISTS catalog_company_guard BEFORE INSERT ON catalog_entries
WHEN EXISTS (SELECT 1 FROM deployment_scope WHERE company != NEW.company)
BEGIN SELECT RAISE(ABORT, 'company boundary'); END;
PRAGMA user_version=4;
COMMIT;
