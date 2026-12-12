# 06 — SQLite WAL Schema & Reversible Migration Specification (`0001`–`0009`)

## 1. Migration Chain Integrity
- **Latest Schema Version**: `9` (`0009_brain_completion.sql`)
- **Clean Rollback Verification**: `MigrationRunner.rollback(target_version=0)` executes `0009_brain_completion.down.sql` -> `0001_initial.down.sql`, leaving **only** `{"rc3_schema_migrations"}` (`tests/test_phase1_migrations.py` `4/4 PASS`).

## 2. Tables Added in `0009_brain_completion.sql` (26 Governed Tables)
| Domain | Table Name | Primary Key | Purpose |
|---|---|---|---|
| `D01` | `rc3_datasets` | `(dataset_id, version)` | Immutable versioned datasets, SHA-256 digests, quality scores & lineage |
| `D01` | `rc3_dataset_fields` | `(dataset_id, version, raw_field)` | Canonical field mapping + explicit `UNCLASSIFIED` surfacing |
| `D01` | `rc3_data_quality_issues` | `issue_id` | Structured missingness, outlier, duplicate & type anomalies |
| `D01` | `rc3_entity_relationships` | `rel_id` | Cross-dataset foreign-key integrity & orphan-rate verification |
| `D02` | `rc3_analytical_runs` | `run_id` | Reproducible slice-and-dice, variance, trend & epistemic causality runs |
| `D03` | `rc3_knowledge_conflicts` | `conflict_id` | Contradictory knowledge detection & resolution gate |
| `D04` | `rc3_skill_signatures` | `(skill_id, version)` | Ed25519 detached signatures & public-key fingerprints |
| `D04` | `rc3_skill_permissions` | `skill_id` | Required RBAC capability bindings per skill |
| `D05` | `rc3_decision_evaluations` | `eval_id` | Multi-criteria option scores, rules/skills/knowledge/learning traces |
| `D05` | `rc3_decision_approvals` | `approval_id` | Four-eyes approval/rejection ledger with authenticated `actor_id` |
| `D05` | `rc3_decision_executions` | `handoff_id` | Post-approval external execution handoff & status ledger |
| `D07` | `rc3_forecast_versions` | `(series_key, version)` | Probabilistic P10/P50/P90 intervals & active policy provenance |
| `D07` | `rc3_forecast_scenarios` | `scenario_id` | Multi-shock scenarios, sensitivity elasticities & reconciliation |
| `D07` | `rc3_forecast_monitors` | `monitor_id` | Forecast-vs-actual MAE/RMSE/MAPE & tracking-signal drift monitors |
| `D08` | `rc3_evidence_sources` | `source_id` | Governed internal/external source registry with license terms |
| `D08` | `rc3_evidence_items` | `evidence_id` | Lineage-backed evidence records (`VERIFIED`, `PROVISIONAL`, `CONFLICTING`) |
| `D08` | `rc3_evidence_conflicts` | `conflict_id` | Evidence contradiction records & resolution audit |
| `D09` | `rc3_operational_cases` | `op_case_id` | Prioritized operational cases, state machine & four-eyes closure |
| `D09` | `rc3_case_actions` | `action_id` | Assigned remediation actions, due dates, progress & evidence |
| `D09` | `rc3_case_events` | `event_id` | Immutable case state-transition & verification audit log |
| `D10` | `rc3_learning_analyses` | `analysis_id` | Quantitative outcome gap & root-cause analyses |
| `D10` | `rc3_learning_artifacts` | `proposal_id` | Candidate artifacts & real-engine regression fixture suites |
| `D10` | `rc3_learning_bindings` | `binding_id` | Active/superseded/rolled-back live operational parameter & policy bindings |
| `D10` | `rc3_learning_monitors` | `monitor_id` | Post-adoption KPI drift checks & auto-rollback triggers |
| `D11` | `rc3_objectives` | `objective_id` | Weighted organizational/branch strategic objectives |
| `D11` | `rc3_kpis` | `kpi_id` | Directional KPIs (`higher_better`, `lower_better`, `target_band`) |
| `D11` | `rc3_kpi_measurements` | `measurement_id` | Period expected vs actual values + exogenous market factor % |
| `D11` | `rc3_management_reviews` | `review_id` | Exogenous-adjusted management effectiveness classifications |
| `D12` | `rc3_market_sources` | `source_id` | Licensed market intelligence feeds & expiry dates |
| `D12` | `rc3_market_signals` | `signal_id` | Freshness-validated competitor/macro/regulatory/supply signals |
| `D12` | `rc3_market_indicators` | `obs_id` | Time-series macro/FX/commodity indicator observations |
| `D12` | `rc3_market_assessments` | `assessment_id` | Epistemically separated market briefs (`facts` vs `interpretations` vs `hypotheses`) |
| `D13` | `rc3_org_configs` | `(company, config_key, version)` | Schema-validated, four-eyes approved org configs |
| `D13` | `rc3_approval_workflows` | `workflow_id` | Multi-step role approval workflows with SLA hours |
| `D13` | `rc3_admin_audit_chain` | `seq` | SHA-256 hash-chained administrative & RBAC audit ledger |
| `D14` | `rc3_secret_vault` | `secret_key` | AES-256-GCM encrypted secrets with key version & AAD binding |
| `D14` | `rc3_principals` | `user_id` | Standalone principals with PBKDF2-SHA256 password hashes & roles |
| `D14` | `rc3_sessions` | `session_id` | Hashed standalone `rc3s_` sessions, expiry & `mfa_verified` state |
| `D14` | `rc3_license_activations` | `activation_id` | Verified offline Ed25519 PROD/DR/Maintenance license activations |
| `D14` | `rc3_trust_entities` | `token_id` | AES-256-GCM encrypted entity catalog + HMAC-SHA256 blind index |
| `D14` | `rc3_trust_calls` | `call_id` | Outbound/inbound Trust Workspace invariant & leak inspection log |
| `D14` | `rc3_trust_audit` | `seq` | SHA-256 hash-chained Trust Workspace audit ledger (zero raw names) |
