# SUPER SEZAR BRAIN v0.9 — engineering and acceptance report

**Disposition: tested NONPROD increment. Independent acceptance and production remain open.**

## Verified identity and changes
- Repository `firstknight75-ops/Draft`, branch `main`, commit
  `279a90bcb3cc3d64e1b37e25beeaf65ef18221a2`. Its v0.8 source tree and
  verification contents match the two extracted archives byte-for-byte.
  v0.8 source: 167,694 bytes and SHA-256
  `2381b847a8ece00042bd645cb35be3999ef3dd032e9480edb8649185060379d5`.
  Verification: 28,998 bytes and SHA-256
  `60d69dab5913bd2327dabef37242ed15cb029b057597483735d56fb28932b200`.
- v0.9 local branch `intelligence-v09` commit
  `56a8ba1c5609535143efd08fbef348ee6c70cf66`. All 90 ZIP file members,
  counting the manifest, map byte-for-byte to this pinned commit. The local
  Git bundle records the new and imported v0.8 branches. It establishes
  archive-to-source correspondence without rewriting the historical commits.
- The schema 8 management lifecycle, legacy Skills, forecast, governance,
  SQLite and file exchange remain in operation. Schema 9 adds automatic
  performance candidate generation under reviewer policies, entity-aware
  multi-day observations, resource scheduling across periods, linked audit
  records with independently checkable signed-prefix support and queue counts.
- The standalone path exercised branch measurement through the existing signed
  file exchange fixture. The audit checks detected altered records, invalid
  signatures and history truncated below a signed checkpoint. Missing required
  observation days now cause the new entity-aware calculation to stop.

## Verification
The v0.8 baseline reproduced 41/41 from its archive. The final v0.9 archive
passed 46/46 after a fresh install and clean extraction. Ten additional
verifications passed, including V4/V6/V7/V8 migrations, authorized source
signing, replay and representative integration. All 89 internal manifest
entries match before and after verification. A byte-identical rebuild of
the source ZIP succeeded. Commands, full logs and the A–N, D01–D14 and A–G
evidence maps are in the verification archive.

Measured on this host for one synthetic run: 500 rows ingested in 0.290 s;
one performance rollup in 0.018 s; one detection event in 0.014 s;
32 initiatives in 0.062 s with a 15,000-node cap. The last run returned a
bounded feasible schedule, not a proof of optimality. See the raw benchmark
log. No production workload SLA or latency percentile is inferred.

## Acceptance decision
Candidate detection currently consumes performance snapshots, and the more
general measurements are quantitative. Causal attribution, learning across
all policy/Skill/model tracks and broad core-intelligence expansion are open.
Current SQLite remains the only backed adapter. The local hash chain detects
divergence from a separately retained signed checkpoint. Governance of
independent witness keys, rotation, revocation and storage is a separate
deployment matter. Live ERP, physical two-server isolation, production egress
and real-client evidence were unavailable. Existing RC3 provenance exceptions
and dependency redistribution evidence remain open.

The integrity manifest is signed with a dedicated self-issued **NONPROD**
Ed25519 key and has an offline verification helper. It does not establish an
independently trusted publisher identity. Automated review rejected the
attempt to upload the full source tree to the **public** GitHub repository
because potentially proprietary material would be disclosed without explicit
public publication authorization. The action was not repeated or bypassed.
The source and verification archives are privately delivered in the Library.
No branch or immutable GitHub Release was created remotely.

Production is **LOCKED**, with no authorization for application integration.

**Source ZIP SHA-256:** `09b7b4df3246b47b5b23ee8960bd42fc6f9862293aa2553caca85dfd86e88209`.
