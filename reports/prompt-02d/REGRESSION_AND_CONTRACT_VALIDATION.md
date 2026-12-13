# Regression, schemas and reproducibility

Run from the corrected v0.9 subtree. Commands were executed on the same final
runtime code and tests for both full runs. See logs/environment.log.

- PYTHONPATH=runtime PYTHONDONTWRITEBYTECODE=1 python -m unittest discover -s runtime/tests -k test_02d -v
- PYTHONPATH=runtime PYTHONDONTWRITEBYTECODE=1 python -m unittest discover -s runtime/tests -v (twice)
- PYTHONPATH=runtime PYTHONDONTWRITEBYTECODE=1 python verification/verify_<name>.py for runtime, workflow_cli, cli_learning, forecast_cli, signed_source_cli, representative_integration
- Validate each contracts/*.schema.json through jsonschema.validators.validator_for(schema).check_schema(schema).
- From repository root, python reports/prompt-02d/matrix.py --check. To regenerate, use --generate; without flags it reads the final CSV. To recreate the entry-point source index, run inventory.py from the materialized runtime root with the reports directory available there.

See raw focused, full, verifier and schema logs. The real CLI fixture
validates GovernanceCommand and GovernanceEvent against the existing schema.
External production API contract validation is not established.
