# Regression and contract validation

Linux x86_64, Python 3.12.16, SQLite 3.53.1. Installed dependency versions in
logs/environment.log. Use PYTHONPATH=runtime and PYTHONDONTWRITEBYTECODE=1 from
the corrected v0.9 runtime subtree.

- Full regressions: python -m unittest discover -s runtime/tests -v (both logs
  include timestamps and exit codes). Same final runtime and tests.
- Focused: python -m unittest discover -s runtime/tests -p 'test_02c*' -v and
  python -m unittest discover -s runtime/tests -k test_recalculation_receipt_requires_same_forecast_horizon -v.
- Verifiers: python verification/verify_<name>.py for runtime, workflow_cli,
  cli_learning, forecast_cli, signed_source_cli and representative_integration.
- Schema metaschema validation: load contracts/*.schema.json and run
  jsonschema.validators.validator_for(schema).check_schema(schema).
  Relevant runtime interactions are exercised by the focused tests and CLIs;
  production external contract integration is NOT_VERIFIED.
