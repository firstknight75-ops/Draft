# BRAIN_FULL_TEST_INVENTORY_AND_RESULTS

## Executed result

```
$ cd runtime
$ PYTHONPATH=$PWD PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -t . -v
Ran 65 tests in 3.223s
OK
```

| Discovered | Scheduled | Executed | Passed | Failed | Errors | Skipped | Blocked | Not executed |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 65 | 65 | 65 | 65 | 0 | 0 | 0 | 1 suite | 0 |

Environment: Linux x86_64, Python 3.11.2, SQLite 3.40.1. Log:
`evidence/completion/test_run.log`. Inventory: `evidence/completion/test_inventory.json`.

## Inventory by module and class

| Module | Tests | Classes |
|---|---:|---|
| `tests.test_phase1_independent_brain` (shipped, unmodified) | 10 | `IndependentBrainTests` |
| `tests.test_brain_completion` (added) | 55 | see below |

`test_brain_completion` breakdown — SchemaMigration 3, AuditChain 2, DataUnderstanding 3,
Confidence 2, Knowledge 7, DecisionExplanation 5, GovernedLearning 3, Forecast 5, Case 3,
Effectiveness 3, Administration 2, ConfigValidation 4, Security 2, CliContract 5,
CliOperation 4, Isolation 2.

## Required categories (§9.2) mapped to reality

| # | Category | Status | Covered by |
|---:|---|---|---|
| 1 | Unit | PASS | all classes |
| 2 | Integration | PASS | `CliOperationTests`, `GovernedLearningTests` |
| 3 | Engine-to-engine | PASS | `DecisionExplanationTests` (knowledge → decision → explanation) |
| 4 | End-to-end | PASS | `CliOperationTests` (subprocess CLI over 20 operations) |
| 5 | Data validation | PASS | `DataUnderstandingTests` |
| 6 | Knowledge retrieval | PASS | `KnowledgeTests` |
| 7 | Skills execution | PARTIAL | skill executed and version-checked; no package loader |
| 8 | Decision | PASS | `DecisionExplanationTests` |
| 9 | Explanation | PASS | `DecisionExplanationTests` |
| 10 | Forecasting | PASS | `ForecastTests` |
| 11 | Learning lifecycle | PASS | `GovernedLearningTests` |
| 12 | Regression | PASS | `GovernedLearningTests` (gate executes the engine) |
| 13 | Rollback | PASS | `GovernedLearningTests` Test D |
| 14 | Historical replay | PASS | Test E, `test_replay_detects_changed_engine_and_skill_drift` |
| 15 | Determinism | PASS | replay produces identical trace; original reproducibility test |
| 16 | Security | PARTIAL | `SecurityTests`, `CliContractTests` |
| 17 | Authorization | PASS | permission tests across all engines |
| 18 | License enforcement | PASS | `SecurityTests`, `CliContractTests` |
| 19 | Trust Workspace | PASS | original suite + `verify_runtime.py` |
| 20 | Migration | PASS | `SchemaMigrationTests` |
| 21 | Backup and recovery | PASS | original `test_backup_restores_decision_history_and_restart` |
| 22 | Fault injection | PASS | trigger-abort test; transport-failure test |
| 23 | Performance | PARTIAL | original 200-decision benchmark only; see below |
| 24 | Package integrity | PASS | `SHA256SUMS` regenerated and verified |
| 25 | Independent runtime | PASS | `IsolationTests` |

## BLOCKED

One suite is **blocked**, not skipped: the 664-test legacy regression. It requires
`SUPER_SEZAR_RC3_PHASE1_2026-12-12_NONPROD_v3.zip` (`2ff5c711…`), absent and unfetchable.
`verification/verify_overlay.sh` exits 2. No dependency is silently omitted; the suite cannot
start.

## Performance, measured honestly

`verification/verify_runtime.py` on this machine reports 200 serial local decisions with a median
of **2.169 ms** and p95 **2.921 ms**, against 0.107 / 0.166 ms recorded on the v1 machine. The
decision path now performs a sufficiency assessment, a knowledge query, policy composition and
exact decimal arithmetic instead of float math, so a real regression in latency is expected and
is reported rather than hidden. Cross-machine comparison is not a like-for-like measurement, no
SLA is asserted, and no optimisation has been attempted.

## Coverage

`evidence/completion/coverage.txt` (branch mode, subprocess patched so the CLI is measured):

| | v1 | v2 |
|---|---:|---:|
| Statements | 538 | 1,444 |
| Line | 80.48 % | **86.08 %** |
| Branch | 59.81 % | **74.38 %** |
| Combined | 75 % | **82 %** |

Weakest modules: `engine.py` 67 %, `trust.py` 70 %, `security.py` 75 %, `cases.py` 77 %.
They are named rather than rounded away.
