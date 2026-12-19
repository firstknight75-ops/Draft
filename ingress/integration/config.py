"""Versioned configuration for the public external-application integration surface.

``sezar.integration-config/v1`` is the only configuration contract external
applications need. It is validated fail-closed at load time against the real
NONPROD Brain home (``principals.json`` and ``deployment.json``), so custody and
company-binding mistakes surface as :class:`~ingress.integration.errors.ConfigurationError`
before any Brain call is made.

Relative paths are resolved against the directory of the configuration file
(``from_file``) or against ``base_dir`` (``from_dict``).
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
import math
import os
from pathlib import Path
import stat
import sys

from .errors import ConfigurationError

CONFIG_CONTRACT = "sezar.integration-config/v1"
_SUPPORTED_SCHEMA_VERSIONS = frozenset({"1.0"})
_SUPPORTED_MODES = frozenset({"OWNER_APPROVED_UNSIGNED", "SIGNED_REQUIRED"})


def _require_str(value, name: str, *, max_length: int = 4096) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > max_length:
        raise ConfigurationError("CONFIG_INVALID", f"{name} must be a non-empty string")
    return value


def _section(value, path: str, *, allowed: set[str], required: tuple[str, ...] = ()) -> dict:
    """Validate one configuration object before any filesystem access."""
    if not isinstance(value, dict):
        raise ConfigurationError("CONFIG_INVALID", f"{path} must be an object")
    unknown = [key for key in value if key not in allowed]
    if unknown:
        names = ", ".join(sorted(str(key) for key in unknown))
        raise ConfigurationError("CONFIG_INVALID", f"unknown configuration keys in {path}: {names}")
    missing = [key for key in required if key not in value]
    if missing:
        raise ConfigurationError(
            "CONFIG_INVALID", f"missing required keys in {path}: {', '.join(missing)}")
    return value


def _string_array(value, path: str, *, allow_empty: bool = False) -> tuple[str, ...]:
    """Require a JSON-style array of non-empty strings, never a string/iterable coercion."""
    if not isinstance(value, (list, tuple)):
        raise ConfigurationError("CONFIG_INVALID", f"{path} must be an array of strings")
    if not value and not allow_empty:
        raise ConfigurationError("CONFIG_INVALID", f"{path} must not be empty")
    return tuple(
        _require_str(item, f"{path}[{index}]", max_length=256)
        for index, item in enumerate(value)
    )


def _validate_binding_shape(data, path: str) -> None:
    section = _section(
        data, path, allowed={"principal", "token_file"},
        required=("principal", "token_file"))
    _require_str(section["principal"], f"{path}.principal", max_length=128)
    _require_str(section["token_file"], f"{path}.token_file")


def _validate_config_shape(data: dict) -> None:
    """Recursively enforce the v1 configuration shape and reject unknown keys.

    This pass deliberately runs before path existence, profile, principal and
    token checks.  A malformed nested section therefore always produces the
    established typed ``CONFIG_INVALID`` error rather than a filesystem error or
    an accidental ``TypeError``.
    """
    brain = _section(
        data.get("brain"), "brain",
        allowed={"home", "runtime_path", "python_executable", "timeout_seconds"},
        required=("home", "runtime_path"))
    _require_str(brain["home"], "brain.home")
    _require_str(brain["runtime_path"], "brain.runtime_path")
    if "python_executable" in brain:
        _require_str(brain["python_executable"], "brain.python_executable")
    if "timeout_seconds" in brain:
        timeout = brain["timeout_seconds"]
        try:
            valid_timeout = (not isinstance(timeout, bool)
                             and isinstance(timeout, (int, float))
                             and math.isfinite(timeout) and timeout > 0)
        except (OverflowError, ValueError):
            valid_timeout = False
        if not valid_timeout:
            raise ConfigurationError(
                "CONFIG_INVALID", "brain.timeout_seconds must be a positive finite number")

    source = _section(
        data.get("source"), "source", allowed={
            "source_id", "source_types", "schema_versions", "required_fields"},
        required=("source_id",))
    _require_str(source["source_id"], "source.source_id", max_length=128)
    for key in ("source_types", "schema_versions", "required_fields"):
        if key in source:
            _string_array(source[key], f"source.{key}")

    binding = _section(
        data.get("binding"), "binding",
        allowed={"company_id", "profile_name", "owner_policy", "requested_by"},
        required=("company_id", "profile_name", "owner_policy", "requested_by"))
    _require_str(binding["company_id"], "binding.company_id", max_length=128)
    _require_str(binding["profile_name"], "binding.profile_name", max_length=128)
    _require_str(binding["requested_by"], "binding.requested_by", max_length=128)
    policy = _section(
        binding["owner_policy"], "binding.owner_policy",
        allowed={"policy_id", "mode", "authorized_by", "approval_reference", "expires_at",
                 "evidence_types", "issuer_ids"},
        required=("policy_id", "mode", "authorized_by", "approval_reference", "expires_at",
                  "evidence_types"))
    for key, maximum in (("policy_id", 128), ("mode", 64), ("authorized_by", 128),
                         ("approval_reference", 256), ("expires_at", 64)):
        _require_str(policy[key], f"binding.owner_policy.{key}", max_length=maximum)
    _string_array(policy["evidence_types"], "binding.owner_policy.evidence_types")
    if "issuer_ids" in policy:
        _string_array(policy["issuer_ids"], "binding.owner_policy.issuer_ids", allow_empty=True)

    credentials = _section(
        data.get("credentials"), "credentials",
        allowed={"requester", "approver", "reconciler"},
        required=("requester", "approver", "reconciler"))
    for name in ("requester", "approver", "reconciler"):
        _validate_binding_shape(credentials[name], f"credentials.{name}")

    _require_str(data.get("registry_path"), "registry_path")

    if "setup" in data:
        setup_data = data["setup"]
        setup = _section(
            setup_data, "setup",
            allowed={"author", "approver", "reason", "grantees", "policy_id",
                     "policy_version", "permission"},
            required=("author", "approver", "reason", "grantees"))
        _validate_binding_shape(setup["author"], "setup.author")
        _validate_binding_shape(setup["approver"], "setup.approver")
        _require_str(setup["reason"], "setup.reason", max_length=256)
        _string_array(setup["grantees"], "setup.grantees")
        for key, maximum in (("policy_id", 128), ("policy_version", 64), ("permission", 128)):
            if key in setup:
                _require_str(setup[key], f"setup.{key}", max_length=maximum)


def _resolve(base: Path, value: str) -> str:
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = (base / path).resolve()
    return str(path)


def _token_platform() -> str:
    """Indirection for platform-specific custody tests and supported hosts."""
    return os.name


def _read_token(path: str, name: str) -> str:
    """Read a token only after enforcing its custody and documented mode.

    POSIX token files must be regular, non-symlink files with exactly mode
    ``0600``.  The function never chmods a file: an unsafe mode is a hard
    configuration error and the caller must correct custody explicitly.  Non-POSIX
    hosts do not have the required POSIX mode bits; this SDK fails closed rather
    than claiming that an ACL is equivalent to the documented ``0600`` contract.
    """
    token_path = Path(path)
    try:
        info = token_path.lstat()
    except FileNotFoundError as exc:
        raise ConfigurationError("CREDENTIAL_UNREADABLE",
                                 f"{name} token file cannot be read") from exc
    except OSError as exc:
        raise ConfigurationError("CREDENTIAL_UNREADABLE",
                                 f"{name} token file cannot be inspected") from exc
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
        raise ConfigurationError("TOKEN_FILE_UNSAFE",
                                 f"{name} token file must be a regular non-symlink file")
    if _token_platform() != "posix":
        raise ConfigurationError(
            "TOKEN_FILE_PERMISSIONS_UNSUPPORTED",
            f"{name} token file requires a verified POSIX 0600 mode; this platform's ACLs are not assumed")
    if stat.S_IMODE(info.st_mode) != 0o600:
        raise ConfigurationError(
            "TOKEN_FILE_PERMISSIONS_UNSAFE",
            f"{name} token file must have mode 0600; permissions were not changed")
    try:
        token = token_path.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError) as exc:
        raise ConfigurationError("CREDENTIAL_UNREADABLE",
                                 f"{name} token file cannot be read") from exc
    if len(token) < 32:
        raise ConfigurationError("CREDENTIAL_INVALID",
                                 f"{name} token is missing or shorter than 32 characters")
    return token


@dataclass(frozen=True)
class PrincipalBinding:
    """One principal's credential custody: a Brain principal name plus its token file."""

    principal: str
    token_file: str
    token_sha256: str = field(default="", repr=False)

    def read_token(self) -> str:
        """Read the token file and re-verify it against the pinned SHA-256."""
        token = _read_token(self.token_file, self.principal)
        digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
        if self.token_sha256 and digest != self.token_sha256:
            raise ConfigurationError(
                "CREDENTIAL_MISMATCH",
                f"token file for {self.principal} no longer matches principals.json")
        return token


