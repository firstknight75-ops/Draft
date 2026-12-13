# Regression receipts

Environment: Linux x86_64 6.18.64, Python 3.12.16, SQLite 3.53.1,
cryptography 50.0.0, jsonschema 4.26.0, jsonschema-specifications 2025.9.1,
referencing 0.37.0, attrs 26.1.0, rpds-py 2026.6.3.
This was the available verification environment, not a locked dependency
reproduction for Gate A. Commands are in REPRODUCIBILITY_INSTRUCTIONS.md.
Fixtures and keys are local. The verification commands do not use a live
external service.

- Baseline: baseline.start and baseline.log record the 02A run of 74 tests.
- Focused tests: focused.log records the eight new passes on the changed sources.
- Red result: workflow-before.log records the expected original strict draft failure.
- Full reruns: regression-1.log and regression-2.log.
- Local tools: the six verify_*.log files include timestamps and exit status.

Both full reruns passed 82/82 with zero failures and skips (100.439 s and
100.356 s). All six local verifiers exited 0.
