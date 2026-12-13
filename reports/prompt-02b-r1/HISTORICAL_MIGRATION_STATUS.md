# Authentic historical migration — NOT TESTED

Base `aff4173c914a202a6c1f991ee6048f4f000ff048`. The verified corrected v0.9
runtime and 02B evidence contained no original SQLite database. No authentic
database was supplied for R1. Test DBs are temporary and synthetic.

Required assets are read-only original SQLite snapshots from the supported
legacy schema versions, corresponding release metadata, provenance and
authority to use them, and independently documented expected records and
outputs. The Independent Brain migration chain uses `schema.sql` through
`schema_v9.sql` under `runtime/rc3/independent/`. Authentic upgrade to the
current schema, restoration, record and output equivalence, audit lineage,
fingerprints and version-specific compatibility remain unverified.