@dataclass(frozen=True)
class BrainEndpoint:
    """Where the official Brain CLI lives and how it is invoked."""

    home: str
    runtime_path: str
    python_executable: str
    timeout_seconds: float = 120.0


@dataclass(frozen=True)
class SourceBinding:
    """Source registration: which application source may submit which formats."""

    source_id: str
    source_types: tuple[str, ...] = ("csv",)
    schema_versions: tuple[str, ...] = ("1.0",)
    required_fields: tuple[str, ...] = ("company", "day")


@dataclass(frozen=True)
class OwnerPolicyConfig:
    """Owner-approved source/company authorization snapshot for the bound company."""

    policy_id: str
    mode: str
    authorized_by: str
    approval_reference: str
    expires_at: str
    evidence_types: tuple[str, ...]
    issuer_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class BindingConfig:
    """Company, business data mapping profile and provenance label binding."""

    company_id: str
    profile_name: str
    owner_policy: OwnerPolicyConfig
    requested_by: str


@dataclass(frozen=True)
class CredentialsConfig:
    """Runtime credential custody. Requester and approver MUST be separate."""

    requester: PrincipalBinding
    approver: PrincipalBinding
    reconciler: PrincipalBinding


@dataclass(frozen=True)
class SetupConfig:
    """Optional one-time NONPROD governance bootstrap (policy + grants, four-eyes)."""

    author: PrincipalBinding
    approver: PrincipalBinding
    reason: str
    grantees: tuple[str, ...]
    policy_id: str = "ingest-csv-governance"
    policy_version: str = "v1"
    permission: str = "evidence.ingest"


