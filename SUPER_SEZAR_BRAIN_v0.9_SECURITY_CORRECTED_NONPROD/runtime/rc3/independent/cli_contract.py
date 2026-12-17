"""Fail-closed validation for the public brain.cli/v1 request contract."""
import json
from pathlib import Path


class CLIContractError(ValueError):
    """A request is invalid or the authoritative CLI contract is unavailable."""


def _contract_path(path=None):
    if path is not None:
        return Path(path)
    return Path(__file__).resolve().parents[3] / "contracts" / "brain.cli.v1.schema.json"


def load_request_validator(path=None):
    """Load and validate only $defs.request, retaining the document's local $defs."""
    try:
        from jsonschema import Draft202012Validator, FormatChecker
    except ImportError:
        raise CLIContractError("CLI contract validator dependency unavailable") from None
    try:
        document = json.loads(_contract_path(path).read_text(encoding="utf-8"))
        definitions = document["$defs"]
        request_definition = definitions["request"]
        if not isinstance(request_definition, dict):
            raise TypeError
        request_schema = dict(request_definition)
        request_schema["$schema"] = document["$schema"]
        request_schema["$defs"] = definitions
        Draft202012Validator.check_schema(request_schema)
        return Draft202012Validator(request_schema, format_checker=FormatChecker())
    except Exception:
        raise CLIContractError("CLI request contract unavailable") from None


def validate_request(request, path=None):
    """Validate one request; omitted input remains compatible only for health."""
    validator = load_request_validator(path)
    candidate = dict(request) if isinstance(request, dict) else request
    if isinstance(candidate, dict) and "input" not in candidate and candidate.get("operation") == "health":
        candidate["input"] = {}
    try:
        validator.validate(candidate)
    except Exception:
        raise CLIContractError("invalid CLI request") from None
    # D13 wraps the protected operation in a nested payload. Validate that
    # operation with the same request contract before the request is recorded.
    if isinstance(candidate, dict) and candidate.get("operation") in {"governance_request", "governance_authorize"}:
        data = candidate.get("input", {})
        if isinstance(data, dict) and isinstance(data.get("operation"), str):
            nested = {"contract": "brain.cli/v1", "operation": data["operation"],
                      "input": data.get("input", {})}
            validate_request(nested, path)
    return candidate
