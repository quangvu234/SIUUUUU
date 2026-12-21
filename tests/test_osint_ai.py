"""Kiểm thử hợp đồng kiểm chứng trung lập, không gọi API thật."""
import json
import unittest
from unittest.mock import patch

from fb_scraper.analysis.ai import client, config, contracts, responses


TEXT = "Bản tin cho biết thành phố đã trồng 500 cây trong tháng 5. Tôi thích có nhiều cây xanh hơn."
SEGMENTS = [{"source_id": "post", "text": TEXT}]


def payload():
    return {"intent": "news", "suggested_label": "needs_verification", "topics": ["environment"],
            "claims": [{"statement": "Thành phố đã trồng 500 cây trong tháng 5.", "source_id": "post", "quote_id": "e1"}],
            "reason": "Có số liệu cần đối chiếu với báo cáo gốc.",
            "evidence": [{"source_id": "post", "quote_id": "e1"}],
            "missing_information": ["Báo cáo gốc và thời điểm công bố."]}


class OSINTContractTests(unittest.TestCase):
    def validate(self, value, segments=None):
        return contracts.validate(json.dumps(value, ensure_ascii=False), segments or SEGMENTS)

    def test_wire_references_resolve_to_original_claim_quote(self):
        result = self.validate(payload())
        self.assertEqual(result["claims"][0]["quote"], TEXT)
        self.assertNotIn("quote_id", result["claims"][0])
        self.assertEqual(result["evidence"][0]["quote"], TEXT)
        self.assertEqual(result["topics"], ["environment"])

    def test_direct_quotes_remain_compatible_without_rewriting(self):
        value = payload()
        for field in ("claims", "evidence"):
            value[field][0].pop("quote_id")
            value[field][0]["quote"] = "thành phố đã trồng 500 cây trong tháng 5."
        self.assertEqual(self.validate(value)["claims"][0]["quote"], "thành phố đã trồng 500 cây trong tháng 5.")
        value["claims"][0]["quote"] = "thành phố đã trồng 5000 cây trong tháng 5."
        with self.assertRaises(contracts.ResponseValidationError) as caught:
            self.validate(value)
        self.assertEqual(caught.exception.code, "evidence_quote")

    def test_claim_references_cannot_cross_sources_or_use_fabricated_ids(self):
        for fields in ({"source_id": "ocr:1"}, {"quote_id": "e999"}):
            value = payload()
            value["claims"][0].update(fields)
            with self.assertRaises(contracts.ResponseValidationError) as caught:
                self.validate(value)
            self.assertEqual(caught.exception.code, "evidence_reference")

    def test_claim_wire_objects_forbid_unrecognized_fields(self):
        value = payload()
        value["claims"][0]["verified"] = True
        with self.assertRaises(contracts.ResponseValidationError):
            self.validate(value)

    def test_status_must_agree_with_claim_presence(self):
        for label, claims in (("needs_verification", []), ("no_claims", payload()["claims"])):
            value = payload()
            value.update(suggested_label=label, claims=claims)
            with self.assertRaises(contracts.ResponseValidationError):
                self.validate(value)
        value = payload()
        value.update(intent="opinion", suggested_label="no_claims", claims=[], evidence=[])
        self.assertEqual(self.validate(value)["claims"], [])
        value.update(intent="mixed_unknown", suggested_label="insufficient_data")
        self.assertEqual(self.validate(value)["suggested_label"], "insufficient_data")

    def test_old_scam_and_political_risk_labels_are_rejected(self):
        for label in ("scam", "legit", "uncertain", "chong_pha", "doi_lap"):
            value = payload()
            value["suggested_label"] = label
            with self.assertRaises(contracts.ResponseValidationError):
                self.validate(value)
        value = payload()
        value["targets"] = ["người đăng"]
        with self.assertRaises(contracts.ResponseValidationError):
            self.validate(value)

    def test_neutral_topics_and_bounds_are_enforced(self):
        for change in ({"topics": []}, {"topics": ["opposition"]}, {"topics": ["society"] * 4},
                       {"claims": payload()["claims"] * 9}, {"claims": [{**payload()["claims"][0], "statement": "x" * 1001}]}):
            value = {**payload(), **change}
            with self.assertRaises(contracts.ResponseValidationError):
                self.validate(value)

    def test_provider_schema_contains_bounded_reference_catalog(self):
        schema = contracts.response_format(responses.catalog(SEGMENTS))["json_schema"]
        self.assertEqual(schema["name"], "osint_verification")
        properties = schema["schema"]["properties"]
        self.assertEqual(properties["claims"]["items"]["properties"]["quote_id"]["enum"], ["e1"])
        self.assertEqual(set(schema["schema"]["required"]), set(properties))
        self.assertEqual(contracts.PROMPT_VERSION, "osint-verification-v3")

    def test_normalization_only_changes_format_not_semantics(self):
        value = payload()
        value["intent"] = " NEWS "
        value["suggested_label"] = " NEEDS_VERIFICATION "
        value["claims"][0]["quote_id"] = " E1 "
        raw, changes = responses.normalize("```json\n" + json.dumps(value) + "\n```", SEGMENTS, responses.catalog(SEGMENTS))
        result = contracts.validate(raw, SEGMENTS)
        self.assertEqual(result["intent"], "news")
        self.assertIn("quote_id_format", changes)
        invalid = payload()
        invalid["suggested_label"] = "scam"
        raw, _ = responses.normalize(json.dumps(invalid), SEGMENTS, responses.catalog(SEGMENTS))
        self.assertEqual(json.loads(raw)["suggested_label"], "scam")

    def test_client_bounded_repair_uses_new_contract_without_network(self):
        malformed = payload()
        malformed["claims"][0]["quote_id"] = "fake"
        def response(value):
            return {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(value)}}],
                    "model": "mock-model", "usage": {"total_tokens": 100}}
        with patch.object(client, "request", side_effect=[response(malformed), response(payload())]) as transport:
            result = client.analyze({**config.DEFAULTS, "auto_repair": True, 'audit_calls':False,'editorial_enabled':False}, SEGMENTS)
        self.assertEqual(result["result"]["suggested_label"], "needs_verification")
        self.assertEqual(result["processing"]["request_count"], 2)
        self.assertEqual(result["usage"]["total_tokens"], 200)
        self.assertEqual(transport.call_count, 2)
        feedback = json.loads(transport.call_args.args[2]["messages"][-1]["content"])
        self.assertEqual(feedback["validation_error"], "evidence_reference")

    def test_errors_do_not_echo_untrusted_provider_fields(self):
        value = payload()
        value["intent"] = "secret-untrusted-response"
        with self.assertRaises(contracts.ResponseValidationError) as caught:
            self.validate(value)
        self.assertNotIn("secret-untrusted-response", str(caught.exception))
