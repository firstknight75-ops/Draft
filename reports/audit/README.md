# SUPER SEZAR BRAIN v0.9 — NONPROD engineering result

**Local engineering regression passed. Full product completion, independent acceptance and production readiness are not established.** The local inventory, credit and management paths can proceed to independent review with the limitations below. Do not treat this as clearance of master gates A–G, an approved release, or evidence of live integration.

## What changed

`initial.md` records the starting assessment; `assessment.md` contains the requirement matrix, architecture, integrity and security findings, defect register continuation and limits. `application-changes.tsv` lists every application file changed since the assigned baseline. `application-commits.txt` records their history. Additional files are confined to this audit directory. `heads`, `divergence`, `inventory`, `baseline-files.tsv`, `interfaces.txt` and `database.txt` record provenance, scope and interface inventory.

The starting commit was 7188913dfff8f46ccea22638438c4fbc016d7fa1 on arena/86a561cd-draft. Fast-forward to verified remote D06 613da77de388a2a0b90269c5bbc04bef01969821 recovered the exact eight-commit descendant series without modifying main or the source branch. D06 files 1/2/5 existed; the old schema and two additional tests were not retrievable. Their replacements are new engineering artifacts, not historical originals. Original D06 tests treated limitations as assumptions; the corrected assertions require separation. No frozen architecture decision was changed.

|Commit|Correction IDs / verification|
|---|---|
|613da77 and preceding seven commits|A5 CLI and D08 recovery, starting D06 artifacts|
|dc0f708|A1–3, A8; recorded trace checks, local explanation, reconstructed schema and actual CLI persistence comparison, parity and dependency declaration|
|df84af4|A6–7, A9–12; reconciliation, events, deterministic zero formatting, diagnostics, migration and analytical fixtures|
|a04b8ea|A9, A13; signed outcome and portfolio verification paths and README|
|ab60023|A4, A14; trigger rejection diagnostic and tracked package manifest|
|82293d8|A15–16; CLI lineage and terminal queue assertions, refreshed manifest|

The final application tree tested is `82293d8d72d8ca85aacf068087d04d422d4350c1`. The following report-only commit adds this evidence without changing the application. Use `git log -1` and `git ls-remote --heads origin arena/86a561cd-draft` to compare the delivery ref; the remote confirmation is reported separately after push.

## Execution ledger

|Run|Exit|Observed result|
|---|---:|---|
|Initial `sha256sum -c SHA256SUMS`|nonzero|17 mismatched baseline entries; manifest also omitted tracked paths|
|Initial `python -m unittest tests.test_d08_confidence` with host SQLite|nonzero|7 run, 2 initialization errors, unsafe json_extract; on test library 7 passed|
|`python -m unittest tests.test_cli_contract tests.test_d08_confidence tests.test_d06_explanation` on recovered source|1|26 run, 1 parity failure (11 omitted .get routes)|
|`python -m unittest discover -s tests -v` exploratory|stopped|Superseded while in lifecycle tests after stale fixtures and lineage failures. Not counted as a completed run|
|Early diagnostic slices|1|One incorrect glob selected 3 import errors; an early non-lifecycle invocation lacked runtime/tests on PYTHONPATH (325 run, 16 failures, 21 errors including loader/subtest errors). After setup and fixes: 87 run, 3 failures/2 errors; 164 run, 3 failures/1 error. Corrected event slice 55/55; corrected non-lifecycle 360/360, then 361/361 with independent forecast reference|
|Initial split management pass|0 / 1|21 OK and 21 with 2 failures/1 error (A14–16). 3/3 focused rechecks passed. No tests excluded from final discovery|
|**Final `bash reports/audit/regression.sh`**|**0**|**403 discovered, 403 passed, 0 failed/errors/skips/blocked**. Two disjoint groups: 202 in 863.144 s and 201 in 1113.413 s. See regression-0.txt and regression-1.txt for individual results|
|`python -m unittest -v verification.test_release_security`|0|22 additional tests, 22 passed, 0 failed/skipped; release-security.txt. Same application code as final run; last changes only to tests and checksums|
|Standalone verification commands below|0 each|Seven successful scripts; see verifiers.txt. Workflow initially exited 1 on incomplete strategy linkage and then noncanonical UTC; corrected and rerun successfully|
|`python verification/check_cli_contract.py`, schema checks, `pip check`, `sha256sum -c SHA256SUMS`, `git diff --check 7188913 HEAD`|0 each|120 routed names, 7 valid schema documents, no broken installed requirements, exact package coverage of 167 files other than the manifest, clean diff|

