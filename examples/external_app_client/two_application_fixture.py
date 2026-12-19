"""Synthetic two-application NONPROD acceptance fixture.

Each application has an independent Brain home and explicit immutable
``application_id``.  The optional shared journal is deliberately negative-test
scaffolding: it must not become a shared Brain or a shared authorization domain.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys

if __package__ in (None, ""):  # allow direct script execution from the repo
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from sezar.integration import IntegrationConfig

try:
    from .synthetic_external_app import SyntheticExternalApplication
except ImportError:  # direct execution from the examples directory
    from synthetic_external_app import SyntheticExternalApplication

REPO_ROOT = Path(__file__).resolve().parents[2]
RUNTIME = REPO_ROOT / "SUPER_SEZAR_BRAIN_v0.9_SECURITY_CORRECTED_NONPROD" / "runtime"
COMPANY = "ACME"
# Keep A's established names for compatibility with the focused regression
# tests, but give B a completely separate credential namespace.  Token values
# are also application-specific; equal names in separate Brain homes would not
# demonstrate credential isolation.
PRINCIPALS = {
    "a": {
        "requester": "operator1", "approver": "reviewer1", "reconciler": "auditor1",
        "setup_author": "auditor1", "setup_approver": "auditor2",
    },
    "b": {
        "requester": "b-operator", "approver": "b-reviewer", "reconciler": "b-auditor",
        "setup_author": "b-auditor", "setup_approver": "b-setup-approver",
    },
}
ROLES = {
    "operator1": "operator", "reviewer1": "reviewer",
    "auditor1": "auditor", "auditor2": "auditor",
    "b-operator": "operator", "b-reviewer": "reviewer",
    "b-auditor": "auditor", "b-setup-approver": "auditor",
}


def _token_values(key: str, names: set[str]) -> dict[str, str]:
    return {
        name: f"n0-fixture-{key}-{name}-token-{index:012d}"
        for index, name in enumerate(sorted(names), start=1)
    }


def _write_brain_home(path: Path, key: str) -> None:
    path.mkdir(parents=True, exist_ok=True)
    path.chmod(0o700)
    names = set(PRINCIPALS[key].values())
    tokens = _token_values(key, names)
    principals = {
        name: {"role": ROLES[name], "company": COMPANY,
               "token_sha256": hashlib.sha256(tokens[name].encode()).hexdigest()}
        for name in names
    }
    (path / "principals.json").write_text(json.dumps(principals), encoding="utf-8")
    (path / "principals.json").chmod(0o600)
    (path / "deployment.json").write_text(json.dumps({"company": COMPANY}), encoding="utf-8")
    (path / "deployment.json").chmod(0o600)


def _write_tokens(root: Path, key: str) -> dict[str, str]:
    result = {}
    tokens = _token_values(key, set(PRINCIPALS[key].values()))
    for name, token in tokens.items():
        path = root / f"token-{name}.txt"
        path.write_text(token + "\n", encoding="utf-8")
        path.chmod(0o600)
        result[name] = str(path)
    return result


def _binding(tokens: dict[str, str], name: str) -> dict:
    return {"principal": name, "token_file": tokens[name]}


def _config(root: Path, *, key: str, application_id: str, source_id: str,
            registry_path: Path) -> dict:
    tokens = _write_tokens(root, key)
    names = PRINCIPALS[key]
    return {
        "contract": "sezar.integration-config/v1",
        "application_id": application_id,
        "brain": {"home": str(root / "brain"), "runtime_path": str(RUNTIME),
                  "python_executable": sys.executable, "timeout_seconds": 120},
        "source": {"source_id": source_id, "source_types": ["csv"],
                   "schema_versions": ["1.0"], "required_fields": ["company", "day"]},
        "binding": {
            "company_id": COMPANY, "profile_name": "sales_metric",
            "owner_policy": {
                "policy_id": f"owner-{source_id}-acme", "mode": "OWNER_APPROVED_UNSIGNED",
                "authorized_by": "application-owner",
                "approval_reference": f"owner-approval-{source_id}",
                "expires_at": "2027-01-01T00:00:00Z",
                "evidence_types": ["business_actual"]},
            "requested_by": application_id,
        },
        "credentials": {
            "requester": _binding(tokens, names["requester"]),
            "approver": _binding(tokens, names["approver"]),
            "reconciler": _binding(tokens, names["reconciler"]),
        },
        "setup": {
            "author": _binding(tokens, names["setup_author"]),
            "approver": _binding(tokens, names["setup_approver"]),
            "reason": f"NONPROD {application_id} independent initialization",
            "grantees": [names["requester"], names["approver"]],
        },
        "registry_path": str(registry_path),
    }


class TwoApplicationFixture:
    """Two independent applications, with an optional shared SDK journal."""

    def __init__(self, root: Path, *, shared_journal: bool = True):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.shared_journal = shared_journal
        journal = self.root / "shared-submissions.json" if shared_journal else None
        self.apps = {}
        self.configs = {}
        for key, application_id, source_id in (
                ("a", "external-app-a", "erp-a"),
                ("b", "external-app-b", "erp-b")):
            app_root = self.root / key
            _write_brain_home(app_root / "brain", key)
            registry = journal or (app_root / "submissions.json")
            data = _config(app_root, key=key, application_id=application_id, source_id=source_id,
                           registry_path=registry)
            config = IntegrationConfig.from_dict(data, base_dir=app_root)
            self.configs[key] = config
            self.apps[key] = SyntheticExternalApplication(config)

    def initialize(self) -> None:
        """Initialize and provision each independent Brain exactly once."""
        for app in self.apps.values():
            app.client.initialize()
            app.client.provision_governance()

    def reconstruct(self, key: str):
        """Simulate process restart with a new configuration/client graph."""
        config = IntegrationConfig.from_dict(
            json.loads(json.dumps({
                "contract": self.configs[key].contract,
                "application_id": self.configs[key].application_id,
                "brain": {"home": self.configs[key].brain.home,
                          "runtime_path": self.configs[key].brain.runtime_path,
                          "python_executable": self.configs[key].brain.python_executable,
                          "timeout_seconds": self.configs[key].brain.timeout_seconds},
                "source": {"source_id": self.configs[key].source.source_id,
                           "source_types": list(self.configs[key].source.source_types),
                           "schema_versions": list(self.configs[key].source.schema_versions),
                           "required_fields": list(self.configs[key].source.required_fields)},
                "binding": {
                    "company_id": self.configs[key].binding.company_id,
                    "profile_name": self.configs[key].binding.profile_name,
                    "owner_policy": {
                        "policy_id": self.configs[key].binding.owner_policy.policy_id,
                        "mode": self.configs[key].binding.owner_policy.mode,
                        "authorized_by": self.configs[key].binding.owner_policy.authorized_by,
                        "approval_reference": self.configs[key].binding.owner_policy.approval_reference,
                        "expires_at": self.configs[key].binding.owner_policy.expires_at,
                        "evidence_types": list(self.configs[key].binding.owner_policy.evidence_types),
                        "issuer_ids": list(self.configs[key].binding.owner_policy.issuer_ids)},
                    "requested_by": self.configs[key].binding.requested_by},
                "credentials": {
                    name: {"principal": getattr(self.configs[key].credentials, name).principal,
                           "token_file": getattr(self.configs[key].credentials, name).token_file}
                    for name in ("requester", "approver", "reconciler")},
                "registry_path": self.configs[key].registry_path,
            })), base_dir=self.root)
        # The serialized setup is intentionally omitted only for this restart
        # helper; runtime submission/reconciliation does not need provisioning.
        return SyntheticExternalApplication(config)


def main() -> int:
    import tempfile
    with tempfile.TemporaryDirectory(prefix="n0-two-app-") as directory:
        fixture = TwoApplicationFixture(Path(directory), shared_journal=True)
        fixture.initialize()
        results = {}
        for key, app in fixture.apps.items():
            batch = f"acceptance-{key}"
            raw = app.build_batch(batch)
            pending = app.submit(raw, batch)
            results[key] = {"pending_request_id": pending["request_id"]}
            if pending["awaiting_approval"]:
                app.approve(pending["request_id"], reason="NONPROD independent approval")
                results[key]["accepted"] = app.submit(raw, batch)["status"]
        print(json.dumps(results, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
