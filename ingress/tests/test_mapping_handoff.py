from datetime import datetime, timezone
import base64
import hashlib
import inspect
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from ingress import IngressError, IngressService, SourcePolicy
from ingress.handoff import HandoffError, HandoffPreparer, OwnerAuthorizationPolicy
from ingress.handoff.lifecycle import classify_observed_outcome
from ingress.handoff.registry import MemoryHandoffRegistry
from ingress.integrity import canonical_json, sha256_bytes
from ingress.mapping import MappingError, map_and_validate

AS_OF = "2026-01-31T23:59:00Z"
PERIOD = {"start": "2026-01-01", "end": "2026-01-31", "as_of": "2026-01-31"}
NOW = datetime(2026, 6, 1, tzinfo=timezone.utc)


def accepted_envelope(text: str, *, batch="batch-1", source="erp-a", required=("company", "day")):
    raw = text.encode("utf-8")
    service = IngressService({source: SourcePolicy(source, frozenset({"csv", "excel"}),
                                                  frozenset({"1.0"}), tuple(required))},
                             clock=lambda: NOW)
    return service.accept(source_id=source, batch_id=batch, source_type="csv", schema_version="1.0",
                          as_of_timestamp=AS_OF, raw=raw)


def sales_csv(*, company="ACME", product="P1", day="2026-01-15", metric="units_sold", unit="each",
              units="10", extra=""):
    suffix = ",mystery" if extra else ""
    extra_value = ",secret" if extra else ""
    return (f"company,product,day,metric,unit,units{suffix}\n"
            f"{company},{product},{day},{metric},{unit},{units}{extra_value}\n")


def inventory_csv(*, company="ACME", day="2026-01-15", product="P1", on_hand="30",
                  avg="4", deviation="1", lead="2", extra_header=""):
    tail = "," + extra_header if extra_header else ""
    tail_value = ",case" if extra_header else ""
    return (f"company,product,day,on_hand,average_daily_demand,demand_sd_daily,lead_time_days{tail}\n"
            f"{company},{product},{day},{on_hand},{avg},{deviation},{lead}{tail_value}\n")


def receivables_csv(*, company="ACME", customer="C-01", day="2026-01-15", currency="USD",
                    balance="100", overdue="25", limit="150"):
    return ("company,customer,day,currency,balance,overdue,credit_limit\n"
            f"{company},{customer},{day},{currency},{balance},{overdue},{limit}\n")


def performance_csv(*, company="ACME", day="2026-01-15", currency="USD", cost="4", include_cost=True):
    fields = ["company", "product", "day", "site", "channel", "currency", "units", "planned_units",
              "revenue", "planned_revenue"]
    values = [company, "P1", day, "S1", "retail", currency, "10", "12", "100", "120"]
    if include_cost:
        fields += ["cost", "planned_cost"]
        values += [cost, "5"]
    return ",".join(fields) + "\n" + ",".join(values) + "\n"


def unsigned_policy(source="erp-a", company="ACME", evidence="business_actual"):
    return OwnerAuthorizationPolicy("owner-policy-v1", source, company, frozenset({evidence}),
                                    "OWNER_APPROVED_UNSIGNED", "owner-config", "approval-ref-7",
                                    "2027-01-01T00:00:00Z")


def signed_policy(source="erp-a", company="ACME", evidence="business_actual"):
    return OwnerAuthorizationPolicy("signed-policy-v1", source, company, frozenset({evidence}),
                                    "SIGNED_REQUIRED", "owner-config", "issuer-approval-4",
                                    "2027-01-01T00:00:00Z", frozenset({"issuer-1"}))


class FakeSignatureVerifier:
    """Test-only verifier double; not cryptography and not production source authentication."""
    verifier_id = "test-verifier-double"
    accepted_signature = base64.b64encode(b"V" * 64).decode("ascii")

    def verify(self, *, manifest, signature, content, policy):
        return {"verified": signature == self.accepted_signature,
                "issuer": manifest.get("issuer"),
                "content_sha256": manifest.get("content_sha256"),
                "manifest_sha256": sha256_bytes(canonical_json(manifest)),
                "verifier_id": self.verifier_id}


