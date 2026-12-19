# SUPER SEZAR BRAIN | unified NONPROD v0.9

This candidate uses the independent Brain v5 runtime on Linux/POSIX and adds the
transactional decision lifecycle, enterprise context controls, portfolio governance, and additive schema migrations through schema 21. See
[verification status](COMPLETION_REPORT.md) and the
[managed decision workflow](docs/DECISION_WORKFLOW.md) and
[executive intelligence operations](docs/INTELLIGENCE_V7.md).

See [general management lifecycle](docs/GENERAL_MANAGEMENT_V08.md) for the new workflow and adapter.

The current NONPROD branch also includes exact portfolio allocation with prerequisite
and hard-conflict constraints, strategic priority/alignment derived from a current,
approved strategic scenario with objective-level provenance (or an explicitly
legacy/manual score mode), counterfactual opportunity-cost comparisons, and a
separately governed execution, outcome, and learning path. Schema 17 adds append-only
decision conflict-of-interest
declarations. Schema 18 adds immutable, actor- and company-scoped idempotency receipts for caller-keyed recommendation requests. Set `require_interest_declaration=true` in the private
`deployment.json` to require decision-specific declarations and enforce reviewer
recusal across approval, assignment, dispatch, outcome review, quality assessment,
and learning publication. The compatibility default is false; enabling this control
is an explicit deployment decision. A disclosed interest permanently recuses that
principal for the affected decision revision.

## Unified NONPROD v0.9 build (this candidate)

This tree is the **UNIFIED NONPROD build** produced on branch
`release/super-sezar-brain-v0.9-unified-nonprod` from the F01 baseline
`b5f546f5ecbcf168f6a213aad1f970ac5db45971`. It preserves F01 behavior and adds
independently verified, individually reconciled increments:

- `Reconciliation.impacts()` now returns `latest_active_versions`, a deterministic
  read-only projection of the current and superseded calculation versions per
  affected object (see [recalculation scope](docs/RECALCULATION_SCOPE.md)).
- `contracts/brain.reconciliation.v1.schema.json` now declares the fields F01
  already emits (`calculation_transitions`, `latest_active_versions`,
  `lineage_references`, `lineage_review_required`), removing a real contract drift.
- The R3 duplicate-predecessor guard in `_correct` is ported as a labelled
  defensive check, reachable through legacy hand-seeded `ingest_conflict` records.
- New test module `runtime/tests/test_02i_unified_lineage_projection.py`
  (23 tests, newly authored / reconstructed, not authentic R2/R3 evidence)
  covering the projection, contract conformance, mutation survivors
  M03–M13, reconstructed lineage scenarios, the two documented `impacts()`
  behavioural differences from F01 and concurrent request-key idempotency.
- Runtime test inventory is **448 tests across 42 test modules** (F01 baseline:
  417 tests across 39 modules). This includes the final-closure additions:
  reconstructed F/G/H/K scenario coverage
  (`tests.test_02i_reconstructed_fg_hk_scenarios`, 5 tests — reconstructed,
  not authentic R2-IR evidence) and the corrected V4 verification-contract
  tests (`tests.test_v4_verification_contract`, 3 tests; its end-to-end test
  runs when `V4_VERIFY_ARCHIVE` names the pinned V4 archive and otherwise
  skips with that reason).

Verification evidence for this exact build (commands, versions, counts, exit
codes, logs) is under `reports/unified/` in the repository root, summarised by
`reports/unified/UNIFIED_BUILD_ACCEPTANCE_REPORT.md` and
`reports/unified/ACCEPTANCE_FINDINGS_CLOSURE.md`. Production remains locked;
this is a NONPROD candidate requiring independent acceptance.

Environment note: verified on CPython 3.11.2 with SQLite 3.51.1 supplied by
`pysqlite3-binary==0.5.4.post2` through a compatibility shim, because the sandbox
system SQLite 3.40.1 rejects JSON expressions in schema DDL under
`PRAGMA trusted_schema = OFF` (SQLite defect fixed after 3.40; see
[docs/SQLITE_RUNTIME_REQUIREMENTS.md](docs/SQLITE_RUNTIME_REQUIREMENTS.md)).
This environment does not claim exact lockfile reproducibility or CPython 3.12
compatibility; see the runtime lock deviation note in
[docs/SQLITE_RUNTIME_REQUIREMENTS.md](docs/SQLITE_RUNTIME_REQUIREMENTS.md).

## Verify, install and run

Install the runtime dependencies (including the fail-closed `brain.cli/v1` JSON Schema validator) in the same Python environment used by the service:

```bash
python3 -m pip install -r runtime/requirements.txt
```

