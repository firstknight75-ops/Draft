"""D14 trust-boundary and local security tests. Added for final acceptance; not run in BRAIN-07."""
import base64
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from hashlib import sha256

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from rc3.independent.data import stable
from rc3.independent.deployment import verify_skill_release
from rc3.independent.authority import source_config
from rc3.independent.__main__ import invoke
from rc3.independent.governance import Governance
from rc3.independent.store import Brain
from rc3.independent.trust import MappingCipher
from rc3.independent.trust_boundary import (
    TrustBoundaryError, read_private, safe_child, verify_database, verify_local,
)


class TrustBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        os.chmod(self.temp.name, 0o700)
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def private_file(self, name, content=b"private"):
        path = self.root / name
        path.write_bytes(content)
        os.chmod(path, 0o600)
        return path

    def brain(self):
        return Brain(self.root, {"auditor": "auditor", "operator": "operator",
                                 "reviewer": "reviewer"}, initialize=True, company="ACME")

    def test_private_file_read_is_bounded(self):
        path = self.private_file("config.json", b'{"ok":true}')
        self.assertEqual(read_private(path, max_bytes=32), b'{"ok":true}')
        with self.assertRaises(TrustBoundaryError):
            read_private(path, max_bytes=4)

    def test_symlink_file_rejected(self):
        target = self.private_file("target")
        link = self.root / "link"
        link.symlink_to(target)
        with self.assertRaises(TrustBoundaryError):
            read_private(link)

    def test_symlink_directory_rejected(self):
        link = self.root / "directory-link"
        link.symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(TrustBoundaryError):
            safe_child(link, "file")

    def test_hard_linked_secret_rejected(self):
        target = self.private_file("secret")
        alias = self.root / "alias"
        os.link(target, alias)
        with self.assertRaises(TrustBoundaryError):
            read_private(target)

    def test_group_readable_secret_rejected(self):
        path = self.private_file("weak-secret")
        os.chmod(path, 0o640)
        with self.assertRaises(TrustBoundaryError):
            read_private(path)

    def test_group_writable_workspace_rejected(self):
        os.chmod(self.root, 0o770)
        with self.assertRaises(TrustBoundaryError):
            safe_child(self.root, "credential")

    def test_path_traversal_rejected(self):
        for name in ("../outside", "..", "/etc/passwd", "sub/file", "..\\outside", "C:\\secret"):
            with self.subTest(name=name), self.assertRaises(TrustBoundaryError):
                safe_child(self.root, name)

    def test_safe_child_stays_in_workspace(self):
        self.assertEqual(safe_child(self.root, "issuer.pem"), self.root / "issuer.pem")

    def test_database_and_audit_chains_verify_on_clean_store(self):
        brain = self.brain()
        try:
            self.assertTrue(verify_local(brain)["verified"])
        finally:
            brain.db.close()

    def test_journal_tampering_fails_closed(self):
        brain = self.brain()
        try:
            with brain.db.transaction() as conn:
                brain.event(conn, "auditor", "security_test", "r1", {"safe": True})
            with brain.db.transaction() as conn:
                conn.execute("DROP TRIGGER journal_no_change")
                conn.execute("UPDATE journal SET details='{}' WHERE action='security_test'")
            with self.assertRaises(ValueError):
                verify_database(brain.db.connection)
        finally:
            brain.db.close()

    def test_governance_event_tampering_fails_closed(self):
        brain = self.brain()
        try:
            Governance(brain).record_denial("auditor", "test", {"x": 1}, "PermissionError")
            with brain.db.transaction() as conn:
                conn.execute("DROP TRIGGER governance_authorization_events_no_update")
                conn.execute("UPDATE governance_authorization_events SET details='{}'")
            with self.assertRaises(TrustBoundaryError):
                verify_database(brain.db.connection)
        finally:
            brain.db.close()

    def test_backup_checks_both_audit_chains(self):
        brain = self.brain()
        try:
            Governance(brain).record_denial("auditor", "test", {"x": 1}, "PermissionError")
            backup = brain.backup("auditor", "known-good.sqlite")
            connection = sqlite3.connect(backup)
            connection.row_factory = sqlite3.Row
            try:
                self.assertTrue(verify_database(connection)["verified"])
            finally:
                connection.close()
        finally:
            brain.db.close()

    def test_tampered_backup_is_rejected(self):
        brain = self.brain()
        try:
            Governance(brain).record_denial("auditor", "test", {"x": 1}, "PermissionError")
            backup = brain.backup("auditor", "tamper.sqlite")
            connection = sqlite3.connect(backup)
            try:
                connection.execute("DROP TRIGGER governance_authorization_events_no_update")
                connection.execute("UPDATE governance_authorization_events SET details='{}'")
                connection.commit()
            finally:
                connection.close()
            connection = sqlite3.connect(backup)
            connection.row_factory = sqlite3.Row
            try:
                with self.assertRaises(TrustBoundaryError):
                    verify_database(connection)
            finally:
                connection.close()
        finally:
            brain.db.close()

    def test_mapping_cipher_binds_actor_and_request(self):
        cipher = MappingCipher(os.urandom(32))
        sealed = cipher.seal("actor-a", "request-1", {"ID_1": "private"})
        self.assertEqual(cipher.unseal("actor-a", "request-1", sealed), {"ID_1": "private"})
        with self.assertRaises(Exception):
            cipher.unseal("actor-b", "request-1", sealed)
        with self.assertRaises(Exception):
            cipher.unseal("actor-a", "request-2", sealed)

    def test_mapping_cipher_nonce_uniqueness(self):
        cipher = MappingCipher(os.urandom(32))
        nonces = set()
        for index in range(128):
            value = cipher.seal("actor", f"request-{index}", {"x": index})
            raw = base64.b64decode(value.split(":", 2)[2])
            nonces.add(raw[:12])
        self.assertEqual(len(nonces), 128)

    def test_mapping_cipher_tamper_rejected(self):
        cipher = MappingCipher(os.urandom(32))
        value = cipher.seal("actor", "request", {"secret": "x"})
        raw = bytearray(base64.b64decode(value.split(":", 2)[2]))
        raw[-1] ^= 1
        changed = "aesgcm:v1:" + base64.b64encode(raw).decode()
        with self.assertRaises(Exception):
            cipher.unseal("actor", "request", changed)

    def test_evidence_issuer_revocation_is_fail_closed(self):
        path = self.private_file("evidence_issuers.json",
                                 json.dumps({"issuer-a": {"kinds": ["demand_actual"],
                                                          "status": "REVOKED"}}).encode())
        brain = type("BrainRef", (), {"db": type("DBRef", (), {"path": self.root / "brain.sqlite"})(),
                                       "_private": staticmethod(Brain._private)})()
        with self.assertRaises(PermissionError):
            source_config(brain, "issuer-a")

    def test_signed_evidence_receipt_replay_rejected(self):
        brain = self.brain()
        try:
            row = {"company": "ACME", "product": "SKU-1", "day": "2026-12-14", "units": "5"}
            mapping = {key: key for key in row}
            manifest = {"company": "ACME", "kind": "demand_actual"}
            receipt = "d14-replay-receipt"
            signed = (receipt, manifest, "signature-placeholder", "key-pin")
            brain._ingest("operator", "demand_actual", "issuer-a", [row], mapping,
                          "2026-12-14", signed_export=signed)
            with self.assertRaises(PermissionError):
                brain._ingest("operator", "demand_actual", "issuer-a", [row], mapping,
                              "2026-12-14", signed_export=signed)
        finally:
            brain.db.close()

    def test_cli_sensitive_operation_cannot_bypass_governance(self):
        brain = self.brain()
        try:
            with self.assertRaises(PermissionError):
                invoke(brain, "operator", "ingest", {})
        finally:
            brain.db.close()

    def _skill(self, status="ACTIVE", valid_from=None, expires_at=None, revoked=False):
        private = Ed25519PrivateKey.generate()
        public = private.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)
        self.private_file("skill-key.pem", public)
        now = datetime.now(timezone.utc)
        from rc3.independent.catalog import skill_manifest
        manifest = skill_manifest("ACME", "inventory", "v1")
        entry = {"public_key_file": "skill-key.pem", "public_key_sha256": sha256(public).hexdigest(),
                 "status": status,
                 "valid_from": valid_from or (now - timedelta(days=1)).isoformat().replace("+00:00", "Z"),
                 "expires_at": expires_at or (now + timedelta(days=1)).isoformat().replace("+00:00", "Z")}
        self.private_file("skill_issuer_keys.json", json.dumps({"publisher-1": entry}).encode())
        envelope = {"contract": "brain.skill-signature/v2", "key_id": "publisher-1",
                    "purpose": "skill-release", "source": "publisher-1",
                    "scope": {"company": "ACME", "kind": "inventory"},
                    "version": "v1", "manifest": manifest}
        body = {"manifest": manifest, "signature": base64.b64encode(
            private.sign(stable(envelope).encode())).decode(), "key_id": "publisher-1"}
        if revoked:
            digest = sha256(stable(manifest).encode()).hexdigest()
            self.private_file("revoked_skill_manifests.json", json.dumps([digest]).encode())
        return body

    def verify_skill(self, body):
        return verify_skill_release(self.root, Brain._private, None, "ACME", "inventory", body)

    def test_trusted_versioned_skill_signature_accepted(self):
        self.verify_skill(self._skill())

    def test_unregistered_skill_key_rejected(self):
        body = self._skill()
        body["key_id"] = "unknown"
        with self.assertRaises(PermissionError):
            self.verify_skill(body)

    def test_revoked_skill_key_rejected(self):
        with self.assertRaises(PermissionError):
            self.verify_skill(self._skill(status="REVOKED"))

    def test_expired_skill_key_rejected(self):
        with self.assertRaises(PermissionError):
            self.verify_skill(self._skill(expires_at="2001-01-01T00:00:00Z"))

    def test_not_yet_valid_skill_key_rejected(self):
        with self.assertRaises(PermissionError):
            self.verify_skill(self._skill(valid_from="2999-01-01T00:00:00Z"))

    def test_skill_signature_tampering_rejected(self):
        body = self._skill()
        body["signature"] = base64.b64encode(bytes(64)).decode()
        with self.assertRaises(Exception):
            self.verify_skill(body)

    def test_skill_manifest_scope_tampering_rejected(self):
        body = self._skill()
        body["manifest"]["company"] = "OTHER"
        with self.assertRaises(ValueError):
            self.verify_skill(body)

    def test_revoked_skill_manifest_rejected(self):
        with self.assertRaises(PermissionError):
            self.verify_skill(self._skill(revoked=True))

    def test_cross_company_skill_scope_rejected(self):
        body = self._skill()
        with self.assertRaises(ValueError):
            verify_skill_release(self.root, Brain._private, None, "OTHER", "inventory", body)

    def test_legacy_single_pinned_skill_signature_compatibility(self):
        private = Ed25519PrivateKey.generate()
        public = private.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)
        self.private_file("skill_issuer_public.pem", public)
        from rc3.independent.catalog import skill_manifest
        manifest = skill_manifest("ACME", "inventory", "legacy-v1")
        body = {"manifest": manifest, "signature": base64.b64encode(private.sign(stable(manifest).encode())).decode()}
        verify_skill_release(self.root, Brain._private, sha256(public).hexdigest(), "ACME", "inventory", body)


if __name__ == "__main__":
    unittest.main()
