# Regression and compatibility

Use the package runtime directory, Python 3.12 and `python -B -m unittest discover -s tests -v` for the full regression. The exact focused command is `python -B -m unittest discover -s tests -p 'test_02i*.py' -v`. R3 tests are named in the existing 02I ordering module. CI installs dependencies from verification/audit-test-requirements.lock.txt. The local interpreter was Python 3.12.16.

Outside the runtime directory, run `python -B reports/prompt-02g/route_inventory.py --check` and `python -B -m unittest discover -s reports/prompt-02g/tests -v` from the repository root. From the package root run `python -B ../reports/prompt-02e/evidence.py --check`, `python -B -m unittest discover -s ../reports/prompt-02e/tests -v`, `sha256sum -c SHA256SUMS` and each of `verification/verify_forecast_cli.py`, `verification/verify_signed_source_cli.py`, `verification/verify_workflow_cli.py` using Python. Raw logs are indexed below.

Historical 02i_r_exact_inputs.log records the command and eight named successful tests, followed by a footer saying seven. The contemporaneous adversarial-final.log contains eight lines and a footer of eight. The current exact-input-only discovery run executed eight. The contradictory footer is proven; its cause and whether an earlier log predates an added test are not established.

NOT_TESTED — AUTHENTIC HISTORICAL FIXTURE UNAVAILABLE. The public strategy scenario seeds a synthetic earlier-admission precondition. The schema remains at 10 and no migration was added.

Final local runtime: 135 passed in 59.722s, exit 0. Final focused: 17 passed, exit 0. Exact-input-only recount: 8 passed, exit 0. Route tests: 5 passed. CSV persistence tests: 5 passed. All three CLI verifiers, both committed catalog checks and all 100 package manifest checks passed. The preceding 134-test run is preserved separately as intermediate evidence.
