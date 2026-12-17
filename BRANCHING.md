# Repository Branching and Change-Control Policy

**Status:** Adopted as the repository operating policy  
**Repository:** `firstknight75-ops/Draft`  
**Policy version:** 1.0  
**Effective baseline:** `576258f9e3e0e49378bf08d91758788bc39eca8b`  
**Scope:** NONPROD engineering and acceptance only. This policy does not authorize production deployment.

## 1. Permanent branch roles

| Branch | Role | Permitted changes | Prohibited |
|---|---|---|---|
| `dev` | Active integration and development branch | Feature/fix/documentation changes through reviewed PRs; integration of approved work | Direct pushes as normal practice; production release |
| `verify` | Independent verification and acceptance candidate | Promotion from `dev` only; acceptance evidence and verification outcomes | Feature development, source edits to repair a candidate, promotion from legacy/topic branches |
| `main` | Accepted stable baseline | Promotion from `verify` only, after explicit owner approval and recorded acceptance | Direct pushes, unaccepted work, automatic production release |

Short-lived work branches must be created from the current `dev`, named descriptively (for example `feature/<topic>` or `fix/<topic>`), and merged to `dev` by pull request. The only normal promotion path is:

`work branch → dev → verify → main`

No direct `work branch → verify` or `work branch → main` promotion is permitted.

## 2. Development rules

1. One change objective per pull request wherever practical.
2. Every PR states scope, affected contracts/modules, compatibility impact, data/schema migration impact, security implications, and evidence required.
3. Do not mix unrelated refactors with behavior changes.
4. Preserve deterministic behavior, explicit units/time semantics, tenant boundaries, authorization, audit lineage, and backward compatibility.
5. Schema and persisted-data changes require migration, rollback/recovery notes, and old-record compatibility coverage.
6. Update the integrity manifest only after the complete intended file set is settled; never use a manifest refresh to conceal unexplained changes.
7. Tests may be authored with the change. Test execution and CI runs must be explicitly authorized by the owner until the owner changes that instruction.
8. A source change is not considered verified merely because it was committed or documented.

## 3. Verification and acceptance rules

1. `verify` accepts promotion PRs from `dev` only.
2. The verification candidate is identified by immutable commit SHA; do not verify a moving branch head.
3. Verification is independent of implementation. Findings are returned to `dev`; fixes are made there and a new candidate is promoted.
4. Acceptance covers, where applicable:
   - specification and requirement traceability;
   - positive, negative, boundary, malformed-input and adversarial cases;
   - deterministic calculations, units, value basis and temporal semantics;
   - conflict, dependency, resource and opportunity-cost behavior;
   - tenant isolation, roles, permissions, trust boundaries and audit records;
   - migrations, legacy records, replay/idempotency and backward compatibility;
   - the full decision → responsibility → execution → outcome → learning lifecycle;
   - security, packaging, deployment and integrity evidence.
5. A passing test suite is necessary where specified, but is not by itself product acceptance.
6. Each candidate receives an Acceptance Record in `ACCEPTANCE_LOG.md`, including candidate SHA, scope, evidence links, exact commands/workflow runs, results, exceptions, reviewer, and disposition.
7. Status values are restricted to `PENDING`, `PASS`, `PASS_WITH_EXCEPTIONS`, `FAIL`, or `NOT_RUN`. Never translate `NOT_RUN` into `PASS`.

## 4. Promotion to main

Promotion from `verify` to `main` requires all of the following:
- a fixed candidate SHA and a completed Acceptance Record;
- all mandatory checks successful for that candidate;
- no unresolved blocking findings;
- explicit owner approval recorded in the PR/Acceptance Record;
- a review of the exact diff against current `main`;
- a release note and a versioned, immutable release tag after promotion.

No automatic deployment is authorized by this policy. `main` is an accepted source baseline, not permission to deploy to a customer environment.

## 5. Merge strategy and branch enforcement

- Use pull requests for all promotions.
- Prefer squash merges for focused work PRs; preserve the source PR and its evidence.
- Enable linear history where supported.
- Do not describe linear-history enforcement as fast-forward-only: GitHub's linear-history rule is not equivalent to a strict fast-forward-only server policy.
- Required checks must use stable job names and must test the exact PR candidate.
- PR-source restrictions (`dev → verify`, `verify → main`) must be enforced by repository rules or a dedicated validation workflow, not merely by convention.
- Branch protection/rulesets must require PRs, prevent force pushes and deletion, and require the configured checks/reviews. Enforcement is **pending configuration and read-back verification**; this document does not claim it is already active.

## 6. Legacy branch preservation and migration

Legacy branches are frozen as historical evidence during transition. Do not delete, rename, force-update, or archive them until:
1. all open PRs and stacked dependencies are inventoried;
2. each unique commit and material file change is mapped to the new development line;
3. required commits are integrated through reviewed PRs or explicitly dispositioned;
4. exact commit SHAs are protected by verified annotated tags or another immutable backup;
5. the new branches are independently checked against the migration inventory;
6. the owner approves the cleanup batch.

A branch that is behind `main`, diverged, or part of a stacked PR chain is not safe to delete based only on its age or name.

## 7. Public repository security

The repository is currently public. Before any new push or release, review the diff for credentials, tokens, private customer data, personal data, internal endpoints, deployment secrets, and licensed third-party material. Use secret scanning and rotate any exposed credential immediately. Do not place customer production data in fixtures or evidence artifacts.

Repository visibility is unchanged by this policy. Any change from Public to Private requires a separate owner decision.

## 8. Current transition snapshot

The new `dev` and `verify` branches were created from the same commit:
`576258f9e3e0e49378bf08d91758788bc39eca8b`.

That commit is the head of `engineering/uia02-uia03-acceptance` and is 518 commits ahead of `main`. It is 230 commits ahead of `engineering/baseline-v16-repair`.

**Important migration exception:** the open Prompt 02F–02I chain is on a separate, diverged line. PRs #6–#10 are open and stacked; the latest Prompt 02I branch is not an ancestor of this baseline. Those changes have not been silently merged into `dev` and remain preserved on their original branches. Their selected feature-level reconciliation is being handled separately in Draft PR #13 (`migration/02e-02i-reconciliation` → `dev`). PR #13 is a port onto the current UIA base, not a merge of the legacy stacked history; it remains unmerged and unaccepted. Prompt 02E generated artifacts and the old 02E workflow are not yet reconciled. No legacy cleanup is authorized.

At adoption time:
- `main` remains unchanged.
- No legacy branch is deleted or renamed.
- No tests or CI workflows are run by this policy adoption.
- Branch protection and PR-source enforcement remain pending until configured and verified.
- `verify` initially mirrors the development baseline; it is not yet an accepted release.

## 9. Change to this policy

Changes to branch roles, promotion direction, acceptance criteria, or release authority require explicit owner approval and a recorded policy revision. Operational details may be clarified without weakening these controls.


## 10. Current migration work (2026-12-16)

- Draft PR #13: `migration/02e-02i-reconciliation` → `dev`; current head `2ded29d1ce89db6df33002bcea9ef3e42c760c75`.
- The PR ports selected 02F, 02G, 02H and 02I source-level work onto the current `dev` base. It does not import the legacy branch ancestry.
- 02E source generator and historical evidence remain subject to current-source reconciliation; no regenerated current-source CSV output is claimed.
- PR #13 is OPEN / DRAFT. Its source is 25 commits ahead and 0 behind `dev` at `8f4b1fb9d6f75afdec7a725d40ba43b59e3ba273` at the latest read-back.
- Tests and CI remain NOT RUN. The owner’s explicit test-execution restriction remains in force.
