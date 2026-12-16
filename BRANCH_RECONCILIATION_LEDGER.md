# Historical Branch Reconciliation Ledger — v1

**Repository:** `firstknight75-ops/Draft`  
**Comparison baseline:** `dev` at `8f4b1fb9d6f75afdec7a725d40ba43b59e3ba273`  
**Secondary comparison baseline:** `migration/02e-02i-reconciliation` at `b045d08780070133908d655fce27548813abb3ec`  
**Snapshot:** 2026-12-16 (GitHub API read-back)  
**Audit branch:** `reconciliation/historical-branch-audit-v1`  
**Purpose:** preserve branch-tip fingerprints and record graph-level reconciliation before any branch cleanup.

## 1. Safety and interpretation

- This is a read-only history reconciliation plus a documentation record. No source/runtime file was modified.
- No branch was deleted, renamed, archived, force-updated, or tagged.
- No tests, CI, generators, migrations, or `--check` commands were run or triggered by this audit.
- No PR was merged and neither `main` nor `verify` was changed.
- Branch-tip SHA values below are the fingerprints captured before any cleanup. The audit branch is a new additional branch created from the exact `dev` SHA above; it is not one of the historical branches.
- `ahead` means commits reachable from the compared branch but not from the baseline. `behind` means commits reachable from the baseline but not from the compared branch. A zero ahead count is a graph fact, not proof that a branch's ideas, files, evidence, or decisions were semantically reviewed.
- A branch can have unique commits even when some of its implementation has been re-created or ported elsewhere. Commit ancestry and content equivalence are separate tests.
- GitHub compare responses are the graph-level evidence used for the counts below. Content-level review is marked separately; unreviewed material is not declared redundant.

## 2. Full branch fingerprint register

The repository contained **30 branches before creation of this audit branch**. The table records all 30 original branch tips, including the three permanent branches.

| Branch | Captured head SHA |
|---|---|
| `brain-only/completion` | `b835b44b6d921176b8d7cd06511f8bc46ad7c848` |
| `ci/validate-v16-86d8f67` | `5189b1b99b134f21f5cb6c05d64def27a40e4cd6` |
| `dev` | `8f4b1fb9d6f75afdec7a725d40ba43b59e3ba273` |
| `docs/model-a-architecture` | `f47e88db2d1973b8fcc55435dc7fc0d3cca0e229` |
| `docs/model-a-c02-evidence-reconciliation` | `a0c51d01a349efe3aa3ed86bd06c1ecaa110c515` |
| `docs/model-a-documentation-corrections` | `3bc9f7c6ce2c53da66fdc608f73887428766bc09` |
| `engineering/baseline-v16-repair` | `91eccfa6cf30b4acc9ca1fcb99435e81144ce55b` |
| `engineering/prompt-01-foundation` | `c0ff7e2948e5dbe07612b88ff94eb67aa6ba6f5f` |
| `engineering/prompt-02-governed-evidence` | `e376edfc08b478a04987d593abe952cf5df4c2e0` |
| `engineering/prompt-02a-consumer-guard-verification` | `e2f353a510c96b3f1054cf5426446e1d8021e808` |
| `engineering/prompt-02b-coverage-closure` | `aff4173c914a202a6c1f991ee6048f4f000ff048` |
| `engineering/prompt-02b-r1-reconciliation` | `5428bbb64a68d344229766813e6ad4a0d1694022` |
| `engineering/prompt-02c-eligibility-closure` | `0e0e81281e4ed4f061bd6bc60b2977b178adcfdd` |
| `engineering/prompt-02d-consumer-closure` | `8b163a5afcb6817d768df4d572cce14e045b2556` |
| `engineering/prompt-02e-final-operational-closure` | `49fee150d7ccd939a2cda1070c98cdd62116566b` |
| `engineering/prompt-02f-recommendation-idempotency` | `cf0d97d363c7706d766d6e8f9eae5ec6aa7d3904` |
| `engineering/prompt-02g-operational-route-catalog` | `ed3367e509ad6be2b414286668f1f76db8ab9dd7` |
| `engineering/prompt-02h-recalculation-scope-integrity` | `9942bb993725fc8ff7157453413db1390367ac88` |
| `engineering/prompt-02i-r2-correction-lineage` | `f3f22cf32b953a416071ababa66bf02c9efd38c9` |
| `engineering/prompt-02i-r3-design-and-test-closure` | `e7171c027e4cb3edbd85c3a5e3c0ef06b8f848d4` |
| `engineering/prompt-02i-r-exact-input-integrity` | `014be96dcca9ff5c254948e691f759a11a906139` |
| `engineering/prompt-02i-recalculation-ordering` | `f044e27a99ca956df336a5d94b8a6806d07d4ac1` |
| `engineering/prompt-02i-recalculation-ordering-closure` | `de29cac50d9e4eba819c6841cb695df4397c7425` |
| `engineering/uia02-uia03-acceptance` | `576258f9e3e0e49378bf08d91758788bc39eca8b` |
| `fix/02e-csv-evidence-persistence` | `f82fa133fa4a6b1e090862e58ac6f384632a219f` |
| `governance/repository-operating-model-v1-1` | `edc1f0d7d2e48fb04282195e39c01d0d7489df51` |
| `main` | `d8e8cfbc2ae3a4de7f2c94dffb02df65cf7a0905` |
| `migration/02e-02i-reconciliation` | `b045d08780070133908d655fce27548813abb3ec` |
| `reports/sezar-brain-v0.9` | `e4eba85fac4f7c5812d2805a95ad1133a0fc64c6` |
| `verify` | `fd4db1b72f8c6d5e09ccf21466d6285145255705` |

