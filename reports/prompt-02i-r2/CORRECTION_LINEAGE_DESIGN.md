# Effective correction lineage

Resolve each typed evidence slot against effective, recorded, authorized
supersession events in the request's SQLite writer transaction. Keep the
original content ID, paths, individual edge IDs and terminal IDs. The trigger
correction must appear in at least one path, and may be followed by later
supersessions. Reject conflicting/withdrawn terminals, cycles, ambiguity,
cross-company rows and duplicate effective IDs inside a distinct collection.
A many-to-one correction can be represented in different slots, but cannot
collapse two entries into a duplicate in one distinct collection.

Keep the frozen manifest immutable. Re-derive it from the original, impact
and current journal at attestation and receipt, and require exact equality.
A later effective change requires reissuance and fresh generation. Writer
transactions serialize changes; for the same original calculation only its
latest request can attest or record, even across trigger corrections.
Stored successful receipt replays remain historical. Performance sorts its
existing unordered evidence collection; forecast history and composite
collections retain their persisted ordering. Compare all non-evidence fields.
