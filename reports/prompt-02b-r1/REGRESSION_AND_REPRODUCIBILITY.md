# Reproduction and evidence

Base `aff4173c914a202a6c1f991ee6048f4f000ff048` and Git tree
`18e0cca5e373f5010243dc8f5c6a2264db3f3ec3`. The local materialization matched
120 remote Git blob hashes (runtime subtree plus 02B evidence). It was clean
before R1 changes. The baseline 82/82 twice and six verifier passes are
historical evidence under `../prompt-02b/`.

Run from the verified corrected v0.9 runtime directory under Linux x86_64,
Python 3.12.16 and SQLite 3.53.1. Use the local project dependencies
(cryptography 50.0.0, jsonschema 4.26.0 for this run). New receipts are generated
against the R1 test sources in the commit containing this report.

```sh
export PYTHONPATH=runtime PYTHONDONTWRITEBYTECODE=1
python -m unittest discover -s runtime/tests -p 'test_02b*_workflow*.py' -v
python -m unittest discover -s runtime/tests -v
python -m unittest discover -s runtime/tests -v
for name in runtime workflow_cli cli_learning forecast_cli signed_source_cli representative_integration
do
  python "verification/verify_$name.py" || exit
done
```

See `focused.log`, `full-1.log`, `full-2.log` and `verify_*.log`. The JSON schema
check used `jsonschema.validators.validator_for(schema).check_schema(schema)`
on every `contracts/*.schema.json`; see `schema-validation.log`.
Run `python reports/prompt-02b-r1/reconcile_matrix.py` from the repository root
to regenerate the two CSVs and produce matrix-derived counts. It requires the
preserved parent matrix under `reports/prompt-02b/`.
