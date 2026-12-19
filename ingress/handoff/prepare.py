"""Prepared-only handoff construction; no Brain imports, storage access or submit client."""
from __future__ import annotations
import base64
from dataclasses import dataclass
from datetime import datetime, timezone
import csv
from io import StringIO
import json
from pathlib import Path
import re
from typing import Mapping, Protocol

from ..contracts import utc_timestamp
from ..durable import DurableConflictError, DurableStateError
from ..integrity import HashChainAuditLog, canonical_json, sha256_bytes
from ..mapping.engine import MappingError, map_and_validate
from ..idempotency import make_idempotency_key
from .registry import MemoryHandoffRegistry

# The SDK wheel carries the public CLI contract as package data.  The repository
# fallback keeps source checkouts usable if the package-data file is absent.
_PACKAGED_BRAIN_CLI_SCHEMA = Path(__file__).with_name("brain.cli.v1.schema.json")
_REPOSITORY_BRAIN_CLI_SCHEMA = (
    Path(__file__).resolve().parents[2]
    / "SUPER_SEZAR_BRAIN_v0.9_SECURITY_CORRECTED_NONPROD"
    / "contracts" / "brain.cli.v1.schema.json"
)
_BRAIN_CLI_SCHEMA = (_PACKAGED_BRAIN_CLI_SCHEMA
                     if _PACKAGED_BRAIN_CLI_SCHEMA.is_file()
                     else _REPOSITORY_BRAIN_CLI_SCHEMA)
_HANDOFF_SCHEMA = Path(__file__).with_name("handoff-request.v1.schema.json")


class HandoffError(ValueError):
    def __init__(self, stage: str, code: str, message: str):
        super().__init__(message)
        self.stage = stage
        self.code = code


@dataclass(frozen=True)
class OwnerAuthorizationPolicy:
    """Owner-supplied policy snapshot; this class does not authenticate its configurator."""
    policy_id: str
    source_id: str
    company_id: str
    evidence_types: frozenset[str]
    mode: str
    authorized_by: str
    approval_reference: str
    expires_at: str
    issuer_ids: frozenset[str] = frozenset()

    def __post_init__(self):
        required = (self.policy_id, self.source_id, self.company_id, self.authorized_by,
                    self.approval_reference, self.expires_at)
        if any(not isinstance(item, str) or not item.strip() for item in required):
            raise ValueError("authorization policy identity and approval metadata are required")
        if self.mode not in {"OWNER_APPROVED_UNSIGNED", "SIGNED_REQUIRED"}:
            raise ValueError("unsupported source authorization mode")
        if not self.evidence_types:
            raise ValueError("authorization policy must scope evidence types")
        if self.mode == "SIGNED_REQUIRED" and not self.issuer_ids:
            raise ValueError("signed policy must scope registered issuer identifiers")


class SignatureVerifier(Protocol):
    """Trusted deployment adapter interface. No built-in verifier/key store is provided."""
    verifier_id: str

    def verify(self, *, manifest: dict, signature: str, content: bytes,
               policy: OwnerAuthorizationPolicy) -> dict: ...