After this register was captured, the audit branch was created from `dev`; its initial head was therefore `8f4b1fb9d6f75afdec7a725d40ba43b59e3ba273`. Its later documentation commit will have a new SHA and does not alter any fingerprint above.

## 3. Graph comparison against dev and migration branch

Counts are `ahead/behind`. The second count is the comparison of the same branch against the migration branch. Permanent branches are listed in the fingerprint register but excluded from the historical-branch comparison table.

| Historical branch | vs dev | vs migration | Graph-level observation |
|---|---:|---:|---|
| `brain-only/completion` | 0/239 | 0/466 | Current tip is an ancestor of both baselines; no branch-only commits at this tip. |
| `ci/validate-v16-86d8f67` | 1/238 | 1/465 | One unique workflow commit; adds isolated V16 validation workflow. |
| `docs/model-a-architecture` | 1/537 | 1/764 | One unique documentation commit; seven Model A architecture/evidence files. |
| `docs/model-a-c02-evidence-reconciliation` | 4/537 | 4/764 | Four unique commits; adds C02 correction and historical evidence records. |
| `docs/model-a-documentation-corrections` | 2/537 | 2/764 | Two unique commits; overlaps the C02 documentation family but has its own correction set. |
| `engineering/baseline-v16-repair` | 0/235 | 0/462 | Current tip is an ancestor of both baselines. |
| `engineering/prompt-01-foundation` | 0/536 | 0/763 | Current tip is an ancestor of both baselines. |
| `engineering/prompt-02-governed-evidence` | 1/535 | 1/762 | One unique commit; forecast-horizon scope correction, regression test and supporting evidence/docs. |
| `engineering/prompt-02a-consumer-guard-verification` | 0/534 | 0/761 | Ancestor snapshot; no branch-only commits at this tip. |
| `engineering/prompt-02b-coverage-closure` | 0/533 | 0/760 | Ancestor snapshot; no branch-only commits at this tip. |
| `engineering/prompt-02b-r1-reconciliation` | 0/532 | 0/759 | Ancestor snapshot; no branch-only commits at this tip. |
| `engineering/prompt-02c-eligibility-closure` | 0/531 | 0/758 | Ancestor snapshot; no branch-only commits at this tip. |
| `engineering/prompt-02d-consumer-closure` | 0/530 | 0/757 | Ancestor snapshot; no branch-only commits at this tip. |
| `engineering/prompt-02e-final-operational-closure` | 0/529 | 0/756 | Ancestor snapshot; PR #4 is merged; no branch-only commits at this tip. |
| `engineering/prompt-02f-recommendation-idempotency` | 24/524 | 24/751 | 24 unique commits; idempotency implementation, legacy schema-10 migration and tests/docs/evidence. |
| `engineering/prompt-02g-operational-route-catalog` | 41/524 | 41/751 | 41 unique commits; route-catalog source, tests, reports and generated evidence. |
| `engineering/prompt-02h-recalculation-scope-integrity` | 59/524 | 59/751 | 59 unique commits; calculation-scope implementation, tests and report. |
| `engineering/prompt-02i-r-exact-input-integrity` | 65/524 | 65/751 | 65 unique commits; exact-input remediation, adversarial matrix, tests and logs. |
| `engineering/prompt-02i-r2-correction-lineage` | 66/524 | 66/751 | 66 unique commits; multi-correction lineage, mutation evidence, recovery and logs. |
| `engineering/prompt-02i-r3-design-and-test-closure` | 67/524 | 67/751 | 67 unique commits; expanded test design, threat model, compatibility and evidence records. |
| `engineering/prompt-02i-recalculation-ordering` | 69/524 | 69/751 | 69 unique commits; recalculation ordering implementation and report. |
| `engineering/prompt-02i-recalculation-ordering-closure` | 63/524 | 63/751 | 63 unique commits; closure variant with ordering evidence and logs. |
| `engineering/uia02-uia03-acceptance` | 0/5 | 0/232 | Ancestor of both baselines; no branch-only commits at this tip. |
| `fix/02e-csv-evidence-persistence` | 7/524 | 7/751 | Seven unique commits; workflow and 02E repair/evidence artifacts. |
| `governance/repository-operating-model-v1-1` | 7/0 | 7/227 | Seven unique governance-document commits; PR #14 open/draft. |
| `migration/02e-02i-reconciliation` | 227/0 | 0/0 | 227 commits ahead of dev; identical to itself; active migration work branch. |
| `reports/sezar-brain-v0.9` | 1/760 | 1/987 | One unique tip commit deletes five previously published report/archive paths; no added file at current tip. |

