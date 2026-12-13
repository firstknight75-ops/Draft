# Historical source and archive reconciliation

Read-only evidence acquisition in Prompt 01, 2026-12-13. Archive bytes were materialized and independently hashed in this engineering session. The packaging/comparison observations below do not resolve publisher authority.

| Artifact | Calculated SHA-256 | Result |
|---|---|---|
| Original v0.9 source | 09b7b4df3246b47b5b23ee8960bd42fc6f9862293aa2553caca85dfd86e88209 | 89 manifest files and 90 source blobs match the historical source-provenance commit. |
| Original signed-manifest ZIP | ba04b46feebca1ef2c08a4b3caf96d89be8f50f4712355a902efd38e194a1f37 | Original historical payload only. The selected corrected artifact is outside its signature. |
| Original verification ZIP | 49d3ea1631bf5fbb5c865cab5f384bef7fec27ad1cf078e9978f946cbf6acee3 | Contains the source-provenance bundle. |
| Private review envelope | df3eb2ccd26961025ee508a50c7620f061f98433c7b458e200b9103e14c0fe6a | Contains CUSTODY, baseline reference, corrected archive and verification. No complete `repository.bundle`. |
| Source-provenance bundle | 73e44c9b9e0008fec2582acfe4501490898ce37ab57f7c1a5fa21a317bfd1c60 | Local Git bundle check and 90/90 file match against `56a8ba1c5609535143efd08fbef348ee6c70cf66`. Distinct from missing custody bundle expected `3dc3da36ddf17d9a0ec56a082de2372f4251aebe159d1970aa324b2a1bc716ff`. |
| Corrected / R2 | See BASELINE_SELECTION_DECISION.md; R2 `1082a1fc3b25c6ba6d84d7ebd153ac2fbeba5194e0bad7a21eeb3c3ce8d4a083` | R2 comparison differs only in `SHA256SUMS`, `docs/V09_PRIVATE_SECURITY_R2.md`, `runtime/rc3/independent/audit_integrity.py`, `runtime/rc3/independent/authority.py`, `runtime/tests/test_retained_audit_floor.py`. |
| Final Blocker Closure original | 7c21a406f7df68a99e907c0fd1e887792c1a03370db0dd668841faa97b9f93d6 | Complete reference for delivery manifest coverage, 922/922. |
| Final Blocker Closure CLEANED | d28c587c80ecc758181f488b3c5e88bcb126c418459c6e673af24099ba15989c | 808 matching declared files and 114 absent, all under `var/verification/`. All 809 shared files identical with original. |

## A-04 and A-05

Freeze result 650/653 for each archive. Exact path/hash differences and the older text manifest results are in the machine-readable sections below. The original Final Blocker delivery manifest governs the original delivery-byte inventory. The earlier V4 freeze and text statements remain separate historical references and are preserved. No authority was established for retroactively declaring changed V4 evidence equivalent. The 114 exclusions are verified differences, not corruption of shared files. Preserve the original as the recovery source for all 114; an authoritative V4/goldens decision still requires approval.

## A-06 to A-08

The private R2 reverification pack (SHA-256 `aa2c78ff7f39709d0e9c65fda88bcba13c466552267861edd38020173dd37140`) includes producer test results for V4/V6/V7/V8. Fresh exact-input migrations and Overlay were not run. This assignment did not obtain the exact historic inputs declared in `verification/verify_v4_upgrade.py` or the pristine Legacy RC3 input. Windows extraction and a complete historical ref/alternative-candidate inventory were not supplied. Public Git refs verify the observed snapshots, not an immutable full custody history or publisher entitlement.

### V4 freeze discrepancies

Manifest SHA-256: `0f12c52d91c4c7bbc44374fb92000114b40b2e487576585158740057b9d7c6b2`.

| Path | Expected | Original and CLEANED actual |
|---|---|---|
| `verification/phase9/baseline_verification.json` | `2742cd242c5aba422c3100231bda70982c92daa357cd9d1dfd17ef35c20f7bc1` | `b82d2af54ed8ddbe5ee5118f4c55028a9f30dc427dac0d42e45cea34bd002565` |
| `verification/phase9/results.json` | `6089c31eb5b42e601f57776d199fcbeffa8ad6f8baaf4107e05ee9a3589c0658` | `e4e11a11707724f08c590d0d71e305508135e532362d42f8e3de7b02ee87278a` |
| `verification/phase9/worker_golden.json` | `0eb13b8be4fc2a444222125286e81af33d6cdca74afdfcb932d456a036379d9d` | `bf3ab3edbcc69b13d122bea31a62db70c7f1149c1c3185c4be942f7bdc7b927a` |

### Older text-manifest discrepancies

Manifest SHA-256: `82dc0f441183bed098e7bf9ccfc5c8aa4c2e37f5a8809573dc4088ca321246b2`.

