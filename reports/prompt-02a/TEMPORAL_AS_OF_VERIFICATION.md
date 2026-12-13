# Temporal as-of verification

Base 866563af72a207a8ec069f7554f9dc9801ac15bf. `test_02a_effective_and_recorded_boundaries` probes a backdated correction independently at one microsecond before, exactly at and one microsecond after both effective and recorded boundaries. It also proves the old observation is superseded at the equality boundary. The original governed suite verifies withdrawal, previously-known conflict, terminal disposition, request replay, prior snapshots and historical decisions.

The evidence API supports explicit effective and knowledge cutoffs. Current consumers generally use their current transaction horizon; they do not accept arbitrary historical cutoff arguments. A historical read is not permission to compute a current result. Future-effective scheduling is unsupported by the correction contract; effective-later-than-business-cutoff was tested with a historical cutoff. Every combination on every consumer was not exercised.
