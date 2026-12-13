# v0.9 security and reproducibility assessment — 2026-12-13

## Decision: NOT ACCEPTED; contained delivery, public exposure unresolved

This is a fresh local engineering assessment, not independent institutional or
external acceptance. Production remains LOCKED; no application integration is
authorized. No v1.0 work, architecture rewrite, release publication, Git push,
history rewrite or remote file deletion was performed.

## Urgent owner action

GitHub reports firstknight75-ops/Draft PUBLIC. An attempted PATCH private=true
was denied with HTTP 403 Resource not accessible by integration. The repository
remains public. Owner must restrict visibility through GitHub Settings or an
authorized administrative integration immediately, then independently check
anonymous access, raw/blob URLs, codeload archives and pull-request refs. This
review cannot retract clones, prior downloads, mirrors or cached copies.

Explicit public publication authorization was NOT ESTABLISHED. Engineering
report says publication was rejected and artifacts were privately delivered;
PRs 1–3 bodies, comments and reviews do not establish express IP publication
permission. Owner merges/public upload commits demonstrate publication actions,
not sufficient evidence resolving that contradiction. Ask the IP owner for a
written decision; until then treat public distribution as unapproved. Do not
republish corrected source. No third party or public issue was contacted.

## Preserved baseline and provenance

Published tree: cde695473ca3df10566252fd624a7ab83095e159 (main at inspection).
Session work remains on arena/3353b462-draft. Three packages were copied before
runtime changes. Original files remain unchanged. Read-only local copies,
SHA256, exact inventories and a reachable-history Git bundle preserve evidence.
This is a content-addressed reference, NOT independently held WORM storage.
An owner must place the baseline and custody manifest in a retention-locked
private evidence store; local chmod cannot guarantee immutability against an
administrator. repository.bundle contains the full fetched reachable history;
its SHA256 is recorded in CUSTODY.json and it is delivered separately.

Bundled source commit: 56a8ba1c5609535143efd08fbef348ee6c70cf66,
bundle-declared local branch intelligence-v09. All 90 archive members match
that commit exactly, including SHA256SUMS. This does not establish trusted
supplier ancestry or prove that branch was a GitHub release. No GitHub releases
or Actions artifacts were listed. Pages returned 404; this is not proof about
all historical Pages states. All advertised remote head/PR commit IDs were in
reachable history; Git history was unshallowed before inventory.

### Exact published package hashes

| Package | Bytes | Members | SHA256 |
|---|---:|---:|---|
| SUPER_SEZAR_BRAIN_UNIFIED_NONPROD_v0.9.zip | 184887 | 90 | `09b7b4df3246b47b5b23ee8960bd42fc6f9862293aa2553caca85dfd86e88209` |
| SUPER_SEZAR_BRAIN_V09_SIGNED_RELEASE_MANIFEST.zip | 2518 | 5 | `ba04b46feebca1ef2c08a4b3caf96d89be8f50f4712355a902efd38e194a1f37` |
| SUPER_SEZAR_BRAIN_V09_VERIFICATION.zip | 210195 | 37 | `49d3ea1631bf5fbb5c865cab5f384bef7fec27ad1cf078e9978f946cbf6acee3` |

All three ZIPs passed full member reads/CRC and extraction. Current inventories
record every file's SHA256 and length. Internal SHA256SUMS checks are complete:
89 source, 36 verification and 4 signed-manifest entries, with no unlisted files
except the manifest itself. The signed release manifest covers the source and
verification ZIP, not its containing ZIP (whose SHA256 is independently listed).
The verification archive includes proprietary source through its Git bundle;
it must not be treated as safe-to-publish merely because it is called evidence.

### Four separate trust statements

1. GitHub reports the merge commit signature verified/valid. This is GitHub's
   commit-signature assertion, not a package signature or IP authorization.
2. SHA256 identifies exact package bytes; it does not identify a publisher.
3. Detached Ed25519 release-manifest signature verifies over exact manifest
   bytes with the supplied key. Fingerprint:
   8f7e1886cda7f12f0e4ed8653493bf75bc5cb06b4af0c68b953dfda6bf2e466d.
4. That key is SELF_ISSUED_NONPROD. No independent publisher identity, key
   custody certification, revocation service or trusted timestamp is established.
   The corrected package is UNSIGNED; the original signature does not cover it.

## Exposure/IP assessment and limits

