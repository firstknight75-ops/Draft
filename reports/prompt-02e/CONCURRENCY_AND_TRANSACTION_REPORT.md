# Concurrency and transaction results — PARTIAL

With conflict first, approval rejects and the workflow, decision and event
rows remain unchanged. With approval first, the stored receipt replays after
the conflict; a new execution-recording request rejects and the audit
checkpoint remains unchanged. The tests synchronize two real transactions;
SQLite exposes no application transaction IDs on these APIs. The SQLite
trigger test aborts the journal insert after workflow and event writes,
proves both roll back, and tests retry followed by response discard and
connection close/reopen. It is a database reopen, not a separate-process or
network-failure test. The focus logs record the test results.

Planning races from 02D were rerun in the full suite. Execution, outcomes,
learning, queue recovery and external publication failure modes lack new
dedicated 02E race evidence.
