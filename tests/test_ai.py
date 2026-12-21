"""AI được giả lập hoàn toàn; không gọi API thật hoặc dùng key trong môi trường."""
import io
from contextlib import closing
import json
import os
import sqlite3
import unittest
from urllib.error import HTTPError, URLError
from unittest.mock import patch

from fb_scraper.analysis.ai import client, config, inputs, service
from fb_scraper.storage import database as storage
from fb_scraper.storage.schema import SCHEMA_VERSION
from fb_scraper.web.api import ai as ai_api
from tests.persistence_fixtures import PersistenceFixture

KEY = "test-key-never-use-for-network"
TEXT = "Tuyển CTV. Nạp tiền để nhận hoa hồng. Zalo 0912345678."


def completion(segments, label="needs_verification"):
    label = {"scam": "needs_verification", "legit": "no_claims", "uncertain": "insufficient_data"}.get(label, label)
    evidence = [{"source_id": segments[0]["source_id"], "quote": "Nạp tiền để nhận hoa hồng."}]
    return {"intent": "news", "suggested_label": label, "topics": ["society"],
            "claims": [{**evidence[0], "statement": "Bài viết đề cập nạp tiền để nhận hoa hồng."}] if label == "needs_verification" else [],
            "reason": "Có nội dung cần người dùng đối chiếu với nguồn gốc.",
            "evidence": evidence, "missing_information": ["Cần nguồn đối chiếu độc lập."]}


def fake_response(settings, segments):
    return {"result": completion(segments), "model": settings["model"], "usage": {"total_tokens": 123}}