17 distinct reachable historical ZIP package blobs were inventoried, plus two
nested XLSX ZIP containers (19 container records). 185 reachable ordinary Git
blobs were inspected. Full historical file inventories, package byte counts,
hashes, first reachable change commits and member-level inventories are in the
separate verification package. Deleted v0.8/v0.7, RC and extraction packages
remain retrievable through history. Source code, specifications, rule catalogs,
configuration templates, architecture and operational procedures are disclosed.
Treat these as potentially proprietary until the IP owner classifies them.

Pattern scanning of reachable blobs and archive members found no PEM private
key marker, GitHub-token pattern or AWS access-key pattern. Five file-level
credential-assignment findings (seven matching assignments) occur in historical
test/verification files. They appear fixture-oriented; production reuse has
NOT been ruled out. Values are deliberately not reproduced. Owners must verify
reuse and rotate any reused credential. This is NOT a secret-free certification:
encoded/encrypted secrets, arbitrary binary payloads, embedded Git bundle
history beyond current source correspondence, unadvertised/dangling objects,
external caches, all third-party forks and operational systems were not
exhaustively examined. GitHub reported zero forks, which does not exclude clones.

Remediation order: (1) restrict access, preserve evidence/custody and record
owner authorization decision; (2) inventory actual recipients and access/cache
logs with GitHub support; (3) independently scan all retained histories/bundles
and classify IP; (4) revoke/rotate confirmed or reused credentials at issuers,
not merely in Git; (5) request removal of unauthorized caches/distributions;
(6) agree evidence-preserving historical remediation with legal/security and
GitHub. Never force-push away evidence as a substitute for retention. No
historical purge has been performed. Restriction cannot undo prior disclosure.

## Fresh reproduction results and limitations

Environment: Linux x86_64, CPython 3.11.2 in a clean venv; exact version output,
SQLite/zlib versions and pip freeze are in raw logs. Documentation specifies
CPython 3.12, unavailable here. This is an explicit environment deviation.
Audit dependency installation and pip check succeeded. Direct versions are
pinned, but lock files lack artifact hashes/platform constraints and the legacy
list permits unpinned transitives. Installation is not a complete supply-chain
or license/redistribution assurance. Legacy dependencies were installed only
after the main original/corrected runs; separate freeze/install logs preserve
that distinction.

Fresh original: v0.8 41/41; v0.9 46/46; clean extraction 46/46. Six CLI/runtime/
integration verifiers and the benchmark succeeded. V7/V8 migration checks
succeeded using exact recovered historical packages. V4/V6 documented input
archives are absent from reachable history: BLOCKED, not passed. Legacy overlay
was attempted and stopped at its mandatory RC3 hash guard, exit 2. Expected
2ff5c711c986af010e79de51d63ac707f5150301deba39ba957d51f9cb20bdf9;
recovered archive ae084ffdfd5977a522f4351d64ab72b6b39f05828d5d8310e9932b27960ce188.
The guard was not bypassed; no claim that legacy overlay regression ran.

Both original and corrected ZIP rebuilds were byte-identical on this host.
Cross-host/Python-3.12 reproducibility has not been established. Raw original
benchmark: 500 rows 0.375866s, rollup 0.031967s, detection 0.026793s,
32-initiative schedule 0.090821s; BOUNDED_FEASIBLE, 15000 nodes. These differ
from historical timings and are not an SLA or optimality proof.

### New negative tests and narrow correction

22 explicit fresh acceptance probes: original 15 pass / 7 fail; corrected 22/22.
The seven failures are expired execution issuer, explicit revoked execution
issuer, expired witness, revoked witness, removed witness key after rotation,
unregistered self-selected witness and checkpoint substitution after truncation.
Original audit verification checks a caller-selected key without a configured
trust registry. This is not independent witness authority. The invalid witness
probe passes rejection in the final run; an early exploratory all-zero probe
was accepted, but no generalized exploit claim is based on that exploratory
result. Pinning/authorizing keys is required regardless.

Receipt unsigned/invalid/tampered, removed issuer, wrong company, wrong
entity-bound decision hash, stale timestamp, wrong phase, key pin mismatch,
unauthorized approval, acknowledgement replay, branch unit/currency/entity
mismatch, unauthorized learning, duplicate events and stale revisions are
exercised. Existing v0.9 extension tests exercise missing periods, currency and
audit truncation; lifecycle tests exercise out-of-order predecessor handling.
Coverage is scoped fixture evidence, not an exhaustive adversarial proof.

Two runtime modules were narrowly corrected: execution_adapter.py now honors
explicit expiry/not-before/revoked fields; audit_integrity.py requires an
owner-only audit_witnesses.json with active, time-bounded key fingerprints.
Existing positive witness tests provision explicit registry authority. A new
standalone security test file and operating note are included. No authorized
keys or private signing keys are shipped. Undated legacy execution issuers
remain compatible, an explicit remaining NONPROD policy limitation. Local
chain-only checks remain labelled LOCAL_CHAIN_ONLY, not independent attestation.

