# Branch reconciliation

The remote R1 base was 5428bbb64a68d344229766813e6ad4a0d1694022
(tree 3f1d7d3e86e2edbd16b5f25385717725e3688ecb, parent aff4173c914a202a6c1f991ee6048f4f000ff048).
The target ref did not exist when inspected. The isolated local materialization
matched all 119 Git blobs for the runtime subtree and R1 evidence, and had a
clean status before changes. Earlier staged R1 receipts in the source
workspace were preserved and matched the published blobs.

The correction source is e376edfc08b478a04987d593abe952cf5df4c2e0;
its parent and the merge base with R1 are both
866563af72a207a8ec069f7554f9dc9801ac15bf. The source comparison had two runtime
files and separate historical report changes. Only the ordered forecast-date
comparison in reconciliation.py and its new test method in
test_governed_evidence.py were moved. Existing forecast bodies carry dated
entries and review_impact already loads both persisted bodies atomically.
No schema, dependency, report or branch merge from source was needed.
The reconciliation implementation matched the source parent at the changed
location. The test was appended without replacing the R1 tests.

The added test failed with “ValueError not raised” on unchanged R1 production
code. After the isolated hunk it passed, including acceptance of matching
dates, historical readback, idempotent receipt replay and unchanged audit
checkpoint after the rejection. The contract does not append a receipt for a
rejected attempt. See logs/horizon-before.log and logs/horizon-after.log.
