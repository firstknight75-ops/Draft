# Prompt 02G — Operational Route Catalog Report

## Disposition

**BOUNDED ROUTE MAP COMPLETE — CI VERIFIED — INDEPENDENT REVIEW REQUIRED**

This work replaces heuristic name matching with an AST-derived map for the declared CLI contract and three literal action registries. It does not claim that every public Python method is an external entry point.

## Route coverage

| Route family | Resolved |
|---|---:|
| CLI schema operations | 55 / 55 |
| Management lifecycle actions | 16 / 16 |
| Decision workflow actions | 8 / 8 |
| Evidence reconciliation transitions | 6 / 6 |
| **Total route records** | **85** |
| Unresolved declared routes | **0** |

The 30 dynamic actions are connected to their actual dispatch chains:

1. **Management:** `management_enqueue` → `GovernanceQueue.enqueue` → persisted governance event → `management_step` → `GovernanceQueue.step` → `_process` → `Management.apply` → registered action method. The catalog records the outer SQLite transaction and the `management_work` savepoint.
2. **Decision workflow:** `workflow_event` → `DecisionWorkflow.apply` → `apply_event` → `_advance`, covering the six transition-registry actions plus `draft` and `supersede`.
3. **Evidence reconciliation:** `evidence_conflict_transition` → `Reconciliation.transition` → state/action transition registry.

Each route records its handler expression, dispatch mechanism, source references, declared role, and the limits of what source inspection proves.

## Verification

GitHub Actions: [Run 28 — 02E Evidence Persistence Validation](https://github.com/firstknight75-ops/Draft/actions/runs/49126911007)

- Route-catalog tests: **5/5 passed**.
- Full runtime regression: **115/115 passed**.
- Deterministic CLI verification scripts: **3/3 passed**.
- CSV persistence regression: **5/5 passed**.
- 02E committed evidence pre-check: **PASS**.
- 02E evidence regeneration and `evidence.py --check`: **PASS**.
- Both 02E CSV artifacts: present and non-empty.
- Package `SHA256SUMS`: **95/95 entries verified**.
- Both CI jobs, including the generated-catalog publication job: **SUCCESS**.

Validated code commit before the generated-artifact publication step: `428cf0a0a516b4abb1fc0ad3d34bb7a4000af057`.

## Scope boundaries

The catalog is complete only for the 55 operations declared by the current CLI schema and the three registries named above. It does **not** establish:

- completeness of all public Python methods, adapters, or runtime entry points;
- handler-level evidence eligibility, side-effect correctness, or authorization beyond the specific guards extracted;
- full concurrency or crash-recovery correctness for every route;
- acceptance of all 02E consumer/condition combinations.

The 02E applicability matrix is unchanged: **59 PASS, 599 NOT_TESTED, 40 N/A** across 658 applicable combinations. Route discovery is not converted into test acceptance.

## Files

- `route_inventory.py` — AST-derived catalog generator and `--check` mode.
- `OPERATIONAL_ROUTE_CATALOG.csv` — 85 deterministic route records.
- `ROUTE_CATALOG_VALIDATION.json` — coverage counts and unresolved-route result.
- `tests/test_route_inventory.py` — regression tests for coverage, dispatch guards, transaction claims, schema drift, and deterministic output.
- `README.md` — reproduction and scope notes.

## Acceptance status

This report does not close Gate A or authorize production. Historical compatibility remains **NOT_TESTED**, Model A two-deployment acceptance remains **NOT_VERIFIED**, and independent review remains **PENDING**.

**Gate A OPEN · Production LOCKED · Prompt 03 BLOCKED**