| Path | Expected | Original and CLEANED actual |
|---|---|---|
| `PHASE11H_ATTRIBUTABLE_CHANGES.json` | `2d180df4ebb563be073b0f5a960e2eaf288e9226f0506981fdef565b0e3e74da` | `7582d1f3de9890d06649f4e4502d4ed467bf039b3daa45ffa3d6dbe4b48840ca` |
| `host/governance/licensing/activation.ts` | `3bb723f33618732d534a1ad7c482fd46a46529e39466efb7297f7eae874d156d` | `cb0a5eb5d16eeb5769189c710196c2cd63ab7b029ee0c98c0ee8848323a6b2e2` |
| `host/governance/licensing/codes.mjs` | `fe3decd23563c86dffaea348acf09a16a5adaca315fe3167a2abc053f190c8fe` | `7ea6f37b1b6693f70558ff2b93f0e6698355cbe4d1ad2057375147e4421a1088` |
| `host/governance/licensing/server.mjs` | `40b193eb2524c3dc01896052876083f633810b05c9b094c865b8bb4717c0cd3c` | `0f602bdb0610385748cd2def7edd40b8ced2b1b96c17d138c1d4f0299a248dea` |
| `tests/test_phase11g_security.py` | `e841913ee5684ee95cb9c835fc1447249c73a393f6b3590c2b8bdba5e12fc7b5` | `415dd40369a11d204a841767855ce266f5cad9fa076a3fb17ac265d9d0b87843` |
| `verification/phase9/baseline_verification.json` | `0c7f7113c38f8a2d25c628294a8ac26f0e10219c3dca28070e406e2cf0fd12ff` | `b82d2af54ed8ddbe5ee5118f4c55028a9f30dc427dac0d42e45cea34bd002565` |
| `verification/phase9/results.json` | `42e6a0764d15b83b7f9b2f2983a9e61c126adbf7dfa2a1381ba8cd395f93e8ff` | `e4e11a11707724f08c590d0d71e305508135e532362d42f8e3de7b02ee87278a` |
| `verification/phase9/security_scan.json` | `167694d782be433ece3f97a3cb0dc1c32c6e90987cdb2f83903c16d3cde38285` | `1f6549d6e5782cb75b3063ad299dbedbfeb626e4578172191b8f6978c147f9ff` |
| `verification/phase9/security_scan.py` | `564610d7fd071f2a76eda97040198edf6bfd4cc17e2f740f987530b2877b3159` | `d937cb062dc3db4a2a1e8f1b896078a8bb0d0c81891e260a00ebf49d44d4760b` |
| `verification/phase9/worker_golden.json` | `0eb13b8be4fc2a444222125286e81af33d6cdca74afdfcb932d456a036379d9d` | `bf3ab3edbcc69b13d122bea31a62db70c7f1149c1c3185c4be942f7bdc7b927a` |

### Original-only verification paths