class HandoffPreparer:
    def __init__(self, *, authorization_policies: Mapping[tuple[str, str], OwnerAuthorizationPolicy],
                 signature_verifier: SignatureVerifier | None = None, registry=None,
                 audit=None, clock=None, cli_schema_path: str | Path | None = None,
                 application_id: str | None = None, application_binding: str | None = None):
        if bool(application_id) != bool(application_binding):
            raise ValueError("application_id and application_binding must be supplied together")
        self.application_id = application_id
        self.application_binding = application_binding
        self.authorization_policies = dict(authorization_policies)
        self.signature_verifier = signature_verifier
        self.registry = registry or MemoryHandoffRegistry()
        self.audit = audit or HashChainAuditLog()
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.cli_schema_path = Path(cli_schema_path) if cli_schema_path else _BRAIN_CLI_SCHEMA

    def _audit(self, event, *, envelope, handoff_id=None, policy_id=None, stage=None, code=None,
               requested_by=None):
        self.audit.append({
            "event_type": event,
            "recorded_at": datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z"),
            "source_id": envelope.get("source_id") if isinstance(envelope, dict) else None,
            "batch_id": envelope.get("batch_id") if isinstance(envelope, dict) else None,
            "raw_sha256": envelope.get("sha256") if isinstance(envelope, dict) else None,
            "handoff_id": handoff_id,
            "authorization_policy_id": policy_id,
            "requested_by": requested_by,
            "stage": stage,
            "reason_code": code,
        })

    def _reject(self, stage, code, message, envelope, policy_id=None, requested_by=None):
        self._audit("HANDOFF_REJECTED", envelope=envelope, policy_id=policy_id, stage=stage, code=code,
                    requested_by=requested_by)
        raise HandoffError(stage, code, message)

    def _validate_cli_request(self, request):
        """Validate the exact prepared operation envelope against the checked-in CLI contract.

        The accepted operation is deliberately governance_request; inner requests are limited to
        the two inspected ingestion handlers and exact keyword sets. Brain validates it again.
        """
        import json
        try:
            schema = json.loads(self.cli_schema_path.read_text(encoding="utf-8"))
            definition = schema["$defs"]["request"]
            properties = definition["properties"]
            operation_schema = properties["operation"]
            allowed = operation_schema["enum"]
            input_schema = properties["input"]
            governance_condition = next(
                item for item in definition.get("allOf", [])
                if item.get("if", {}).get("properties", {}).get("operation", {}).get("const") == "governance_request"
            )
            governed_input_schema = governance_condition["then"]["properties"]["input"]
            if (properties["contract"].get("const") != "brain.cli/v1" or
                    definition.get("additionalProperties") is not False or
                    input_schema.get("$ref") != "#/$defs/genericInput" or
                    schema["$defs"]["genericInput"].get("type") != "object" or
                    governed_input_schema.get("required") != ["operation"] or
                    governed_input_schema.get("additionalProperties") is not False):
                raise ValueError
        except (OSError, ValueError, KeyError, TypeError, StopIteration):
            self._reject("HANDOFF", "CLI_CONTRACT_UNAVAILABLE", "authoritative Brain CLI contract unavailable", {})
        if (not isinstance(request, dict) or set(request) != {"contract", "operation", "input"} or
                request.get("contract") != "brain.cli/v1" or request.get("operation") not in allowed or
                request.get("operation") != "governance_request" or not isinstance(request.get("input"), dict)):
            self._reject("HANDOFF", "INVALID_CLI_REQUEST", "prepared request is not a valid governance_request envelope", {})
        nested = request["input"]
        if (set(nested) != {"operation", "input", "correlation_id"} or
                nested.get("operation") not in {"ingest_csv", "ingest_signed_csv"} or
                not isinstance(nested.get("input"), dict) or
                not isinstance(nested.get("correlation_id"), str) or
                not 1 <= len(nested["correlation_id"]) <= 128):
            self._reject("HANDOFF", "INVALID_CLI_REQUEST", "governance request payload is invalid", {})
        op, args = nested["operation"], nested["input"]
        expected = ({"kind", "source", "content", "mapping", "as_of"}
                    if op == "ingest_csv" else {"manifest", "signature", "content"})
        if set(args) != expected:
            self._reject("HANDOFF", "INVALID_CLI_REQUEST", "ingestion input keys do not match the existing handler contract", {})
        if not isinstance(args.get("content"), str) or not args["content"]:
            self._reject("HANDOFF", "INVALID_CLI_REQUEST", "CLI content must be non-empty text", {})
        if op == "ingest_csv":
            if (not isinstance(args.get("kind"), str) or not isinstance(args.get("source"), str) or
                    not isinstance(args.get("mapping"), dict) or not isinstance(args.get("as_of"), str)):
                self._reject("HANDOFF", "INVALID_CLI_REQUEST", "unsigned CSV CLI arguments have invalid types", {})
        elif (not isinstance(args.get("manifest"), dict) or not isinstance(args.get("signature"), str)):
            self._reject("HANDOFF", "INVALID_CLI_REQUEST", "signed CSV CLI arguments have invalid types", {})
        return request

    def _validate_artifact(self, artifact, envelope):
        import json
        try:
            schema = json.loads(_HANDOFF_SCHEMA.read_text(encoding="utf-8"))
            required = set(schema["required"])
            if (schema["properties"]["contract"].get("const") != "sezar.handoff/v1" or
                    schema.get("additionalProperties") is not False or set(artifact) != required):
                raise ValueError
        except (OSError, ValueError, KeyError, TypeError):
            self._reject("HANDOFF", "HANDOFF_CONTRACT_UNAVAILABLE", "versioned handoff contract is invalid", envelope)
        for name in ("handoff_id", "raw_sha256", "mapping_sha256", "submission_idempotency_key", "request_sha256"):
            if not isinstance(artifact.get(name), str) or not re.fullmatch(r"[0-9a-f]{64}", artifact[name]):
                self._reject("HANDOFF", "INVALID_HANDOFF_ARTIFACT", f"{name} must be a SHA-256 hex digest", envelope)
        if artifact.get("handoff_status") != "PREPARED" or artifact.get("canonical_envelope_version") != "sezar.ingress-envelope/v1":
            self._reject("HANDOFF", "INVALID_HANDOFF_ARTIFACT", "new handoff must remain PREPARED and retain envelope version", envelope)
        if artifact.get("request_sha256") != sha256_bytes(canonical_json(artifact.get("cli_request"))):
            self._reject("HANDOFF", "INVALID_HANDOFF_ARTIFACT", "CLI request fingerprint mismatch", envelope)
        if not isinstance(artifact.get("lineage"), list) or not artifact["lineage"]:
            self._reject("HANDOFF", "INVALID_HANDOFF_ARTIFACT", "handoff lineage is required", envelope)
        if not isinstance(artifact.get("unit_context"), dict):
            self._reject("HANDOFF", "INVALID_HANDOFF_ARTIFACT", "unit_context must be an object", envelope)
        try:
            utc_timestamp(artifact.get("as_of_timestamp"), "as_of_timestamp")
            utc_timestamp(artifact.get("prepared_at"), "prepared_at")
        except ValueError as exc:
            self._reject("HANDOFF", "INVALID_HANDOFF_ARTIFACT", str(exc), envelope)
        if artifact.get("mapping_profile") is None or artifact.get("mapping_version") is None:
            self._reject("HANDOFF", "INVALID_HANDOFF_ARTIFACT", "mapping profile/version required", envelope)
        return artifact

    @staticmethod
    def _csv_content(mapped):
        columns = list(mapped["rows"][0])
        stream = StringIO(newline="")
        writer = csv.DictWriter(stream, fieldnames=columns, lineterminator="\n", extrasaction="raise")
        writer.writeheader()
        writer.writerows(mapped["rows"])
        return stream.getvalue(), {field: field for field in columns}

    def prepare(self, envelope: dict, *, requested_by: str, **options) -> dict:
        """Record claimed initiating actor and build a prepared request; never submit it.

        `requested_by` is provenance supplied by the calling application, not an authenticated
        principal. The downstream Brain CLI authenticates the real operator independently.
        """
        if not isinstance(requested_by, str) or not requested_by.strip() or len(requested_by) > 128:
            self._audit("HANDOFF_INITIATION_REJECTED", envelope=envelope, stage="AUTHORIZATION",
                        code="INITIATOR_REQUIRED", requested_by=None)
            raise HandoffError("AUTHORIZATION", "INITIATOR_REQUIRED", "a claimed initiating actor id is required")
        try:
            artifact = self._prepare(envelope, requested_by=requested_by, **options)
        except HandoffError as exc:
            self._audit("HANDOFF_INITIATION_REJECTED", envelope=envelope, stage=exc.stage,
                        code=exc.code, requested_by=requested_by)
            raise
        self._audit("HANDOFF_INITIATION_PREPARED", envelope=envelope,
                    handoff_id=artifact["handoff_id"], requested_by=requested_by)
        return artifact

    def _prepare(self, envelope: dict, *, requested_by: str, profile_name: str, company_id: str,
                 business_period: dict, mapping_version: str | None = None,
                 unit_context: dict[str, str] | None = None,
                 signed_export: dict | None = None) -> dict:
        """Validate, map and prepare an authorized CLI governance request; never submit it."""
        policy_id = None
        try:
            mapped = map_and_validate(envelope, profile_name=profile_name, company_id=company_id,
                                      business_period=business_period, mapping_version=mapping_version,
                                      unit_context=unit_context)
        except MappingError as exc:
            self._reject(exc.stage, exc.code, str(exc), envelope)
        policy = self.authorization_policies.get((mapped["source_id"], company_id))
        if policy is None:
            self._reject("AUTHORIZATION", "NO_OWNER_POLICY", "no owner-approved source/company policy is configured", envelope)
        policy_id = policy.policy_id
        if (policy.source_id != mapped["source_id"] or policy.company_id != company_id or
                mapped["target_evidence_type"] not in policy.evidence_types):
            self._reject("AUTHORIZATION", "POLICY_SCOPE_MISMATCH", "source policy does not authorize this company/evidence type", envelope, policy_id)
        now = self.clock()
        try:
            expires = datetime.fromisoformat(policy.expires_at.replace("Z", "+00:00"))
        except (ValueError, AttributeError):
            self._reject("AUTHORIZATION", "INVALID_POLICY_EXPIRY", "authorization policy expiry is invalid", envelope, policy_id)
        if (not isinstance(now, datetime) or now.tzinfo is None or expires.tzinfo is None or now >= expires):
            self._reject("AUTHORIZATION", "POLICY_EXPIRED", "owner authorization policy is expired or clock is invalid", envelope, policy_id)

        source_authenticity = "UNAUTHENTICATED_UNSIGNED"
        verifier_id = None
        if policy.mode == "OWNER_APPROVED_UNSIGNED":
            if signed_export is not None:
                self._reject("AUTHORIZATION", "SOURCE_MODE_MISMATCH", "unsigned policy cannot substitute for a signed-source policy", envelope, policy_id)
            operation = "ingest_csv"
            content, brain_mapping = self._csv_content(mapped)
            cli_input = {"kind": mapped["target_evidence_type"], "source": mapped["source_id"],
                         "content": content, "mapping": brain_mapping, "as_of": mapped["as_of"]}
        else:
            if signed_export is None:
                self._reject("AUTHENTICITY", "SIGNED_PROOF_REQUIRED", "signed-source policy requires the original signed CSV export", envelope, policy_id)
            if envelope.get("source_type") != "csv":
                self._reject("AUTHENTICITY", "SIGNED_FORMAT_UNSUPPORTED", "Brain signed evidence route accepts CSV only", envelope, policy_id)
            if self.signature_verifier is None:
                self._reject("AUTHENTICITY", "SIGNATURE_VERIFIER_UNAVAILABLE", "no trusted read-only source signature verifier is configured", envelope, policy_id)
            try:
                manifest = signed_export["manifest"]
                signature = signed_export["signature"]
                raw_content = signed_export["content"]
                exact_fields = {"contract", "issuer", "company", "kind", "mapping", "as_of", "content_sha256", "valid_from", "expires_at"}
                if (not isinstance(manifest, dict) or set(manifest) != exact_fields or
                        manifest.get("contract") != "brain.evidence-export/v1" or
                        manifest.get("issuer") not in policy.issuer_ids or
                        manifest.get("company") != company_id or
                        manifest.get("kind") != mapped["target_evidence_type"] or
                        manifest.get("as_of") != mapped["as_of"] or
                        manifest.get("mapping") != {rule["target_field"]: rule["source_field"]
                                                      for rule in json.loads(Path(__file__).parents[1].joinpath("mapping/profiles.v1.json").read_text())["profiles"][profile_name]["fields"]}):
                    raise ValueError("signed manifest is not bound to the authorized mapping/company/period")
                valid_from = utc_timestamp(manifest.get("valid_from"), "manifest.valid_from")
                expires_at = utc_timestamp(manifest.get("expires_at"), "manifest.expires_at")
                valid_from_dt = datetime.fromisoformat(valid_from.replace("Z", "+00:00"))
                expires_at_dt = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
                if valid_from_dt >= expires_at_dt or now < valid_from_dt or now >= expires_at_dt:
                    raise ValueError("signed manifest validity interval is inactive or reversed")
                if not isinstance(raw_content, bytes) or sha256_bytes(raw_content) != envelope.get("sha256"):
                    raise ValueError("signed source content bytes do not match the ingress envelope digest")
                content = raw_content.decode("utf-8", errors="strict")
                if sha256_bytes(content.encode("utf-8")) != manifest.get("content_sha256"):
                    raise ValueError("signed manifest digest does not match exact UTF-8 content bytes")
                decoded_signature = base64.b64decode(signature, validate=True)
                if base64.b64encode(decoded_signature).decode("ascii") != signature or len(decoded_signature) != 64:
                    raise ValueError("signature must have Ed25519 signature length")
                verification = self.signature_verifier.verify(
                    manifest=manifest, signature=signature, content=raw_content, policy=policy)
                if (not isinstance(verification, dict) or verification.get("verified") is not True or
                        verification.get("issuer") != manifest["issuer"] or
                        verification.get("content_sha256") != manifest["content_sha256"] or
                        verification.get("manifest_sha256") != sha256_bytes(canonical_json(manifest)) or
                        not isinstance(verification.get("verifier_id"), str) or not verification["verifier_id"]):
                    raise ValueError("configured verifier did not attest this exact signed export")
                verifier_id = verification["verifier_id"]
                source_authenticity = "VERIFIED_BY_CONFIGURED_VERIFIER"
            except (KeyError, TypeError, ValueError, UnicodeDecodeError, OSError) as exc:
                self._reject("AUTHENTICITY", "SIGNED_EXPORT_INVALID", str(exc), envelope, policy_id)
            operation = "ingest_signed_csv"
            cli_input = {"manifest": manifest, "signature": signature, "content": content}

        # Governance.request currently caps its nested operation input at 200,000 UTF-8 bytes.
        # Fail closed here instead of preparing a request that the existing boundary will refuse.
        if len(canonical_json({"operation": operation, "input": cli_input})) > 200_000:
            self._reject("HANDOFF", "GOVERNANCE_INPUT_TOO_LARGE", "Brain governance request input exceeds its 200 KB limit", envelope, policy_id)
        # Wrap only the request proposal in Brain governance. Approval, execution, entitlement,
        # actor/MFA checks, company scope and actual evidence acceptance remain downstream.
        handoff_seed = {
            "batch_id": mapped["batch_id"], "source_id": mapped["source_id"],
            "requested_by": requested_by,
            "company_id": company_id, "business_period": mapped["business_period"],
            "raw_sha256": mapped["raw_sha256"], "mapping_version": mapped["mapping_version"],
            "mapping_sha256": mapped["mapping_sha256"],
            "target_evidence_type": mapped["target_evidence_type"],
        }
        if self.application_id is not None:
            handoff_seed["application_id"] = self.application_id
            handoff_seed["application_binding"] = self.application_binding
        handoff_id = sha256_bytes(canonical_json({"contract": "sezar.handoff/v1", **handoff_seed}))
        request = {"contract": "brain.cli/v1", "operation": "governance_request",
                   "input": {"operation": operation, "input": cli_input, "correlation_id": handoff_id}}
        self._validate_cli_request(request)
        request_digest = sha256_bytes(canonical_json(request))
        submission_key = sha256_bytes(canonical_json({"contract": "sezar.submission-key/v1",
                                                       "handoff_id": handoff_id,
                                                       "request_sha256": request_digest}))
        prepared_at = now.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")
        artifact = {
            "contract": "sezar.handoff/v1",
            "handoff_id": handoff_id,
            "batch_id": mapped["batch_id"],
            "source_id": mapped["source_id"],
            "requested_by": requested_by,
            "company_id": company_id,
            "business_period": mapped["business_period"],
            "as_of_timestamp": envelope["as_of_timestamp"],
            "raw_sha256": mapped["raw_sha256"],
            "canonical_envelope_version": envelope["contract"],
            "mapping_version": mapped["mapping_version"],
            "mapping_sha256": mapped["mapping_sha256"],
            "mapping_profile": profile_name,
            "target_evidence_type": mapped["target_evidence_type"],
            "authorization_context": {
                "policy_id": policy.policy_id,
                "approval_reference": policy.approval_reference,
                "authorized_by": policy.authorized_by,
                "source_mode": policy.mode,
                "source_authenticity": source_authenticity,
                "signature_verifier_id": verifier_id,
                "brain_governance_status": "NOT_REQUESTED",
            },
            "submission_idempotency_key": submission_key,
            "prepared_at": prepared_at,
            "handoff_status": "PREPARED",
            "cli_request": request,
            "request_sha256": request_digest,
            "lineage": mapped["lineage"],
            "unit_context": mapped["unit_context"],
        }
        self._validate_artifact(artifact, envelope)
        registry_key = make_idempotency_key(mapped["source_id"], mapped["batch_id"])
        fingerprint_material = {"request_sha256": request_digest,
                                "company_id": company_id,
                                "mapping_version": mapped["mapping_version"],
                                "mapping_sha256": mapped["mapping_sha256"],
                                "business_period": mapped["business_period"]}
        if self.application_id is not None:
            fingerprint_material["application_id"] = self.application_id
            fingerprint_material["application_binding"] = self.application_binding
        fingerprint = sha256_bytes(canonical_json(fingerprint_material))
        try:
            _disposition, artifact = self.registry.reserve(registry_key, fingerprint, artifact)
        except DurableConflictError:
            self._reject("HANDOFF", "HANDOFF_IDEMPOTENCY_CONFLICT", "batch identity is already prepared with different content, mapping or scope", envelope, policy_id)
        except DurableStateError:
            # Do not disguise missing/corrupt/incompatible state as a payload
            # conflict; the public facade translates this typed error directly.
            raise
        except ValueError:
            self._reject("HANDOFF", "HANDOFF_IDEMPOTENCY_CONFLICT", "batch identity is already prepared with different content, mapping or scope", envelope, policy_id)
        self._validate_artifact(artifact, envelope)
        if (artifact.get("handoff_id") != handoff_id
                or artifact.get("submission_idempotency_key") != submission_key
                or artifact.get("request_sha256") != request_digest):
            self._reject("HANDOFF", "DURABLE_STATE_INVALID",
                         "durable handoff receipt does not match the prepared operation", envelope, policy_id)
        self._audit("HANDOFF_PREPARED", envelope=envelope, handoff_id=artifact["handoff_id"], policy_id=policy_id)
        return artifact
