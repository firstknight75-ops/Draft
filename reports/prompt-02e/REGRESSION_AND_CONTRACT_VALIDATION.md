# Reproduction

From the corrected v0.9 runtime directory use PYTHONPATH=runtime and
PYTHONDONTWRITEBYTECODE=1. Commands and exits are summarized in
TEST_EXECUTION_LOG.txt; raw results and environment are in logs/.
The two full runs used the same final runtime and tests. The focused horizon
test verifies rejection without an audit write and allows a matching
replacement without changing the prior output.