## 4. High-priority findings and content review

### 4.1 Migration branch is the current integration candidate, not an archive candidate

Current branch: `migration/02e-02i-reconciliation`  
Head: `b045d08780070133908d655fce27548813abb3ec`  
Base: `dev` at `8f4b1fb9d6f75afdec7a725d40ba43b59e3ba273`  
PR #13: OPEN / DRAFT / unmerged; latest API read-back: 45 changed files, 4,742 additions, 173 deletions, mergeable=true / clean.

The branch's 227 commits are later work than the current dev baseline and include dependency lifecycle corrections and transactional execution-outbox work. It must remain intact pending review and owner decision.

Source/document review confirmed these categories are present on the migration branch:

- Dependency lifecycle: causal predecessor and explicit dependency readiness, terminal mismatch handling, retry validation, tenant-scope checks, and recovery semantics.
- Schema 19: durable execution outbox with immutable request identity/envelope, guarded state transitions, lease fields and published-receipt immutability.
- Outbox recovery: transactional enqueue before filesystem publication, lease reclaim/fencing, recovery after publication-before-acknowledgement crash, retry/status/drain routes, and consumer-side request-ID deduplication requirement.
- Tests for dependency and outbox recovery are authored in the branch history/documents; they are **not run in this audit** and are not accepted test evidence.

The schema-19 document explicitly states at-least-once delivery attempts and idempotent publication, not exactly-once external execution. The consumer's persistent deduplication is a required external boundary. Do not weaken this distinction during integration.

### 4.2 Prompt 02F–02I stacked branches

PRs #6–#10 remain OPEN/DRAFT and form a stacked dependency chain:

- #6 `fix/02e-csv-evidence-persistence` → `main`
- #7 `engineering/prompt-02f-recommendation-idempotency` → #6 branch
- #8 `engineering/prompt-02g-operational-route-catalog` → #7 branch
- #9 `engineering/prompt-02h-recalculation-scope-integrity` → #8 branch
- #10 `engineering/prompt-02i-recalculation-ordering-closure` → #9 branch

