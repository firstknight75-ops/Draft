# v0.8 transition acceptance and UIA status

**Evidence boundary:** VERIFIED in the local executable fixture below applies to the mechanism in the stated row. Acceptance against an independently operated external system is separate.

Exact suite command from the source root:

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=runtime /path/to/venv/bin/python -m unittest discover -s runtime/tests -v
```

The exact local invocation, directory, interpreter and exit are in
[commands.json](commands.json); the result and test names are in
[logs/v08-unittest.log](logs/v08-unittest.log) and
[logs/clean-extraction-unittest.log](logs/clean-extraction-unittest.log).
The following are methods in `runtime/tests/test_general_management_lifecycle.py`:

- **COMM** `test_commercial_performance_from_intake_to_governed_learning`
- **OPS** `test_operational_portfolio_from_allocation_to_governed_learning`
- **CONFLICT** `test_unresolved_conflict_and_altered_source`
- **ORDER** `test_dead_predecessor_blocks_dependent_and_retries_are_bounded`
- **REVISION** `test_rejected_revision_is_preserved_and_new_revision_requires_approval`
- **CONTRACT** `test_schema_rejects_incomplete_execution_receipt`

| Transition | Result | Exact source | Executed test |
|---|---|---|---|
| Intake → analysis → issue, with evidence, site, period, variance, lineage | VERIFIED locally | `runtime/rc3/independent/store.py`, `intelligence.py`, `management.py:Management.open` | COMM and OPS, PASS |
| Conflict from normalized intake to open issue; altered admitted evidence rejected | VERIFIED locally | `runtime/rc3/independent/store.py:Brain._conflict`, `management.py:Management.open` | CONFLICT, PASS |
| Issue → explicit scenario alternatives → stored recommendation and explanation | VERIFIED locally | `runtime/rc3/independent/management.py:Management.propose`, `store.py:Brain.replay`, `__main__.py:invoke` | COMM and OPS, PASS |
| Reviewer approval and owner assignment, rejection and protected revision replacement | VERIFIED locally | `runtime/rc3/independent/management.py:Management.approve/reject/assign` | COMM and REVISION, PASS |
| Approved request reaches a file adapter; acknowledgement, claim and corroboration persist independently | VERIFIED mechanism with fixture; live external truth BLOCKED | `runtime/rc3/independent/execution_adapter.py`, `management.py:Management.request/dispatch/_receive` | COMM and OPS, PASS |
| Invalid signature/hash, wrong authority, same-key observer, premature and duplicate transitions | VERIFIED locally | `runtime/rc3/independent/execution_adapter.py:check_receipt`, `management.py:Management._receive`, `governance_queue.py` | COMM and CONTRACT, PASS |
| Corroboration → observed result → review; insufficient result rejected | VERIFIED locally; result causal attribution open | `runtime/rc3/independent/management.py:Management.measure/close` | COMM and OPS, PASS |
| Closed outcome → reviewed advisory proposal → publication → consumption → rollback and historical replay | VERIFIED advisory track; broader tracks open | `runtime/rc3/independent/management.py:Management.learn/approve_learning/publish_learning/rollback_learning` | COMM and OPS, PASS |
| Durable cross-stage queue, stale revisions, causal failure, deduplication and bounded retry | VERIFIED scoped queue | `runtime/rc3/independent/governance_queue.py` | COMM, ORDER and REVISION, PASS |
| Backup, independent restore and historical linked replay | VERIFIED local SQLite | `runtime/rc3/independent/store.py:Brain.backup/replay`, `schema_v8.sql`, `verification/verify_v4_upgrade.py` | COMM, PASS; see `logs/verify_v7_upgrade.log` and exact archive-pinned command in `commands.json` |

## Updated UIA domain matrix

Statuses describe the overall UIA domain, not the narrower passing transition above.

| Domain | Status | Current evidence and open condition |
|---|---|---|
| D01 Data understanding | PARTIALLY VERIFIED | Original intake and normalization plus conflicted evidence provenance (CONFLICT). Broad schema discovery and ontology remain open. |
| D02 Analysis | PARTIALLY VERIFIED | Financial/performance and bounded portfolio results flow into issues (COMM/OPS); full commercial and causal breadth open. |
| D03 Management knowledge | PARTIALLY VERIFIED | Advisory lessons versioned and consumed after review (COMM/OPS), inherited structured catalogue retained; generalized content governance open. |
| D04 Skills | PARTIALLY VERIFIED | Inherited signed execution and catalogue tests pass in the full logs; generic Skills runtime and lifecycle proposal consumption open. |
| D05 Decision intelligence | PARTIALLY VERIFIED | General scenario, constraints, decision persistence and human approval linked (COMM/OPS/REVISION); timetabled multi-period optimization open. |
| D06 Explanation | PARTIALLY VERIFIED | Existing CLI explains actual general decision from its pinned strategic snapshot (COMM/OPS); confidence and source explanation scope remains limited. |
| D07 Forecasting | PARTIALLY VERIFIED | Existing versioned model forecast/promotion/rollback tests pass in the full logs; full forecasting and scenario coverage open. |
| D08 Evidence | PARTIALLY VERIFIED | Preserved source lineage, decision hash, signed authority, independent corroborator claim with historical key replay (COMM); broader confidence calibration and real provider evidence open. |
| D09 Issues | PARTIALLY VERIFIED | Issues without decisions and linked case closure (COMM/OPS/CONFLICT); automatic event-driven issue opening across domains open. |
| D10 Learning | PARTIALLY VERIFIED | Closed outcome → advisory version with controlled rollback (COMM/OPS); generalized policy/Skill/model changes per case open. |
| D11 Management effectiveness | PARTIALLY VERIFIED | Baseline, target, expectation, observed delta and explicit unknown attribution (COMM/OPS); long-term causal outcomes and dashboards outside slice. |
| D12 Market | PARTIALLY VERIFIED | Existing representative market input verification passes in `logs/verify_signed_source_cli.log`; authorized live sources open. |
| D13 Governance | PARTIALLY VERIFIED | Durable queue, human approvals, revisions, correlation and failure visibility (COMM/ORDER/REVISION); audit anchoring and external reconciliation open. |
| D14 Trust/security | PARTIALLY VERIFIED | Inherited Trust and role tests plus fixture execution signatures (COMM, `logs/verify_representative_integration.log`); live authority, actual egress, hardening and production key management open. |

## Gates A–G

| Gate | Status | Condition |
|---|---|---|
| A | PARTIALLY VERIFIED | v0.7 identity pinned and original untouched. Existing parent RC3 provenance and dependency redistribution evidence remain unresolved. |
| B | PARTIALLY VERIFIED | Proven source lineage and reuse. Global reconciliation across competing implementations remains open. |
| C | PARTIALLY VERIFIED | Versioned JSON contracts validate executed outputs. Formal deployment and all UIA scopes remain unapproved. |
| D | PARTIALLY VERIFIED | Executable evidence for this lifecycle slice and preserved legacy operations. Full component acceptance across layers remains open. |
| E | PARTIALLY VERIFIED | Single update branch, schema 8 and tested local migration and rollback via recovery. General distributed integration open. |
| F | PARTIALLY VERIFIED | Independent package extraction, applicable regression and real subprocess/file exchange fixtures. External truth, second DB and two-host evidence unavailable. |
| G | PARTIALLY VERIFIED | NONPROD source release with SHA-256 manifest. No production approval or signed supply-chain provenance. |

Physical two-host deployment and authorized live ERP/provider acceptance remain **BLOCKED BY EXTERNAL DEPENDENCY** on the test infrastructure and credentials. Multi-period scheduling and the second database adapter remain **NOT IMPLEMENTED** in this branch. Tamper-evident external journal anchoring, platform egress isolation and production assurance are separate open tracks.