```text
var/verification/acceptance_replay.json
var/verification/playwright-l10n/l10n-ar-engine-failure.png
var/verification/playwright-l10n/l10n-ar-engine-result.png
var/verification/playwright-l10n/l10n-ar-forbidden.png
var/verification/playwright-l10n/l10n-ar-recommendation-approved.png
var/verification/playwright-l10n/l10n-ar-tab-advisor.png
var/verification/playwright-l10n/l10n-ar-tab-chat.png
var/verification/playwright-l10n/l10n-ar-tab-compare.png
var/verification/playwright-l10n/l10n-ar-tab-dashboard.png
var/verification/playwright-l10n/l10n-ar-tab-decisions.png
var/verification/playwright-l10n/l10n-ar-tab-explain.png
var/verification/playwright-l10n/l10n-ar-tab-history.png
var/verification/playwright-l10n/l10n-ar-tab-learning.png
var/verification/playwright-l10n/l10n-ar-tab-montecarlo.png
var/verification/playwright-l10n/l10n-ar-tab-offers.png
var/verification/playwright-l10n/l10n-ar-tab-pareto.png
var/verification/playwright-l10n/l10n-ar-tab-pricing.png
var/verification/playwright-l10n/l10n-ar-tab-promotion.png
var/verification/playwright-l10n/l10n-ar-tab-recommendations.png
var/verification/playwright-l10n/l10n-ar-tab-variance.png
var/verification/playwright-l10n/l10n-ar-tab-whatif.png
var/verification/playwright-l10n/l10n-ar-validation-error.png
var/verification/playwright-l10n/l10n-ckb-engine-failure.png
var/verification/playwright-l10n/l10n-ckb-engine-result.png
var/verification/playwright-l10n/l10n-ckb-forbidden.png
var/verification/playwright-l10n/l10n-ckb-recommendation-approved.png
var/verification/playwright-l10n/l10n-ckb-tab-advisor.png
var/verification/playwright-l10n/l10n-ckb-tab-chat.png
var/verification/playwright-l10n/l10n-ckb-tab-compare.png
var/verification/playwright-l10n/l10n-ckb-tab-dashboard.png
var/verification/playwright-l10n/l10n-ckb-tab-decisions.png
var/verification/playwright-l10n/l10n-ckb-tab-explain.png
var/verification/playwright-l10n/l10n-ckb-tab-history.png
var/verification/playwright-l10n/l10n-ckb-tab-learning.png
var/verification/playwright-l10n/l10n-ckb-tab-montecarlo.png
var/verification/playwright-l10n/l10n-ckb-tab-offers.png
var/verification/playwright-l10n/l10n-ckb-tab-pareto.png
var/verification/playwright-l10n/l10n-ckb-tab-pricing.png
var/verification/playwright-l10n/l10n-ckb-tab-promotion.png
var/verification/playwright-l10n/l10n-ckb-tab-recommendations.png
var/verification/playwright-l10n/l10n-ckb-tab-variance.png
var/verification/playwright-l10n/l10n-ckb-tab-whatif.png
var/verification/playwright-l10n/l10n-ckb-validation-error.png
var/verification/playwright-l10n/l10n-en-engine-failure.png
var/verification/playwright-l10n/l10n-en-engine-result.png
var/verification/playwright-l10n/l10n-en-forbidden.png
var/verification/playwright-l10n/l10n-en-recommendation-approved.png
var/verification/playwright-l10n/l10n-en-tab-advisor.png
var/verification/playwright-l10n/l10n-en-tab-chat.png
var/verification/playwright-l10n/l10n-en-tab-compare.png
var/verification/playwright-l10n/l10n-en-tab-dashboard.png
var/verification/playwright-l10n/l10n-en-tab-decisions.png
var/verification/playwright-l10n/l10n-en-tab-explain.png
var/verification/playwright-l10n/l10n-en-tab-history.png
var/verification/playwright-l10n/l10n-en-tab-learning.png
var/verification/playwright-l10n/l10n-en-tab-montecarlo.png
var/verification/playwright-l10n/l10n-en-tab-offers.png
var/verification/playwright-l10n/l10n-en-tab-pareto.png
var/verification/playwright-l10n/l10n-en-tab-pricing.png
var/verification/playwright-l10n/l10n-en-tab-promotion.png
var/verification/playwright-l10n/l10n-en-tab-recommendations.png
var/verification/playwright-l10n/l10n-en-tab-variance.png
var/verification/playwright-l10n/l10n-en-tab-whatif.png
var/verification/playwright-l10n/l10n-en-validation-error.png
var/verification/playwright-l10n/localization-summary.json
var/verification/playwright-l10n/localization-verification.json
var/verification/playwright/approval-approved.png
var/verification/playwright/auditor-chain.png
var/verification/playwright/console-e2e.webm
var/verification/playwright/language-ar.png
var/verification/playwright/language-ckb.png
var/verification/playwright/language-en.png
var/verification/playwright/module-advisor-iis.png
var/verification/playwright/module-advisor.png
var/verification/playwright/module-chat.png
var/verification/playwright/module-compare.png
var/verification/playwright/module-dashboard.png
var/verification/playwright/module-decisions.png
var/verification/playwright/module-explain.png
var/verification/playwright/module-history.png
var/verification/playwright/module-learning.png
var/verification/playwright/module-montecarlo-result.png
var/verification/playwright/module-montecarlo.png
var/verification/playwright/module-offers-result.png
var/verification/playwright/module-offers.png
var/verification/playwright/module-pareto-result.png
var/verification/playwright/module-pareto.png
var/verification/playwright/module-pricing-result.png
var/verification/playwright/module-pricing.png
var/verification/playwright/module-promotion-result.png
var/verification/playwright/module-promotion.png
var/verification/playwright/module-recommendations.png
var/verification/playwright/module-variance-result.png
var/verification/playwright/module-variance.png
var/verification/playwright/module-whatif.png
var/verification/playwright/role-admin.png
var/verification/playwright/role-commercial.png
var/verification/playwright/role-finance.png
var/verification/playwright/role-general.png
var/verification/playwright/role-outsider.png
var/verification/playwright/role-reader-forbidden.png
var/verification/playwright/scenario-saved.png
var/verification/playwright/summary.json
var/verification/playwright/unified-advisor-إثبات-الحل-والبداية-الدافئة.png
var/verification/playwright/unified-advisor-المخزن-الحتمي-للحلول.png
var/verification/playwright/unified-advisor-تشخيص-الاسترخاء-المشترك.png
var/verification/playwright/unified-learning-التعلم-من-نتائج-التوصيات.png
var/verification/playwright/unified-montecarlo-مخاطر-تجارية-مترابطة.png
var/verification/playwright/unified-variance-أسباب-الانحراف-مقيدة-بالأدلة-.png
var/verification/playwright/verification.json
var/verification/playwright/video/180b1784a97d9acaeba593967ce32b97.webm
var/verification/playwright/video/d5b530d4c6ba94548d8f9570c8be9028.webm
var/verification/playwright/video/e8717ae2e69bd46aa6f24053f7a53723.webm
var/verification/portable_offers_verification.json
```