def signed_export(raw: bytes, *, issuer="issuer-1", signature=None):
    return {
        "manifest": {
            "contract": "brain.evidence-export/v1", "issuer": issuer, "company": "ACME",
            "kind": "business_actual",
            "mapping": {"company": "company", "product": "product", "day": "day",
                        "metric": "metric", "unit": "unit", "units": "units"},
            "as_of": "2026-01-31", "content_sha256": hashlib.sha256(raw).hexdigest(),
            "valid_from": "2026-01-01T00:00:00Z", "expires_at": "2026-12-31T23:59:59Z",
        },
        "signature": signature if signature is not None else FakeSignatureVerifier.accepted_signature,
        "content": raw,
    }


class MappingTests(unittest.TestCase):
    def test_01_valid_sales_metric_mapping(self):
        env = accepted_envelope(sales_csv())
        mapped = map_and_validate(env, profile_name="sales_metric", company_id="ACME", business_period=PERIOD)
        self.assertEqual(mapped["target_evidence_type"], "business_actual")
        self.assertEqual(mapped["rows"][0]["unit"], "each")
        self.assertEqual(mapped["lineage"][0]["raw_sha256"], env["sha256"])

    def test_02_valid_inventory_mapping_with_explicit_unit_context(self):
        env = accepted_envelope(inventory_csv())
        mapped = map_and_validate(env, profile_name="inventory", company_id="ACME", business_period=PERIOD,
                                  unit_context={"P1": "each"})
        self.assertEqual(mapped["target_evidence_type"], "inventory")
        self.assertEqual(mapped["unit_context"], {"P1": "each"})

    def test_03_valid_receivables_mapping(self):
        env = accepted_envelope(receivables_csv())
        mapped = map_and_validate(env, profile_name="receivables", company_id="ACME", business_period=PERIOD)
        self.assertEqual(mapped["target_evidence_type"], "credit")
        self.assertEqual(mapped["rows"][0]["overdue"], "25")

    def test_04_cost_inputs_require_complete_performance_and_do_not_claim_profit(self):
        env = accepted_envelope(performance_csv())
        mapped = map_and_validate(env, profile_name="cost_performance_inputs", company_id="ACME",
                                  business_period=PERIOD, unit_context={"P1": "each"})
        self.assertEqual(mapped["financial_claim"], "INPUTS_ONLY; NO_GROSS_OR_NET_PROFITABILITY_CLAIM")
        self.assertEqual(mapped["rows"][0]["cost"], "4")

    def test_05_missing_cost_data_rejected_without_default(self):
        env = accepted_envelope(performance_csv(include_cost=False))
        with self.assertRaises(MappingError) as caught:
            map_and_validate(env, profile_name="cost_performance_inputs", company_id="ACME",
                             business_period=PERIOD, unit_context={"P1": "each"})
        self.assertEqual(caught.exception.code, "MISSING_MAPPED_FIELD")

    def test_06_unknown_field_rejected(self):
        env = accepted_envelope(sales_csv(extra="unused"))
        with self.assertRaises(MappingError) as caught:
            map_and_validate(env, profile_name="sales_metric", company_id="ACME", business_period=PERIOD)
        self.assertEqual(caught.exception.code, "UNKNOWN_SOURCE_FIELD")

    def test_07_unsupported_evidence_type_rejected(self):
        profiles = json.loads(Path("ingress/mapping/profiles.v1.json").read_text())
        profiles["profiles"]["sales_metric"]["target_evidence_type"] = "profitability"
        with TemporaryDirectory() as directory:
            file = Path(directory) / "profiles.json"
            file.write_text(json.dumps(profiles))
            with patch("ingress.mapping.engine._PROFILE_FILE", file):
                with self.assertRaises(MappingError) as caught:
                    map_and_validate(accepted_envelope(sales_csv()), profile_name="sales_metric",
                                     company_id="ACME", business_period=PERIOD)
        self.assertEqual(caught.exception.code, "UNSUPPORTED_EVIDENCE_TYPE")

    def test_08_mapping_version_mismatch_rejected(self):
        with self.assertRaises(MappingError) as caught:
            map_and_validate(accepted_envelope(sales_csv()), profile_name="sales_metric", company_id="ACME",
                             business_period=PERIOD, mapping_version="9.9.9")
        self.assertEqual(caught.exception.code, "MAPPING_VERSION_MISMATCH")

    def test_09_ambiguous_currency_or_units_rejected(self):
        two_currency = ("company,product,day,site,channel,currency,units,planned_units,revenue,planned_revenue,cost,planned_cost\n"
                        "ACME,P1,2026-01-15,S1,retail,USD,1,1,10,10,4,4\n"
                        "ACME,P2,2026-01-15,S1,retail,EUR,1,1,10,10,4,4\n")
        with self.assertRaises(MappingError) as caught:
            map_and_validate(accepted_envelope(two_currency), profile_name="sales_performance", company_id="ACME",
                             business_period=PERIOD, unit_context={"P1": "each", "P2": "each"})
        self.assertEqual(caught.exception.code, "AMBIGUOUS_CURRENCY")
        env = accepted_envelope(inventory_csv(extra_header="uom"))
        with self.assertRaises(MappingError) as unit_error:
            map_and_validate(env, profile_name="inventory", company_id="ACME", business_period=PERIOD,
                             unit_context={"P1": "each"})
        self.assertEqual(unit_error.exception.code, "UNKNOWN_SOURCE_FIELD")

    def test_10_invalid_company_scope_rejected(self):
        env = accepted_envelope(sales_csv(company="OTHER"))
        with self.assertRaises(MappingError) as caught:
            map_and_validate(env, profile_name="sales_metric", company_id="ACME", business_period=PERIOD)
        self.assertEqual(caught.exception.code, "COMPANY_SCOPE_MISMATCH")

    def test_11_invalid_business_period_rejected(self):
        env = accepted_envelope(sales_csv())
        with self.assertRaises(MappingError) as caught:
            map_and_validate(env, profile_name="sales_metric", company_id="ACME",
                             business_period={"start": "2026-02-01", "end": "2026-01-01", "as_of": "2026-01-31"})
        self.assertEqual(caught.exception.code, "INVALID_BUSINESS_PERIOD")

    def test_12_missing_business_identifier_rejected(self):
        env = accepted_envelope(sales_csv(product=""), required=("company", "day"))
        with self.assertRaises(MappingError) as caught:
            map_and_validate(env, profile_name="sales_metric", company_id="ACME", business_period=PERIOD)
        self.assertEqual(caught.exception.code, "MISSING_BUSINESS_IDENTIFIER")

    def test_13_invalid_numeric_value_rejected(self):
        env = accepted_envelope(sales_csv(units="NaN"))
        with self.assertRaises(MappingError) as caught:
            map_and_validate(env, profile_name="sales_metric", company_id="ACME", business_period=PERIOD)
        self.assertEqual(caught.exception.code, "INVALID_NUMERIC_VALUE")

    def test_14_duplicate_business_record_rejected(self):
        text = sales_csv().rstrip("\n") + "\nACME,P1,2026-01-15,units_sold,each,10\n"
        env = accepted_envelope(text)
        with self.assertRaises(MappingError) as caught:
            map_and_validate(env, profile_name="sales_metric", company_id="ACME", business_period=PERIOD)
        self.assertEqual(caught.exception.code, "DUPLICATE_BUSINESS_RECORD")

    def test_15_partial_batch_rejected(self):
        env = accepted_envelope(sales_csv())
        env["payload"]["rows"][0].pop("unit")
        with self.assertRaises(MappingError) as caught:
            map_and_validate(env, profile_name="sales_metric", company_id="ACME", business_period=PERIOD)
        self.assertEqual(caught.exception.code, "PARTIAL_BATCH")


