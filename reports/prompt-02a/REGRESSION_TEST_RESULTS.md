# Regression testing

Base `866563af72a207a8ec069f7554f9dc9801ac15bf`. Final source digests are in the manifest. Tested 13 December 2026 with 3.12.16, Linux-6.18.64-x86_64-with-glibc2.41, SQLite 3.53.1. Host preinstalled dependencies: `{"cryptography": "50.0.0", "cffi": "2.1.1", "pycparser": "3.0", "jsonschema": "4.26.0", "attrs": "26.1.0", "jsonschema-specifications": "2025.9.1", "referencing": "0.37.0", "rpds-py": "2026.6.3", "typing_extensions": "4.16.0"}`. This does not assert an isolated locked environment. Final starts (UTC): `2026-12-13T11:28:58Z` and repeat `2026-12-13T11:28:58Z`.

| Run | Command | Result |
|---|---|---|
| Baseline | `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=runtime python -m unittest discover -s runtime/tests -v` | 55 PASS, 0 fail, 0 skip, exit 0, 38.041s |
| Pre-fix independent checks | Same command with `-k test_02a` on baseline plus tests available at that point | 10 pass, 6 deliberate regression failures exposing gaps, exit 1, 41.710s |
| Pre-fix catalog | `PYTHONPATH=runtime python -m unittest runtime.tests.test_governed_evidence -k 02a_catalog -v` | 1 deliberate regression failure, exit 1 |
| Final | Full unit command on delivery runtime | 74 PASS, 0 fail, 0 skip, exit 0, 87.951s |
| Repeat | Identical full command on separate fixture executions | 74 PASS, 0 fail, 0 skip, exit 0, 88.148s |
| Local verification | `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=runtime python verification/<script>.py` | All 6 exit 0 |
| Schema checks | Draft202012Validator.check_schema on each contracts/*.schema.json | All contract files passed |
| API/CLI | Executed programmatic functions and real subprocess CLI in tests | CLI exercised; deployed service API NOT TESTED |

No live external service was invoked. Loopback and local signing/provider fixtures only. Baseline and amended execution output, command identities for each verifier and log digests are retained in TEST_EXECUTION_EVIDENCE.log. Mandatory missing conditions are listed in the CSV; NOT TESTED is not an execution result. No frozen expected assertion was weakened.
