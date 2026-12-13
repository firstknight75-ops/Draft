# Reproduction

Use the exact Prompt 02 commit `866563af72a207a8ec069f7554f9dc9801ac15bf` for baseline verification. The amended code is on `engineering/prompt-02a-consumer-guard-verification`. Use the immutable delivery commit linked in the executive response. The runtime root is `SUPER_SEZAR_BRAIN_v0.9_SECURITY_CORRECTED_NONPROD/`.

With Python 3.12 and the package's local requirements available:

```sh
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=runtime
python -m unittest discover -s runtime/tests -v
python -m unittest discover -s runtime/tests -k test_02a -v
for f in verification/verify_runtime.py verification/verify_workflow_cli.py verification/verify_cli_learning.py verification/verify_forecast_cli.py verification/verify_signed_source_cli.py verification/verify_representative_integration.py; do python "$f"; done
```

To reproduce the pre-fix negative run, apply only appended 02A tests to a disposable exact baseline tree, with no production code changes. Use only synthetic or authorized copies. Current verification uses local subprocesses and fixtures, including loopback/local cryptographic tests, without live external providers. Compare artifacts against source manifest and test receipts, not the retained original archive checksum file.
