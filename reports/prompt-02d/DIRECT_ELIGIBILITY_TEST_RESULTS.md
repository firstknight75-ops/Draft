# New direct receipts

See logs/focused.log. Five tests passed. Four new matrix PASS rows cover
queued approval after conflict, portfolio conflict-first, and scheduling both
orderings. The recommendation retry test records behavior without giving
credit to additional evidence-state rows. No prior matrix result is erased or
promoted. Initial concurrency fixtures failed because they omitted the
legitimate conflict snapshot: logs/fixture-before.log. The final tests require
exactly that new conflict snapshot and no new planning output.