The CLI loads `contracts/brain.cli.v1.schema.json` from the package root for every request. Missing, malformed or invalid contracts, or an unavailable validator dependency, reject the request before Brain initialization or operation dispatch. `health` remains compatible with an omitted `input`; all other public operations require an input object.

```bash
sha256sum -c SHA256SUMS
cd runtime
python3 -m pip install -r ../verification/audit-test-requirements.lock.txt
PYTHONPATH=..:. PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
```

The service account must own the storage directory (0700), config (0600) and database (0600). Create one independently generated high-entropy token per role holder, for example via `secrets.token_urlsafe(48)`. Store each raw token through your local credential manager. Compute its SHA-256 from the exact UTF-8 text and place only the hash in `principals.json` in the selected directory. The object keys are the actor names, and each value is an object containing `role` and `token_sha256`. Use distinct identities for operator and reviewer. Inject the caller's token as `SEZAR_BRAIN_TOKEN` through the local launcher. Initialize with an auditor:

```bash
printf '%s\n' '{"contract":"brain.cli/v1","operation":"health"}' |
  python3 -m rc3.independent --directory /absolute/private/brain-data --actor auditor --initialize
```

The process exits after each request. Restart with the same directory and omit `--initialize`. Named local histories persist. Source tests have reproducible learning and market fixtures.

| Operation | Input fields | Role |
|---|---|---|
| health | none | all |
| ingest | kind, source, rows, mapping, as_of | operator |
| recommend | evidence_id | operator |
| explain / replay | decision_id | operator, auditor |
| propose | decision_id, observed_id, policy, checks | operator |
| learning | version, action | reviewer |
| monitor | version | reviewer, auditor |
| compare | kind, evidence_ids | operator, auditor |
| scenarios | evidence_id, daily_demand, days | operator, auditor |
| backup | name | auditor |
| trust | records | ai_operator |

Inventory canonical fields: company, product, day, on_hand, average_daily_demand, demand_sd_daily, lead_time_days. Outcome canonical fields: company, product, day, expected, actual. Market canonical fields: company, product, day, competitor, price, currency. Map each field to one input column. Date format YYYY-MM-DD. Decimal strings preserve trailing zeros; integer quantities are also accepted.

Policy requires service_level_z and review_period_days. Each regression check names evidence_id and expected candidate (HOLD or REPLENISH). Actions: review, approve, publish, adopt, rollback. The same review role may execute all actions and must differ from the proposal owner. Recommendation always requires human review. The package issues no ERP command.

Trust uses operator-provisioned `SEZAR_TRUST_ENDPOINT`, `SEZAR_TRUST_TOKEN`, and `SEZAR_TRUST_MAPPING_KEY_FILE`. The last value is the path to a 0600 owner-only file containing exactly 32 cryptographically random bytes. Provision the key outside deployment artifacts. The CLI refuses an external endpoint if the key is absent. Endpoint must accept `{"contract":"brain.trust/v1","records":[...]}` and return `{"action":"REVIEW","records":[...]}` or action NO_ACTION, with exactly the original encoded rows. No redirects. Exercise the contract fixture before enabling network access. If the endpoint is unset, local calculations are available and external requests fail closed. The POSIX account and configured transport are part of the trusted computing base.

## Backup and recovery

Run backup as auditor with a new basename ending in .sqlite. The file is created inside private storage; existing files are rejected. Back up the private principals configuration separately via the authorized secret-management process. Recover to a new 0700 directory with a 0600 copy of the snapshot named brain.sqlite and a correctly permissioned principals.json. Run health and replay a known decision. Do not overwrite a running database. Maintain the current database and prior backup until the rehearsal passes. Snapshots can contain protected business records and in-flight mappings, so restrict them to the service account and approved backup operators.

Current verification logs are in evidence/. The provenance directory preserves the design and supplier evidence. The archive has an unsigned integrity manifest.

تشغيل فحص HTTPS المحلي وعينة الأداء مع OpenSSL متاح من جذر الحزمة:

```bash
PYTHONPATH="$PWD/runtime" PYTHONDONTWRITEBYTECODE=1 python3 verification/verify_runtime.py
```

Full legacy regression is separate from the standalone runtime. Install the pinned direct test dependencies from `verification/legacy_test_requirements.txt` in an isolated environment. Use the original Brain lock/platform notes for transitive dependencies. For the recorded browser run, Node 24.24.0 resolved Playwright 1.62.1, Chromium 158.0.8127.0 was available on PATH, and FFmpeg 7.1.6 was available at the expected Playwright recorder path. Chromium was extracted from `@sparticuz/chromium@158.0.1` because the standard Playwright browser download was blocked. With the test environment active:

```bash
./verification/verify_overlay.sh /absolute/path/to/SUPER_SEZAR_RC3_PHASE1_2026-12-12_NONPROD_v3.zip
```