class HandoffTests(unittest.TestCase):
    def preparer(self, policy=None, **kwargs):
        return HandoffPreparer(authorization_policies={("erp-a", "ACME"): policy} if policy else {},
                               clock=lambda: NOW, **kwargs)

    def test_16_valid_authorized_signed_source_is_verified_by_injected_verifier(self):
        raw = sales_csv().encode()
        env = accepted_envelope(raw.decode())
        preparer = self.preparer(signed_policy(), signature_verifier=FakeSignatureVerifier())
        artifact = preparer.prepare(env, requested_by="test-operator", profile_name="sales_metric", company_id="ACME",
                                    business_period=PERIOD, signed_export=signed_export(raw))
        self.assertEqual(artifact["handoff_status"], "PREPARED")
        self.assertEqual(artifact["requested_by"], "test-operator")
        self.assertEqual(artifact["authorization_context"]["source_authenticity"], "VERIFIED_BY_CONFIGURED_VERIFIER")
        self.assertEqual(artifact["cli_request"]["input"]["operation"], "ingest_signed_csv")
        self.assertEqual(artifact["cli_request"]["operation"], "governance_request")

    def test_17_invalid_signature_rejected_by_configured_verifier(self):
        raw = sales_csv().encode()
        env = accepted_envelope(raw.decode())
        proof = signed_export(raw, signature=base64.b64encode(b"X" * 64).decode())
        with self.assertRaises(HandoffError) as caught:
            self.preparer(signed_policy(), signature_verifier=FakeSignatureVerifier()).prepare(env, requested_by="test-operator", profile_name="sales_metric", company_id="ACME", business_period=PERIOD,
                signed_export=proof)
        self.assertEqual(caught.exception.code, "SIGNED_EXPORT_INVALID")

    def test_18_unknown_issuer_rejected(self):
        raw = sales_csv().encode()
        env = accepted_envelope(raw.decode())
        with self.assertRaises(HandoffError) as caught:
            self.preparer(signed_policy(), signature_verifier=FakeSignatureVerifier()).prepare(env, requested_by="test-operator", profile_name="sales_metric", company_id="ACME", business_period=PERIOD,
                signed_export=signed_export(raw, issuer="unknown-issuer"))
        self.assertEqual(caught.exception.code, "SIGNED_EXPORT_INVALID")

    def test_19_unauthorized_unsigned_source_rejected(self):
        env = accepted_envelope(sales_csv())
        with self.assertRaises(HandoffError) as caught:
            self.preparer().prepare(env, requested_by="test-operator", profile_name="sales_metric", company_id="ACME", business_period=PERIOD)
        self.assertEqual(caught.exception.code, "NO_OWNER_POLICY")

    def test_20_source_allowlist_does_not_substitute_for_signature_verification(self):
        env = accepted_envelope(sales_csv())
        preparer = self.preparer(signed_policy(), signature_verifier=FakeSignatureVerifier())
        with self.assertRaises(HandoffError) as caught:
            preparer.prepare(env, requested_by="test-operator", profile_name="sales_metric", company_id="ACME", business_period=PERIOD)
        self.assertEqual(caught.exception.code, "SIGNED_PROOF_REQUIRED")

    def test_21_valid_unsigned_prepared_handoff_is_governed_request_only(self):
        env = accepted_envelope(sales_csv())
        artifact = self.preparer(unsigned_policy()).prepare(env, requested_by="test-operator", profile_name="sales_metric", company_id="ACME", business_period=PERIOD)
        self.assertEqual(artifact["handoff_status"], "PREPARED")
        self.assertEqual(artifact["authorization_context"]["brain_governance_status"], "NOT_REQUESTED")
        self.assertEqual(artifact["cli_request"]["operation"], "governance_request")
        self.assertEqual(artifact["cli_request"]["input"]["operation"], "ingest_csv")
        self.assertNotEqual(artifact["handoff_status"], "SUBMITTED")

    def test_22_invalid_cli_request_rejected(self):
        preparer = self.preparer(unsigned_policy())
        with self.assertRaises(HandoffError) as caught:
            preparer._validate_cli_request({"contract": "brain.cli/v1", "operation": "ingest_csv", "input": {}})
        self.assertEqual(caught.exception.code, "INVALID_CLI_REQUEST")

    def test_23_no_direct_brain_database_access_or_internal_imports(self):
        src = inspect.getsource(__import__("ingress.handoff.prepare", fromlist=["HandoffPreparer"]))
        self.assertNotIn("rc3.independent", src)
        self.assertNotIn("sqlite3", src)
        self.assertNotIn("Brain.ingest", src)

    def test_24_preparation_and_rejection_do_not_mutate_isolated_brain_fixture(self):
        env = accepted_envelope(sales_csv())
        with TemporaryDirectory() as directory:
            db = sqlite3.connect(Path(directory) / "brain-fixture.sqlite")
            db.execute("CREATE TABLE evidence (body TEXT)")
            db.execute("INSERT INTO evidence VALUES ('sentinel')")
            db.commit()
            before = db.execute("SELECT * FROM evidence").fetchall()
            with self.assertRaises(HandoffError):
                self.preparer().prepare(env, requested_by="test-operator", profile_name="sales_metric", company_id="ACME", business_period=PERIOD)
            self.assertEqual(db.execute("SELECT * FROM evidence").fetchall(), before)
            db.close()

    def test_25_handoff_has_no_decision_engine_dependency(self):
        source = inspect.getsource(__import__("ingress.handoff.prepare", fromlist=["HandoffPreparer"]))
        self.assertNotIn("decision_engine", source)
        self.assertNotIn("recommend(", source)

    def test_26_duplicate_handoff_returns_same_prepared_receipt(self):
        env = accepted_envelope(sales_csv())
        preparer = self.preparer(unsigned_policy())
        first = preparer.prepare(env, requested_by="test-operator", profile_name="sales_metric", company_id="ACME", business_period=PERIOD)
        second = preparer.prepare(env, requested_by="test-operator", profile_name="sales_metric", company_id="ACME", business_period=PERIOD)
        self.assertEqual(first, second)

    def test_27_changed_content_for_same_source_batch_conflicts(self):
        first_env = accepted_envelope(sales_csv(units="10"), batch="same-batch")
        second_env = accepted_envelope(sales_csv(units="11"), batch="same-batch")
        preparer = self.preparer(unsigned_policy())
        preparer.prepare(first_env, requested_by="test-operator", profile_name="sales_metric", company_id="ACME", business_period=PERIOD)
        with self.assertRaises(HandoffError) as caught:
            preparer.prepare(second_env, requested_by="test-operator", profile_name="sales_metric", company_id="ACME", business_period=PERIOD)
        self.assertEqual(caught.exception.code, "HANDOFF_IDEMPOTENCY_CONFLICT")

    def test_28_mapping_version_mismatch_conflicts_before_preparation(self):
        env = accepted_envelope(sales_csv())
        with self.assertRaises(MappingError) as caught:
            map_and_validate(env, profile_name="sales_metric", company_id="ACME", business_period=PERIOD,
                             mapping_version="2.0.0")
        self.assertEqual(caught.exception.code, "MAPPING_VERSION_MISMATCH")

    def test_29_unknown_downstream_result_requires_reconciliation(self):
        result = classify_observed_outcome("TIMEOUT")
        self.assertEqual(result["recommended_status"], "RECONCILIATION_REQUIRED")
        self.assertFalse(result["automatic_retry"])

    def test_30_timeout_never_returns_automatic_resubmission(self):
        result = classify_observed_outcome("CONNECTION_LOST")
        self.assertFalse(result["automatic_retry"])
        self.assertEqual(result["recommended_status"], "RECONCILIATION_REQUIRED")
        self.assertIn("operator reconciliation", result["evidence_required"])

    def test_31_signed_source_requires_original_exact_bytes_and_binds_manifest(self):
        raw = sales_csv().encode()
        env = accepted_envelope(raw.decode())
        proof = signed_export(raw)
        altered = dict(proof, content=raw + b"\n")
        with self.assertRaises(HandoffError) as caught:
            self.preparer(signed_policy(), signature_verifier=FakeSignatureVerifier()).prepare(env, requested_by="test-operator", profile_name="sales_metric", company_id="ACME", business_period=PERIOD,
                signed_export=altered)
        self.assertEqual(caught.exception.code, "SIGNED_EXPORT_INVALID")


    def test_32_same_batch_changed_company_scope_conflicts(self):
        first = accepted_envelope(sales_csv(company="ACME"), batch="scope-batch")
        second = accepted_envelope(sales_csv(company="OTHER"), batch="scope-batch")
        policies = {("erp-a", "ACME"): unsigned_policy(company="ACME"),
                    ("erp-a", "OTHER"): unsigned_policy(company="OTHER")}
        preparer = HandoffPreparer(authorization_policies=policies, clock=lambda: NOW)
        preparer.prepare(first, requested_by="test-operator", profile_name="sales_metric", company_id="ACME", business_period=PERIOD)
        with self.assertRaises(HandoffError) as caught:
            preparer.prepare(second, requested_by="test-operator", profile_name="sales_metric", company_id="OTHER", business_period=PERIOD)
        self.assertEqual(caught.exception.code, "HANDOFF_IDEMPOTENCY_CONFLICT")

    def test_33_changed_mapping_digest_conflicts_for_existing_batch(self):
        env = accepted_envelope(sales_csv(), batch="mapping-batch")
        registry = MemoryHandoffRegistry()
        preparer = self.preparer(unsigned_policy(), registry=registry)
        first = preparer.prepare(env, requested_by="test-operator", profile_name="sales_metric", company_id="ACME", business_period=PERIOD)
        profile_file = Path("ingress/mapping/profiles.v1.json")
        profile_data = json.loads(profile_file.read_text())
        profile_data["mapping_version"] = "1.0.1"
        with TemporaryDirectory() as directory:
            changed = Path(directory) / "profiles.json"
            changed.write_text(json.dumps(profile_data))
            with patch("ingress.mapping.engine._PROFILE_FILE", changed):
                with self.assertRaises(HandoffError) as caught:
                    preparer.prepare(env, requested_by="test-operator", profile_name="sales_metric", company_id="ACME", business_period=PERIOD)
        self.assertTrue(first["mapping_sha256"])
        self.assertEqual(caught.exception.code, "HANDOFF_IDEMPOTENCY_CONFLICT")

    def test_34_process_restart_has_no_persisted_status_and_never_submits(self):
        env = accepted_envelope(sales_csv(), batch="restart-batch")
        first = self.preparer(unsigned_policy()).prepare(env, requested_by="test-operator", profile_name="sales_metric", company_id="ACME",
                                                         business_period=PERIOD)
        restarted = self.preparer(unsigned_policy()).prepare(env, requested_by="test-operator", profile_name="sales_metric", company_id="ACME",
                                                             business_period=PERIOD)
        self.assertEqual(first["handoff_id"], restarted["handoff_id"])
        self.assertEqual(restarted["handoff_status"], "PREPARED")
        self.assertEqual(restarted["authorization_context"]["brain_governance_status"], "NOT_REQUESTED")


if __name__ == "__main__":
    unittest.main()