Counts exclude reruns, schema documents, benchmarks and scripts from unittest totals. The in-scope discovery and security suites total **425** passing tests. This is not a count of independently accepted requirements. Prior release ZIP upgrade rehearsal was not run: the pinned V4/V6/V7/V8 archives required by verify_v4_upgrade.py were not identified. Approximate prior DDL tests do not substitute for those artifacts. No unavailable external system is included in the pass count.

## Reproduction

Linux x86_64 CPython 3.11.2. Host SQLite 3.40.1 incompatible. A 3.12-only hash lock rejected the cp311 cffi artifact, and `uv python install 3.12` failed during TLS connection to the release host. No lock hashes or trusted-schema settings changed. Isolated alternative used pinned runtime versions and jsonschema 4.26.0, not the approved 3.12 artifact set. Additional resolved dependencies: attrs 26.1.0, jsonschema-specifications 2025.9.1, referencing 0.37.0, rpds-py 2026.9.1, typing_extensions 4.16.0. Reproduction equivalent with fresh temporary paths (original venv /tmp/v and library /tmp/sql):

```bash
set -e
root=$PWD
pkg=$root/SUPER_SEZAR_BRAIN_v0.9_SECURITY_CORRECTED_NONPROD
tmp=$(mktemp -d)
python3 -m venv "$tmp/v"
export PATH="$tmp/v/bin:$PATH"
python -m pip install -r "$pkg/requirements.lock.txt"
mkdir "$tmp/sql"
(cd "$tmp/sql"; npm pack better-sqlite3@13.2.0 --silent | xargs -n1 tar xf
 gcc -shared -fPIC -DSQLITE_ENABLE_FTS5 -DSQLITE_ENABLE_COLUMN_METADATA package/deps/sqlite3/sqlite3.c -o libsqlite3.so.0 -lm)
export LD_LIBRARY_PATH="$tmp/sql"
python -c 'import sqlite3; print(sqlite3.sqlite_version)' # observed 3.54.1
pip check
bash reports/audit/regression.sh
cd "$pkg"
export PYTHONPATH="$pkg:$pkg/runtime"
sha256sum -c SHA256SUMS
python verification/check_cli_contract.py
python - <<'PY'
from pathlib import Path
import json, subprocess
from jsonschema import Draft202012Validator
for path in Path('contracts').glob('*.schema.json'):
    Draft202012Validator.check_schema(json.loads(path.read_text()))
assert set(subprocess.check_output(['git','ls-files'], text=True).splitlines())-{'SHA256SUMS'} == {s.split(None,1)[1] for s in Path('SHA256SUMS').read_text().splitlines()}
PY
python -m unittest -v verification.test_release_security
for f in verification/verify_{runtime,forecast_cli,cli_learning,signed_source_cli,representative_integration,management_effectiveness_cli,workflow_cli}.py; do python "$f"; done
```

The local SQLite build is a lab dependency, not a deployment recommendation. No customer data or production services were used. Remaining work includes a supported-environment repeat, external source and release provenance, second database adapter proof, broader product requirements review, independent threat/dependency assessment, authorized provider exercises and operational acceptance. No application-wide claim of zero remaining high-severity defects is justified by these tests.
