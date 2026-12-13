# Concurrency — PARTIAL

New tests use actual Brain handles and independent SQLite connections on one
database, and wait at SQL trace callbacks. In conflict-first cases the ingest
writer is in its transaction at COMMIT and waits until the publisher attempts
BEGIN IMMEDIATE. Publication then fails eligibility; the committed conflict
receipt is required. For scheduling-publication-first, the planner holds its
write transaction at COMMIT and a separate real ingest call attempts BEGIN
without completing; both commits finish in the serialized order. Subsequent
ineligible publication cannot replace the historically readable result.
The only additional snapshot in conflict-first is the intake's own conflict
snapshot. See logs/focused.log and the test source for synchronization and
assertions. SQLite does not expose application transaction IDs on these APIs;
tests identify each connection by its dedicated caller and trace sequence.

Portfolio publication-first is preserved from 02C and rerun. Decision
approval, outcome recording, publication on other paths, execution authority
and recording, and recovery/failure races remain unverified in 02D. The
sequential queued approval test receives no concurrency credit.
