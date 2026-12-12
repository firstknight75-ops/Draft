# BRAIN_KNOWLEDGE_AND_SKILLS_VERIFICATION

## Knowledge library (implemented in v2)

Nine kinds: `RULE, PRINCIPLE, INDUSTRY, BUSINESS_CASE, CASE_STUDY, LESSON,
DECISION_PATTERN, BEST_PRACTICE, FAILURE_PATTERN`.

Only `RULE`, `DECISION_PATTERN` and `BEST_PRACTICE` may carry an executable `effect`
(`{"policy": {...}}`). Attempting to give a `CASE_STUDY` an effect is rejected — test:
`test_non_executable_kind_cannot_carry_an_effect`.

### Governance rules proven by test

| Rule | Test |
|---|---|
| DRAFT never governs a decision | `test_draft_knowledge_never_governs` |
| Approval requires the reviewer role | `test_four_eyes_and_status_transitions` |
| The author cannot approve their own document | `test_owner_cannot_approve_own_knowledge` |
| Applicability is contextual, not universal | `test_applicability_is_contextual_not_universal` (C1/P2 declared, C1/P1 context → not applied) |
| Future-dated and expired documents do not apply | `test_expiry_and_future_dating_are_respected` |
| Two approved versions disagreeing on one policy key fail closed | `test_conflicting_approved_versions_are_detected_and_fail_closed` |
| Conflicting knowledge is reported, not auto-merged | `Knowledge.conflicts()` returns `resolved: false` |
| Provenance is mandatory | `register` rejects empty provenance |

### Content identity

Each document row's `id` is the SHA-256 of its canonical content, so a decision can cite the
exact text it was evaluated against, and a rewrite changes the id.

## Skills engine (partial)

`rc3/edksl/methods.py` is **unmodified**. It provides:

- a closed registry (`METHODS`) of two pure functions;
- `METHOD_VERSIONS` (`reorder_point_v1: 1.0.0`, `import_batch_validation_v1: 1.0.0`);
- `method_digest(name)` — SHA-256 over the function source;
- `assert_pure_methods()` — scans each method's source for banned tokens.

v2 **wires version and digest into the decision trace**: `engine.skill_identity()` records
`skill_version` and `skill_digest`, replay compares them and raises `SKILL_VERSION_DRIFT` on
mismatch (test: `test_replay_detects_changed_engine_and_skill_drift`).

### Not implemented — stated plainly

- `assert_pure_methods()` is **never called** by any loader. It is available, not enforced.
- There is no skill package format, no signed skill, no promotion or rollback of a skill
  version (learning promotion covers policy, not skills).
- A skill is not loaded from outside the module; adding one requires a code change.

Evidence: `grep -rn "assert_pure_methods"` matches only the definition.
