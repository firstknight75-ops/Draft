# Portfolio and scheduling

Portfolio.evaluate: prior publication-first receipt is preserved; 02D
verifies conflict-first. Scheduling.evaluate: 02D verifies both orderings.
In each conflict-first test, the prior snapshot is still readable, only the
expected conflict intake snapshot is added, two affected requests fail, and
an unrelated request succeeds and deduplicates. Scheduling publication-first
preserves the committed snapshot and rejects the next affected request.
No separate rescheduling, cancellation or external publication API was
verified.
