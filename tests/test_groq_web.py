"""API + giao diện Groq với database tạm, key giả và transport giả."""
import http.client
import json
import os
import threading
import unittest
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from fb_scraper.analysis import pipeline
from fb_scraper.analysis.groq import batch, client, config, service
from fb_scraper.browser.launcher import find_chrome
from fb_scraper.storage import database as storage
from fb_scraper.web.server import AppServer
from tests.persistence_fixtures import PersistenceFixture
from tests.test_groq import KEY, TEXT, completion
from tests.test_web import FakeJobs


class GroqWebTests(PersistenceFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ, {"GROQ_API_KEY": ""}))
        self.db = storage.init_db()
        self.addCleanup(self.db.close)
        self.identity = storage.save_post(self.db, {"post_id": "groq-ui", "text": TEXT})
        pipeline.run_analysis(self.db)
        self.enterContext(patch.object(AppServer, "browser_ready", return_value=False))
        self.provider = self.enterContext(patch.object(client, "request", side_effect=self.fake_request))
        self.enterContext(patch.object(client, "build_opener", side_effect=AssertionError("No real API")))
        self.server = AppServer(("127.0.0.1", 0), FakeJobs())
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"
        self.batch_queue = batch.BatchQueue(self.data / ".groq-batch.json")
        self.enterContext(patch.object(batch, "QUEUE", self.batch_queue))
        service.TEXT_CACHE.clear()
        self.addCleanup(service.TEXT_CACHE.clear)
        self.addCleanup(self.stop_batch)

    def stop_batch(self):
        self.batch_queue.stop.set()
        if self.batch_queue.thread:
            self.batch_queue.thread.join(timeout=5)

    def test_second_server_cannot_share_listening_port(self):
        with self.assertRaises(OSError):
            duplicate = AppServer(("127.0.0.1", self.server.server_port), FakeJobs())
            duplicate.server_close()

    @staticmethod
    def fake_request(path, settings, payload=None):
        if path == "models":
            return {"data": [{"id": config.MODELS[0]}]}
        segments = json.loads(payload["messages"][1]["content"])["segments"]
        return {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(completion(segments))}}],
                "model": settings["model"], "usage": {"total_tokens": 123}}

    def request(self, path, payload=None, token=True):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        self.addCleanup(connection.close)
        headers = {"Content-Type": "application/json"}
        if token:
            headers["X-Scraper-Token"] = self.server.token
        body = json.dumps(payload).encode() if payload is not None else None
        connection.request("POST" if payload is not None else "GET", path, body, headers)
        response = connection.getresponse()
        return response.status, json.loads(response.read())

    def test_api_token_privacy_and_explicit_requests(self):
        prefix = "/api/analysis/groq/"
        self.assertEqual(self.request(prefix + "config", {"api_key": KEY}, token=False)[0], 403)
        saved = self.request(prefix + "config", {"api_key": KEY})
        self.assertEqual(saved[0], 200)
        self.assertNotIn(KEY, str(saved))
        self.assertEqual(self.request(prefix + "config")[0], 200)
        self.assertEqual(self.request(prefix + "preview", {"post_id": self.identity})[0], 200)
        self.assertEqual(self.request(prefix + f"posts/{self.identity}")[1]["items"], [])
        # Danh sách bao gồm cả bài chưa chấm điểm luật.
        unscored = storage.save_post(self.db, {"post_id": "unscored", "text": "Chưa phân tích"})
        self.assertIn(unscored, [item["post_id"] for item in self.request(prefix + "posts")[1]["items"]])
        self.provider.assert_not_called()
        self.assertEqual(self.request(prefix + "test", {})[1]["connected"], True)
        result = self.request(prefix + "analyze", {"post_id": self.identity})
        self.assertEqual(result[0], 200)
        self.assertEqual(result[1]["result"]["suggested_label"], "scam")
        self.assertEqual(self.request(prefix + "analyze", {"post_id": self.identity})[1]["cached"], True)
        self.assertEqual(self.provider.call_count, 2)
        self.assertNotIn(KEY, json.dumps(self.request(prefix + f"posts/{self.identity}")[1]))
        self.assertEqual(self.db.execute("SELECT count(*) FROM labels").fetchone()[0], 0)

    def test_failed_evidence_has_safe_specific_diagnostic_and_never_writes_result(self):
        prefix = "/api/analysis/groq/"
        bad = completion([{"source_id": "post"}])
        bad["evidence"][0]["quote"] = "private-response-value-never-echo"
        self.provider.side_effect = lambda *_args: {
            "choices": [{"finish_reason": "stop", "message": {"content": json.dumps(bad)}}]}
        response = self.request(prefix + "analyze", {"post_id": self.identity})
        self.assertEqual(response[0], 400)
        self.assertEqual(response[1]["code"], "evidence_quote")
        self.assertIn("Bằng chứng số 1", response[1]["error"])
        self.assertNotIn("private-response-value", str(response))
        self.assertEqual(self.provider.call_count, 1)
        self.assertEqual(self.db.execute("SELECT count(*) FROM groq_assessments").fetchone()[0], 0)
        self.assertEqual(self.db.execute("SELECT count(*) FROM labels").fetchone()[0], 0)
        self.assertEqual(self.db.execute("SELECT count(*) FROM risk_assessments").fetchone()[0], 1)

    def test_batch_browser_reaches_older_posts_and_processes_entire_database(self):
        for index in range(60):
            storage.save_post(self.db, {"post_id": "batch-" + str(index), "text": TEXT})
        config.save({"api_key": KEY})
        try:
            chrome = find_chrome()
        except RuntimeError as error:
            self.skipTest(str(error))
        original_start = self.batch_queue.start
        self.enterContext(patch.object(self.batch_queue, "start", side_effect=lambda _interval: original_start(interval=0)))
        gate, entered = threading.Event(), threading.Event()
        self.addCleanup(gate.set)
        def delayed_request(*args):
            entered.set()
            gate.wait(timeout=10)
            return self.fake_request(*args)
        self.provider.side_effect = delayed_request
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=str(chrome), headless=True)
            try:
                page = browser.new_page(viewport={"width": 1440, "height": 1000})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(self.base + "/analysis/groq")
                expect(page.locator("#groq-page-info")).to_have_text("1–50 / 61 bài")
                page.locator("#groq-next").click()
                expect(page.locator("#groq-page-info")).to_have_text("51–61 / 61 bài")
                expect(page.locator("#groq-post option")).to_have_count(11)
                self.assertIn(str(self.identity), page.locator("#groq-post option").evaluate_all("nodes=>nodes.map(n=>n.value)"))
                self.provider.assert_not_called()
                # Tìm kiếm chỉ còn một kết quả nhưng nút phân tích tất cả vẫn lấy đủ 61 bài.
                page.locator("#groq-search").fill("không có nội dung phù hợp")
                page.locator("#groq-search-button").click()
                expect(page.locator("#groq-page-info")).to_have_text("0 bài")
                expect(page.locator("#groq-batch-start")).to_contain_text("61 bài")
                page.locator("#groq-batch-start").click()
                self.assertTrue(entered.wait(timeout=3))
                expect(page.locator("#groq-batch-status")).to_contain_text("/61 bài")
                expect(page.locator("#groq-key")).to_be_disabled()
                page.locator("#groq-batch-pause").click()
                gate.set()
                expect(page.locator("#groq-batch-resume")).to_be_visible(timeout=10000)
                self.provider.side_effect = self.fake_request
                page.locator("#groq-batch-resume").click()
                expect(page.locator("#groq-batch-status")).to_contain_text("61/61 bài", timeout=20000)
                expect(page.locator("#groq-batch-counts")).to_contain_text("Lỗi: 0")
                self.assertEqual(self.db.execute("SELECT count(DISTINCT post_id) FROM groq_assessments").fetchone()[0], 61)
                self.assertEqual(self.provider.call_count, 61)
                self.assertEqual(self.db.execute("SELECT count(*) FROM labels").fetchone()[0], 0)
                page.locator("#groq-batch-start").click()
                expect(page.locator("#groq-batch-counts")).to_contain_text("Dùng cache: 61", timeout=20000)
                self.assertEqual(self.provider.call_count, 61)
                page.reload()
                expect(page.locator("#groq-batch-status")).to_contain_text("61/61 bài")
                self.assertEqual(errors, [])
            finally:
                gate.set()
                browser.close()

    def test_browser_config_preview_analyze_and_history(self):
        try:
            chrome = find_chrome()
        except RuntimeError as error:
            self.skipTest(str(error))
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=str(chrome), headless=True)
            try:
                page = browser.new_page(viewport={"width": 1440, "height": 1000})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(self.base + "/analysis/groq")
                expect(page.locator("#groq-run")).to_be_disabled()
                expect(page.locator("#groq-post option")).to_have_count(1)
                self.provider.assert_not_called()
                expect(page.locator("#groq-paste")).to_be_hidden()
                page.locator("#groq-key").fill(KEY)
                page.get_by_role("button", name="Lưu cấu hình", exact=True).click()
                expect(page.locator("#groq-key")).to_have_value("")
                expect(page.locator("#groq-run")).to_be_enabled()
                self.assertNotIn(KEY, page.content())
                page.locator("#groq-test").click()
                expect(page.locator("#groq-status")).to_contain_text("Kết nối thành công")
                page.locator("#groq-preview").click()
                expect(page.locator("#groq-preview-result")).to_contain_text("[SĐT]")
                expect(page.locator("#groq-preview-result")).not_to_contain_text("0912345678")
                gate = threading.Event()
                def delayed_request(*args):
                    gate.wait(timeout=10)
                    return self.fake_request(*args)
                self.provider.side_effect = delayed_request
                try:
                    page.locator("#groq-run").click()
                    expect(page.locator("#groq-mode")).to_be_disabled()
                    expect(page.locator("#groq-post")).to_be_disabled()
                    expect(page.locator("#groq-key")).to_be_disabled()
                finally:
                    gate.set()
                expect(page.locator("#groq-result")).to_contain_text("Đề xuất AI: Có dấu hiệu lừa đảo")
                self.provider.side_effect = self.fake_request
                expect(page.locator("#groq-result")).to_contain_text("Nạp tiền để nhận hoa hồng.")
                expect(page.locator("#groq-result")).to_contain_text("123 token")
                page.reload()
                expect(page.locator("#groq-result")).to_contain_text("Đề xuất AI")
                self.assertEqual(self.provider.call_count, 2)
                page.locator("#groq-run").click()
                expect(page.locator("#groq-result")).to_contain_text("không gọi lại API")
                page.get_by_role("button", name="Phân tích lại bằng API (dùng token)").click()
                expect(page.locator("#groq-result")).not_to_contain_text("không gọi lại API")
                self.assertEqual(self.provider.call_count, 3)
                # Văn bản người dùng/AI được render dạng text, không thực thi HTML.
                page.locator("#groq-mode").select_option("paste")
                expect(page.locator("#groq-saved")).to_be_hidden()
                page.locator("#groq-text").fill(TEXT + " <img src=x onerror=alert(1)>")
                page.locator("#groq-run").click()
                expect(page.locator("#groq-status")).to_contain_text("Đã nhận kết quả")
                self.assertEqual(self.db.execute("SELECT count(*) FROM groq_assessments").fetchone()[0], 2)
                page.goto(self.base + f"/analysis/review?post={self.identity}")
                page.get_by_role("tab", name="Phân tích AI", exact=True).click()
                expect(page.get_by_role("link", name="Mở phân tích AI cho bài này")).to_have_attribute(
                    "href", f"/analysis/groq?selected={self.identity}")
                self.assertEqual(self.provider.call_count, 4)
                # Lỗi mới hiển thị ngay cạnh kết quả và không xóa lịch sử hợp lệ.
                self.provider.side_effect = client.GroqError("Bằng chứng số 1 không khớp nội dung đã gửi.", "evidence_quote")
                page.goto(self.base + "/analysis/groq")
                expect(page.locator("#groq-result")).to_contain_text("Đề xuất AI")
                page.locator("#groq-run").click()
                page.get_by_role("button", name="Phân tích lại bằng API (dùng token)").click()
                expect(page.locator("#groq-error")).to_contain_text("Bằng chứng số 1")
                expect(page.locator("#groq-result")).to_contain_text("Đề xuất AI")
                self.assertEqual(self.db.execute("SELECT count(*) FROM groq_assessments").fetchone()[0], 2)
                self.provider.side_effect = self.fake_request
                self.assertEqual(errors, [])
                page.goto(self.base + "/analysis/groq")
                page.set_viewport_size({"width": 390, "height": 844})
                expect(page.locator("#groq-result")).to_contain_text("Đề xuất AI")
                self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 390)
                # Ảnh chỉ chứa dữ liệu giả, không có key hoặc dữ liệu Facebook thật.
                from fb_scraper.common.paths import PROJECT_ROOT
                target = PROJECT_ROOT / "data/ui-preview/groq-mobile.png"
                target.parent.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(target), full_page=True)
            finally:
                browser.close()