Corrected runtime: 46/46 unit; 22/22 negative; repeated on clean extraction;
six verifiers, V7/V8 migrations, benchmark and rebuild all succeeded. This is
TESTED_LOCAL only. Review the exact source patch in the verification package.

## Engineering gaps A–J (full scope, not module existence)

| Gap | Classification | Actual implementation / new evidence | Remaining dependency or work |
|---|---|---|---|
| A Generalized outcomes | TESTED_LOCAL | measurement.py entity observations; period and signed-branch tests in full-unit log, governed branch probe | Quantitative only; qualitative measures, revisions and broader domains not complete |
| B External execution boundary | BLOCKED_EXTERNAL_DEPENDENCY | FileOutbox and signed receipts, subprocess fixtures and representative integration | Authorized independently operated provider/endpoint, credentials and corroborator; no live execution |
| C Broader issue generation | NOT_IMPLEMENTED | detection.py performance candidates only; candidate review test passes | Additional source detectors and governance-negative tests |
| D Decision quality | NOT_IMPLEMENTED | Bounded scheduling and strategic scores tested, not full downside framework | Sensitivity, uncertainty, opportunity cost and causal extensions |
| E Governed learning breadth | NOT_IMPLEMENTED | Existing advisory, Skill and forecast governance tests only | Unified knowledge/Skill/model/policy lifecycle with no silent changes |
| F Second persistent DB | NOT_IMPLEMENTED | SQLite only; migration/restore tests are not a second adapter | Design, implementation, conformance and recovery evidence |
| G Two-node architecture | BLOCKED_EXTERNAL_DEPENDENCY | Local processes only; no new deployment specification/test completed | Approved nodes, isolation/network policy and real two-node rehearsal |
| H Native HTTP/API | NOT_IMPLEMENTED | Versioned CLI schemas and fixture contracts only | Native server contracts, auth, negative API tests |
| I Witness lifecycle | TESTED_LOCAL | New registry/expiry/revocation/rotation/substitution checks pass locally | Independent custody, retention-locked checkpoints, historical key-review procedure, operator rotation governance |
| J Operations | NOT_IMPLEMENTED | Queue counts, local backup/recovery and provider-failure fixture only | Distributed monitoring/alerts, dependency readiness and recovery exercises |

No full A–J item is INDEPENDENTLY_VERIFIED. This turn closes the reproduced
local fail-open paths, not the broad engineering mandate. Unimplemented items
are explicitly outstanding, not relabelled as external blockers.

## D01–D14 reassessment

All status entries below concern implemented local mechanisms, NOT full domain
acceptance. Common command U: PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=runtime
<venv>/bin/python -m unittest discover -s runtime/tests -v. Evidence:
logs/v09-full-unit.log and logs/corrected-full-unit.log. Common command N:
<venv>/bin/python verification/test_release_security.py. Evidence:
logs/corrected-security-negative.log. Full machine-readable argv, cwd, exit and
environment are in results.json and corrected-results.json. Environment is
Linux/CPython 3.11.2 as above. Independent verification status for EVERY row:
NOT PERFORMED. No row is complete at full acceptance scope.

| Domain | Status | Actual implementation / exact evidence command | Limitation / remaining dependency |
|---|---|---|---|
| D01 Data understanding | TESTED_LOCAL | data.py/measurement.py; U, period aggregation test | Ontology/profiling/reconciliation breadth |
| D02 Analysis | TESTED_LOCAL | intelligence.py/scheduling.py; U, multiperiod scheduling test | Domain breadth and production scale |
| D03 Management knowledge | TESTED_LOCAL | catalog.py/management.py; U and verify_cli_learning.py | General representation and reviewed domain content |
| D04 Skills | TESTED_LOCAL | catalog.py signed built-in manifests; U | Arbitrary Skill contracts and external custody |
| D05 Decision intelligence | TESTED_LOCAL | management.py/quality.py/scheduling.py; U | Downside/sensitivity/opportunity cost not completed |
| D06 Explanation | TESTED_LOCAL | frozen decision replay/explain in lifecycle; U | Richer causal/explanatory validation |
| D07 Forecast | TESTED_LOCAL | forecast.py/model_governance.py; verify_forecast_cli.py | Wider uncertainty/drift/risk domains |
| D08 Evidence | TESTED_LOCAL | signed-source/receipt/measurement; U, N, verify_signed_source_cli.py | External attestations; original security failures |
| D09 Issues | TESTED_LOCAL | detection.py/governance_queue.py; U candidate review test | Only performance candidates |
| D10 Learning | TESTED_LOCAL | advisory governed lifecycle; U, N, verify_cli_learning.py | Full governed model/Skill/policy breadth |
| D11 Effectiveness | TESTED_LOCAL | measurement.py quantitative observed deltas; U branch/period tests | Counterfactual and causal attribution |
| D12 Market | TESTED_LOCAL | signed-source fixture; verify_signed_source_cli.py | Authorized live market provider absent |
| D13 Governance | TESTED_LOCAL | authority/queue approval and learning guards; U and N | Deployment custody and external policy validation |
| D14 Trust/security | TESTED_LOCAL | narrow issuer/witness correction; N, U | Original fails 7 probes; external hardening, secret/IP closure and independent review open |

