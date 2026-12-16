# Current Git Branch & Pull Request Inventory

**Snapshot:** 2026-12-16 (refreshed after opening PR #14)  
**Repository:** `firstknight75-ops/Draft`  
**Purpose:** Exact point-in-time preservation record. This file supplements the historical `LEGACY_BRANCH_INVENTORY.md`; it does not authorize deletion.

## Branches observed

| Branch | Head SHA | Protected | Initial disposition |
|---|---|---:|---|
| `brain-only/completion` | `b835b44b6d921176b8d7cd06511f8bc46ad7c848` | no | PRESERVE — PR #11 closed unmerged; unique content review required |
| `ci/validate-v16-86d8f67` | `5189b1b99b134f21f5cb6c05d64def27a40e4cd6` | no | PRESERVE — inspect workflow/evidence and unique commits |
| `dev` | `8f4b1fb9d6f75afdec7a725d40ba43b59e3ba273` | no | PERMANENT — development |
| `docs/model-a-architecture` | `f47e88db2d1973b8fcc55435dc7fc0d3cca0e229` | no | PRESERVE — documentation provenance review |
| `docs/model-a-c02-evidence-reconciliation` | `a0c51d01a349efe3aa3ed86bd06c1ecaa110c515` | no | PRESERVE — documentation/evidence review |
| `docs/model-a-documentation-corrections` | `3bc9f7c6ce2c53da66fdc608f73887428766bc09` | no | PRESERVE — documentation provenance review |
| `engineering/baseline-v16-repair` | `91eccfa6cf30b4acc9ca1fcb99435e81144ce55b` | no | PRESERVE — baseline/repair history review |
| `engineering/prompt-01-foundation` | `c0ff7e2948e5dbe07612b88ff94eb67aa6ba6f5f` | no | PRESERVE — historical foundation review |
| `engineering/prompt-02-governed-evidence` | `e376edfc08b478a04987d593abe952cf5df4c2e0` | no | PRESERVE — evidence lineage review |
| `engineering/prompt-02a-consumer-guard-verification` | `e2f353a510c96b3f1054cf5426446e1d8021e808` | no | PRESERVE — consumer guard history review |
| `engineering/prompt-02b-coverage-closure` | `aff4173c914a202a6c1f991ee6048f4f000ff048` | no | PRESERVE — coverage history review |
| `engineering/prompt-02b-r1-reconciliation` | `5428bbb64a68d344229766813e6ad4a0d1694022` | no | PRESERVE — reconciliation history review |
| `engineering/prompt-02c-eligibility-closure` | `0e0e81281e4ed4f061bd6bc60b2977b178adcfdd` | no | PRESERVE — eligibility history review |
| `engineering/prompt-02d-consumer-closure` | `8b163a5afcb6817d768df4d572cce14e045b2556` | no | PRESERVE — consumer closure history review |
| `engineering/prompt-02e-final-operational-closure` | `49fee150d7ccd939a2cda1070c98cdd62116566b` | no | PRESERVE — compare against final reconciled 02E |
| `engineering/prompt-02f-recommendation-idempotency` | `cf0d97d363c7706d766d6e8f9eae5ec6aa7d3904` | no | PRESERVE — PR #7 stacked dependency |
| `engineering/prompt-02g-operational-route-catalog` | `ed3367e509ad6be2b414286668f1f76db8ab9dd7` | no | PRESERVE — PR #8 stacked dependency |
| `engineering/prompt-02h-recalculation-scope-integrity` | `9942bb993725fc8ff7157453413db1390367ac88` | no | PRESERVE — PR #9 stacked dependency |
| `engineering/prompt-02i-r2-correction-lineage` | `f3f22cf32b953a416071ababa66bf02c9efd38c9` | no | PRESERVE — inspect distinct correction-lineage work |
| `engineering/prompt-02i-r3-design-and-test-closure` | `e7171c027e4cb3edbd85c3a5e3c0ef06b8f848d4` | no | PRESERVE — inspect design/test closure work |
| `engineering/prompt-02i-r-exact-input-integrity` | `014be96dcca9ff5c254948e691f759a11a906139` | no | PRESERVE — inspect exact-input integrity work |
| `engineering/prompt-02i-recalculation-ordering` | `f044e27a99ca956df336a5d94b8a6806d07d4ac1` | no | PRESERVE — inspect original ordering line |
| `engineering/prompt-02i-recalculation-ordering-closure` | `de29cac50d9e4eba819c6841cb695df4397c7425` | no | PRESERVE — PR #10 stacked dependency |
| `engineering/uia02-uia03-acceptance` | `576258f9e3e0e49378bf08d91758788bc39eca8b` | no | PRESERVE — source of governance baseline; reconcile to dev |
| `fix/02e-csv-evidence-persistence` | `f82fa133fa4a6b1e090862e58ac6f384632a219f` | no | PRESERVE — PR #6 open; root of stacked chain |
| `main` | `d8e8cfbc2ae3a4de7f2c94dffb02df65cf7a0905` | no | PERMANENT — accepted stable baseline only |
| `migration/02e-02i-reconciliation` | `b045d08780070133908d655fce27548813abb3ec` | no | ACTIVE MIGRATION — PR #13 to dev |
| `governance/repository-operating-model-v1-1` | `f504b54d4cfbf17c82afac0f8f8bff66fefb1e38` | no | GOVERNANCE PROPOSAL — PR #14 to dev |
| `reports/sezar-brain-v0.9` | `e4eba85fac4f7c5812d2805a95ad1133a0fc64c6` | no | PRESERVE — compare report/artifact provenance |
| `verify` | `fd4db1b72f8c6d5e09ccf21466d6285145255705` | no | PERMANENT — independent verification |

## Pull request state observed

| PR | Head → Base | State | Disposition |
|---:|---|---|---|
| #14 | `governance/repository-operating-model-v1-1 → dev` | OPEN / DRAFT | Governance v1.1 proposal; pending review |
| #13 | `migration/02e-02i-reconciliation → dev` | OPEN / DRAFT | Active migration candidate; do not merge without review/authorization |
| #12 | `dev → verify` | MERGED | Governance v1.0 documents promoted to verify; not a product release |
| #11 | `brain-only/completion → main` | CLOSED / UNMERGED | Preserve branch and review unique work |
| #10 | `engineering/prompt-02i-recalculation-ordering-closure → engineering/prompt-02h-recalculation-scope-integrity` | OPEN / DRAFT | Stacked chain; preserve |
| #9 | `engineering/prompt-02h-recalculation-scope-integrity → engineering/prompt-02g-operational-route-catalog` | OPEN / DRAFT | Stacked chain; preserve |
| #8 | `engineering/prompt-02g-operational-route-catalog → engineering/prompt-02f-recommendation-idempotency` | OPEN / DRAFT | Stacked chain; preserve |
| #7 | `engineering/prompt-02f-recommendation-idempotency → fix/02e-csv-evidence-persistence` | OPEN / DRAFT | Stacked chain; preserve |
| #6 | `fix/02e-csv-evidence-persistence → main` | OPEN / DRAFT | Root of stacked chain; preserve |
| #5 | `fix/02e-csv-evidence-persistence → main` | MERGED | Historical PR; branch also has later open PR #6 |
| #4 | `engineering/prompt-02e-final-operational-closure → main` | MERGED | Historical merged PR |
| #3/#2 | `reports/sezar-brain-v0.9 → main` | MERGED | Historical report PRs |
| #1 | `arena/a9335c70-draft → main` | MERGED | Historical archive/RC4 PR; source ref not in current branch list |

## Safety findings

- 29 branch refs were returned by GitHub after PR #14's governance branch was created (the initial pre-PR snapshot contained 28).
- `dev`, `verify`, and `main` all reported `protected=false`. Branch protection/rulesets are therefore not established by this read.
- PR #6–#10 are still an open stacked dependency chain. The separate PR #13 migration branch contains a reconciliation attempt but remains draft/unmerged.
- Branch names alone do not establish redundancy. Some branches have merged PRs and later commits; others are open PR heads or have unique design/evidence work.
- GitHub has no per-branch archive state. Do not delete a branch until its exact head is preserved by a verified immutable backup tag/ref and all unique content has a recorded disposition.
- No branch deletion, force-update, rename, tag creation, or archive operation was performed for this snapshot.
- PR #14's API metadata currently reports OPEN / DRAFT / merged=false. A non-null `merge_commit_sha` was also returned despite `merged=false` and `merged_at=null`; this field is treated as anomalous metadata and not as evidence of a merge.

## Required reconciliation matrix

For each non-permanent branch, add a row with:
- branch head SHA and merge base against current `dev`;
- ahead/behind counts and unique commit SHAs;
- open/closed/merged PR relationships;
- changed-file inventory and whether each material change exists on `dev`;
- unique ideas/specifications/decisions/tests/docs found only on that branch;
- disposition: INTEGRATED, SUPERSEDED_WITH_RATIONALE, HISTORICAL_BACKUP, or UNRESOLVED;
- backup tag/ref and verification result;
- reviewer and owner approval.

Until this matrix is complete, all non-permanent branches remain PRESERVE / UNRESOLVED.
