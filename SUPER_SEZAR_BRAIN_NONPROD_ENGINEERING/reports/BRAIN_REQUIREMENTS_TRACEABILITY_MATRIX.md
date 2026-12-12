# BRAIN_REQUIREMENTS_TRACEABILITY_MATRIX

Fifteen frozen capability areas. Status uses only: **PASS**, **PARTIAL**, **BLOCKED**, **OPEN**
(requires authorization), **OUT OF SCOPE** (application integration).

"Demonstrated by" always names an executed test, not a file that exists.

| # | Capability area | Status | Demonstrated by | Remaining gap |
|---|---|---|---|---|
| 1 | Product identity | PASS (definition frozen) | definition unchanged; no new area introduced | none |
| 2 | Target customer | PASS (definition) | no engineering surface | none |
| 3 | Business value proposition | PASS (definition) | no engineering surface | none |
| 4 | Functional scope | PASS | 65 tests across all engines | see rows 5–15 |
| 5 | Company data & integration | PARTIAL | `DataUnderstandingTests` (3), `AuditChainTests` provenance/lineage | no live ERP connector; provenance is operator-declared, unauthenticated |
| 6 | Intelligence architecture | PASS | `DecisionExplanationTests`, `GovernedLearningTests` | — |
| 7 | Confidence & data sufficiency | PASS | `ConfidenceTests` (2); `CORROBORATED` ceiling enforced | VERIFIED unattainable without authenticated provenance (by design) |
| 8 | Decision & case management | PASS | `CaseTests` (3), `CliOperationTests.test_knowledge_case_and_objective_operations_are_reachable` | responsibility assignment uses declared owner, not an HR authority |
| 9 | Management knowledge & organisational intelligence | PASS | `KnowledgeTests` (7), `ConfigValidationTests` | conflict *resolution* is by retirement, not automatic merge (deliberate) |
| 10 | Forecasting & scenario intelligence | PASS | `ForecastTests` (4) | 4 deterministic methods; no seasonal/ML model |
| 11 | Management effectiveness | PARTIAL | `EffectivenessTests` (3) | attribution deliberately not modelled; context evidence must be supplied |
| 12 | External & market intelligence | PARTIAL | `analytics.py` market compare (original 10 tests), `TrustTests` | no external market feed; `trust.py` unmodified and still fail-closed |
| 13 | Governance, configuration, administration | PASS | `AdministrationTests`, `ConfigValidationTests` (4), `AuditChainTests` | — |
| 14 | Executive UX / human-system interaction | OUT OF SCOPE | CLI + JSON contract only | per mandate, no application |
| 15 | Technical architecture, deployment, security, resilience | PARTIAL | `SecurityTests`, `CliContractTests`, `SchemaMigrationTests`, `IsolationTests` | MFA optional-by-provisioning; asymmetric signing OPEN; no two-server rehearsal |

## Mandated capability areas (§5 of the mandate)

| Area | Status | Evidence |
|---|---|---|
| 5.1 Data Understanding | PASS with caveat | explicit MISSING / INVALID / STALE / DUPLICATED / CONFLICTING / UNKNOWN, unknown kind rejected, stale preserved then gated at decision time. Caveat: insufficient rows are returned to the caller and **not persisted as evidence of the gap** |
| 5.2 Analytical Intelligence | PARTIAL | variance and market comparison exist and are exact; trend/root-cause/impact analysis not implemented |
| 5.3 Management Knowledge | PASS | 9 knowledge kinds, versioning, approval, expiry, applicability, conflict detection, provenance |
| 5.4 Skills Engine (EDKSL) | PARTIAL | `.edksl` registry has 2 pure methods, versioning and digest exist; `assert_pure_methods()` and `METHOD_VERSIONS` are **not wired into any loader**, signed skill promotion is OPEN |
| 5.5 Decision Engine | PASS | knowledge + policy compose the decision, all ten required steps representable, `execution: PROHIBITED` enforced |
| 5.6 Explanation Engine | PASS | 23 sections, reproducible from trace, never re-selects policy |
| 5.7 Forecasting & Scenarios | PASS | backtest, MAE/RMSE/bias/MAPE, forecast≠actual enforced by schema |
| 5.8 Evidence & Confidence | PASS | integrity re-derivation, derived confidence, staleness gating |
| 5.9 Cases & Issues | PASS | explicit state machine with append-only history |
| 5.10 Governed Learning | PASS | Tests A–E executed in-process and through the CLI; regression executes the engine; `NO_BEHAVIOURAL_EFFECT` blocks adoption |
| 5.11 Management Effectiveness | PARTIAL | objectives/KPI/outcome implemented; accountability model is declared, not derived |
| 5.12 Market & External | PARTIAL | internal market comparison only; external provider acceptance OPEN |
| 5.13 Governance & Administration | PASS | typed config, audited changes, role checks, health |
| 5.14 Security & Resilience | PARTIAL | token auth, MFA (when enrolled), license, audit chain, backup/recovery tested; MFA mandate, asymmetric signing, two-server rehearsal OPEN |

## Enterprise AI Trust Workspace (§6)

| Requirement | Status | Evidence |
|---|---|---|
| Local encoding before any external call | PASS | `trust.py` unchanged; `TrustWorkspaceTests` in original suite |
| Protected mapping database | PARTIAL | mapping stored in `trust_requests.tokens`; wiped on success/failure, **not** on crash between `sent` and restore |
| Numeric/date fidelity preserved | PASS | original test round-trips 20-digit amounts and `005.80` formatting |
| Every external request through the boundary | PASS | `trust` is the only outbound path; `https_transport` enforces HTTPS, no redirects, no proxy |
| Permission-based restoration | PASS | `ai_operator` required for request and restore |
| Fail-closed | PASS | transport failure and response mismatch both raise; local engine keeps working (original test) |

## Final status separation (§12)

| Dimension | Status |
|---|---|
| 1. Product definition | CLOSED 15/15 |
| 2. Engineering implementation | Substantially complete for the independent runtime; 4 areas PARTIAL |
| 3. Functional verification | 65/65 independent tests pass |
| 4. Intelligence-cycle verification | PASS on replenishment (the only shipped decision engine) |
| 5. Security verification | Partial: unit-verified controls, no independent penetration test |
| 6. Technical acceptance | **PENDING** — see final report |
| 7. Independent isolation acceptance | PASS for the shipped path; no application exists to isolate *from* |
| 8. Governance approvals | 0/4 unchanged |
| 9. Six-level promotion | BLOCKED |
| 10. Production authorization | LOCKED |