class AITests(PersistenceFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ, {"FREELLMAPI_API_KEY": ""}))
        self.db = storage.init_db()
        self.addCleanup(self.db.close)
        self.identity = storage.save_post(self.db, {"post_id": "groq", "text": TEXT})
        service.TEXT_CACHE.clear()
        self.addCleanup(service.TEXT_CACHE.clear)
        self.settings = {**config.DEFAULTS, "api_key": KEY}
        # Outbound bị chặn mặc định trong mọi ca test.
        self.transport = self.enterContext(patch.object(client, "build_opener", side_effect=AssertionError("No network")))

    def test_config_key_is_private_rotatable_and_not_in_public_json(self):
        public = config.save({"api_key": KEY})
        self.assertTrue(public["configured"])
        self.assertNotIn(KEY, json.dumps(public))
        self.assertEqual(config.load()["api_key"], KEY)
        saved = (self.data / ".ai-config.json").read_text(encoding="utf-8")
        if os.name == "nt":
            self.assertNotIn(KEY, saved)
            self.assertIn('"dpapi"', saved)
        config.save({"api_key": "", "model": "custom-test-model"})
        self.assertEqual(config.load()["api_key"], KEY)
        config.save({"api_key": KEY + "2"})
        self.assertEqual(config.load()["api_key"], KEY + "2")
        self.assertFalse(config.clear_key()["configured"])
        with patch.dict(os.environ, {"FREELLMAPI_API_KEY": KEY}):
            self.assertEqual(config.clear_key()["key_source"], "environment")

    def test_invalid_settings_never_echo_key(self):
        for payload in ({"api_key": "abc\nsecretvalue"}, {"model": "invalid model"}, {"timeout": True},
                        {"max_input_chars": 100000}, {"include_author_comments": "yes"}):
            value, code = ai_api.handle_post(ai_api.PREFIX + "config", payload)
            self.assertEqual(code, 400)
            self.assertNotIn("secretvalue", str(value))

    def test_preview_redacts_and_bounds_without_any_provider_call(self):
        prepared = inputs.prepare({"text": TEXT + " a@example.com https://t.me/private?token=secret STK: 123456789012"}, self.settings)
        sent = json.dumps(prepared, ensure_ascii=False)
        for value in ("0912345678", "a@example.com", "123456789012", "token=secret", "/private"):
            self.assertNotIn(value, sent)
        self.assertIn("t.me", sent)
        result = inputs.prepare({"text": "x" * 3000}, {**self.settings, "max_input_chars": 2000})
        self.assertTrue(result["truncated"])
        self.assertEqual(result["characters"], 2000)
        self.transport.assert_not_called()

    def test_only_verified_author_comments_and_ocr_are_sent(self):
        with self.db:
            self.db.execute("UPDATE posts SET author_url='https://www.facebook.com/author.test' WHERE id=?", (self.identity,))
        storage.save_post(self.db, {"post_id": "groq", "text": TEXT,
            "top_comments": [{"comment_id": "own", "text": "Chính chủ", "author_url": "https://www.facebook.com/author.test"},
                             {"comment_id": "other", "text": "Bình luận khác", "author_url": "https://www.facebook.com/other.test"}],
            "images": ["https://example.com/banner.jpg"], "ocr": [{"text": "Chữ ảnh bài", "image": "https://example.com/banner.jpg"}]})
        # Gán OCR trực tiếp trong DB tạm để kiểm tra đúng nguồn, không gọi OCR thật.
        with self.db:
            self.db.execute("UPDATE media SET ocr_text='Chữ ảnh bài' WHERE post_id=?", (self.identity,))
        prepared = inputs.prepare({"post_id": self.identity}, self.settings)
        text = str(prepared)
        self.assertIn("Chữ ảnh bài", text)
        self.assertIn("Chính chủ", text)
        self.assertNotIn("Bình luận khác", text)
        without = inputs.prepare({"post_id": self.identity}, {**self.settings, "include_author_comments": False})
        self.assertNotIn("Chính chủ", str(without))

    def test_cache_force_history_and_labels_are_independent(self):
        config.save({"api_key": KEY})
        with patch.object(client, "analyze", side_effect=fake_response) as provider:
            first = service.analyze({"post_id": self.identity})
            self.assertFalse(first["cached"])
            self.assertTrue(service.analyze({"post_id": self.identity})["cached"])
            service.analyze({"post_id": self.identity, "force": True})
            self.assertEqual(provider.call_count, 2)
            self.assertEqual(len(service.history(self.identity)["items"]), 2)
            storage.save_post(self.db, {"post_id": "groq", "text": TEXT + " Mới"})
            self.assertTrue(service.history(self.identity)["items"][0]["stale"])
            service.analyze({"post_id": self.identity})
            self.assertEqual(provider.call_count, 3)
        self.assertRetiredStorageAbsent(self.db)
        storage.export_jsonl(self.db)
        self.assertNotIn(KEY, (self.data / "groq_assessments.jsonl").read_text(encoding="utf-8"))

    def test_pasted_check_does_not_create_database_records(self):
        with patch.object(client, "analyze", side_effect=fake_response) as provider:
            service.analyze({"text": TEXT})
            self.assertTrue(service.analyze({"text": TEXT})["cached"])
            provider.assert_called_once()
        self.assertEqual(self.db.execute("SELECT count(*) FROM groq_assessments").fetchone()[0], 0)
        self.assertEqual(self.db.execute("SELECT count(*) FROM posts").fetchone()[0], 1)

    def test_structured_request_and_validation(self):
        segments = inputs.prepare({"text": TEXT}, self.settings)["segments"]
        raw = {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(completion(segments))}}],
               "model": config.MODELS[0], "usage": {"total_tokens": 10, "unexpected": KEY}}
        with patch.object(client, "request", return_value=raw) as send:
            result = client.analyze(self.settings, segments)
            payload = send.call_args.args[2]
            self.assertTrue(payload["response_format"]["json_schema"]["strict"])
            self.assertEqual(payload["temperature"], 0)
            self.assertNotIn(KEY, json.dumps(result))
            for content in ('{}', 'not json', json.dumps({**completion(segments), "suggested_label": "invalid"}),
                            json.dumps({**completion(segments), "evidence": [{"source_id": "post", "quote": "invented"}]})):
                raw["choices"][0]["message"]["content"] = content
                with self.assertRaises(client.AIError):
                    client.analyze(self.settings, segments)
            raw["choices"][0]["finish_reason"] = "length"
            with self.assertRaises(client.AIError):
                client.analyze(self.settings, segments)

    def test_transport_has_fixed_https_no_redirect_and_sanitized_errors(self):
        with self.assertRaises(client.AIError) as invalid:
            client.request("models", {**self.settings, "api_key": "bad-key\nprivate-value"})
        self.assertNotIn("private-value", str(invalid.exception))
        self.transport.assert_not_called()
        with patch.object(client, "build_opener") as opener:
            opener.return_value.open.return_value.__enter__.return_value.read.return_value = b'{"data": []}'
            client.test_connection(self.settings)
            req = opener.return_value.open.call_args.args[0]
            self.assertEqual(req.full_url, "http://127.0.0.1:31415/v1/models?available=true")
            self.assertEqual(req.get_header("Authorization"), "Bearer " + KEY)
            self.assertIsNone(req.data)
            self.assertIsNone(client.NoRedirect().redirect_request(None, None, None, None, None, None))
            for error in (HTTPError(req.full_url, 401, KEY, {}, io.BytesIO(KEY.encode())),
                          HTTPError(req.full_url, 429, KEY, {}, io.BytesIO(KEY.encode())),
                          URLError(KEY), TimeoutError(KEY)):
                opener.return_value.open.side_effect = error
                with self.assertRaises(client.AIError) as caught:
                    client.test_connection(self.settings)
                self.assertNotIn(KEY, str(caught.exception))
            opener.return_value.open.side_effect = HTTPError(req.full_url, 429, KEY, {"retry-after": "7"}, None)
            with self.assertRaises(client.AIError) as limited:
                client.test_connection(self.settings)
            self.assertEqual((limited.exception.code, limited.exception.retry_after), ("rate_limit", 7))

    def test_failed_request_not_persisted_and_busy_does_not_send(self):
        with patch.object(client, "analyze", side_effect=client.AIError("Không kết nối")) as provider:
            service.LOCK.acquire()
            try:
                with self.assertRaises(ValueError):
                    service.analyze({"post_id": self.identity})
                provider.assert_not_called()
            finally:
                service.LOCK.release()
            with self.assertRaises(client.AIError):
                service.analyze({"post_id": self.identity})
        self.assertEqual(service.history(self.identity)["items"], [])

    def test_v7_migration_preserves_posts_and_adds_empty_ai_table(self):
        self.db.close()
        with closing(sqlite3.connect(storage.DB_PATH)) as db, db:
            db.execute("DROP TABLE groq_assessments")
            db.execute("PRAGMA user_version=7")
        self.db = storage.init_db()
        self.addCleanup(self.db.close)
        self.assertEqual(self.db.execute("SELECT content FROM posts WHERE id=?", (self.identity,)).fetchone()[0], TEXT)
        self.assertEqual(service.history(self.identity)["items"], [])
        self.assertTrue(list(self.data.glob(f"posts.before-v{SCHEMA_VERSION}-*.db")))
