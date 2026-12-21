"""API + giao diện AI với database tạm, key giả và transport giả."""
import http.client
import json
import os
import threading
import unittest
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from fb_scraper.analysis.ai import batch, client, config, service
from fb_scraper.browser.launcher import find_chrome
from fb_scraper.storage import database as storage
from fb_scraper.web.server import AppServer
from tests.persistence_fixtures import PersistenceFixture
from tests.test_ai import KEY, TEXT, completion
from tests.test_dashboard_ai import assessment
from tests.test_web import FakeJobs


class AIWebTests(PersistenceFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ, {"FREELLMAPI_API_KEY": ""}))
        self.db = storage.init_db()
        self.addCleanup(self.db.close)
        self.identity = storage.save_post(self.db, {"post_id": "ai-ui", "text": TEXT})
        self.enterContext(patch.object(AppServer, "browser_ready", return_value=False))
        self.provider = self.enterContext(patch.object(client, "request", side_effect=self.fake_request))
        self.enterContext(patch.object(client, "build_opener", side_effect=AssertionError("No real API")))
        self.server = AppServer(("127.0.0.1", 0), FakeJobs())
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"
        self.batch_queue = batch.BatchQueue(self.data / ".ai-batch.json")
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

    def test_analysis_and_audio_initialize_when_unrelated_feature_asset_is_unavailable(self):
        try:
            chrome = find_chrome()
        except RuntimeError as error:
            self.skipTest(str(error))
        with sync_playwright() as toolkit, toolkit.chromium.launch(executable_path=str(chrome), headless=True) as browser:
            for path in ('/analysis/ai', '/posts/media'):
                with self.subTest(path=path):
                    page = browser.new_page()
                    requested = []
                    page.on('request', lambda request: requested.append(request.url))
                    page.route('**/analysis-similar.js', lambda route: route.abort())
                    page.goto(self.base + path)
                    expect(page.locator('#app-sidebar').get_by_role('link', name='Tổng quan', exact=True)).to_be_visible()
                    if path == '/analysis/ai':
                        expect(page.locator('#ai-post option')).to_contain_text([TEXT[:50]])
                        expect(page.locator('#ai-status')).not_to_contain_text('Đang đọc cấu hình')
                    else:
                        expect(page.locator('#media-list')).to_contain_text('Chưa có media phù hợp')
                        self.assertFalse(any(url.endswith('/ai.js') for url in requested))
                    self.assertFalse(any(url.endswith('/analysis-similar.js') for url in requested))
                    expect(page.locator('#connection-error')).to_be_hidden()
                    page.close()
        self.provider.assert_not_called()

    def test_feature_load_failure_shows_persistent_restart_guidance(self):
        try:
            chrome = find_chrome()
        except RuntimeError as error:
            self.skipTest(str(error))
        with sync_playwright() as toolkit, toolkit.chromium.launch(executable_path=str(chrome), headless=True) as browser:
            page = browser.new_page()
            page.route('**/media.js', lambda route: route.abort())
            page.goto(self.base + '/posts/media')
            expect(page.locator('#connection-error')).to_contain_text('khởi động lại server')
            expect(page.locator('#app-sidebar').get_by_role('link', name='Tổng quan', exact=True)).to_be_visible()
            page.wait_for_timeout(5200)
            expect(page.locator('#connection-error')).to_be_visible()
        self.provider.assert_not_called()

    def test_human_review_api_requires_token_and_does_not_call_provider(self):
        assessment(self.db, self.identity)
        identity = self.db.execute("SELECT MAX(id) FROM groq_assessments").fetchone()[0]
        payload = {"assessment_id": identity, "expected_review_id": None, "verdict": "correct"}
        self.assertEqual(self.request("/api/analysis/ai/review", payload, token=False)[0], 403)
        self.assertEqual(self.db.execute("SELECT count(*) FROM ai_reviews").fetchone()[0], 0)
        status, result = self.request("/api/analysis/ai/review", payload)
        self.assertEqual(status, 200)
        self.assertEqual(result["human_review"]["verdict"], "correct")
        self.assertEqual(self.request("/api/analysis/ai/review", payload)[0], 409)
        history = self.request(f"/api/analysis/ai/posts/{self.identity}")[1]
        self.assertEqual(history["items"][0]["human_review"], result["human_review"])
        self.provider.assert_not_called()

    def test_browser_human_confirmation_on_ai_and_posts_pages_without_key(self):
        try:
            chrome = find_chrome()
        except RuntimeError as error:
            self.skipTest(str(error))
        assessment(self.db, self.identity)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=str(chrome), headless=True)
            try:
                page = browser.new_page(viewport={"width": 1440, "height": 1000})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(self.base + f"/analysis/ai?selected={self.identity}")
                page.get_by_text("Phản hồi về chất lượng AI", exact=True).click()
                panel = page.get_by_role("region", name="Xác nhận của con người")
                expect(panel.locator(".human-review-status")).to_have_text("Chưa xác nhận")
                panel.get_by_role("radio", name="AI nhận định đúng").check()
                panel.get_by_text("Người xác nhận & ghi chú", exact=True).click()
                panel.get_by_label("Người xác nhận", exact=True).fill("Người kiểm tra")
                panel.get_by_label("Ghi chú (tùy chọn)").fill("<img src=x onerror=alert(1)> Đã đối chiếu bằng chứng")
                panel.get_by_role("button", name="Lưu xác nhận").click()
                expect(panel.locator(".human-review-status")).to_have_text("AI nhận định đúng")
                page.reload()
                page.get_by_text("Phản hồi về chất lượng AI", exact=True).click()
                expect(panel.locator(".human-review-status")).to_have_text("AI nhận định đúng")
                page.goto(self.base + f"/posts?post_id={self.identity}")
                page.get_by_role('tab',name='Đánh giá',exact=True).click()
                panel=page.locator('#detail-review .alert-review')
                expect(panel).to_have_attribute('data-verdict','correct')
                expect(panel.locator('img')).to_have_count(0)
                expect(panel).to_contain_text('<img src=x onerror=alert(1)>')
                panel.get_by_role('button',name='Sửa đánh giá',exact=True).click()
                panel.get_by_role('button',name='Không chính xác',exact=True).click()
                expect(panel).to_have_attribute('data-verdict','incorrect')
                # Tab cũ giữ phiên bản cũ: thông báo xung đột, không ghi đè ngầm.
                other = browser.new_page()
                other.goto(self.base + f"/analysis/ai?selected={self.identity}")
                other.get_by_text("Phản hồi về chất lượng AI", exact=True).click()
                other_panel = other.get_by_role("region", name="Xác nhận của con người")
                expect(other_panel.locator(".human-review-status")).to_have_text("AI nhận định sai")
                panel.get_by_role('button',name='Sửa đánh giá',exact=True).click()
                panel.get_by_role('button',name='Cần thêm bằng chứng',exact=True).click()
                expect(panel).to_have_attribute('data-verdict','needs_evidence')
                other_panel.get_by_text("Sửa xác nhận", exact=True).click()
                other_panel.get_by_role("radio", name="AI nhận định đúng").check()
                other_panel.get_by_role("button", name="Lưu xác nhận").click()
                expect(other_panel.get_by_role("alert")).to_contain_text("Đã có xác nhận mới")
                other_panel.get_by_role("button", name="Tải lại kết quả").click()
                expect(other.get_by_text("Phản hồi về chất lượng AI", exact=True)).to_be_visible()
                other.get_by_text("Phản hồi về chất lượng AI", exact=True).click()
                expect(other_panel.locator(".human-review-status")).to_have_text("Cần thêm bằng chứng")
                other.close()
                # Giới hạn nhỏ vẫn xem/duyệt được mà không tràn ngang.
                page.set_viewport_size({"width": 390, "height": 844})
                self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 391)
                self.assertEqual(errors, [])
                self.provider.assert_not_called()
            finally:
                browser.close()

    @staticmethod
    def fake_request(path, settings, payload=None):
        if path.startswith("models"):
            return {"data": [{"id": config.MODELS[0]}, {"id": "test-model"}]}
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
        prefix = "/api/analysis/ai/"
        self.assertEqual(self.request(prefix + "config", {"api_key": KEY}, token=False)[0], 403)
        self.assertEqual(self.request(prefix + "batch/retry-failed", {}, token=False)[0], 403)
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
        self.assertEqual(result[1]["result"]["suggested_label"], "needs_verification")
        self.assertEqual(self.request(prefix + "analyze", {"post_id": self.identity})[1]["cached"], True)
        self.assertEqual(self.provider.call_count, 2)
        self.assertNotIn(KEY, json.dumps(self.request(prefix + f"posts/{self.identity}")[1]))
        self.assertRetiredStorageAbsent(self.db)

    def test_failed_evidence_has_safe_specific_diagnostic_and_never_writes_result(self):
        prefix = "/api/analysis/ai/"
        bad = completion([{"source_id": "post"}])
        bad["evidence"][0]["quote"] = "private-response-value-never-echo"
        self.provider.side_effect = lambda *_args: {
            "choices": [{"finish_reason": "stop", "message": {"content": json.dumps(bad)}}]}
        response = self.request(prefix + "analyze", {"post_id": self.identity})
        self.assertEqual(response[0], 400)
        self.assertEqual(response[1]["code"], "evidence_quote")
        self.assertIn("Bằng chứng số 1", response[1]["error"])
        self.assertNotIn("private-response-value", str(response))
        self.assertEqual(self.provider.call_count, 2)
        self.assertEqual(self.db.execute("SELECT count(*) FROM groq_assessments").fetchone()[0], 0)
        self.assertRetiredStorageAbsent(self.db)

    def test_browser_retry_failed_preserves_completed_items(self):
        try:
            chrome = find_chrome()
        except RuntimeError as error:
            self.skipTest(str(error))
        config.save({"api_key": KEY})
        failed = storage.save_post(self.db, {"post_id": "retry-ui", "text": TEXT})
        batch.write(self.batch_queue._path(), {"status": "paused", "interval": 0, "tokens": 123,
            "items": [{"post_id": self.identity, "status": "done", "assessment_id": 99},
                      {"post_id": failed, "status": "failed", "error": "Bad intent"}]})
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=str(chrome), headless=True)
            try:
                page = browser.new_page()
                page.goto(self.base + "/analysis/ai")
                expect(page.locator("#ai-batch-retry")).to_have_text("Thử lại 1 bài lỗi")
                page.get_by_role('tab',name='Theo lượt thu thập',exact=True).click()
                expect(page.locator("#ai-batch-retry-help")).to_be_visible()
                self.provider.assert_not_called()
                page.locator("#ai-batch-retry").click()
                # Số 2/2 cũ đã có từ trạng thái paused; chờ kết thúc lượt thử lại thật.
                expect(page.locator("#ai-batch-status")).to_have_text(
                    "Đã xử lý hết hàng đợi · 2/2 bài", timeout=10000)
                expect(page.locator("#ai-batch-counts")).to_contain_text("Lỗi: 0", timeout=10000)
                expect(page.locator("#ai-batch-retry")).to_be_hidden()
                self.assertEqual(self.provider.call_count, 1)
                self.assertEqual(self.db.execute("SELECT post_id FROM groq_assessments").fetchone()[0], failed)
                self.assertEqual(batch.read(self.batch_queue._path())["items"][0]["assessment_id"], 99)
                page.reload()
                expect(page.locator("#ai-batch-retry")).to_be_hidden()
                self.assertEqual(self.provider.call_count, 1)
            finally:
                browser.close()

    def test_batch_browser_reaches_older_posts_and_processes_entire_database(self):
        for index in range(60):
            storage.save_post(self.db, {"post_id": "batch-" + str(index), "text": TEXT})
        config.save({"api_key": KEY})
        try:
            chrome = find_chrome()
        except RuntimeError as error:
            self.skipTest(str(error))
        original_start = self.batch_queue.start
        self.enterContext(patch.object(self.batch_queue, "start", side_effect=lambda _interval, **options: original_start(interval=0, **options)))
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
                page.goto(self.base + "/analysis/ai")
                expect(page.locator("#ai-page-info")).to_have_text("1–50 / 61 bài")
                page.locator('.ai-search-options > summary').click()
                page.locator("#ai-next").click()
                expect(page.locator("#ai-page-info")).to_have_text("51–61 / 61 bài")
                expect(page.locator("#ai-post option")).to_have_count(11)
                self.assertIn(str(self.identity), page.locator("#ai-post option").evaluate_all("nodes=>nodes.map(n=>n.value)"))
                self.provider.assert_not_called()
                # Tìm kiếm không thay đổi phạm vi hàng đợi bài chưa phân tích.
                page.locator("#ai-search").fill("không có nội dung phù hợp")
                page.locator("#ai-search-button").click()
                expect(page.locator("#ai-page-info")).to_have_text("0 bài")
                expect(page.locator("#ai-batch-start")).to_contain_text("61 bài")
                page.get_by_role('tab',name='Theo lượt thu thập',exact=True).click()
                page.locator("#ai-batch-start").click()
                self.assertTrue(entered.wait(timeout=3))
                expect(page.locator("#ai-batch-status")).to_contain_text("/61 bài")
                expect(page.locator("#ai-key")).to_be_disabled()
                page.locator("#ai-batch-pause").click()
                gate.set()
                expect(page.locator("#ai-batch-resume")).to_be_visible(timeout=10000)
                self.provider.side_effect = self.fake_request
                page.locator("#ai-batch-resume").click()
                expect(page.locator("#ai-batch-status")).to_contain_text("61/61 bài", timeout=20000)
                expect(page.locator("#ai-batch-counts")).to_contain_text("Lỗi: 0")
                self.assertEqual(self.db.execute("SELECT count(DISTINCT post_id) FROM groq_assessments").fetchone()[0], 61)
                self.assertEqual(self.provider.call_count, 61)
                self.assertRetiredStorageAbsent(self.db)
                expect(page.locator("#ai-batch-panel")).to_be_visible()
                expect(page.locator("#ai-batch-start")).to_contain_text("0 bài")
                expect(page.locator("#ai-batch-start")).to_be_disabled()
                self.assertEqual(self.provider.call_count, 61)
                page.reload()
                expect(page.locator("#ai-batch-status")).to_contain_text("61/61 bài")
                self.assertEqual(errors, [])
            finally:
                gate.set()
                browser.close()

    def test_browser_crawl_scope_only_analyzes_missing_and_history_links_to_run(self):
        from fb_scraper.storage.crawl_store import CrawlRun
        try:
            chrome = find_chrome()
        except RuntimeError as error:
            self.skipTest(str(error))
        pending = storage.save_post(self.db, {'post_id':'run-pending','text':TEXT})
        outside = storage.save_post(self.db, {'post_id':'other-run','text':TEXT})
        run = CrawlRun(self.db, {'sources':['Nguồn thử']})
        with self.db:
            for identity in (self.identity,pending):
                self.db.execute("INSERT INTO post_hits(run_id,post_id,discovery_key,found_at) VALUES(?,?,'test','2026-12-20')", (run.id,identity))
        run.finish('failed','worker_failed')
        assessment(self.db,self.identity)
        config.save({'api_key':KEY})
        original_start = self.batch_queue.start
        self.enterContext(patch.object(self.batch_queue,'start',side_effect=lambda interval,**options: original_start(0,**options)))
        with sync_playwright() as toolkit, toolkit.chromium.launch(executable_path=str(chrome),headless=True) as browser:
            page=browser.new_page(viewport={'width':1440,'height':1000}); errors=[]
            page.on('pageerror',lambda error:errors.append(str(error)))
            page.goto(self.base+'/history')
            link=page.get_by_role('link',name='Phân tích bài chưa có kết quả của lượt này')
            expect(link).to_have_attribute('href',f'/analysis/ai?crawl_run_id={run.id}')
            link.click()
            expect(page.locator('#ai-batch-run')).to_have_value(str(run.id))
            expect(page.locator('#ai-batch-selection')).to_contain_text('Chưa phân tích: 1')
            expect(page.locator('#ai-batch-start')).to_have_text('Phân tích 1 bài chưa phân tích')
            page.locator('#ai-batch-start').click()
            expect(page.locator('#ai-batch-status')).to_contain_text('1/1 bài',timeout=10000)
            expect(page.locator('#ai-batch-start')).to_be_disabled()
            self.assertEqual(self.provider.call_count,1)
            self.assertEqual(self.db.execute('SELECT count(*) FROM groq_assessments WHERE post_id=?',(outside,)).fetchone()[0],0)
            self.assertEqual(self.db.execute('SELECT count(*) FROM groq_assessments WHERE post_id=?',(self.identity,)).fetchone()[0],1)
            with self.db:
                self.db.execute('UPDATE posts SET data_version=data_version+1 WHERE id=?',(self.identity,))
            expect(page.locator('#ai-batch-selection')).to_contain_text('Nội dung thay đổi: 1',timeout=7000)
            expect(page.locator('#ai-batch-start')).to_be_disabled()
            page.locator('#ai-batch-include-stale').check()
            expect(page.locator('#ai-batch-start')).to_have_text('Phân tích 1 bài cần xử lý')
            expect(page.locator('#ai-batch-start')).to_be_enabled()
            page.locator('#ai-batch-include-stale').uncheck()
            expect(page.locator('#ai-batch-start')).to_be_disabled()
            page.locator('#ai-batch-run').select_option('')
            expect(page.locator('#ai-batch-start')).to_have_text('Phân tích 1 bài chưa phân tích')
            page.set_viewport_size({'width':390,'height':844})
            self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'),391)
            self.assertEqual(self.provider.call_count,1)
            self.assertEqual(errors,[])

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
                page.goto(self.base + "/analysis/ai")
                expect(page.locator("#ai-run")).to_be_disabled()
                expect(page.locator("#ai-post option")).to_have_count(1)
                self.provider.assert_not_called()
                expect(page.locator("#ai-paste")).to_be_hidden()
                page.locator("#ai-key").fill(KEY)
                page.get_by_role("button", name="Lưu cấu hình", exact=True).click()
                expect(page.locator("#ai-key")).to_have_value("")
                expect(page.locator("#ai-run")).to_be_enabled()
                self.assertNotIn(KEY, page.content())
                page.locator("#ai-test").click()
                expect(page.locator("#ai-status")).to_contain_text("Đã kết nối FreeLLMAPI")
                page.locator("#ai-preview").click()
                expect(page.locator("#ai-preview-result")).to_contain_text("[SĐT]")
                expect(page.locator("#ai-preview-result")).not_to_contain_text("0912345678")
                gate = threading.Event()
                def delayed_request(*args):
                    gate.wait(timeout=10)
                    return self.fake_request(*args)
                self.provider.side_effect = delayed_request
                try:
                    page.locator("#ai-run").click()
                    expect(page.locator("#ai-mode")).to_be_disabled()
                    expect(page.locator("#ai-post")).to_be_disabled()
                    expect(page.locator("#ai-key")).to_be_disabled()
                finally:
                    gate.set()
                expect(page.locator("#ai-result")).to_contain_text("Đề xuất AI: Có tuyên bố cần kiểm chứng")
                self.provider.side_effect = self.fake_request
                expect(page.locator("#ai-result")).to_contain_text("Nạp tiền để nhận hoa hồng.")
                expect(page.locator("#ai-result")).to_contain_text("123 token")
                page.reload()
                expect(page.locator("#ai-result")).to_contain_text("Đề xuất AI")
                self.assertEqual(self.provider.call_count, 2)
                page.locator("#ai-run").click()
                expect(page.locator("#ai-result")).to_contain_text("không gọi lại API")
                page.get_by_role("button", name="Phân tích lại bằng API (dùng token)").click()
                expect(page.locator("#ai-result")).not_to_contain_text("không gọi lại API")
                self.assertEqual(self.provider.call_count, 3)
                # Văn bản người dùng/AI được render dạng text, không thực thi HTML.
                page.locator("#ai-mode").select_option("paste")
                expect(page.locator("#ai-saved")).to_be_hidden()
                page.locator("#ai-text").fill(TEXT + " <img src=x onerror=alert(1)>")
                page.locator("#ai-run").click()
                expect(page.locator("#ai-status")).to_contain_text("Đã nhận kết quả")
                self.assertEqual(self.db.execute("SELECT count(*) FROM groq_assessments").fetchone()[0], 2)
                page.goto(self.base + f"/analysis/review?post={self.identity}")
                page.get_by_role('tab',name='Phân tích & bằng chứng',exact=True).click()
                expect(page.locator('#detail-analyze')).to_have_attribute(
                    "href", f"/analysis/ai?selected={self.identity}")
                self.assertEqual(self.provider.call_count, 4)
                # Lỗi mới hiển thị ngay cạnh kết quả và không xóa lịch sử hợp lệ.
                self.provider.side_effect = client.AIError("Bằng chứng số 1 không khớp nội dung đã gửi.", "evidence_quote")
                page.goto(self.base + "/analysis/ai")
                expect(page.locator("#ai-result")).to_contain_text("Đề xuất AI")
                page.locator("#ai-run").click()
                page.get_by_role("button", name="Phân tích lại bằng API (dùng token)").click()
                expect(page.locator("#ai-error")).to_contain_text("Bằng chứng số 1")
                expect(page.locator("#ai-result")).to_contain_text("Đề xuất AI")
                self.assertEqual(self.db.execute("SELECT count(*) FROM groq_assessments").fetchone()[0], 2)
                self.provider.side_effect = self.fake_request
                self.assertEqual(errors, [])
                page.goto(self.base + "/analysis/ai")
                page.set_viewport_size({"width": 390, "height": 844})
                expect(page.locator("#ai-result")).to_contain_text("Đề xuất AI")
                self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 390)
                # Ảnh chỉ chứa dữ liệu giả, không có key hoặc dữ liệu Facebook thật.
                target = self.data / "ui-preview/ai-mobile.png"
                target.parent.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(target), full_page=True)
            finally:
                browser.close()
