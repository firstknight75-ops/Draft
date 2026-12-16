# Legacy Branch Inventory

**Snapshot date:** 2026-12-16
**Purpose:** Preserve all pre-governance refs while migrating to `dev → verify → main`.

Do not delete, rename, force-update, or archive any branch in this inventory until its unique commits and material file changes have been reconciled, protected by immutable backup refs, and explicitly dispositioned in a reviewed cleanup batch.

| Branch | Snapshot HEAD | Protected at snapshot | Disposition |
|---|---|---:|---|
| `brain-only/completion` | `b835b44b6d921176b8d7cd06511f8bc46ad7c848` | no | PRESERVE — reconciliation pending |
| `ci/validate-v16-86d8f67` | `5189b1b99b134f21f5cb6c05d64def27a40e4cd6` | no | PRESERVE — reconciliation pending |
| `docs/model-a-architecture` | `f47e88db2d1973b8fcc55435dc7fc0d3cca0e229` | no | PRESERVE — reconciliation pending |
| `docs/model-a-c02-evidence-reconciliation` | `a0c51d01a349efe3aa3ed86bd06c1ecaa110c515` | no | PRESERVE — reconciliation pending |
| `docs/model-a-documentation-corrections` | `3bc9f7c6ce2c53da66fdc608f73887428766bc09` | no | PRESERVE — reconciliation pending |
| `engineering/baseline-v16-repair` | `91eccfa6cf30b4acc9ca1fcb99435e81144ce55b` | no | PRESERVE — reconciliation pending |
| `engineering/prompt-01-foundation` | `c0ff7e2948e5dbe07612b88ff94eb67aa6ba6f5f` | no | PRESERVE — reconciliation pending |
| `engineering/prompt-02-governed-evidence` | `e376edfc08b478a04987d593abe952cf5df4c2e0` | no | PRESERVE — reconciliation pending |
| `engineering/prompt-02a-consumer-guard-verification` | `e2f353a510c96b3f1054cf5426446e1d8021e808` | no | PRESERVE — reconciliation pending |
| `engineering/prompt-02b-coverage-closure` | `aff4173c914a202a6c1f991ee6048f4f000ff048` | no | PRESERVE — reconciliation pending |
| `engineering/prompt-02b-r1-reconciliation` | `5428bbb64a68d344229766813e6ad4a0d1694022` | no | PRESERVE — reconciliation pending |
| `engineering/prompt-02c-eligibility-closure` | `0e0e81281e4ed4f061bd6bc60b2977b178adcfdd` | no | PRESERVE — reconciliation pending |
| `engineering/prompt-02d-consumer-closure` | `8b163a5afcb6817d768df4d572cce14e045b2556` | no | PRESERVE — reconciliation pending |
| `engineering/prompt-02e-final-operational-closure` | `49fee150d7ccd939a2cda1070c98cdd62116566b` | no | PRESERVE — reconciliation pending |
| `engineering/prompt-02f-recommendation-idempotency` | `cf0d97d363c7706d766d6e8f9eae5ec6aa7d3904` | no | PRESERVE — reconciliation pending |
| `engineering/prompt-02g-operational-route-catalog` | `ed3367e509ad6be2b414286668f1f76db8ab9dd7` | no | PRESERVE — reconciliation pending |
| `engineering/prompt-02h-recalculation-scope-integrity` | `9942bb993725fc8ff7157453413db1390367ac88` | no | PRESERVE — reconciliation pending |
| `engineering/prompt-02i-r2-correction-lineage` | `f3f22cf32b953a416071ababa66bf02c9efd38c9` | no | PRESERVE — reconciliation pending |
| `engineering/prompt-02i-r3-design-and-test-closure` | `e7171c027e4cb3edbd85c3a5e3c0ef06b8f848d4` | no | PRESERVE — reconciliation pending |
| `engineering/prompt-02i-r-exact-input-integrity` | `014be96dcca9ff5c254948e691f759a11a906139` | no | PRESERVE — reconciliation pending |
| `engineering/prompt-02i-recalculation-ordering` | `f044e27a99ca956df336a5d94b8a6806d07d4ac1` | no | PRESERVE — reconciliation pending |
| `engineering/prompt-02i-recalculation-ordering-closure` | `de29cac50d9e4eba819c6841cb695df4397c7425` | no | PRESERVE — reconciliation pending |
| `engineering/uia02-uia03-acceptance` | `576258f9e3e0e49378bf08d91758788bc39eca8b` | no | PRESERVE — reconciliation pending |
| `fix/02e-csv-evidence-persistence` | `f82fa133fa4a6b1e090862e58ac6f384632a219f` | no | PRESERVE — reconciliation pending |
| `main` | `e6d463106c75e924ad88af8c89c114707928dad4` | no | PRESERVE — reconciliation pending |
| `reports/sezar-brain-v0.9` | `e4eba85fac4f7c5812d2805a95ad1133a0fc64c6` | no | PRESERVE — reconciliation pending |

## Known open stacked PR chain

| PR | Head branch | Head SHA | Base branch | State |
|---:|---|---|---|---|
| #6 | `fix/02e-csv-evidence-persistence` | `f82fa133fa4a6b1e090862e58ac6f384632a219f` | `main` | OPEN / DRAFT |
| #7 | `engineering/prompt-02f-recommendation-idempotency` | `cf0d97d363c7706d766d6e8f9eae5ec6aa7d3904` | `fix/02e-csv-evidence-persistence` | OPEN / DRAFT |
| #8 | `engineering/prompt-02g-operational-route-catalog` | `ed3367e509ad6be2b414286668f1f76db8ab9dd7` | `engineering/prompt-02f-recommendation-idempotency` | OPEN / DRAFT |
| #9 | `engineering/prompt-02h-recalculation-scope-integrity` | `9942bb993725fc8ff7157453413db1390367ac88` | `engineering/prompt-02g-operational-route-catalog` | OPEN / DRAFT |
| #10 | `engineering/prompt-02i-recalculation-ordering-closure` | `de29cac50d9e4eba819c6841cb695df4397c7425` | `engineering/prompt-02h-recalculation-scope-integrity` | OPEN / DRAFT |

## Migration constraints

- The active UIA branch is 518 commits ahead of `main` and is the baseline used to create `dev` and `verify`.
- The Prompt 02F–02I stack is on a separate, diverged history. It must not be assumed present in `dev`.
- `engineering/prompt-02e-final-operational-closure` is behind `main` and is not a substitute for PR #6's actual head.
- Branch names and age are not evidence that a branch is disposable.
- Before cleanup, compare every branch with the final integrated `dev`, inspect open PR dependencies, create and verify annotated backup tags by peeled commit SHA, and retain the inventory as evidence.

## Inventory limitation

This is a point-in-time snapshot of GitHub branch heads. Re-run the inventory immediately before any cleanup because branch heads, open PRs, and protection state may change.