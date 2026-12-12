# BRAIN_DECISION_AND_EXPLANATION_VERIFICATION

## Decision path (implemented)

`store.recommend` performs, in one transaction:

1. load and integrity-check the evidence (`evidence()` re-derives the fingerprint);
2. assess sufficiency (`confidence.assess`); refuse if `INSUFFICIENT`;
3. compose the effective policy from the active learning version (`store.policy`) and approved,
   in-force, in-context knowledge (`store.resolve_policy`);
4. fail closed if two approved documents disagree on a policy key;
5. evaluate in exact decimal arithmetic (`engine.evaluate`, `prec=50`);
6. cross-check the registered skill's own result against the exact arithmetic; raise on
   disagreement;
7. persist the full trace with checksum, and journal `recommend` with the knowledge ids.

Steps 1–7 are the ten mandated decision actions in this engine's scope. `execution` is recorded
as `PROHIBITED` in every trace.

### Demonstrated by test

| Claim | Test |
|---|---|
| Knowledge changes the verdict | `test_knowledge_changes_the_decision_and_is_attributed` (HOLD → REPLENISH) |
| The cause is identifiable | same test, `policy_sources["service_level_z"]["knowledge"][0]["doc_id"] == "K-Z"` |
| Sufficiency gates the decision | `test_stale_evidence_blocks_a_recommendation_instead_of_degrading_silently` |
| Exact arithmetic at the boundary | `test_boundary_arithmetic_is_exact` |
| Tampered evidence yields no decision | original `test_evidence_integrity_failure_never_creates_recommendation` |
| Missing permission is refused | original `test_failed_regression_and_missing_permission_preserve_active_policy` |

## Explanation path (implemented, independent)

`engine.explain(trace)` reads only the stored trace. It never re-selects policy and never reads
the database, so it cannot fabricate reasoning that was not part of the decision.

Sections produced (23): issue, recommendation, evidence, evidence_digest, data_sufficiency,
applied_knowledge, policy, base_policy, policy_sources, policy_version, skill, skill_version,
decision_rule, alternatives, selected, rejected, expected_impact, risks, assumptions,
confidence, limitations, required_approvals, execution.

| Claim | Test |
|---|---|
| Every required section present | `test_explanation_covers_every_required_section` |
| Reproducible from the trace alone | `test_explanation_is_reproducible_from_the_recorded_trace` |
| Rejection of the alternative is explicit | `selected != rejected` asserted |

## Historical replay

`store.replay` verifies the trace checksum, refuses on skill drift, re-evaluates from the trace's
own evidence, policy, knowledge and sufficiency, and requires the recomputed trace to hash to the
recorded checksum. A mismatch now reports **which** invariant failed
(trace checksum, skill drift, or replay divergence) instead of the v1 generic message.
