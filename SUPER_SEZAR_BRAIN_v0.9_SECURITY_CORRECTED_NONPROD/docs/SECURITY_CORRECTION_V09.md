# v0.9 NONPROD security correction (not an accepted release)

Original published source SHA256:
09b7b4df3246b47b5b23ee8960bd42fc6f9862293aa2553caca85dfd86e88209

No product-definition or UIA change. Two runtime modules are changed:
- execution_adapter.py rejects explicitly revoked, expired and not-yet-valid
  authorities. Removal from the registry and pin mismatch continue to revoke.
  Legacy undated entries remain compatible; production policy must require
  issuer validity windows. This is not a complete managed issuer lifecycle.
- audit_integrity.py requires an operator-provisioned, owner-only
  audit_witnesses.json registry for SIGNED_PREFIX verification. JSON keys are
  SHA256 of the raw 32-byte public key; values require status ACTIVE,
  valid_from and expires_at (UTC timestamps ending Z). Caller-supplied keys
  cannot authorize themselves. Known zero/identity keys are rejected.
  Missing registry fails closed. No registry is shipped with authorized keys.

Local chain-only checking does NOT attest independent history retention.
Witness expiry/revocation blocks current prefix verification; a governed
historical-review procedure is not implemented. Rotation is operator managed:
verify/export a checkpoint under the old key before retiring it, provision the
new key through independently authenticated custody, retain prior registry
versions and checkpoints in independently controlled immutable storage, and
rehearse restore. No independent witness/storage service was available here.
Do not silently replace a checkpoint or treat a shorter local chain as an
independently attested history. Operator filesystem custody remains trusted.

Run:
python -m venv /absolute/private/env
/absolute/private/env/bin/python -m pip install -r verification/audit-test-requirements.lock.txt
PYTHONPATH=runtime /absolute/private/env/bin/python -m unittest discover -s runtime/tests -v
/absolute/private/env/bin/python verification/test_release_security.py

The original source remains unchanged. This correction is unsigned, NONPROD,
and requires independent review, provider tests and the remaining acceptance
work. No production or application-integration authorization is granted.
