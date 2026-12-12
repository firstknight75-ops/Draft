# 08 — Operational Learning Proof (`D10` Real Engine Consumption & Historical Replay)

All 5 mandatory operational learning scenarios are verified with zero mocks in `tests/test_phase1_d10_operational_learning.py` (`4/4 test methods covering Scenarios 1–5, 100% PASS`):

1. **Scenario 1 — Decision Policy Adoption & Live Consumption**:
   - Baseline `DecisionEngine.evaluate_and_recommend` selects `"aggressive_credit"` under default risk penalty (`1.0`).
   - Adverse realized outcome triggers root-cause analysis, proposal of `decision_policies:credit_policy` (`risk_penalty_multiplier: 2.8`), real engine regression inside an isolated SQLite backup clone, independent reviewer approval, publication, and adoption into `rc3_learning_bindings`.
   - Subsequent `DecisionEngine.evaluate_and_recommend` on the identical operational input consumes the adopted policy and selects `"secured_credit"`.
2. **Scenario 2 — Rule Promotion & Live Hierarchy Consumption**:
   - Governed learning promotes corporate rule `CORP-MARGIN-FLOOR` (`min_margin_pct >= 18%`) through real `RuleHierarchy` sandbox regression and adoption; subsequent `RuleHierarchy.evaluate` enforces the newly adopted rule.
3. **Scenario 3 — Skill Promotion, Post-Adoption Monitoring & Automatic Rollback**:
   - Promotes `SKL-DI-0001` from `1.0.0` to `1.1.0` after `SkillExecutor` regression passes; `monitor_publication` detects adverse post-adoption KPI drift (`18.0% > max_adverse_drift_pct 10.0%`) and automatically executes atomic rollback restoring `SKL-DI-0001@1.0.0` as the active version.
4. **Scenario 4 — Failed-Regression Blocking & Valid Forecast Policy Consumption**:
   - A candidate forecast policy whose fixture expectation fails inside `ForecastScenarioEngine` transitions to `regression_failed` and is **refused** approval/publication (`LearningError`).
   - A valid `forecast_policies:holt_damping` policy passes real `ForecastScenarioEngine` regression, is adopted, and measurably alters subsequent `generate_forecast` outputs with recorded provenance.
5. **Scenario 5 — Historical Reproducibility Without History Mutation**:
   - Calling `replay_historical_decision(d_before["decision_id"])` **after** the new credit policy is adopted replays `d_before` in an isolated snapshot using its pinned rule/knowledge/learning versions, reproduces `"aggressive_credit"` (`algorithmic_reproducibility_ok=True`, `explanation_replay_ok=True`), and proves `history_unmutated=True` (`stored_record_digest == post_check_record_digest`).