def _binding(data: dict, name: str, base: Path, *, section: str = "credentials") -> PrincipalBinding:
    path = f"{section}.{name}"
    _validate_binding_shape(data, path)
    principal = _require_str(data.get("principal"), f"{path}.principal", max_length=128)
    token_file = _resolve(base, _require_str(data.get("token_file"), f"{path}.token_file"))
    return PrincipalBinding(principal=principal, token_file=token_file)


def _load_principals(brain_home: str) -> dict:
    path = Path(brain_home) / "principals.json"
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ConfigurationError("BRAIN_HOME_INVALID",
                                 "brain home must contain a readable principals.json") from exc
    except ValueError as exc:
        raise ConfigurationError("BRAIN_HOME_INVALID", "principals.json is not valid JSON") from exc
    if not isinstance(raw, dict) or not raw:
        raise ConfigurationError("BRAIN_HOME_INVALID", "principals.json must map principals to records")
    return raw


def _load_deployment_company(brain_home: str) -> str:
    path = Path(brain_home) / "deployment.json"
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ConfigurationError("BRAIN_HOME_INVALID",
                                 "brain home must contain a readable deployment.json") from exc
    except ValueError as exc:
        raise ConfigurationError("BRAIN_HOME_INVALID", "deployment.json is not valid JSON") from exc
    company = raw.get("company") if isinstance(raw, dict) else None
    if not isinstance(company, str) or not company.strip():
        raise ConfigurationError("BRAIN_HOME_INVALID",
                                 "deployment.json must prove a non-empty company scope")
    return company


def _verify_binding(binding: PrincipalBinding, principals: dict, *, company_id: str, label: str) -> PrincipalBinding:
    record = principals.get(binding.principal)
    if not isinstance(record, dict):
        raise ConfigurationError("PRINCIPAL_UNKNOWN",
                                 f"{label} principal {binding.principal!r} is not registered in principals.json")
    if record.get("company") != company_id:
        raise ConfigurationError("PRINCIPAL_COMPANY_MISMATCH",
                                 f"{label} principal {binding.principal!r} is not scoped to {company_id!r}")
    token = _read_token(binding.token_file, f"{label} ({binding.principal})")
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    if digest != record.get("token_sha256"):
        raise ConfigurationError(
            "CREDENTIAL_MISMATCH",
            f"token file for {label} principal {binding.principal!r} does not match principals.json")
    return PrincipalBinding(principal=binding.principal, token_file=binding.token_file,
                            token_sha256=digest)


