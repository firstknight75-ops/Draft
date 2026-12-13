# Consumer eligibility

Provisional inventory: 52/651 applicable combinations PASS; 599 NOT_TESTED;
40 N/A carried forward. Fully completed consumers 0/31. Consumers with a
direct receipt for at least one combination 23/31. Matrix script and its
output are authoritative for these counts. Historical R1: 47/620.

Change to denominator: review_impact was missing from the prior C32 action
inventory. This public method owns its own transaction, role check, replay and
audit effects. Three actions receive 30 provisional evidence-state rows
(A–J each); their applicability remains unresolved, so no exclusions were
assumed. One additional mismatched-horizon row has its own passing receipt.
Four existing NOT_TESTED rows now PASS (C02/A, C02/C, C03/A and C03/D).
The counted denominator is a provisional inventory of applicable and unresolved
combinations, not proof of an exhaustive inventory.

Source review identified the public GovernanceQueue.enqueue and step,
Detection.step, and their distinct dispatch/approval/execution/outcome routes.
The retained R1 matrix references management subactions and does not
exhaustively decompose these adapters and their operation-specific side
effects. Queue dispatch, scheduling, alternatives, outcome and learning
variants and publication-race coverage remain incomplete. The full suite
reruns prior focused tests, but its aggregate success earns no new row credit.
