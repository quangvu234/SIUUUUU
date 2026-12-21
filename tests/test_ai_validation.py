"""Hồi quy trích dẫn Facebook: chấp nhận khác định dạng, từ chối nội dung bị sửa/bịa."""
import json
import unicodedata
import unittest
from unittest.mock import patch

from fb_scraper.analysis.ai import client, contracts
from fb_scraper.analysis.ai.responses import source_quote


def result(quote, source_id="post", **overrides):
    evidence = overrides.get("evidence", [{"source_id": source_id, "quote": quote}])
    return {"intent": "news", "suggested_label": "needs_verification", "topics": ["society"],
            "claims": [{**item, "statement": "Tuyên bố thực tế cần kiểm chứng."} for item in evidence],
            "reason": "Cần đối chiếu thông tin.", "evidence": evidence, "missing_information": [], **overrides}


def envelope(content, **overrides):
    return {"choices": [{"finish_reason": "stop", "message": {"content": content}}], **overrides}


class EvidenceMatchingTests(unittest.TestCase):
    def test_whitespace_unicode_fonts_and_combining_marks_restore_original_quote(self):
        for source, quote in (
            ("Mở đầu. Nạp\u00a0tiền\r\n  để nhận\t hoa hồng. Kết.", "Nạp tiền để nhận hoa hồng."),
            ("Yêu cầu: 𝗡𝗮̣𝗽 𝘁𝗶𝗲̂̀𝗻 để nhận hoa hồng.", "Nạp tiền để nhận hoa hồng."),
            ("Nạp\u200b tiền\ufeff để nhận hoa hồng.", "Nạp tiền để nhận hoa hồng."),
            (unicodedata.normalize("NFD", "Nạp tiền để nhận hoa hồng."), "Nạp tiền để nhận hoa hồng."),
            ("Nạp tiền để nhận hoa hồng.", unicodedata.normalize("NFD", "Nạp tiền để nhận hoa hồng.")),
        ):
            with self.subTest(source=source):
                checked = contracts.validate(json.dumps(result(quote)), [{"source_id": "post", "text": source}])
                anchored = checked["evidence"][0]["quote"]
                self.assertIn(anchored, source)
                self.assertIn("hồng", unicodedata.normalize("NFKC", anchored))

    def test_no_fuzzy_rewriting_of_negation_numbers_accents_or_omitted_words(self):
        source = "Không nạp tiền. Lương 500k/ngày, cần kinh nghiệm."
        for quote in ("Có nạp tiền.", "Lương 900k/ngày", "Luong 500k/ngay", "Lương 500k/ngày, không cần kinh nghiệm.",
                      "Lương 500k/ngày...cần kinh nghiệm.", " ", "\u200b"):
            with self.subTest(quote=quote):
                with self.assertRaises(contracts.ResponseValidationError) as error:
                    contracts.validate(json.dumps(result(quote)), [{"source_id": "post", "text": source}])
                self.assertEqual(error.exception.code, "evidence_quote")
        self.assertIsNone(source_quote("-100", "+100"))
        self.assertIsNone(source_quote("f", "ﬀ"))

    def test_source_identity_cannot_be_invented_or_crossed(self):
        segments = [{"source_id": "post", "text": "Tuyển CTV"}, {"source_id": "ocr:2", "text": "Nạp tiền."}]
        for identity, code in (("post_1", "evidence_source"), ("post", "evidence_quote")):
            with self.assertRaises(contracts.ResponseValidationError) as error:
                contracts.validate(json.dumps(result("Nạp tiền.", identity)), segments)
            self.assertEqual(error.exception.code, code)
        self.assertEqual(contracts.validate(json.dumps(result("Nạp tiền.", "ocr:2")), segments)["evidence"][0]["source_id"], "ocr:2")

    def test_diagnostics_do_not_echo_bad_values_or_unknown_field_names(self):
        segments = [{"source_id": "post", "text": "Nạp tiền."}]
        secret = "sensitive-value-must-not-be-returned"
        for raw, code in (
            ("not JSON " + secret, "response_json"),
            (None, "response_content"),
            (json.dumps(result("Nạp tiền.", intent=secret)), "response_schema"),
            (json.dumps(result("Nạp tiền.", **{secret: secret})), "response_schema"),
            (json.dumps(result("Nạp tiền.", reason=secret * 300)), "response_schema"),
            (json.dumps(result("Nạp tiền.", evidence=[])), "evidence_missing"),
        ):
            with self.subTest(code=code):
                with self.assertRaises(contracts.ResponseValidationError) as error:
                    contracts.validate(raw, segments)
                self.assertEqual(error.exception.code, code)
                self.assertNotIn(secret, str(error.exception))

    def test_client_keeps_specific_validation_errors_and_validates_without_retry(self):
        segments = [{"source_id": "post", "text": "Nạp\n  tiền."}]
        settings = {"model": "openai/gpt-oss-20b"}
        with patch.object(client, "request", return_value=envelope(json.dumps(result("Nạp tiền.")))) as provider:
            checked = client.analyze(settings, segments)
            self.assertEqual(checked["result"]["evidence"][0]["quote"], "Nạp\n  tiền.")
            provider.assert_called_once()
        cases = [
            (envelope(json.dumps(result("Bịa nội dung"))), "evidence_quote", "Bằng chứng số 1"),
            (envelope(json.dumps(result("Nạp tiền.", "post_wrong"))), "evidence_source", "nguồn không tồn tại"),
            (envelope(json.dumps(result("Nạp tiền.", intent="invalid"))), "response_schema", "intent"),
            (envelope("bad JSON"), "response_json", "JSON hợp lệ"),
            (envelope(None), "response_content", "không trả văn bản"),
            ({"choices": [{"finish_reason": "length", "message": {"content": "{"}}]}, "response_truncated", "hết giới hạn token"),
            ({"choices": []}, "response_envelope", "Chat Completions"),
        ]
        for response, code, message in cases:
            with self.subTest(code=code), patch.object(client, "request", return_value=response) as provider:
                with self.assertRaises(client.AIError) as error:
                    client.analyze(settings, segments)
                self.assertEqual(error.exception.code, code)
                self.assertIn(message, str(error.exception))
                provider.assert_called_once()