Do not merge, close, retarget, rebase, or delete one branch independently while this stack remains unresolved.

The migration branch's existing `reports/branch-migration/RECONCILIATION_STATUS.md` says it ported 02F idempotency into schema 18 because the legacy branch's `schema_v10.sql` collides with the current UIA schema sequence; it also says 02H scope and 02I generation-ordering behavior were ported to the current reconciliation implementation. It further says the old 02G generated CSV/JSON/Markdown outputs were deliberately not copied because they must be generated from the current runtime. This is a useful migration record, but it does not replace independent file-by-file equivalence review.

Disposition:
- Preserve all original branches and PRs as source-history evidence.
- Compare source, tests, specifications, manifests and logs separately before calling any legacy content redundant.
- Do not copy legacy generated outputs or run generators as part of this audit.
- Keep schema 18 and schema 19 histories distinct; do not restore legacy schema-10 numbering into the current chain.

### 4.3 Governed evidence correction branch

The branch `engineering/prompt-02-governed-evidence` has one commit not in dev or migration branch ancestry. Its tip commit `e376edfc08b478a04987d593abe952cf5df4c2e0` adds forecast-horizon equality to recalculation receipt scope and a focused regression test. It also updates the governed-evidence specification, adds an authority matrix and follow-up evidence logs. The migration branch has related reconciliation changes, but semantic equivalence of this exact commit and its evidence bundle has not been proven. Preserve the branch and its supporting `reports/prompt-02/` records until that comparison is completed.

### 4.4 Model A documentation branches

The three `docs/model-a-*` branches share the same historical base and contain overlapping but non-identical report sets. The C02 branch includes correction reports, corrected and historical preservation registers, traceability matrices, missing-evidence records and independent-review decisions. The documentation-corrections branch has its own subset and variants. Do not collapse these as duplicates based on matching filenames; compare file contents and decision chronology first.

### 4.5 Isolated V16 validation workflow

`ci/validate-v16-86d8f67` contains a unique workflow that pins a specific historical commit and checks its parent and working-tree cleanliness before running its validation steps. The workflow is a unique repository artifact. It was not triggered or executed by this audit. Preserve it until the validation record and workflow purpose are reconciled with the current verification policy.

### 4.6 Brain-only completion branch and PR #11 head mismatch

The current branch tip is `b835b44b6d921176b8d7cd06511f8bc46ad7c848`, while closed-unmerged PR #11 records head `ac6cbb7736eb1de3fc729ee9aa10f12cd98cda33`. These are different refs. Both current branch tip and PR #11 head are ancestors of dev in the graph comparisons; the PR head has zero commits ahead of dev. Its recorded commit changes only a SHA256SUMS digest line. No branch-only commit remains at either compared tip, but the ref mismatch must remain documented until the PR/branch record is reconciled. Do not infer product acceptance from PR #11's closure or from ancestry.

### 4.7 v0.9 report branch

The current `reports/sezar-brain-v0.9` tip is a unique deletion commit removing five paths under `reports/super-sezar-brain-v0.9/` (acceptance report, engineering report, and three ZIP artifacts). PR #3 previously merged the report branch at an earlier head. The current tip therefore represents a later deletion, not new product implementation. Preserve the branch fingerprint and confirm that the prior merged artifacts remain retrievable before any future cleanup.

## 5. Preliminary disposition matrix

These are recommendations for a later cleanup decision, **not authorization to clean up now**.

