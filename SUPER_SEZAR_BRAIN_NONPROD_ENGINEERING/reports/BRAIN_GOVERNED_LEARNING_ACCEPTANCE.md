# BRAIN_GOVERNED_LEARNING_ACCEPTANCE

## Lifecycle as implemented

`Outcome → proposal → review → approve → publish → adopt (regression executes) → monitor → rollback`

State machine in `store.change`: `PROPOSED → REVIEWED → APPROVED → PUBLISHED → ADOPTED →
ROLLED_BACK`, with `REGRESSION_FAILED` and `NO_BEHAVIOURAL_EFFECT` as terminal non-adopting
states. Every transition is journalled in the hash chain.

## Tests A–E (executed)

`tests.test_brain_completion.GovernedLearningTests.test_full_lifecycle_A_to_E`

| Test | Action | Observed |
|---|---|---|
| A | `recommend` on evidencing `on_hand=25`, default policy (z=0, review=0) | `HOLD`, reorder point 20 |
| B | propose z=2, review=1 from a real outcome; review/approve/publish/adopt | state `ADOPTED`; same evidence now `REPLENISH`; trace `policy_version` = proposal id |
| C | recommend on unrelated control evidence (P2, on_hand=100) | `HOLD` — unrelated behaviour unchanged |
| D | `rollback` | same evidence returns to `HOLD`; replay of the original decision reproduces the original trace |
| E | `replay` A's decision after learning and rollback | identical trace, original `policy_version` — history not rewritten |

The test additionally asserts that the gate reports **which case changed**:
`changed[0] == {evidence_id: <focus>, before: HOLD, after: REPLENISH}`.

## The gate cannot be satisfied by documentation

`store._regress` executes `evaluate()` twice per case — once under the baseline policy and once
under the candidate — and returns `discriminating: bool`. `change()` refuses adoption with
`NO_BEHAVIOURAL_EFFECT` when every case is unchanged, even if every declared expectation is
met. Test: `test_gate_rejects_a_nondiscriminating_proposal` submits a policy identical to the
active one and observes the state `NO_BEHAVIOURAL_EFFECT` with the active policy untouched.

## Attribution

The proposal artifact records `origin_knowledge` (the knowledge ids in force when the decision
was made) and `baseline_policy`. The adopted trace records `policy_sources`, naming for each
policy key whether it came from the active learning version or from a specific approved
knowledge document. Test:
`DecisionExplanationTests.test_knowledge_changes_the_decision_and_is_attributed` asserts that
knowledge `K-Z` changes the verdict and is cited in `policy_sources["service_level_z"]["knowledge"]`.

## Fault injection

`test_failed_regression_preserves_active_policy` installs a trigger that aborts the `adopt`
journal entry and asserts that after the failure the proposal state is still `PUBLISHED`, the
active pointer is unchanged, and the recommendation is unchanged. The
`active_policy` pointer and the proposal state are written in one transaction.

## Verified through the CLI as well

`verification/verify_cli_learning.py` repeats the same A–E sequence using only
`python3 -m rc3.independent` subprocesses with per-role tokens, and asserts the same
transitions. It is runnable at any time and prints a JSON summary.
