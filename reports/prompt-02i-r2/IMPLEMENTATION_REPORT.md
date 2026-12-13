# Prompt 02I-R2 remediation

**PARTIAL — SPECIFIC REMEDIATION GAPS REMAIN**

The exact base is `014be96dcca9ff5c254948e691f759a11a906139`, tree `8895ebd2bac8f79f3563fb833c2afb271e17ee02`, direct child of `38815dec98cbf0a70de7df3556ae7e2c18419098`. The Git bundle depended on the base. Its review commit `c14ee27e40d4589f7ec2bddee72538f906b8ae68` is a separate direct child of the same base. All 27 ZIP files matched the review commit blobs. The separately supplied findings CSV also matched.

A request previously substituted only the triggering correction, leaving other superseded inputs in the frozen manifest. The revised manifest resolves active correction chains at each typed input path, preserves the original inputs and each authorized edge, and binds the resulting exact structure to the original impact. Generation and receipt validate the frozen manifest against the current lineage. The latest request for the original calculation governs new receipts across trigger corrections. Previously issued receipts remain replayable under their original key. Pending pre-R2 manifests require reissuance and a fresh calculation. Schema stays at 10.

The reviewer’s original probe accepted an extra evidence ID on de29cac and rejected it with zero proofs and an unchanged receipt-time journal on R2. Its two-correction performance probe accepted the fully corrected inputs under either trigger and rejected inputs that still contained a superseded ID. The reserved-name request probe also passed. The new tests exercise stale and cross-correction receipt rejection, preservation of immutable replay, and failure to commit followed by failure to roll back.

Reconciliation changes are confined to `reconciliation.py`. The transaction cleanup change is in `db.py`. Focused regressions are in `test_02i_recalculation_ordering.py`. Existing generators refreshed runtime source references in the 02E inventory and bounded 02G route catalog. The applicability CSV is unchanged. The CI branch filter and package manifest were updated.

Remaining evidence gaps include the full independent mutation sensitivity campaign, a dedicated multi-correction forecast test, the full manifest identity mismatch matrix, multiple predecessor IDs through the public correction interface, and the complete A–L scenario matrix. The reviewer’s multiprocess harness could not create its local manager socket in this environment. Existing two-connection ordering and registration tests ran. Raw output and exact limitations are listed alongside this report.
