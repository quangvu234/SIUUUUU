"""AI chọn mã bằng chứng; không cần API thật hoặc key để kiểm thử."""
import json
import unittest
from unittest.mock import patch

from fb_scraper.analysis.ai import client, contracts
from fb_scraper.analysis.ai.responses import catalog, wire_segments
from tests.test_ai_validation import envelope, result


class ReferenceTests(unittest.TestCase):
    def setUp(self):
        self.segments = [{"source_id": "post", "text": "Không tuyển người. Đây là bài cảnh báo!\nNạp tiền."},
                         {"source_id": "ocr:12", "text": "𝗡𝗮̣𝗽 𝘁𝗶𝗲̂̀𝗻\u00a0để nhận hoa hồng. [SĐT]"}]
        self.quotes = catalog(self.segments)

    def response(self, **overrides):
        return result("unused", evidence=[{"source_id": self.quotes[-1]["source_id"],
                                          "quote_id": self.quotes[-1]["quote_id"]}], **overrides)

    def test_reference_resolves_exact_original_text_and_same_saved_result_shape(self):
        checked = contracts.validate(json.dumps(self.response()), self.segments)
        self.assertEqual(checked["evidence"], [{"source_id": "ocr:12", "quote": self.segments[-1]["text"]}])
        self.assertNotIn("quote_id", str(checked))

    def test_unknown_cross_source_and_ambiguous_evidence_are_rejected(self):
        for evidence in ([{"source_id": "ocr:12", "quote_id": "e999999"}],
                         [{"source_id": "post", "quote_id": self.quotes[-1]["quote_id"]}],
                         [{"source_id": "ocr:12", "quote_id": self.quotes[-1]["quote_id"], "quote": "invented"}]):
            with self.subTest(evidence=evidence), self.assertRaises(contracts.ResponseValidationError):
                contracts.validate(json.dumps(result("unused", evidence=evidence)), self.segments)

    def test_mixed_reference_and_direct_quotes_are_independently_checked(self):
        evidence = [{"source_id": "post", "quote": "Nạp tiền."},
                    {"source_id": "ocr:12", "quote_id": self.quotes[-1]["quote_id"]}]
        checked = contracts.validate(json.dumps(result("unused", evidence=evidence)), self.segments)
        self.assertEqual(checked["evidence"][0]["quote"], "Nạp tiền.")
        self.assertEqual(checked["evidence"][1]["quote"], self.segments[-1]["text"])
        evidence[0]["quote"] = "Đoạn bịa đặt."
        with self.assertRaises(contracts.ResponseValidationError) as error:
            contracts.validate(json.dumps(result("unused", evidence=evidence)), self.segments)
        self.assertEqual(error.exception.code, "evidence_quote")

    def test_catalog_preserves_all_nonwhitespace_characters_order_and_sources(self):
        text = ("Không nạp tiền. Đề phòng!\n" + "Nội dung 500.000 đồng. " * 100
                + "\n" + "x" * 1200 + "\nKết thúc.\u200b")
        segments = [{"source_id": "post", "text": text}, {"source_id": "comment:5", "text": "Tiền 900k/ngày!"}]
        quotes = catalog(segments)
        self.assertEqual(quotes, catalog(segments))
        self.assertEqual(len({q["quote_id"] for q in quotes}), len(quotes))
        for segment in segments:
            excerpts = [q["quote"] for q in quotes if q["source_id"] == segment["source_id"]]
            self.assertEqual("".join("".join(excerpts).split()), "".join(segment["text"].split()))
            for quote in excerpts:
                self.assertIn(quote, segment["text"])
                self.assertLessEqual(len(quote), 400)
        wire = wire_segments(segments, quotes)
        self.assertEqual([s["source_id"] for s in wire], [s["source_id"] for s in segments])
        self.assertNotIn("text", wire[0])  # Không nhân đôi toàn bộ nội dung trong request.
        self.assertEqual(sum(len(q["quote"]) for q in quotes),
                         sum(len(e["text"]) for s in wire for e in s["excerpts"]))

    def test_prompt_explains_all_intents_and_schema_enumerates_actual_references(self):
        schema = contracts.response_format(self.quotes)["json_schema"]["schema"]
        for intent in contracts.Result.model_fields["intent"].annotation.__args__:
            self.assertIn(intent, contracts.SYSTEM_PROMPT)
        evidence = schema["properties"]["evidence"]["items"]
        self.assertEqual(evidence["required"], ["source_id", "quote_id"])
        self.assertEqual(evidence["properties"]["quote_id"]["enum"], [q["quote_id"] for q in self.quotes])
        self.assertEqual(evidence["properties"]["source_id"]["enum"], ["post", "ocr:12"])

    def test_invalid_intent_is_still_rejected_and_error_lists_only_allowed_values(self):
        for intent in ("job_offer", "tuyển dụng", "RECRUITMENT", ["recruitment"], "private-intent-value"):
            with self.subTest(intent=intent), self.assertRaises(contracts.ResponseValidationError) as error:
                contracts.validate(json.dumps(self.response(intent=intent)), self.segments)
            self.assertEqual(error.exception.code, "response_schema")
            self.assertIn("news", str(error.exception))
            self.assertNotIn("private-intent-value", str(error.exception))
        for intent in contracts.Result.model_fields["intent"].annotation.__args__:
            self.assertEqual(contracts.validate(json.dumps(self.response(intent=intent)), self.segments)["intent"], intent)

    def test_client_sends_reference_protocol_and_validates_once_without_network_retry(self):
        with patch.object(client, "request", return_value=envelope(json.dumps(self.response()))) as provider:
            checked = client.analyze({"model": "auto:scam-deep", "provider": "freellmapi"}, self.segments)
            self.assertEqual(checked["result"]["evidence"][0]["quote"], self.segments[-1]["text"])
            provider.assert_called_once()
            payload = provider.call_args.args[2]
            self.assertEqual(json.loads(payload["messages"][1]["content"])["segments"],
                             wire_segments(self.segments, self.quotes))
            self.assertEqual(payload["response_format"], contracts.response_format(self.quotes))
        with patch.object(client, "request", return_value=envelope(json.dumps(self.response(intent="job_offer")))) as provider:
            with self.assertRaises(client.AIError) as error:
                client.analyze({"model": "auto:scam-deep", "provider": "freellmapi"}, self.segments)
            self.assertEqual(error.exception.code, "response_schema")
            provider.assert_called_once()