Commands verify_*.py above mean <venv>/bin/python verification/<name>.py
with PYTHONPATH=runtime and PYTHONDONTWRITEBYTECODE=1; exact raw argv and logs
are in both results ledgers. Each command is tied to actual execution, not
historical logs. Historical evidence shipped in source is NOT counted here.

## Gates A–G decision (full acceptance scope)

| Gate | Decision | Evidence / remaining condition |
|---|---|---|
| A Baseline/provenance | HOLD | Local hashes, bundle correspondence and deterministic rebuild pass; authorization, independent immutable custody, ancestry/redistribution, RC3 mismatch and 3.12 reproduction unresolved |
| B Core intelligence | HOLD | U passes bounded mechanisms; remaining C/D/E breadth not implemented |
| C Complete lifecycle | HOLD | Local CLI fixture passes; authorized independent executor and generalized acceptance absent |
| D Security/Trust | FAIL original; HOLD correction | N original 7 failures; corrected N passes; public exposure unresolved and external trust/hardening incomplete |
| E Deployment/integration | BLOCKED | Second DB and native API not implemented; approved two-node/provider infrastructure absent |
| F Independent acceptance | NOT GRANTED | This is local engineering, not independent reviewer execution; V4/V6/RC3 and exact environment outstanding |
| G Production authorization | LOCKED / NOT GRANTED | No production issuer, provider, operational approval or integration authorization |

## External acceptance blockers and delivery limits

Owner visibility action and written IP publication decision; private WORM
custody; GitHub/cache/recipient assessment; exact V4/V6 archives; RC3 archive
matching its pinned hash; CPython 3.12 clean environment and second independent
host; independently trusted publisher/key custody and witness checkpoint
retention; authorized live provider and independent observer; approved two-node
infrastructure; dependency redistribution/license evidence; independent reviewer
execution and production security/operations authority. Separately, second DB,
native API and broad intelligence/operations gaps require engineering, not just
external access. Nothing here authorizes production or application integration.

## Reproduction / evidence index

1. Verify delivery SHA256SUMS; extract BASELINE_REFERENCE.zip and verify its
   original SHA256SUMS. Preserve originals; do not execute historical logs.
2. Create a clean CPython 3.12 POSIX venv for the mandated follow-up (current
   evidence used 3.11.2); install audit-test-requirements.lock.txt; pip check.
3. Run U, all six verifiers, benchmark_v09.py, security test and manifests.
   Baseline negative harness is in scripts/test_release_security.py; set
   SEZAR_TEST_SOURCE to the extracted original root. Corrected harness is in
   verification/test_release_security.py. No fixture keys are production keys.
4. Run verify_v4_upgrade.py --from-schema N /exact/archive.zip for N=4,6,7,8.
   Verify the input archive hash first. Missing inputs remain blocked.
5. Run sh verification/verify_overlay.sh /exact/RC3.zip with documented legacy
   dependencies. Never bypass its hash guard or count an exit-2 guard as tests.
6. Run scripts/build_release.py SOURCE DESTINATION.zip twice with the SAME
   destination basename and compare SHA256. Build fixes ZIP metadata; Python/
   zlib differences can affect compression. Original basename must be
   SUPER_SEZAR_BRAIN_UNIFIED_NONPROD_v0.9.zip. Corrected basename must be
   SUPER_SEZAR_BRAIN_v0.9_SECURITY_CORRECTED_NONPROD.zip.

VERIFY_CURRENT.zip includes full fresh logs, inventories, exact argv/exit
ledgers, patch, scripts and this decision. It intentionally contains no original
source Git bundle; baseline source/history are separate restricted artifacts.
No new publisher signature was issued. Delivery SHA256SUMS is integrity data,
not a trusted publisher attestation. Private Drive ACL must be checked after
upload; files must not be given anyone/domain/public permissions.
