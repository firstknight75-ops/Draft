# Queue and detection

A real CLI enqueues an authorized approval, then intake creates a conflict
before the worker runs. GovernanceQueue.step returns DEAD for ineligibility,
with no approval, execution or other business mutation. The same event ID
replays the terminal receipt, the worker becomes IDLE, and audit records show
exactly the enqueue and step for that ID. An unrelated decision proceeds
through the same approval path.

Detection.step's historical conflict-rejection test was rerun in both full
suites. New direct tests of other detection states, workflow inbox stages,
retry recovery and individual queue actions remain incomplete.
