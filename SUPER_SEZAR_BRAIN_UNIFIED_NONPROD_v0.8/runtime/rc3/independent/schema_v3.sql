BEGIN IMMEDIATE;
CREATE TABLE IF NOT EXISTS forecast_versions (
    id TEXT PRIMARY KEY,
    body TEXT NOT NULL,
    created_at TEXT NOT NULL
);
PRAGMA user_version = 3;
COMMIT;
