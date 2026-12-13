# Reproduce 02I-R

Run with Python 3.12, dependencies in the existing audit lock, and
PYTHONDONTWRITEBYTECODE=1. Use the corrected v0.9 directory as the working
directory for runtime commands, with PYTHONPATH=runtime. The verifier log
headers record the exact invocations and exit codes.

- python -m unittest discover -s runtime/tests -v
- python -m unittest discover -s runtime/tests -p 'test_02i_r_exact_inputs.py' -v
- Repeat discovery with test_02i_recalculation_ordering.py, test_02h*.py and test_02f*.py.
- python -m unittest discover -s ../reports/prompt-02e/tests -p 'test_*.py' -v
- python verification/verify_forecast_cli.py
- python verification/verify_signed_source_cli.py
- python verification/verify_workflow_cli.py
- sha256sum -c SHA256SUMS
- python ../reports/prompt-02e/evidence.py --check
- From the repository root: python reports/prompt-02g/route_inventory.py --check
- From the repository root: python -m unittest discover -s reports/prompt-02g/tests -p 'test_*.py' -v

To reproduce the red case, copy only the new test file from the delivery
into a disposable worktree at de29cac and select
test_additional_evidence_rejected_without_attestation_or_receipt with -k.
The archived red receipt used the earlier audit reproduction with the
same additional-evidence acceptance criterion. To reproduce the commit
failure, run the new commit-failure test with the baseline db.py on a
disposable copy of the remediation.
