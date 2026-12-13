# Reproduce source discovery

From the materialized corrected runtime root, run
`PYTHONDONTWRITEBYTECODE=1 python reports/prompt-02e/evidence.py --check`.
The script parses non-test Python modules, the CLI request enum and three
literal transition registries; it checks source-derived IDs, fingerprints
by byte-for-byte regeneration, and duplicate entry IDs. CLI literal matches
identify source leads, not proof of a dispatch/action mapping. Nested
callbacks, runtime indirection, adapter entry boundaries and the exclusion of
internal helpers still need manual review. Unclassified candidates remain
visible. A passing reproducibility check is compatible with PARTIAL inventory.
