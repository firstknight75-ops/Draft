# Reproduction

Python 3.12.16 and Git 2.56.1. Execute runtime commands from the package root with `PYTHONPATH=runtime` and `PYTHONDONTWRITEBYTECODE=1`.

- `python -m unittest discover -s runtime/tests -v`
- `python -m unittest discover -s runtime/tests -p 'test_02i*.py' -v`
- `python verification/verify_forecast_cli.py`, `python verification/verify_signed_source_cli.py`, `python verification/verify_workflow_cli.py`
- `python -m unittest discover -s ../reports/prompt-02e/tests -v`
- `python ../reports/prompt-02e/evidence.py --check`
- `sha256sum -c SHA256SUMS`
- From repository root, `python reports/prompt-02g/route_inventory.py --check` and `python -m unittest discover -s reports/prompt-02g/tests -v`
- Extract the unmodified reviewer scripts from the original ZIP into a temporary directory. Run `RUNTIME=/absolute/checkout/package/runtime python -B /temporary/review_harness.py` on a clean export of de29cac and on R2. The optional `--concurrency` invocation was blocked by socket creation in this environment.
- Run `python /temporary/mutation_check.py /absolute/base-checkout` on an export of 014be96. The exact original runner aborts on R2 at M01. The per-selector log applies only original, uniquely matching literal replacements on disposable copies, with the original unittest modules. No replacement definitions were used.
