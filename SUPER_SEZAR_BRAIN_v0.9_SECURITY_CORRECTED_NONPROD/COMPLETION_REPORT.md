# SUPER SEZAR BRAIN v0.9 — scoped NONPROD increment

This release preserves the v0.8 lifecycle and adds company-scoped candidate
detection from committed performance snapshots, entity-aware numerical
measurements across complete date windows, deterministic multi-period capacity
scheduling, externally witnessable hash-linked audit checkpoints, and
auditor-only operational counts. Schema 9 is additive.

The source baseline matches repository main
`279a90bcb3cc3d64e1b37e25beeaf65ef18221a2` and verified v0.8 source ZIP
`2381b847a8ece00042bd645cb35be3999ef3dd032e9480edb8649185060379d5`.
The v0.8 verification ZIP is
`60d69dab5913bd2327dabef37242ed15cb029b057597483735d56fb28932b200`.
Evidence is distributed separately. Existing evidence/ logs document v0.8;
retain them as historical records. Consult docs/OPERATING_V09.md for the new
validated scope, migration and contracts. No real ERP, independent provider
acceptance, second database, physical two-node deployment or production
authorization is provided.


## Subsequent integration note — schema 18

The current development line has an ordered schema history through schema 17. Recommendation request idempotency from the separate Prompt 02F line is being reconciled as schema 18, not by importing its historical schema-10 migration. The source implementation and regression tests have been added on a dedicated migration branch. They have **not been executed or independently accepted**. This note does not revise the historical evidence above or claim production readiness.

## Unified NONPROD v0.9 build note

The unified candidate on branch `release/super-sezar-brain-v0.9-unified-nonprod`
(baseline F01 `b5f546f5ecbcf168f6a213aad1f970ac5db45971`) preserves the history
above and adds the reconciled increments listed in `README.md`. Schema history
stands at schema 21. Runtime tests: 440 across 40 modules (F01 baseline: 417
across 39 modules), passing in the recorded environment
(`reports/unified/UNIFIED_BUILD_ACCEPTANCE_REPORT.md` and
`reports/unified/ACCEPTANCE_FINDINGS_CLOSURE.md`). The earlier "not executed"
note above is historical and superseded by that report for the unified build
only. Production remains LOCKED.

