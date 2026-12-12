# 07 — Domain Completion Engineering Dossier (`D01` through `D14`)

## `D01` — Data Understanding & Semantic Quality Engine (`rc3/data/understanding.py`)
- Canonical entity schemas (`commercial`, `inventory`, `financial`, `procurement`, `customer_order`, `transaction`) with alias synonym resolution.
- Surfaces unmapped columns explicitly as `UNCLASSIFIED` (`unclassified_fields`) — zero silent field drops.
- Computes completeness/validity/uniqueness quality scores, records structured issues, enforces immutable dataset versioning, and validates cross-entity foreign-key orphan rates.

## `D02` — Analytical Intelligence Engine (`rc3/analytics/engine.py`)
- Multi-dimensional slice-and-dice performance aggregation, plan-vs-actual variance bridges, root-cause driver ranking, and risk/opportunity extraction.
- Delegates statistical trend kernels to `brain/python/decision_worker.py` with deterministic fallback.
- Enforces hard epistemic separation: observational series return `CORRELATION_ONLY` (`causal_claim_allowed=False`); `CAUSAL_SUPPORTED` requires an explicit causal design (`rct`, `difference_in_differences`, `matched_cohort`, `instrumental_variable`), adequate sample size, covariate balance, and `VERIFIED`/`PROVISIONAL` study evidence.

## `D03` — Governed Knowledge Library & Rules Hierarchy (`rc3/knowledge/library.py`, `rc3/rules/hierarchy.py`)
- Supports all 10 knowledge kinds (`SOP`, `Policy`, `Playbook`, `Guideline`, `CasePattern`, `GlossaryConcept`, `DecisionTemplate`, `DomainHeuristic`, `ExceptionProtocol`, `RegulatoryDigest`) with contextual scope/jurisdiction/effective-date retrieval and conflict gating.
- Evaluates multi-tier rules (`legal > regulatory > corporate > branch`) with shadow rules and pinned historical rule versions (`pinned_versions={code: ver}`).

## `D04` — EDKSL Pure Skills, Signing & Governance (`rc3/edksl/*`)
- 6 pure deterministic methods (`reorder_point_v1`, `import_batch_validation_v1`, `reorder_point_v2`, `working_capital_cycle_v1`, `margin_bridge_v1`, `supplier_risk_score_v1`) verified free of I/O, network, randomness, or wall-clock calls by `assert_pure_methods()`.
- Ed25519 detached signing (`signing.py`), capability permission enforcement, semantic upgrade compatibility checks, four-eyes promotion, and atomic version rollback.

## `D05` — Structured Decision Engine (`rc3/decision/engine.py`)
- Consumes validated D01 datasets, D02 analytics, D03 rules & knowledge, D04 skills, D08 evidence/confidence, and active D10 `decision_policies` bindings.
- Refuses automatic selection on unresolved mandatory legal rule conflicts; enforces strict separation of `recommendation_status`, `approval_status` (four-eyes required), and `execution_status`.

## `D06` — Independent Explanation Engine (`rc3/decision/explanation.py`)
- Reconstructs a complete 13-section audit & executive explanation pack (`decision_header`, `context_and_scope`, `supporting_evidence`, `knowledge_used`, `skills_executed`, `rules_evaluated`, `considered_alternatives`, `selected_recommendation`, `expected_impact`, `risks`, `assumptions`, `confidence`, `limitations`, `human_approvals_and_lifecycle`) strictly read-only from persisted records without mutating the decision digest, while preserving legacy 4-part L1 explanations.

## `D07` — Probabilistic Forecast, Scenario & Drift Engine (`rc3/forecast/engine.py`)
- Generates Holt-linear, moving-average, and Croston intermittent forecasts with calibrated empirical/parametric P10/P50/P90 intervals, consumes adopted D10 `forecast_policies`, runs multi-shock scenarios & sensitivity elasticities, reconciles hierarchies via MinT-WLS/bottom-up/top-down, and monitors actuals for MAPE/tracking-signal drift.

## `D08` — Evidence & Non-Probabilistic Confidence Engine (`rc3/evidence/engine.py`)
- Rejects unlicensed/unknown sources and unbacked `request_verified=True` claims fail-closed; tracks contradictory evidence in `rc3_evidence_conflicts`, resolves conflicts with rationale, and computes rubric-based confidence (`high`, `medium`, `low`, `insufficient`) without fabricating numeric probabilities.

## `D09` — Operational Case & Issue Management (`rc3/cases/manager.py`)
- Full operational lifecycle (`open -> investigating -> action_planned -> in_progress -> pending_verification -> resolved -> closed`, plus `reopened`), priority scoring, action tracking, fail-closed block on incomplete actions or `CONFLICTING` evidence, and independent four-eyes closure verification.

## `D10` — Operational Governed Learning Engine (`rc3/learning/operational.py`)
- Full 8-stage closed loop (`Outcome -> Root-Cause Analysis -> Proposal -> Real-Engine Sandbox Regression -> Four-Eyes Approval -> Publication -> Live Operational Adoption -> Post-Adoption Drift Monitoring & Auto-Rollback`) plus deterministic historical replay.

## `D11` — Management Effectiveness Engine (`rc3/management/effectiveness.py`)
- Evaluates weighted objective/KPI trees alongside tracked execution discipline and exogenous market factors, distinguishing `MARKET_TAILWIND_MASKING_UNDERPERFORMANCE` from `RESILIENT_EXECUTION_UNDER_HEADWIND` and `HIGH_EFFECTIVENESS`.

## `D12` — Licensed Market Intelligence Engine (`rc3/market/intelligence.py`)
- Enforces active licensed sources, freshness windows, indicator trend computation, and strict epistemic separation between `verified_facts`, `analytical_interpretations`, and `unconfirmed_hypotheses`.

## `D13` — Governance, RBAC, Config, Workflows & Audit (`rc3/governance/admin.py`)
- Fail-closed RBAC + MFA enforcement + tenant isolation, schema-validated versioned org configs with four-eyes approval & rollback, SLA approval workflows, and a SHA-256 hash-chained administrative audit ledger.

## `D14` — Security, Licensing & Enterprise AI Trust Workspace (`rc3/security/*`, `rc3/trust/workspace.py`)
- AES-256-GCM secret vault with key rotation, standalone PBKDF2 + TOTP MFA auth, offline Ed25519 licensing (PROD/DR/Maintenance + `codes.mjs` interop), and local offline multilingual Trust Workspace (`[[TRUST_<TYPE>_<6ALPHA>]]`) with invariant verification and static anti-bypass enforcement.
