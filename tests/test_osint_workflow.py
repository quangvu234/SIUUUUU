"""HTTP tích hợp cho kiểm chứng trung lập, DB tạm và FreeLLMAPI giả lập."""
import base64
import csv
import http.client
import io
import json
import threading
import unittest
from unittest.mock import patch

from fb_scraper.analysis.ai import batch, client, config, service
from fb_scraper.storage import database as storage
from fb_scraper.web.server import AppServer
from tests.persistence_fixtures import PersistenceFixture
from tests.test_web import FakeJobs

TEXT = "Báo cáo công khai ghi nhận 120 trường hợp trong tháng này. Liên hệ 0912345678."


class OSINTWorkflowTests(PersistenceFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.db = storage.init_db()
        self.addCleanup(self.db.close)
        self.settings = {**config.DEFAULTS, "api_key": "fake-key-no-network", "key_source": "environment", "auto_repair": False}
        self.enterContext(patch.object(config, "load", return_value=self.settings))
        self.provider = self.enterContext(patch.object(client, "request", side_effect=self.fake_request))
        self.enterContext(patch.object(client, "build_opener", side_effect=AssertionError("No external request")))
        self.enterContext(patch.object(AppServer, "browser_ready", return_value=False))
        self.enterContext(patch.object(batch, "QUEUE", batch.BatchQueue(self.data / ".ai-batch.json")))
        self.server = AppServer(("127.0.0.1", 0), FakeJobs())
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        service.TEXT_CACHE.clear()
        self.addCleanup(service.TEXT_CACHE.clear)

    @staticmethod
    def fake_request(path, settings, payload=None):
        segments = json.loads(payload["messages"][1]["content"])["segments"]
        excerpt = segments[0]["excerpts"][0]
        result = {"intent": "news", "suggested_label": "needs_verification", "topics": ["society"],
                  "reason": "Có số liệu cụ thể để người đọc đối chiếu.",
                  "claims": [{"statement": "Báo cáo ghi nhận 120 trường hợp trong tháng này.",
                              "source_id": segments[0]["source_id"], "quote_id": excerpt["quote_id"]}],
                  "evidence": [{"source_id": segments[0]["source_id"], "quote_id": excerpt["quote_id"]}],
                  "missing_information": ["Tài liệu công bố số liệu."]}
        return {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(result)}}],
                "model": "fake-model", "usage": {"total_tokens": 42}}

    def request(self, path, payload=None, *, token=True, origin=None, raw=False):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        self.addCleanup(connection.close)
        headers = {"Content-Type": "application/json"}
        if token:
            headers["X-Scraper-Token"] = self.server.token
        if origin:
            headers["Origin"] = origin
        connection.request("POST" if payload is not None else "GET", path,
                           json.dumps(payload).encode() if payload is not None else None, headers)
        response = connection.getresponse()
        content = response.read()
        return response.status, content if raw else json.loads(content)

    def import_post(self, key="osint-http"):
        data = json.dumps([{"post_id": key, "text": TEXT, "author": "Tác giả mẫu"}]).encode()
        status, body = self.request("/api/analysis/import", {"file_name": "neutral.json", "format": "json",
                                                            "data_base64": base64.b64encode(data).decode()})
        self.assertEqual(status, 200, body)
        return self.db.execute("SELECT id FROM posts WHERE post_key=?", (key,)).fetchone()[0]

    def test_import_ai_history_dashboard_exports_and_retired_verification(self):
        identity = self.import_post()
        self.provider.assert_not_called()
        status, assessment = self.request("/api/analysis/ai/analyze", {"post_id": identity})
        self.assertEqual(status, 200, assessment)
        self.assertEqual(assessment["result"]["suggested_label"], "needs_verification")
        claim, = assessment["result"]["claims"]
        self.assertIn("120 trường hợp", claim["quote"])
        self.assertNotIn("0912345678", json.dumps(self.provider.call_args.args, ensure_ascii=False))
        payload = {"assessment_id": assessment["id"], "claim_index": 0, "expected_review_id": None,
                   "conclusion": "unresolved"}
        self.assertEqual(self.request("/api/analysis/ai/verify", payload, token=False)[0], 403)
        self.assertEqual(self.request("/api/analysis/ai/verify", payload, origin="https://outside.example")[0], 403)
        self.assertEqual(self.request("/api/analysis/ai/verify", payload)[0], 404)
        record, = self.request(f"/api/analysis/ai/posts/{identity}")[1]["items"]
        self.assertNotIn('claim_reviews',record)
        self.assertEqual(record["result"], assessment["result"])
        cached = self.request("/api/analysis/ai/analyze", {"post_id": identity})[1]
        self.assertTrue(cached["cached"])
        self.assertEqual(cached['id'],assessment['id'])
        report = self.request("/api/dashboard?period=all")[1]
        self.assertEqual(report["metrics"]["ai_analyzed"], 1)
        self.assertEqual(report["metrics"]["ai_scam"], 1)  # internal compatibility key, user label is neutral
        code, exported = self.request("/api/analysis/export", raw=True)
        self.assertEqual(code, 200)
        rows = list(csv.DictReader(io.StringIO(exported.decode("utf-8-sig"))))
        self.assertEqual(rows[0]["ai_label"], "needs_verification")
        self.assertTrue(storage.export_jsonl(self.db))
        self.assertFalse((self.data / 'claim_verifications.jsonl').exists())
        self.assertRetiredStorageAbsent(self.db)
        self.assertEqual(self.provider.call_count, 1)

    def test_legacy_and_changed_content_cannot_receive_new_claim_conclusions(self):
        identity = self.import_post()
        assessment = self.request("/api/analysis/ai/analyze", {"post_id": identity})[1]
        storage.save_post(self.db, {"post_id": "osint-http", "text": TEXT + " Đã cập nhật."})
        payload = {"assessment_id": assessment["id"], "claim_index": 0, "expected_review_id": None, "conclusion": "unresolved"}
        self.assertEqual(self.request("/api/analysis/ai/verify", payload)[0], 404)
        self.assertTrue(self.request(f"/api/analysis/ai/posts/{identity}")[1]["items"][0]["stale"])
        self.assertEqual(self.request("/api/dashboard?period=all")[1]["metrics"]["ai_analyzed"], 0)
        with self.db:
            self.db.execute("UPDATE groq_assessments SET data_version=(SELECT data_version FROM posts WHERE id=?),result=? WHERE id=?",
                            (identity, json.dumps({**assessment["result"], "suggested_label": "scam"}), assessment["id"]))
        self.assertEqual(self.request("/api/analysis/ai/verify", payload)[0], 404)
        self.assertEqual(self.request("/api/dashboard?period=all")[1]["metrics"]["ai_analyzed"], 0)
        self.assertRetiredStorageAbsent(self.db)

    def test_similar_content_api_reports_similarity_without_profiling(self):
        self.import_post()
        self.import_post("same-content")
        status, body = self.request("/api/analysis/similar?limit=100&threshold=0.8")
        self.assertEqual(status, 200, body)
        self.assertEqual(len(body["groups"]), 1)
        self.assertEqual(len(body["groups"][0]["items"]), 2)
        self.assertEqual(body["groups"][0]["matches"][0]["similarity"], 1.0)
        self.assertNotIn("author", json.dumps(body))
        self.assertIn("không chứng minh", body["note"])
        self.provider.assert_not_called()
