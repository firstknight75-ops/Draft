# Dependency traceability

Reproduce: PYTHONPATH=runtime PYTHONDONTWRITEBYTECODE=1 python reports/prompt-02c/benchmark.py
from the materialized runtime root with reports available there.

The fixture creates real inventory evidence and recommendation decisions,
with exactly two decisions dependent on one known root. At 10, 100 and 500
persisted decisions it verifies exact IDs over 21 samples per size. The log
reports total evidence stored, the one source root queried, expected and
discovered edges, expected and detected impacts, missed IDs and median
wall-clock traversal time. The helper inspects persisted objects, not every
stored evidence row; the evidence count is workload size. See logs/benchmark.log.

External application dependencies and transient outputs were not observable
in this fixture. No claim of complete production coverage or end-to-end latency
is made.
