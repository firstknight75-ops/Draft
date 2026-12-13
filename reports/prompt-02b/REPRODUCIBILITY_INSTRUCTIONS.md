# Reproduction

Pin the 02A base to e2f353a510c96b3f1054cf5426446e1d8021e808.
The remote tree is dcb9e479ef6f6b524a5babeac5958e471f1183b4. All 96 Git blob
identities in the corrected v0.9 subtree matched the materialized baseline
before publication. Reports are stored at repository root. Run the commands
from SUPER_SEZAR_BRAIN_v0.9_SECURITY_CORRECTED_NONPROD with local dependencies.

```sh
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=runtime TZ=Asia/Baghdad
python -m unittest discover -s runtime/tests -v
python -m unittest discover -s runtime/tests -p 'test_02b*' -v
for name in runtime workflow_cli cli_learning forecast_cli signed_source_cli representative_integration
do
  python "verification/verify_${name}.py" || exit
done
```

To reproduce 02B-01 on a disposable baseline, copy only
runtime/tests/test_02b_workflow_eligibility.py from the delivery commit into 02A
and run unittest discovery with -p test_02b_workflow_eligibility.py. The strict
draft test fails before the production change. Inputs and SQLite files are
generated in temporary directories. No authentic frozen fixture is replaced.
