# Preservation register reconciliation

**100 original → 100 corrected records.** Reviewed 13 December 2026. The base register at commit `f47e88db2d1973b8fcc55435dc7fc0d3cca0e229` is preserved at its existing path and as a byte-identical [historical copy](historical/EXISTING_WORK_PRESERVATION_REGISTER.csv). The corrected CSV separates result, evidence, action and notes. Row-by-row CSV comparison confirmed every original field and its original ordinal, including the verbatim original verification field. Duplicate assets, if any, were not consolidated.

95 prior identity/listing checks are recorded as VERIFIED at their original scope. Five rows remain UNVERIFIED. Four of those used an evidence label rather than a status. Asset-level VERIFIED records are inventory assertions only.

| Record | Asset | Original value | Corrected status |
|---|---|---|---|
| 94 | GitHub main root outside baseline subtree | VERIFIED TREE LISTING | VERIFIED |
| 95 | Original v0.9 source, signed manifest and verification ZIP | PHASE_A_EVIDENCE | UNVERIFIED |
| 96 | R2 and reverification ZIP | PHASE_A_EVIDENCE | UNVERIFIED |
| 97 | RC1/RC2, Phase11 and Final Blocker Closure original/CLEANED | PHASE_A_EVIDENCE | UNVERIFIED |
| 99 | Phase 0, Phase A and historical security review reports | PHASE_A_EVIDENCE | UNVERIFIED |

Record 100 (`repository.bundle`) retained UNVERIFIED. The open set is records 95, 96, 97, 99, 100. Missing in-repository supporting references and external records are listed in [MISSING_EVIDENCE_REGISTER.csv](MISSING_EVIDENCE_REGISTER.csv), especially ME-01, ME-07, ME-09 and ME-11.

Original register SHA-256 `f7b7aec05aa3bbb02204c8d84bdd9b2594e399ea2662e6abc0650a8d7f3b013a`. Corrected register SHA-256 `91400b2404f1e670586d1087c05429e329efac6b9737c133f2c2cba4b0bde0ba`.
