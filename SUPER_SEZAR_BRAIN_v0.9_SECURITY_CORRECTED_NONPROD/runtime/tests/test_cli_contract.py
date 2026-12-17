"""End-to-end brain.cli/v1 contract validation and D13 regression coverage."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

_RUNTIME = Path(__file__).resolve().parents[1]
_PACKAGE = _RUNTIME.parent
_VERIFICATION = _PACKAGE / "verification"
if str(_VERIFICATION) not in sys.path:
    sys.path.insert(0, str(_VERIFICATION))

from rc3.independent.store import Brain
from rc3.independent.cli_contract import CLIContractError, load_request_validator, validate_request
from governed_cli import governed_cli_call
from check_cli_contract import check_contract


class CLIContractRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.directory = self.root / "brain"
        self.directory.mkdir(mode=0o700)
        self.roles = {"audit": "auditor"}
        self.tokens = {"audit": "cli-contract-test-token-auditor-0001"}
        self._write_principals()
        self._write_deployment()

    def _write_principals(self):
        principals = {
            name: {"role": role, "company": "ACME",
                   "token_sha256": sha256(self.tokens[name].encode()).hexdigest()}
            for name, role in self.roles.items()
        }
        path = self.directory / "principals.json"
        path.write_text(json.dumps(principals), encoding="utf-8")
        path.chmod(0o600)

    def _write_deployment(self):
        path = self.directory / "deployment.json"
        path.write_text(json.dumps({"company": "ACME"}), encoding="utf-8")
        path.chmod(0o600)

    def _initialize(self):
        brain = Brain(self.directory, self.roles, initialize=True, company="ACME")
        brain.db.close()

    def _cli(self, request, *, initialize=False):
        command = [sys.executable, "-m", "rc3.independent", "--directory", str(self.directory),
                   "--actor", next(iter(self.roles))]
        if initialize:
            command.append("--initialize")
        return subprocess.run(command, input=json.dumps(request), text=True, capture_output=True,
                              cwd=_RUNTIME,
                              env={**os.environ, "SEZAR_BRAIN_TOKEN": self.tokens[next(iter(self.roles))]})

    def _response(self, result):
        self.assertTrue(result.stdout.strip(), msg=result.stderr)
        return json.loads(result.stdout)

    def test_valid_health_without_input_remains_compatible(self):
        self._initialize()
        result = self._cli({"contract": "brain.cli/v1", "operation": "health"})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        body = self._response(result)
        self.assertTrue(body["ok"])
        self.assertEqual(body["result"]["database"], "ok")

    def test_missing_contract_or_operation_is_rejected_at_entrypoint(self):
        for request in ({"operation": "health"}, {"contract": "brain.cli/v1"}):
            result = self._cli(request, initialize=True)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(self._response(result)["error"], "CLIContractError")
            self.assertFalse((self.directory / "brain.sqlite").exists())

    def test_unknown_and_internal_only_operations_are_rejected(self):
        for operation in ("not_a_command", "policy_revoke", "governance_policy_revoke"):
            result = self._cli({"contract": "brain.cli/v1", "operation": operation}, initialize=True)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(self._response(result)["error"], "CLIContractError")
            self.assertFalse((self.directory / "brain.sqlite").exists())

    def test_operation_input_constraints_reject_before_brain_initialization(self):
        requests = [
            {"contract": "brain.cli/v1", "operation": "market_position",
             "input": {"company": "ACME", "unexpected": True}},
            {"contract": "brain.cli/v1", "operation": "governance_execute", "input": {}},
            {"contract": "brain.cli/v1", "operation": "context_create", "input": {"company": "ACME"}},
        ]
        for request in requests:
            result = self._cli(request, initialize=True)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(self._response(result)["error"], "CLIContractError")
            self.assertFalse((self.directory / "brain.sqlite").exists())

    def test_unexpected_top_level_property_is_rejected(self):
        result = self._cli({"contract": "brain.cli/v1", "operation": "health", "extra": True},
                           initialize=True)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self._response(result)["error"], "CLIContractError")
        self.assertFalse((self.directory / "brain.sqlite").exists())

    def test_nested_d13_payload_is_validated_before_request_creation(self):
        request = {"contract": "brain.cli/v1", "operation": "governance_request",
                   "input": {"operation": "market_position", "input": {"company": "ACME"}}}
        result = self._cli(request, initialize=True)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self._response(result)["error"], "CLIContractError")
        self.assertFalse((self.directory / "brain.sqlite").exists())

    def test_governance_commands_share_the_same_validation_boundary(self):
        invalid = self._cli({"contract": "brain.cli/v1", "operation": "governance_audit_read"},
                            initialize=True)
        self.assertEqual(invalid.returncode, 1)
        self.assertEqual(self._response(invalid)["error"], "CLIContractError")
        self.assertFalse((self.directory / "brain.sqlite").exists())
        self._initialize()
        valid = self._cli({"contract": "brain.cli/v1", "operation": "governance_audit_read", "input": {}})
        self.assertEqual(valid.returncode, 0, valid.stdout + valid.stderr)
        self.assertTrue(self._response(valid)["ok"])

    def test_missing_and_malformed_contract_files_fail_closed(self):
        missing = self.root / "missing.schema.json"
        malformed = self.root / "malformed.schema.json"
        malformed.write_text("{not-json", encoding="utf-8")
        for path in (missing, malformed):
            with self.assertRaises(CLIContractError):
                load_request_validator(path)
        with self.assertRaises(CLIContractError):
            validate_request({"contract": "brain.cli/v1", "operation": "health"}, missing)

    def test_dispatcher_and_schema_have_exact_operation_parity(self):
        result = check_contract(_PACKAGE)
        self.assertEqual(result["operation_count"], 120)
        self.assertIn("context_create", result["operations"])
        self.assertNotIn("policy_revoke", result["operations"])

    def test_protected_operation_retains_d13_request_approval_execute_path(self):
        self.roles = {"operator": "operator", "reviewer": "reviewer",
                      "auditor_a": "auditor", "auditor_b": "auditor"}
        self.tokens = {
            "operator": "cli-contract-test-token-operator-0001",
            "reviewer": "cli-contract-test-token-reviewer-0001",
            "auditor_a": "cli-contract-test-token-auditor-a-0001",
            "auditor_b": "cli-contract-test-token-auditor-b-0001",
        }
        self._write_principals()
        brain = Brain(self.directory, self.roles, initialize=True, company="ACME")
        brain.db.close()
        row = {"company": "ACME", "product": "SKU-1", "day": "2026-12-10", "units": "12"}
        payload = {"kind": "demand_actual", "source": "cli-contract-test", "rows": [row],
                   "mapping": {key: key for key in row}, "as_of": "2026-12-14"}
        response = governed_cli_call(_RUNTIME, self.directory, self.tokens, self.roles,
                                     "operator", "ingest", payload)
        self.assertTrue(response.get("ok"), response)
        check = Brain(self.directory, self.roles, company="ACME")
        try:
            self.assertEqual(check.db.one("SELECT COUNT(*) FROM evidence")[0], 1)
            self.assertEqual(check.db.one("SELECT COUNT(*) FROM governance_execution_receipts")[0], 1)
        finally:
            check.db.close()


if __name__ == "__main__":
    unittest.main()
