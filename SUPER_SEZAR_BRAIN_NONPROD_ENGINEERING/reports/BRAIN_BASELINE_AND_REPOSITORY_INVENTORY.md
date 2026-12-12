# BRAIN_BASELINE_AND_REPOSITORY_INVENTORY

## Stage A — what was actually inspected

| Item | Observed value |
|---|---|
| Repository | `firstknight75-ops/Draft`, branch `arena/57a861f3-draft` (base `13cb005`) |
| Repository contents at start | one file: `SUPER_SEZAR_BRAIN_NONPROD_ENGINEERING.zip` (115 KB) |
| Archive contents | 60 files, 1,325 Python LoC, 449,349 bytes |
| Manifest check | `sha256sum -c SHA256SUMS` → **59/59 OK** |
| VCS inside the archive | absent (`"vcs": "absent"`) |
| Independent tests at baseline | 10, all passing (0.266 s) |
| Runtime at baseline | Python 3.11.2, SQLite 3.40.1 |
| Coverage at baseline | 538 statements, 80.48 % line / 59.81 % branch |

Baseline tree hashes were captured to `evidence/baseline_v1/tree_sha256.txt` (40 files) before
any edit, so every change in this artifact is diffable against the shipped state.

## Frozen and authorized components

| Component | State | Evidence |
|---|---|---|
| Original RC3 v3 release (`2ff5c711…`) | **not modified** — not present, not regenerated | no file of that hash exists in the repo |
| `independent/schema.sql` (v1 baseline) | **byte-identical**, hash `7411eead…` | retained as the v1 baseline; all v2 objects in `schema_v2.sql` |
| `tests/test_phase1_independent_brain.py` | **byte-identical**, `b75fc66a…` matches `SHA256SUMS` | 10 original tests pass unmodified |
| `api/`, `access/`, `quality_gate.py`, `decision_worker.py` | **not present in this artifact** | nothing to freeze or unfreeze |
| `rc3/db.py`, `rc3/util.py`, `rc3/edksl/methods.py` | unmodified | hashes unchanged |

**No frozen component was modified, regenerated, or replaced.** A formal authorization
request was not required because no restricted file was touched.

## Component map after completion

| Layer | Modules |
|---|---|
| Data understanding | `data.py` (intake, validation, lineage, duplicate/conflict detection) |
| Evidence and confidence | `confidence.py`, `store.evidence` (integrity re-derivation) |
| Knowledge | `knowledge.py` |
| Skills | `edksl/methods.py` (unmodified, now version-identified by `engine.skill_identity`) |
| Decision | `engine.evaluate`, `store.recommend`, `store.resolve_policy` |
| Explanation | `engine.explain` (independent of the decision path; reads only the trace) |
| Analytics | `analytics.py` (unmodified behaviour) |
| Forecasting | `forecast.py` |
| Cases | `cases.py` |
| Effectiveness | `effectiveness.py` |
| Learning | `store.propose/change/_regress`, `schema.sql` proposals/active_policy |
| Governance | `admin.py`, `audit.py` |
| Security | `security.py`, `__main__.py` |
| Trust | `trust.py` (unmodified fail-closed design) |
| Schema | `schema.sql` (v1) + `schema_v2.sql` + `migrate.py` |
| Contract | `__main__.py` dispatch, `contracts/brain.cli.v1.schema.json` |

## Dependency inventory

Runtime: **Python standard library only**. No third-party import exists in `rc3/`.

Verification-only: `coverage 7.18.0` (installed in an isolated venv for measurement — not a
runtime dependency). The legacy regression additionally lists `numpy 2.3.5`, `scipy 1.17.0`,
`pyomo 6.11.0`, `highspy 1.16.1`, `mha-flow 2.1.0`, `tqdm 4.70.1` in
`verification/legacy_test_requirements.txt`; those are for the **blocked** legacy suite and are
not needed by the independent runtime.

## Environment caveat recorded honestly

The delivered README states Python 3.12. The complete suite in this artifact was executed on
**Python 3.11.2 / SQLite 3.40.1** because that is the interpreter present in this environment.
The code uses no 3.12-only syntax and the `requires-python` floor is 3.11. Python 3.12
re-verification remains TODO and is listed in the known limitations.
