# SUPER SEZAR BRAIN v0.9 — tested scope and open acceptance

The unit and CLI suites use synthetic information and loopback or filesystem
fixtures. TESTED_LOCAL denotes executed evidence in that scope. No physical
client environment or independently hosted provider was made available.

| ID | Status | Implementation and executed test | Remaining condition |
|---|---|---|---|
| A-01 lifecycle | TESTED_LOCAL | `runtime/rc3/independent/management.py`, `governance_queue.py`; the v0.8 commercial and operational regressions and v0.9 `test_signed_execution_to_measured_branch_outcome`. | Live execution, broader domain suite, suspend/escalate/re-authorize policies. |
| B-01 event detection | TESTED_LOCAL | `detection.py`, `intelligence.py:snapshot`; `test_policy_candidate_detection_replay_escalation_and_review` verifies durable deduplication, correlation, stale revision rejection, permission checks and separate confirmation. | Additional sources, cross-domain causality, automatic dead-letter operational recovery and rearm policy. |
| C-01 measured outcome | TESTED_LOCAL | `measurement.py` and management adapter; `test_period_aggregation_missing_period_and_currency_rejection`, `test_signed_execution_to_measured_branch_outcome`. | Qualitative and revised measures, formal attribution and broader signed-source scenarios. |
| D-01 live execution | BLOCKED_EXTERNAL_DEPENDENCY | Existing file outbox and fixture tests in `test_general_management_lifecycle.py`; no live ERP/provider claim. | Authorized independently operated endpoint, credentials and corroboration. Production execution is locked. |
| E-01 multi-criteria | TESTED_LOCAL | Inherited `intelligence.py:strategic_evaluate` and decision/quality tests in full log. | Full downside/sensitivity/qualitative decision quality extension remains open. |
| F-01 multi-period | TESTED_LOCAL | `scheduling.py:solve`, `test_multiperiod_capacity_dependencies_conflict_and_search_bound`. | Additional opportunity-cost explanation across timed schedules, richer scenarios and production-scale solver verification. |
| G-01 forecast | TESTED_LOCAL | Inherited forecasting and governing tests plus `logs/verify_forecast_cli.log`. | Risk, liquidity, drift and wider forecast uncertainty acceptance. |
| H-01 knowledge and Skills | TESTED_LOCAL | v0.8 advisory publication/rollback and existing separately governed tracks; full legacy suite and `logs/verify_cli_learning.log`. | Learning across arbitrary domain outcomes and comprehensive Skill contracts. |
| I-01 data | TESTED_LOCAL | `data.py:intake`, inherited source-to-issue tests and new quantitative observation records. | Wider profiling, ontology and controlled cross-source reconciliation. |
| J-01 security | TESTED_LOCAL | Auth, evidence, key pins, local Trust fixtures and auditor-only digest checks; `logs/verify_signed_source_cli.log` and full regression log. | Production hardening, egress isolation, encrypted stores, key lifecycle and hybrid licensing acceptance. |
| K-01 audit | TESTED_LOCAL | `audit_integrity.py`, `schema_v9.sql`; `test_audit_checkpoint_signed_prefix_invalid_signature_and_truncation`. | Independent checkpoint retention, managed witness rotation/revocation and signed pre-migration history unavailable. |
| L-01 second database | NOT_IMPLEMENTED | Current runtime remains SQLite; migration/restore tests exercise SQLite. | Actual second persisted backend and physical two-node evidence. |
| M-01 interfaces | TESTED_LOCAL | Versioned CLI enum, measurement and evidence contracts, checks in full suite; operation names are connected to real handlers. | Native HTTP/API and complete contract-negative coverage remain open. |
| N-01 operational status | TESTED_LOCAL | `detection.py:operations_status`; positive/negative assertions in candidate test. | Distributed monitoring, alerts, full dependency readiness, recovery and resource metrics. |

Exact tests and commands appear in the full logs and `command-results.json`.
A changed schema number is the only refreshed inherited test assertion.
Existing v0.8 logs shipped in the source tree are historical records.

## D01–D14 coverage map

| UIA domain | Status | Evidence scope / limitation |
|---|---|---|
| D01 Data understanding | TESTED_LOCAL | I-01; entity observation intake exercised, ontology breadth open. |
| D02 Analysis | TESTED_LOCAL | B-01/F-01; exercised performance and bounded exact search. |
| D03 Management knowledge | TESTED_LOCAL | H-01 inherited advisory publication and rollback; broader representation open. |
| D04 Skills | TESTED_LOCAL | Inherited signed Skill tests; no generalized runtime introduced. |
| D05 Decision intelligence | TESTED_LOCAL | A-01/E-01/F-01; scenario/approval and schedule mechanisms, full decision quality open. |
| D06 Explanation | TESTED_LOCAL | Existing pinned rationale in lifecycle tests; wider explanatory models open. |
| D07 Forecast | TESTED_LOCAL | G-01; no full forecast domain expansion here. |
| D08 Evidence | TESTED_LOCAL | C-01/K-01 and signed-evidence logs; no real external attestation. |
| D09 Issues | TESTED_LOCAL | B-01; reviewed performance candidates, broader detection open. |
| D10 Learning | TESTED_LOCAL | H-01; governed advisory track remains the general lifecycle's feedback path. |
| D11 Management effectiveness | TESTED_LOCAL | C-01; observed quantitative deltas, causal attribution open. |
| D12 Market | TESTED_LOCAL | Signed-source fixture in inherited script; no live endpoint evidence. |
| D13 Governance | TESTED_LOCAL | A-01/B-01/K-01; authority and linked evidence in local tests. |
| D14 Trust and security | TESTED_LOCAL | J-01/K-01; local controls, independent deployment and key management open. |

## Mandate Gates A–G

| Gate | Status | Boundary |
|---|---|---|
| A Baseline and provenance | TESTED_LOCAL | Published v0.8 main content and both ZIPs match. v0.9 Git bundle and signed NONPROD manifest verifiable locally. Public publication blocked; trusted publisher key and prior RC3 ancestry acceptance remain separate. |
| B Core intelligence | TESTED_LOCAL | Exercised bounded implementation in release; full core breadth open. |
| C Complete lifecycle | TESTED_LOCAL | True local CLI lifecycle in commercial/operational/branch fixtures. External execution acceptance blocked. |
| D Security and Trust | TESTED_LOCAL | Audit-chain mechanism, signatures and inherited controls exercised locally. External witness and production hardening open. |
| E Deployment and integration | BLOCKED_EXTERNAL_DEPENDENCY | Physical nodes and independently operated integrations unavailable; second DB adapter also not implemented. |
| F Independent Brain acceptance | TESTED_LOCAL | Fresh installation, extraction, reproducible manifest and migrations locally; independent external review not completed. |
| G Production authorization | BLOCKED_EXTERNAL_DEPENDENCY | Production locked; no production approval, infrastructure or keys. |

The previous UIA gates use their own labels: Source Inventory corresponds to A;
Source Reconciliation and Contracts map to provenance and local test evidence;
Component Approval, Unified Rebuild, Independent Verification and Unified
Release remain open at full scope. The mechanism validation above grants no
component transfer, application integration or production authorization.