@dataclass(frozen=True)
class IntegrationConfig:
    """Validated ``sezar.integration-config/v1`` configuration."""

    brain: BrainEndpoint
    source: SourceBinding
    binding: BindingConfig
    credentials: CredentialsConfig
    registry_path: str
    setup: SetupConfig | None = None
    contract: str = CONFIG_CONTRACT
    # Optional for backward-compatible v1 configuration loading.  Omission
    # derives a stable identity from the existing deployment/source/principal
    # binding; independent applications should still supply an explicit ID.
    application_id: str | None = None

    def _application_identity_material(self) -> dict:
        owner = self.binding.owner_policy
        return {
            "contract": "sezar.application-binding/v1",
            "brain_home": str(Path(self.brain.home).resolve()),
            "company_id": self.binding.company_id,
            "source": {
                "source_id": self.source.source_id,
                "source_types": list(self.source.source_types),
                "schema_versions": list(self.source.schema_versions),
                "required_fields": list(self.source.required_fields),
            },
            "profile_name": self.binding.profile_name,
            "requested_by": self.binding.requested_by,
            "owner_policy": {
                "policy_id": owner.policy_id,
                "mode": owner.mode,
                "authorized_by": owner.authorized_by,
                "approval_reference": owner.approval_reference,
                "expires_at": owner.expires_at,
                "evidence_types": list(owner.evidence_types),
                "issuer_ids": list(owner.issuer_ids),
            },
            "principals": {
                "requester": self.credentials.requester.principal,
                "approver": self.credentials.approver.principal,
                "reconciler": self.credentials.reconciler.principal,
            },
        }

    @staticmethod
    def _binding_digest(material: dict) -> str:
        return hashlib.sha256(json.dumps(
            material, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")).hexdigest()

    @property
    def resolved_application_id(self) -> str:
        """Return the explicit ID or a stable legacy-configuration identity."""
        if self.application_id is not None:
            return self.application_id
        return "derived-" + self._binding_digest(self._application_identity_material())

    @property
    def application_binding(self) -> str:
        """Immutable authorization binding for this application configuration.

        The explicit ID (or deterministic legacy-derived ID) is stable across
        restarts.  The binding additionally pins the Brain deployment and
        authorization/credential principals, so a changed source, company,
        policy, or approver cannot silently inherit an existing application's
        durable records.  Token values and token hashes are deliberately
        excluded: deliberate credential reconstruction remains governed by the
        pinned-hash checks, not by automatic rotation.
        """
        material = self._application_identity_material()
        material["application_id"] = self.resolved_application_id
        return self._binding_digest(material)

    # -------------------------------------------------------------- construction

    @classmethod
    def from_file(cls, path: str | Path) -> "IntegrationConfig":
        config_path = Path(path).expanduser().resolve()
        try:
            data = json.loads(config_path.read_text(encoding="utf-8"))
        except OSError as exc:
            raise ConfigurationError("CONFIG_UNREADABLE",
                                     "integration configuration file cannot be read") from exc
        except ValueError as exc:
            raise ConfigurationError("CONFIG_INVALID",
                                     "integration configuration file is not valid JSON") from exc
        return cls.from_dict(data, base_dir=config_path.parent)

    @classmethod
    def from_dict(cls, data, *, base_dir: str | Path | None = None) -> "IntegrationConfig":
        base = Path(base_dir).resolve() if base_dir is not None else Path.cwd()
        if not isinstance(data, dict):
            raise ConfigurationError("CONFIG_INVALID", "configuration must be a JSON object")
        if data.get("contract") != CONFIG_CONTRACT:
            raise ConfigurationError("CONFIG_CONTRACT",
                                     f"configuration contract must be {CONFIG_CONTRACT}")
        unknown = set(data) - {"contract", "brain", "source", "binding", "credentials",
                               "registry_path", "setup", "application_id"}
        if unknown:
            raise ConfigurationError(
                "CONFIG_INVALID",
                "unknown configuration keys: " + ", ".join(sorted(str(key) for key in unknown)))
        _validate_config_shape(data)
        application_id = None
        if "application_id" in data:
            application_id = _require_str(data.get("application_id"), "application_id", max_length=128)
            if any(ord(char) < 32 for char in application_id):
                raise ConfigurationError("CONFIG_INVALID", "application_id contains control characters")

        brain = data.get("brain")
        if not isinstance(brain, dict):
            raise ConfigurationError("CONFIG_INVALID", "brain section is required")
        brain_home = _resolve(base, _require_str(brain.get("home"), "brain.home"))
        runtime_path = _resolve(base, _require_str(brain.get("runtime_path"), "brain.runtime_path"))
        if not Path(brain_home).is_dir():
            raise ConfigurationError("BRAIN_HOME_INVALID", "brain.home must be an existing directory")
        if not Path(runtime_path).is_dir():
            raise ConfigurationError("BRAIN_HOME_INVALID", "brain.runtime_path must be an existing directory")
        python_executable = str(brain.get("python_executable") or sys.executable)
        timeout = brain.get("timeout_seconds", 120.0)
        if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or timeout <= 0:
            raise ConfigurationError("CONFIG_INVALID", "brain.timeout_seconds must be a positive number")

        source = data.get("source")
        if not isinstance(source, dict):
            raise ConfigurationError("CONFIG_INVALID", "source section is required")
        source_types = tuple(source.get("source_types") or ("csv",))
        schema_versions = tuple(source.get("schema_versions") or ("1.0",))
        required_fields = tuple(source.get("required_fields") or ("company", "day"))
        source_binding = SourceBinding(
            source_id=_require_str(source.get("source_id"), "source.source_id", max_length=128),
            source_types=source_types, schema_versions=schema_versions,
            required_fields=required_fields)
        if not source_types or not schema_versions or not required_fields:
            raise ConfigurationError("CONFIG_INVALID", "source bindings must not be empty")
        if not set(schema_versions) <= _SUPPORTED_SCHEMA_VERSIONS:
            raise ConfigurationError("CONFIG_INVALID", "unsupported source schema version")
        if len(set(required_fields)) != len(required_fields):
            raise ConfigurationError("CONFIG_INVALID", "source.required_fields must be unique")

        binding = data.get("binding")
        if not isinstance(binding, dict):
            raise ConfigurationError("CONFIG_INVALID", "binding section is required")
        company_id = _require_str(binding.get("company_id"), "binding.company_id", max_length=128)
        profile_name = _require_str(binding.get("profile_name"), "binding.profile_name", max_length=128)
        requested_by = _require_str(binding.get("requested_by"), "binding.requested_by", max_length=128)
        policy_data = binding.get("owner_policy")
        if not isinstance(policy_data, dict):
            raise ConfigurationError("CONFIG_INVALID", "binding.owner_policy is required")
        owner_policy = OwnerPolicyConfig(
            policy_id=_require_str(policy_data.get("policy_id"), "binding.owner_policy.policy_id",
                                   max_length=128),
            mode=_require_str(policy_data.get("mode"), "binding.owner_policy.mode", max_length=64),
            authorized_by=_require_str(policy_data.get("authorized_by"),
                                       "binding.owner_policy.authorized_by", max_length=128),
            approval_reference=_require_str(policy_data.get("approval_reference"),
                                            "binding.owner_policy.approval_reference", max_length=256),
            expires_at=_require_str(policy_data.get("expires_at"),
                                    "binding.owner_policy.expires_at", max_length=64),
            evidence_types=tuple(policy_data.get("evidence_types") or ()),
            issuer_ids=tuple(policy_data.get("issuer_ids") or ()))
        if owner_policy.mode not in _SUPPORTED_MODES:
            raise ConfigurationError("CONFIG_INVALID", "unsupported owner policy mode")
        if not owner_policy.evidence_types:
            raise ConfigurationError("CONFIG_INVALID", "owner policy must scope evidence types")
        if owner_policy.mode == "SIGNED_REQUIRED" and not owner_policy.issuer_ids:
            raise ConfigurationError("CONFIG_INVALID",
                                     "signed owner policy must scope issuer identifiers")
        # Fail fast against the checked-in mapping catalog.
        profiles_path = Path(__file__).resolve().parents[1] / "mapping" / "profiles.v1.json"
        try:
            profiles = json.loads(profiles_path.read_text(encoding="utf-8")).get("profiles", {})
        except (OSError, ValueError) as exc:
            raise ConfigurationError("CONFIG_INVALID", "mapping profile catalog is unavailable") from exc
        if profile_name not in profiles:
            raise ConfigurationError("PROFILE_UNKNOWN",
                                     f"mapping profile {profile_name!r} does not exist")

        credentials = data.get("credentials")
        if not isinstance(credentials, dict):
            raise ConfigurationError("CONFIG_INVALID", "credentials section is required")
        requester = _binding(credentials.get("requester"), "requester", base)
        approver = _binding(credentials.get("approver"), "approver", base)
        reconciler_data = credentials.get("reconciler")
        if reconciler_data is None:
            raise ConfigurationError(
                "CONFIG_INVALID",
                "credentials.reconciler is required (an auditor/reviewer principal used "
                "for governance audit reads)")
        reconciler = _binding(reconciler_data, "reconciler", base)
        if requester.principal == approver.principal:
            raise ConfigurationError("CUSTODY_REQUESTER_IS_APPROVER",
                                     "requester and approver must be different principals")
        if reconciler.principal == approver.principal:
            raise ConfigurationError("CUSTODY_RECONCILER_IS_APPROVER",
                                     "the reconciler credential must not be the approver credential")

        registry_path = _resolve(base, _require_str(data.get("registry_path"), "registry_path"))

        setup = None
        if "setup" in data:
            setup_data = data["setup"]
            if not isinstance(setup_data, dict):
                raise ConfigurationError("CONFIG_INVALID", "setup must be an object")
            setup_author = _binding(setup_data.get("author"), "author", base, section="setup")
            setup_approver = _binding(setup_data.get("approver"), "approver", base, section="setup")
            if setup_author.principal == setup_approver.principal:
                raise ConfigurationError("CUSTODY_SETUP_FOUR_EYES",
                                         "setup author and approver must be different principals")
            setup = SetupConfig(
                author=setup_author, approver=setup_approver,
                reason=_require_str(setup_data.get("reason"), "setup.reason", max_length=256),
                grantees=tuple(setup_data.get("grantees") or ()),
                policy_id=str(setup_data.get("policy_id") or "ingest-csv-governance"),
                policy_version=str(setup_data.get("policy_version") or "v1"),
                permission=str(setup_data.get("permission") or "evidence.ingest"))
            if not setup.grantees:
                raise ConfigurationError("CONFIG_INVALID", "setup.grantees must not be empty")

        # Real deployment binding: company scope, principal registry, token hashes.
        deployment_company = _load_deployment_company(brain_home)
        if deployment_company != company_id:
            raise ConfigurationError(
                "BRAIN_COMPANY_MISMATCH",
                f"configuration company {company_id!r} does not match deployment company "
                f"{deployment_company!r}")
        principals = _load_principals(brain_home)
        requester = _verify_binding(requester, principals, company_id=company_id, label="requester")
        approver = _verify_binding(approver, principals, company_id=company_id, label="approver")
        reconciler = _verify_binding(reconciler, principals, company_id=company_id, label="reconciler")
        if setup is not None:
            setup_author = _verify_binding(setup_author, principals, company_id=company_id,
                                           label="setup author")
            setup_approver = _verify_binding(setup_approver, principals, company_id=company_id,
                                             label="setup approver")
            setup = SetupConfig(author=setup_author, approver=setup_approver, reason=setup.reason,
                                grantees=setup.grantees, policy_id=setup.policy_id,
                                policy_version=setup.policy_version, permission=setup.permission)

        # Custody: the approver's token value must never appear in any other session.
        approver_token = _read_token(approver.token_file, "approver")
        for other, label in ((requester, "requester"), (reconciler, "reconciler")):
            if _read_token(other.token_file, label) == approver_token:
                raise ConfigurationError("CUSTODY_SHARED_TOKEN",
                                         f"the {label} token must not be the approver token")

        return cls(brain=BrainEndpoint(home=brain_home, runtime_path=runtime_path,
                                       python_executable=python_executable,
                                       timeout_seconds=float(timeout)),
                  source=source_binding,
                  binding=BindingConfig(company_id=company_id, profile_name=profile_name,
                                        owner_policy=owner_policy, requested_by=requested_by),
                  credentials=CredentialsConfig(requester=requester, approver=approver,
                                                reconciler=reconciler),
                  registry_path=registry_path, application_id=application_id, setup=setup)