The script writes logs to a fresh temporary directory and leaves it available for inspection. It runs the pristine integrity guard first because a later legacy localization test regenerates one documentation file in the test copy. A failed pristine guard remains a failed verification even if the subsequent regression passes.

## v2 additive commands

Back up the v1 database before migration. Use the existing auditor health command with `--initialize` to apply both versioned schemas to a new database, or migrate an existing v1 database in place. For rollback of the software upgrade, restore the v1 snapshot to a separate directory and use the previous executable. Restoring a snapshot does not merge work entered after that snapshot.

| Command | Input object | Role |
|---|---|---|
| ingest_csv | kind, source, content, mapping, as_of | operator |
| recommend | evidence_id, optional kind (inventory by default, credit for receivables) | operator |
| market_trend | evidence_ids | operator, auditor |
| case_create | decision_id, owner, department, due_day, objective, target | operator |
| case_change | case_id, action, outcome_id only for measure | reviewer or assigned operator for measure |
| case_summary | as_of | reviewer, auditor |

CSV accepts UTF-8 text including a BOM, 5 MB and 10,000 records maximum, with unique headers and one physical line per data record. Mapping binds canonical names to export headers. Lineage row is the 1-based data record number, excluding the header. Company, entity, date and currency, where applicable, define comparable observations. Conflicting later readings are flagged and kept out of decision inputs. Source attribution comes from the operator and is not source authentication.

Credit canonical columns are company, customer, day, currency, balance, overdue, credit_limit. Credit outcome columns are company, customer, day, currency, expected, actual. Credit policy uses overdue_percent_limit in (0,100]. A balance above credit_limit, or an overdue share meeting the configured threshold for a positive balance, triggers REVIEW_CREDIT. This is a recommendation for human review. Case objective is MINIMUM or MAXIMUM, with an immutable target declared before review. The dashboard payload reports current case states and measured outcomes through the requested date. It does not reconstruct past case states.

### Offline entitlement enforcement

Set `license_policy.json` to an object with the provisioned installation_id and issuer_public_key_sha256 (SHA-256 of the exact PEM bytes). On the protected service account, provision `issuer_public.pem`, `entitlement.json`, and the detached 64-byte Ed25519 signature `entitlement.sig`, each at mode 0600. `entitlement.json` contains contract (`brain.entitlement/v1`), product (`SUPER SEZAR BRAIN`), installation_id, operations (the array of authorized CLI command names), valid_from and expires_at (UTC ISO timestamps ending Z). The signature covers the exact JSON file bytes. The verifying runtime expects OpenSSL at `/usr/bin/openssl`. The approved launcher should pass `--require-license` to reject a missing entitlement policy. If the policy exists, enforcement is automatic. Production issuance, key custody, clock trust, distribution and revocation remain deployment requirements. Installation binding is configuration-based, and a privileged local service-account administrator is trusted.

## v3 engineering candidate

The independent SQLite schema is now 9. Use the same auditor initialization command to migrate after taking a backup. Production activation remains outside this package.

- Pass `--require-closed-case` in the approved CLI launcher to require a closed managed case for learning. For decisions with a managed case, even without that flag the proposal must carry the matching case_id, owner and recorded outcome. Case-free v2 commands remain compatible when strict mode is off.
- `forecast_create` takes evidence_ids, window and horizon. Ingest `demand_actual` records (company, product, day, units) first. Use unique consecutive dates from one company/product with at least window + 1 records.
- `forecast_score` takes version and evidence_ids. It compares actual demand only for dates and subject in that forecast. It reports unavailable forecast dates separately, and zero actuals are excluded from MAPE. Report has no production accuracy guarantee.
- `python3 verification/verify_cli_learning.py` executes the strict case-backed cycle with a synthetic fixture.
- Current forecast verification logs are in evidence/.

## v4 continuation

Schema 4 is applied by the existing auditor initialization path. Make a backup before upgrading. The v3 CLI contract and forecasting/replay remain available. New operations:

| Operation | Input | Role |
|---|---|---|
| catalog_create | category, company, kind, body | operator |
| catalog_change | entry_id, action (approve/publish/retire) | reviewer |
| catalog_retrieve | kind, evidence_id | operator/reviewer/auditor |
| skill_promote | entry_id, expected_active (null for first promotion) | reviewer |

Knowledge entries contain type, text, provenance, valid_from, valid_until, applies_to and policy. Types: rule, principle, case_study, lesson, decision_pattern. Applicability is an exact item key (product for inventory; customer and/or currency for credit), with date evaluated at evidence.as_of. Policies must use the engine's current policy fields. Non-actionable items use null for policy. If several published rules with policy overlap on the same subject and period, publication is rejected. An active learned policy takes precedence. A previous decision retains its frozen catalog context. After context changes, regenerate a recommendation before proposing from the new baseline.

