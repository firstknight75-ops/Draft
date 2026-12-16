# Acceptance and Promotion Log

This log is the durable record for candidate verification and branch promotion. Each entry is tied to immutable commit SHAs. A commit, merge, or workflow badge alone is not acceptance.

## Status vocabulary

- `PENDING`: candidate awaiting verification.
- `PASS`: all mandatory acceptance criteria satisfied.
- `PASS_WITH_EXCEPTIONS`: accepted only with explicitly documented, non-blocking exceptions and owner approval.
- `FAIL`: one or more blocking criteria failed.
- `NOT_RUN`: evidence has not been executed or is unavailable.

## Initial branch-governance adoption

| Field | Value |
|---|---|
| Record | GOV-001 |
| Policy | 1.0 |
| Development baseline | `576258f9e3e0e49378bf08d91758788bc39eca8b` |
| New `dev` head at creation | `576258f9e3e0e49378bf08d91758788bc39eca8b` |
| New `verify` head at creation | `576258f9e3e0e49378bf08d91758788bc39eca8b` |
| `main` | Unchanged: `e6d463106c75e924ad88af8c89c114707928dad4` |
| Tests / CI | NOT_RUN — no execution authorized in this transition |
| Product acceptance | NOT CLAIMED |
| Branch protection / rulesets | PENDING configuration and verification |
| PR-source enforcement | PENDING |
| Legacy branch cleanup | NOT AUTHORIZED; preserve all branches |

### Known migration work still outstanding

- Open PR #6: `fix/02e-csv-evidence-persistence` → `main`.
- Open PR #7: Prompt 02F recommendation idempotency, stacked on PR #6 branch.
- Open PR #8: Prompt 02G operational route catalog, stacked on PR #7 branch.
- Open PR #9: Prompt 02H recalculation scope integrity, stacked on PR #8 branch.
- Open PR #10: Prompt 02I recalculation ordering closure, stacked on PR #9 branch.
- The Prompt 02F–02I chain diverges from `engineering/uia02-uia03-acceptance`; do not delete or overwrite either line.
- Compare and disposition all other legacy branches before cleanup.

## Candidate record template

Copy this section for each candidate.

### [ACCEPTANCE-ID] — [short title]

| Field | Value |
|---|---|
| Source branch | |
| Candidate SHA | |
| Target branch | |
| Scope / requirements | |
| Verification status | PENDING / PASS / PASS_WITH_EXCEPTIONS / FAIL / NOT_RUN |
| Test/workflow run URLs | |
| Commands and environment | |
| Positive / negative / boundary evidence | |
| Compatibility and migration evidence | |
| Security and tenant-isolation evidence | |
| Known exceptions / blockers | |
| Independent reviewer | |
| Owner decision and date | |
| Resulting promotion SHA | |
| Release tag | |

### Decision

Record the exact disposition, rationale, unresolved risks, and links to the PR and evidence. Never overwrite a previous record; append a new record for every new candidate or re-verification.



## Governance policy promotion PR — final disposition

- PR: [#12 — Adopt repository governance policy v1.0](https://github.com/firstknight75-ops/Draft/pull/12)
- Source: `dev`; target: `verify`.
- Final source head: `88d7a91fd6121d40c8af6d66ed8842bc5f6ac85f`.
- Merged by squash; resulting `verify` merge SHA: `c8c4de805f0724113fbec08f4eb0b3e606658765`.
- Scope: `BRANCHING.md`, `ACCEPTANCE_LOG.md`, and `LEGACY_BRANCH_INVENTORY.md`.
- Disposition: MERGED TO VERIFY. This adopts the governance documents on the verification line only; it does not promote the 518-commit development baseline to `main`.
- Tests / CI: NOT_RUN. No product acceptance or production authorization is claimed.
