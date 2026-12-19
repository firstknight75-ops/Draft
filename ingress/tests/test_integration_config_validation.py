"""Recursive, fail-closed validation tests for the public integration config."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from sezar.integration import ConfigurationError, IntegrationConfig, SezarIntegrationClient


_DELETE = object()


class IntegrationConfigValidationTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.brain = self.root / "brain"
        self.runtime = self.root / "runtime"
        self.brain.mkdir(mode=0o700)
        self.runtime.mkdir()

        self.tokens = {
            name: f"config-validation-{name}-token-0000000000"
            for name in ("operator1", "reviewer1", "auditor1", "auditor2")
        }
        token_paths = {}
        for name, token in self.tokens.items():
            path = self.root / f"{name}.token"
            path.write_text(token + "\n", encoding="utf-8")
            path.chmod(0o600)
            token_paths[name] = path
        principals = {
            name: {
                "role": "auditor" if name.startswith("auditor") else "operator",
                "company": "ACME",
                "token_sha256": hashlib.sha256(token.encode("utf-8")).hexdigest(),
            }
            for name, token in self.tokens.items()
        }
        (self.brain / "principals.json").write_text(json.dumps(principals), encoding="utf-8")
        (self.brain / "deployment.json").write_text(
            json.dumps({"company": "ACME"}), encoding="utf-8")

        def binding(name):
            return {"principal": name, "token_file": str(token_paths[name])}

        self.data = {
            "contract": "sezar.integration-config/v1",
            "application_id": "external-app-erp-a",
            "brain": {
                "home": str(self.brain),
                "runtime_path": str(self.runtime),
                "python_executable": sys.executable,
                "timeout_seconds": 120,
            },
            "source": {
                "source_id": "erp-a",
                "source_types": ["csv"],
                "schema_versions": ["1.0"],
                "required_fields": ["company", "day"],
            },
            "binding": {
                "company_id": "ACME",
                "profile_name": "sales_metric",
                "owner_policy": {
                    "policy_id": "owner-erp-a-acme",
                    "mode": "OWNER_APPROVED_UNSIGNED",
                    "authorized_by": "application-owner",
                    "approval_reference": "owner-approval-2026",
                    "expires_at": "2027-01-01T00:00:00Z",
                    "evidence_types": ["business_actual"],
                },
                "requested_by": "external-app-erp-a",
            },
            "credentials": {
                "requester": binding("operator1"),
                "approver": binding("reviewer1"),
                "reconciler": binding("auditor1"),
            },
            "setup": {
                "author": binding("auditor1"),
                "approver": binding("auditor2"),
                "reason": "NONPROD config validation fixture",
                "grantees": ["operator1", "reviewer1"],
            },
            "registry_path": str(self.root / "submissions.json"),
        }

    def tearDown(self):
        self._tmp.cleanup()

    def _changed(self, path, value):
        data = deepcopy(self.data)
        target = data
        for part in path[:-1]:
            target = target[part]
        if value is _DELETE:
            del target[path[-1]]
        else:
            target[path[-1]] = value
        return data

    def _load(self, data):
        return IntegrationConfig.from_dict(data, base_dir=self.root)

    def _assert_invalid(self, data, code="CONFIG_INVALID"):
        with self.assertRaises(ConfigurationError) as caught:
            self._load(data)
        self.assertEqual(caught.exception.code, code)

    def test_valid_configuration_and_documented_defaults(self):
        config = self._load(self.data)
        self.assertEqual(config.binding.company_id, "ACME")
        self.assertEqual(config.credentials.reconciler.principal, "auditor1")

        data = self._changed(("brain", "python_executable"), _DELETE)
        data = self._changed_from(data, ("brain", "timeout_seconds"), _DELETE)
        for key in ("source_types", "schema_versions", "required_fields"):
            data = self._changed_from(data, ("source", key), _DELETE)
        config = self._load(data)
        self.assertEqual(config.brain.python_executable, sys.executable)
        self.assertEqual(config.brain.timeout_seconds, 120.0)
        self.assertEqual(config.source.source_types, ("csv",))
        self.assertEqual(config.source.schema_versions, ("1.0",))
        self.assertEqual(config.source.required_fields, ("company", "day"))
        self.assertEqual(config.setup.policy_id, "ingest-csv-governance")
        self.assertEqual(config.setup.policy_version, "v1")
        self.assertEqual(config.setup.permission, "evidence.ingest")

    def _changed_from(self, data, path, value):
        data = deepcopy(data)
        target = data
        for part in path[:-1]:
            target = target[part]
        if value is _DELETE:
            del target[path[-1]]
        else:
            target[path[-1]] = value
        return data

    def test_brain_section_positive_and_negative_cases(self):
        data = self._changed(("brain", "timeout_seconds"), 0.5)
        self.assertEqual(self._load(data).brain.timeout_seconds, 0.5)
        cases = [
            (("brain", "unexpected"), True),
            (("brain", "home"), 7),
            (("brain", "runtime_path"), _DELETE),
            (("brain", "python_executable"), ""),
            (("brain", "timeout_seconds"), True),
            (("brain", "timeout_seconds"), float("nan")),
        ]
        for path, value in cases:
            with self.subTest(path=path, value=value):
                self._assert_invalid(self._changed(path, value))

    def test_source_section_positive_and_negative_cases(self):
        data = self._changed(("source", "source_types"), ["csv", "excel"])
        self.assertEqual(self._load(data).source.source_types, ("csv", "excel"))
        cases = [
            (("source", "unknown"), "value"),
            (("source", "source_types"), "csv"),
            (("source", "source_types"), []),
            (("source", "schema_versions"), "1.0"),
            (("source", "required_fields"), ["company", 4]),
            (("source", "source_id"), _DELETE),
        ]
        for path, value in cases:
            with self.subTest(path=path, value=value):
                self._assert_invalid(self._changed(path, value))

    def test_binding_and_owner_policy_positive_and_negative_cases(self):
        data = self._changed(("binding", "owner_policy", "mode"), "SIGNED_REQUIRED")
        data = self._changed_from(data, ("binding", "owner_policy", "issuer_ids"), ["issuer-1"])
        config = self._load(data)
        self.assertEqual(config.binding.owner_policy.issuer_ids, ("issuer-1",))
        cases = [
            (("binding", "unknown"), True),
            (("binding", "requested_by"), 9),
            (("binding", "owner_policy", "unknown"), True),
            (("binding", "owner_policy", "policy_id"), _DELETE),
            (("binding", "owner_policy", "evidence_types"), "business_actual"),
            (("binding", "owner_policy", "evidence_types"), []),
            (("binding", "owner_policy", "issuer_ids"), "issuer-1"),
        ]
        for path, value in cases:
            with self.subTest(path=path, value=value):
                self._assert_invalid(self._changed(path, value))

    def test_credentials_and_individual_bindings_positive_and_negative_cases(self):
        data = self._changed(("credentials", "requester", "token_file"), "operator1.token")
        config = self._load(data)
        self.assertEqual(config.credentials.requester.token_file,
                         str((self.root / "operator1.token").resolve()))
        cases = [
            (("credentials", "unknown"), {}),
            (("credentials", "requester", "unknown"), True),
            (("credentials", "approver", "token_file"), 17),
            (("credentials", "reconciler"), _DELETE),
            (("credentials", "requester", "principal"), []),
        ]
        for path, value in cases:
            with self.subTest(path=path, value=value):
                self._assert_invalid(self._changed(path, value))

    def test_setup_and_setup_bindings_positive_and_negative_cases(self):
        data = self._changed_from(self.data, ("setup", "policy_id"), "custom-policy")
        data = self._changed_from(data, ("setup", "policy_version"), "v2")
        data = self._changed_from(data, ("setup", "permission"), "evidence.read")
        config = self._load(data)
        self.assertEqual(config.setup.policy_id, "custom-policy")
        self.assertEqual(config.setup.policy_version, "v2")
        self.assertEqual(config.setup.permission, "evidence.read")
        cases = [
            (("setup", "unknown"), True),
            (("setup", "author", "unknown"), True),
            (("setup", "approver", "token_file"), False),
            (("setup", "grantees"), "operator1"),
            (("setup", "grantees"), []),
            (("setup", "policy_id"), 7),
            (("setup", "reason"), _DELETE),
        ]
        for path, value in cases:
            with self.subTest(path=path, value=value):
                self._assert_invalid(self._changed(path, value))

    def test_setup_omission_and_explicit_null_contract(self):
        omitted = self._changed(("setup",), _DELETE)
        self.assertIsNone(self._load(omitted).setup)

        data = self._changed(("setup",), None)
        data = self._changed_from(data, ("brain", "home"), str(self.root / "does-not-exist"))
        with self.assertRaises(ConfigurationError) as caught:
            self._load(data)
        self.assertEqual(caught.exception.code, "CONFIG_INVALID")
        self.assertIn("setup", caught.exception.message)

    def test_nested_shape_errors_precede_filesystem_errors(self):
        data = self._changed(("brain", "home"), str(self.root / "does-not-exist"))
        data = self._changed_from(data, ("brain", "typo"), True)
        with self.assertRaises(ConfigurationError) as caught:
            self._load(data)
        self.assertEqual(caught.exception.code, "CONFIG_INVALID")
        self.assertIn("brain", caught.exception.message)
        self.assertIn("typo", caught.exception.message)

    def test_application_identity_supports_explicit_and_derived_bindings(self):
        omitted = self._changed(("application_id",), _DELETE)
        legacy = self._load(omitted)
        self.assertIsNone(legacy.application_id)
        self.assertTrue(legacy.resolved_application_id.startswith("derived-"))
        self.assertEqual(legacy.resolved_application_id,
                         self._load(deepcopy(omitted)).resolved_application_id)
        self._assert_invalid(self._changed(("application_id",), None))

        config = self._load(self.data)
        self.assertEqual(config.application_id, "external-app-erp-a")
        self.assertEqual(config.resolved_application_id, "external-app-erp-a")
        self.assertRegex(config.application_binding, r"^[0-9a-f]{64}$")
        self.assertEqual(config.application_binding, self._load(deepcopy(self.data)).application_binding)
        changed_source = self._changed(("source", "source_id"), "erp-b")
        self.assertNotEqual(config.application_binding,
                            self._load(changed_source).application_binding)
        changed_approver = self._changed(("credentials", "approver", "principal"), "auditor2")
        changed_approver = self._changed_from(
            changed_approver, ("credentials", "approver", "token_file"),
            str(self.root / "auditor2.token"))
        self.assertNotEqual(config.application_binding,
                            self._load(changed_approver).application_binding)

    def test_token_mode_is_enforced_without_changing_permissions(self):
        path = self.root / "operator1.token"
        path.chmod(0o644)
        with self.assertRaises(ConfigurationError) as caught:
            self._load(self.data)
        self.assertEqual(caught.exception.code, "TOKEN_FILE_PERMISSIONS_UNSAFE")
        self.assertEqual(path.stat().st_mode & 0o777, 0o644)

    def test_token_symlink_is_rejected(self):
        target = self.root / "operator1.token"
        link = self.root / "operator-link.token"
        link.symlink_to(target)
        data = self._changed(("credentials", "requester", "token_file"), str(link))
        with self.assertRaises(ConfigurationError) as caught:
            self._load(data)
        self.assertEqual(caught.exception.code, "TOKEN_FILE_UNSAFE")

    def test_stale_credential_fails_closed_on_reconstruction(self):
        config = self._load(self.data)
        client = SezarIntegrationClient(config)
        old_token = client.requester_client.tokens["operator1"]
        path = self.root / "operator1.token"
        path.write_text("stale-credential-value-000000000000000000\n", encoding="utf-8")
        path.chmod(0o600)
        self.assertEqual(client.requester_client.tokens["operator1"], old_token)
        with self.assertRaises(ConfigurationError) as caught:
            self._load(self.data)
        self.assertEqual(caught.exception.code, "CREDENTIAL_MISMATCH")

    def test_non_posix_token_platform_fails_closed(self):
        for platform in ("nt", "java"):
            with self.subTest(platform=platform), patch(
                    "ingress.integration.config._token_platform", return_value=platform):
                with self.assertRaises(ConfigurationError) as caught:
                    self._load(self.data)
                self.assertEqual(caught.exception.code, "TOKEN_FILE_PERMISSIONS_UNSUPPORTED")


if __name__ == "__main__":
    unittest.main()