Skill manifest format: Python API `rc3.independent.catalog.skill_manifest(company, kind, version)` builds the current compatible contract. Sign its canonical `rc3.independent.data.stable(manifest).encode()` externally with the authorized Ed25519 issuer. Submit body with manifest and base64 signature. Put the public key in owner-only `skill_issuer_public.pem`, and pin its exact SHA-256 under `skill_key_sha256` in `deployment.json`. Version identifiers are unique per company/kind. To restore a previously published release, promote it with the currently active release as `expected_active`. The executable allowlist contains the built-in inventory and credit skills. Signed manifests bind to their current source hashes; arbitrary code cannot be uploaded.

**Isolated company mode:** Use one database directory and OS service identity per company, and distinct principal tokens. An owner-only `deployment.json` in that directory has company and optional require_mfa and skill_key_sha256 fields. Add matching company to each principals.json entry. Auditor initialization binds the database to that company only after checking for foreign records; subsequent startup requires the same scope. Use a new directory or a properly partitioned migration for mixed-company legacy databases. Company isolation is file/database scope, not OS isolation when the operator has direct filesystem access.

**MFA:** With require_mfa: true, provision a trusted 0600 32-byte `mfa_storage_key` and a 0600 `mfa_secrets.json`. Each actor's value is prepared with `MappingCipher(key).seal(actor, "totp-storage/v1", {"secret": BASE32_SEED})`. Provision the seed via your trusted enrollment route and inject the current code as SEZAR_BRAIN_TOTP per CLI invocation. A code can only be used once per actor/counter. Secure and back up these artifacts separately from ordinary evidence exports. MFA and company scope remain opt-in on legacy unbound deployments. The production launcher policy, separate OS accounts, key custody, real approval and external provider integration remain outside this NONPROD candidate.

**Controlled verification:** `python3 verification/verify_representative_integration.py` runs CSV fixtures and Brain/provider as separate processes on one machine. A local temporary TLS certificate and test secrets are created during verification. The script proves provider failure-closed/recovery and Brain backup/replay without live ERP, real customer data, real market feed or a real AI provider.

## v5 signed evidence intake

Run the existing auditor initialization path to migrate to SQLite schema 9 after taking a separate backup. The v4 CLI contract and its legacy paths are still supported. For a company-bound deployment, set `require_signed_evidence: true` in `deployment.json` to use the strict intake and consumer checks. Otherwise, manual operations behave as before.

Create owner-only `evidence_issuers.json` under the deployment directory. It maps each issuer ID to company, kinds (authorized evidence types), public_key_file (local basename) and public_key_sha256 (exact public PEM byte hash). Public key files must be private to the deployment account. Keep private signing keys on the approved source side, never in the Brain package. To disable an issuer, remove its entry. A changed key pin prevents use of old receipts in new strict operations. Replay of a historical recorded decision continues to use its original frozen evidence.

Operation `ingest_signed_csv` uses the evidence-export schema in contracts/. The signer covers the exact CSV byte digest, company, kind, issuer, field map, as_of and UTC intake window. CSV uses UTF-8 without line ending rewrites after signature. See `verification/sign_evidence_export.py --help` for offline source signing (an owner-only Ed25519 PEM for the local tool). `verification/verify_signed_source_cli.py` runs synthetic publisher, licensing, and Brain subprocesses. `verification/verify_v4_upgrade.py /path/to/SUPER_SEZAR_BRAIN_NONPROD_ENGINEERING_V4.zip` verifies the corrected V4 upgrade contract in disposable storage: exact pinned-archive identity (SHA-256 `f4df64c3…`), migration from schema 4 to the current schema 21, byte-identical historical replay, deterministic current-runtime recommendations whose checksum differs from the v4 era by exactly the schema-11+ `confidence_assessment` trace field, and prior-backup recovery at the original schema. For disaster recovery, restore a v4 backup to a separate directory with the v4 executable instead of attempting to downgrade a v8 database.

Current evidence is in evidence/. The config directory contains input templates with empty hashes. Provision real credentials outside the package.

Operational changes, migration and command inputs are described in [v0.9 operations](docs/OPERATING_V09.md).

### Recorded decision explanations

`explain` returns `ExplanationResult/v1` (see `contracts/brain.explanation-result.v1.schema.json`). Use the decision ID from the recommendation or managed revision, not the scenario version. Operator/auditor access still applies. The local response includes the recorded trace fingerprint; renderer-specific fields are additive. Legacy identity comes from the recommendation journal receipt, managed identity from the revision link. `replay` remains the separate legacy evaluation check. An explanation is neither an approval nor a new decision.
