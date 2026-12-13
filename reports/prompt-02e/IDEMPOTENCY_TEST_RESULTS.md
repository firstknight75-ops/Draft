# Idempotency tests

Approval: same key after a committed call replays after reopening the
database, and a different valid action under the same key is rejected.
One approval audit event remains. A journal abort leaves the same key
available for valid retry. Existing draft same-key concurrent protection and
Brain.recommend duplicate-success behavior were rerun in both full suites.
There is no new concurrent same-key approval test or retention proof.
