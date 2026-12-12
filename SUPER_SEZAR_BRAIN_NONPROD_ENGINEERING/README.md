# SUPER SEZAR BRAIN | NONPROD engineering delivery (completion artifact)

Run **runtime/** with Python 3.11+ on Linux/POSIX (verified on 3.11.2; 3.12 is the documented
target and has not been re-verified here). Runtime dependencies are the Python standard library
only. This is an independent, scoped engineering build: it has no dependency on the SUPER SEZAR
application, and application integration is a separate future phase.

**Status: ACCEPTANCE PENDING.** Production authorization is LOCKED. Read
`reports/BRAIN_FINAL_TECHNICAL_ACCEPTANCE_REPORT.md` and
`reports/BRAIN_KNOWN_LIMITATIONS_AND_BLOCKERS.md` before relying on anything here.

## Verify, install and run

```bash
sha256sum -c SHA256SUMS
cd runtime
export PYTHONPATH="$PWD"
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -t . -v   # 65 tests
```

The service account must own the storage directory (0700), config (0600) and database (0600).
Generate one high-entropy token per role holder (for example `secrets.token_urlsafe(48)`), store
the raw token in your credential manager, and place only its SHA-256 (hex) in `principals.json`:

```json
{
  "operator1": {"role": "operator", "token_sha256": "…64 hex…"},
  "reviewer1": {"role": "reviewer", "token_sha256": "…", "totp_secret_b32": "JBSWY3DPEHPK3PXP"},
  "auditor1":  {"role": "auditor",  "token_sha256": "…", "totp_secret_b32": "…"}
}
```

Roles are `operator`, `reviewer`, `auditor`, `ai_operator`. If a reviewer or auditor has
`totp_secret_b32`, a valid TOTP **must** accompany the call; `health` reports any privileged
principal that has not enrolled.

`--initialize` creates the private directory and database. It must be run once by an auditor:

```bash
mkdir -p /absolute/private/brain-data && chmod 700 /absolute/private/brain-data
# write principals.json (0600) into that directory first
printf '%s\n' '{"contract":"brain.cli/v1","operation":"health"}' |
  SEZAR_BRAIN_TOKEN="…" SEZAR_BRAIN_MFA_CODE="123456" \
  python3 -m rc3.independent --directory /absolute/private/brain-data \
    --actor auditor1 --initialize
```

The process exits after each request. Re-run with the same directory and omit `--initialize`;
history persists. The database is upgraded in place from schema v1 to v2 on first open.

## Operations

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
| knowledge_register | doc_id, version, kind, title, body, applicability, effect, effective_from, effective_to, provenance | operator, reviewer |
| knowledge_approve / knowledge_retire | kid [, reason] | reviewer |
| knowledge_library | none | operator, reviewer, auditor |
| knowledge_applicable | context, on | any |
| knowledge_conflicts | doc_id | operator, reviewer, auditor |
| audit_verify | none | reviewer, auditor |
| forecast | company, product, history, horizon_days, method, assumptions | operator, reviewer |
| forecast_actualize | forecast_id, observations | operator, reviewer |
| case_open | company, category, severity, summary, expected, evidence_ids, product, owner | operator |
| case_triage / case_action | case_id, severity\|action_taken [, decision_id] | reviewer |
| case_resolve | case_id, actual, evidence_ids | reviewer |
| case_close | case_id, verdict | auditor |
| case_get / case_board | case_id \| company | any staff role |
| objective_define | company, name, kpi, unit, target, direction, period_start, period_end, context_evidence | operator, reviewer |
| objective_measure | objective_id, day, value, evidence_id | operator |
| objective_assess | objective_id | operator, reviewer, auditor |
| config_set | key, value | reviewer |
| config_get / config_effective | key \| none | any staff role |

Inventory canonical fields: company, product, day, on_hand, average_daily_demand,
demand_sd_daily, lead_time_days. Outcome: company, product, day, expected, actual. Market:
company, product, day, competitor, price, currency. Map each field to one input column. Dates are
YYYY-MM-DD. Decimal strings preserve trailing zeros; integers are also accepted. An unrecognised
`kind` is an **error**, not an empty success. Rows older than 30 days are marked `STALE` and are
preserved as `INSUFFICIENT`; a recommendation on them is refused.

Policy requires `service_level_z` and `review_period_days`. Each regression check names
`evidence_id` and `candidate` (HOLD or REPLENISH). Learning actions: review, approve, publish,
adopt, rollback. Adoption runs the regression gate, which must prove a behavioural difference or
the state becomes `NO_BEHAVIOURAL_EFFECT`. The proposer cannot approve. Recommendations always
require human review; the Brain never executes an ERP action (`execution: PROHIBITED`).

Errors are returned as `{"ok": false, "error": "<STABLE_CODE>", "message": "…"}` with exit 1.

## Trust

Trust uses operator-provisioned `SEZAR_TRUST_ENDPOINT` and `SEZAR_TRUST_TOKEN`. The endpoint must
accept `{"contract":"brain.trust/v1","records":[...]}` and return
`{"action":"REVIEW","records":[...]}` or `NO_ACTION` with the original encoded rows. HTTPS only,
no redirects, 256 KiB cap. If unset, local calculations still work and external requests fail
closed. **Known defect:** a crash between the `sent` and `restored` states leaves the local
name-mapping in the database; see the limitations report.

## License (optional)

If `<directory>/license.json` exists, it is verified offline with `SEZAR_LICENSE_SECRET`
(HMAC-SHA256). `health` reports `UNLICENSED` or `LICENSED`. This is a symmetric mechanism, not an
asymmetric release signature.

## Backup and recovery

Run backup as an auditor with a new basename ending in `.sqlite`; the file is created in private
storage and existing files are rejected. Back up `principals.json` separately through your secret
manager. To recover: new 0700 directory, 0600 copy of the snapshot named `brain.sqlite`, a
correctly permissioned `principals.json`, then run `health` and replay a known decision. Do not
overwrite a running database. Snapshots contain protected business records.

## Verification

```bash
PYTHONPATH="$PWD/runtime" PYTHONDONTWRITEBYTECODE=1 python3 verification/verify_runtime.py
PYTHONPATH="$PWD/runtime" PYTHONDONTWRITEBYTECODE=1 python3 verification/verify_cli_learning.py
```

The first exercises HTTPS transport on loopback and benchmarks the local decision path; the
second reproduces the full A–E learning cycle through the installed CLI.

Legacy regression is separate and **currently BLOCKED**: `verification/verify_overlay.sh`
requires `SUPER_SEZAR_RC3_PHASE1_2026-12-12_NONPROD_v3.zip` (`2ff5c711…`), which is not in this
repository and cannot be fetched.

See `reports/` for the full evidence package. This artifact carries hashes for verification; its
integrity metadata is unsigned.