| Branch family | Required disposition now | Candidate later action | Evidence still required |
|---|---|---|---|
| `migration/02e-02i-reconciliation` | KEEP ACTIVE | None until PR #13 is reviewed and owner-approved | Full review of 227 commits, 45 changed files, schema 18/19 and compatibility |
| PR stack #6–#10 | KEEP ALL / STACKED | Archive only after stack is resolved and source/evidence porting is proven | Per-branch unique commit and file-content reconciliation; PR dependency review |
| `engineering/prompt-02-governed-evidence` | KEEP | Possible consolidation after proof | Compare horizon-scope code/test and all reports/logs with migration branch |
| `docs/model-a-*` | KEEP ALL | Consolidate documentation only after decision chronology is reconciled | File-level overlap, historical versions, authoritative correction decisions |
| `ci/validate-v16-86d8f67` | KEEP | Archive workflow branch only after evidence is retained | Workflow purpose, run history, pinned commit provenance |
| `brain-only/completion` | KEEP pending PR record reconciliation | Candidate for archive | Explain current branch vs PR #11 head mismatch; confirm all useful artifacts in dev history |
| `engineering/baseline-v16-repair`, `prompt-01`, `prompt-02a`–`02e`, `uia02-uia03-acceptance` | KEEP fingerprints; no unique commits at current tips | Candidate archive group | Confirm no external references, no unique untracked artifacts, and no unresolved PR dependency |
| `reports/sezar-brain-v0.9` | KEEP | Candidate archive after artifact recovery check | Verify all five deleted paths remain accessible from merged PR #3 / historical commit |
| `governance/repository-operating-model-v1-1` | KEEP / PR #14 OPEN-DRAFT | No cleanup until governance review | PR #14 review and decision; not a product acceptance branch |

## 6. Open reconciliation work

1. Obtain full per-branch commit lists and compare unique commits individually where branches have nonzero ahead counts; preserve commit SHA/message/date and parent lineage.
2. Produce a file-level matrix for every unique branch file: identical, equivalent-but-reimplemented, superseded, conflicting, historical-only, or not yet reviewed.
3. Compare complete file contents for overlapping Model A documents and Prompt 02 evidence bundles.
4. Review migration branch source and tests against each legacy branch at the semantic level, especially schema 18 idempotency, route catalog generation, recalculation scope, exact-input integrity, correction lineage and ordering.
5. Reconcile the latest outbox/dependency work on PR #13 against the currently active development plan; no tests or CI are authorized by this audit.
6. Verify all historical archive/ZIP assets and report files are still retrievable from a retained commit or merged PR before classifying any report branch as disposable.
7. Refresh this register immediately before any future cleanup, because branch heads can move. A cleanup operation must use the then-current SHA, not this snapshot.

## 7. Current PR state at snapshot

| PR | State | Head branch | Base branch | Audit disposition |
|---:|---|---|---|---|
| #14 | OPEN / DRAFT / unmerged | `governance/repository-operating-model-v1-1` | `dev` | Preserve; governance proposal only |
| #13 | OPEN / DRAFT / unmerged | `migration/02e-02i-reconciliation` | `dev` | Preserve; 227 commits ahead; primary integration review |
| #12 | CLOSED / MERGED | `dev` | `verify` | Historical governance promotion; does not imply product acceptance |
| #11 | CLOSED / UNMERGED | `brain-only/completion` (PR head SHA differs from current branch tip) | `main` | Preserve PR/branch history until ref mismatch is reconciled |
| #10–#6 | OPEN / DRAFT / unmerged | Prompt 02I through 02E stack | Stacked bases ending at `main` | Preserve entire stack |
| #5 | CLOSED / MERGED | `fix/02e-csv-evidence-persistence` | `main` | Historical merged ancestor; current branch has seven later unique commits |
| #4 | CLOSED / MERGED | `engineering/prompt-02e-final-operational-closure` | `main` | Historical merged ancestor |
| #3 | CLOSED / MERGED | `reports/sezar-brain-v0.9` (earlier head) | `main` | Prior report artifacts merged; later branch tip deletes five paths |
| #2 | CLOSED / MERGED | `reports/sezar-brain-v0.9` (earlier head) | `main` | Historical report publication |
| #1 | CLOSED / MERGED | `arena/a9335c70-draft` | `main` | Historical RC4 archive PR |

## 8. Acceptance boundary

This ledger is a **preliminary graph-level reconciliation and preservation record**. It is not a complete semantic reconciliation of every unique commit, does not certify all files or historical archives as preserved, and does not authorize branch deletion, archive, merge, release, or production use.

Tests: NOT RUN. CI: NOT RUN. Generators: NOT RUN. Migrations: NOT RUN. Independent acceptance: NOT PERFORMED.
