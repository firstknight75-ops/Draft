# Concurrency

New 02C receipt: test_portfolio_publication_races_conflict. Publisher reaches
COMMIT after evaluating eligible evidence. A separate connection attempts
BEGIN IMMEDIATE in the actual ingest path while the publisher controls the
write transaction. It has not finished when the publisher releases COMMIT.
The conflict then becomes visible. Two requests for the affected evidence are
rejected, the original persisted snapshot is historically readable, and the
rejects do not change snapshot rows or the audit checkpoint. An unaffected
portfolio request and its content-addressed retry resolve to the same snapshot
and the same checkpoint. See logs/direct.log.

The R1 draft-ordering tests were rerun in both full suites. New evidence
covers portfolio publication-first only. Portfolio conflict-first racing,
other publication operations, approval, execution authorization and
remaining action-specific races are NOT_TESTED by 02C.
