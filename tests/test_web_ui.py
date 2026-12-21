"""Kiểm tra giao diện thật bằng Chrome headless; dữ liệu tạm và worker giả."""
import threading
import unittest

from playwright.sync_api import sync_playwright, expect

from fb_scraper.browser.launcher import find_chrome
from fb_scraper.storage import database as storage
from fb_scraper.web.server import AppServer
from tests.persistence_fixtures import PersistenceFixture
from tests.test_web import FakeJobs


class WebUITests(PersistenceFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            executable = find_chrome()
        except RuntimeError as error:
            raise unittest.SkipTest(str(error))
        cls.playwright = sync_playwright().start()
        cls.addClassCleanup(cls.playwright.stop)
        cls.browser = cls.playwright.chromium.launch(executable_path=str(executable), headless=True)
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        from unittest.mock import patch
        super().setUp()
        self.jobs = FakeJobs()
        self.enterContext(patch.object(AppServer, "browser_ready", return_value=False))
        self.server = AppServer(("127.0.0.1", 0), self.jobs)
        # Chờ handler đóng SQLite trước khi PersistenceFixture xóa database tạm.
        self.server.daemon_threads = False
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.page = self.browser.new_page(viewport={"width": 1440, "height": 1100})
        self.addCleanup(self.page.close)
        self.errors = []
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))

    def open(self):
        self.page.goto(f"http://127.0.0.1:{self.server.server_port}")
        expect(self.page.locator("#browser-state")).to_have_text("Chrome chưa được mở")
        self.page.locator('#open-crawl-config').click()
        self.page.locator('input[name="analysis_mode"][value="ai"]').uncheck()
        self.page.locator('#apply-crawl-config').click()
        self.page.locator(".collection-preview > summary").click()

    def test_enter_mixed_sources_start_and_stop(self):
        self.open()
        expect(self.page.locator("#start-button")).to_be_disabled()
        self.page.locator("#sources").fill("việc làm\nhttps://www.facebook.com/groups/123")
        expect(self.page.locator("#source-count")).to_have_text("2 nguồn")
        self.page.locator('#open-crawl-config').click()
        self.page.locator("#max-posts").fill("3")
        self.page.locator("#max-comments").fill("2")
        self.page.locator('#apply-crawl-config').click()
        self.page.locator("#start-button").click()
        expect(self.page.locator("#job-badge")).to_have_text("Đang thu thập")
        self.assertEqual(self.jobs.configs[0]["options"]["max_posts"], 3)
        self.assertEqual([source["kind"] for source in self.jobs.configs[0]["plan"]], ["keyword", "group"])
        self.page.locator("#stop-button").click()
        expect(self.page.locator("#job-badge")).to_have_text("Đã dừng")
        self.assertEqual(self.errors, [])

    def test_dashboard_filters_export_and_review_on_mobile(self):
        import csv
        db = storage.init_db()
        self.addCleanup(db.close)
        with db:
            db.execute("INSERT INTO sources(id,source_type,source_label) VALUES(1,'page','=TEST'),(2,'group','B')")
            db.execute("""INSERT INTO posts(id,source_id,post_key,collected_at) VALUES
                       (1,1,'a','2026-12-01'),(2,2,'b','2026-12-02')""")
        self.page.set_viewport_size({"width":390,"height":844})
        self.open()
        self.page.get_by_role("button",name="Mở điều hướng",exact=True).click()
        self.page.get_by_role("link",name="Tổng quan",exact=True).click()
        with self.page.expect_response(lambda response: "/api/dashboard?period=all" in response.url) as report:
            self.page.get_by_role("button",name="Tất cả",exact=True).click()
        self.assertEqual(report.value.json()["metrics"]["posts"], 2)
        expect(self.page.locator('#data-progress')).to_contain_text('2')
        self.page.locator("#origin").select_option("s:1")
        self.page.locator("#custom-period").click()
        self.page.locator("#from-date").fill("2026-12-01")
        self.page.locator("#to-date").fill("2026-12-01")
        self.page.get_by_role("button",name="Áp dụng").click()
        expect(self.page.locator("#dash-state")).to_contain_text("01/12/2026")
        expect(self.page.locator('#data-progress')).to_contain_text('1')
        self.assertTrue(self.page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        with self.page.expect_download() as event:
            self.page.locator("#export-report").click()
        with event.value.path().open(encoding="utf-8-sig",newline="") as handle:
            rows = list(csv.reader(handle))
        self.assertIn(["Tổng số bài viết","1"],rows)
        self.assertIn(["Phạm vi","'=TEST"],rows)
        self.page.goto(f"http://127.0.0.1:{self.server.server_port}/analysis/results")
        expect(self.page.locator("#queue-total")).to_have_text("2 bài viết")
        self.assertEqual(self.errors, [])

    def test_page_mode_and_invalid_url_feedback(self):
        self.open()
        self.page.locator('#open-crawl-config').click()
        self.page.locator("#source-mode").select_option("page")
        self.page.locator('#apply-crawl-config').click()
        self.page.locator("#sources").fill("https://example.org")
        self.page.locator("#start-button").click()
        expect(self.page.locator("#form-error")).to_be_visible()
        self.assertEqual(self.jobs.configs, [])
        self.page.locator("#sources").fill("https://www.facebook.com/example.page")
        self.page.locator("#start-button").click()
        expect(self.page.locator("#job-badge")).to_have_text("Đang thu thập")
        self.assertEqual(self.jobs.configs[0]["plan"][0]["mode"], "page")
        self.assertEqual(self.jobs.configs[0]["plan"][0]["kind"], "profile")

    def test_post_detail_reply_tree_and_html_is_rendered_as_text(self):
        db = storage.init_db()
        self.addCleanup(db.close)
        storage.save_post(db, {"post_id": "1", "author": "Tác giả mẫu", "text": '<img src=x onerror="window.injected=true">',
                              "top_comments": [
                                  {"comment_id": "10", "text": "Bình luận gốc", "is_reply": False},
                                  {"comment_id": "11", "text": "Reply cấp 1", "parent_comment_id": "10", "root_comment_id": "10"},
                                  {"comment_id": "12", "text": "Reply cấp 2", "parent_comment_id": "11", "root_comment_id": "10"},
                                  {"comment_id": "13", "text": "Chưa biết cha", "is_reply": True, "root_comment_id": "10"}]})
        self.open()
        self.page.locator(".post-row-main").click()
        expect(self.page.locator("#post-dialog")).to_be_visible()
        expect(self.page.locator(".article-content .detail-text")).to_contain_text('<img src=x')
        self.page.get_by_role("tab", name="Bình luận (4)").click()
        expect(self.page.locator('[data-comment-id="12"]')).to_have_attribute("data-depth", "2")
        expect(self.page.locator('[data-comment-id="13"]')).to_contain_text("chưa rõ cha trực tiếp")
        self.assertIsNone(self.page.evaluate("window.injected"))
        self.assertEqual(self.page.locator("#post-detail img").count(), 0)
        self.page.keyboard.press("Escape")
        expect(self.page.locator("#post-dialog")).not_to_be_visible()
        self.assertEqual(self.errors, [])

    def test_small_screen_has_no_horizontal_overflow(self):
        self.page.set_viewport_size({"width": 390, "height": 844})
        self.open()
        self.assertTrue(self.page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        expect(self.page.locator("#sources")).to_be_visible()
        expect(self.page.locator("#open-browser")).to_be_visible()
        self.page.locator("#open-browser").click()
        expect(self.page.locator("#job-badge")).to_have_text("Đang mở Chrome")
        self.assertEqual(self.jobs.configs[0]["action"], "browser")
        self.assertEqual(self.errors, [])

    def test_result_list_is_compact_and_detail_preserves_entire_long_post(self):
        db = storage.init_db()
        self.addCleanup(db.close)
        text = '\n'.join(f'Dòng nội dung đầy đủ số {index}' for index in range(30))
        storage.save_post(db, {"post_id": "1", "author": "Tác giả", "text": text})
        self.open()
        excerpt = self.page.locator('.post-copy > strong')
        expect(excerpt).to_contain_text('Dòng nội dung đầy đủ số 0')
        self.assertEqual(excerpt.evaluate('el => getComputedStyle(el).webkitLineClamp'), '2')
        self.assertLess(len(excerpt.inner_text()),len(text))
        self.page.locator('.post-row-main').click()
        expect(self.page.locator('.article-content .detail-text')).to_have_text(text)

    def test_posts_filters_pagination_tabs_and_mobile_detail(self):
        db=storage.init_db();self.addCleanup(db.close)
        for i in range(18):
            storage.save_post(db,{'post_id':str(i),'author':f'Tác giả {i}','text':f'Bài thử {i}',
                'source_ref':f'https://www.facebook.com/source{i%2}','source_label':f'Nguồn {i%2}'})
        self.page.goto(f'http://127.0.0.1:{self.server.server_port}/posts')
        expect(self.page.locator('.content-row')).to_have_count(10)
        self.page.locator('#queue-next').click();expect(self.page.locator('#queue-page-count')).to_have_text('Trang 2 / 2')
        expect(self.page.locator('.content-row')).to_have_count(8)
        self.page.locator('#queue-source').select_option(label='Nguồn 0');expect(self.page.locator('.content-row')).to_have_count(9)
        self.page.locator('#queue-search').fill('Bài thử 2');expect(self.page.locator('.content-row')).to_have_count(1)
        self.page.locator('.queue-item').click();expect(self.page.locator('#queue-content .detail-text')).to_have_text('Bài thử 2')
        self.page.set_viewport_size({'width':390,'height':844});self.assertTrue(self.page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
        self.page.locator('#detail-back').click();expect(self.page.locator('#queue-search')).to_have_value('Bài thử 2')
        self.page.locator('#queue-level').select_option('ALERT');expect(self.page.locator('.queue-empty')).to_be_visible()
        self.page.locator('#queue-level').select_option('');self.page.locator('#queue-analysis').select_option('unanalysed')
        expect(self.page.locator('.content-row')).to_have_count(1);self.assertEqual(self.errors,[])

    def test_independent_keyword_source_and_import_forms(self):
        db=storage.init_db()
        self.addCleanup(db.close)
        base=f"http://127.0.0.1:{self.server.server_port}"
        self.page.goto(base+"/collect/keywords")
        expect(self.page.locator("#kw-count")).to_contain_text("đang bật")
        self.page.locator("#keyword-form input").fill("từ khóa kiểm thử độc lập")
        self.page.locator("#keyword-form button").click()
        expect(self.page.locator("#keywords")).to_contain_text("từ khóa kiểm thử độc lập")
        self.page.goto(base+"/collect/sources")
        self.page.locator("#source-form input").fill("https://www.facebook.com/test.page")
        self.page.locator("#source-form button").click()
        expect(self.page.locator("#sources-table tbody")).to_contain_text("test.page")
        self.page.locator("#monitor-options input[name=max_posts]").fill("3")
        self.page.locator("#monitor-options input[name=ocr]").check()
        self.page.locator("#monitor-options input[name=all_comments]").check()
        expect(self.page.locator("#monitor-options input[name=max_comments]")).to_be_disabled()
        self.page.locator("#collect-monitored").click()
        expect(self.page.locator("#toast")).to_contain_text("nguồn theo dõi")
        self.assertEqual(self.jobs.configs[0]["options"]["max_posts"],3)
        self.assertTrue(self.jobs.configs[0]["options"]["ocr"])
        self.assertTrue(self.jobs.configs[0]["options"]["all_comments"])
        self.page.goto(base+"/posts/import")
        self.page.locator("#import-form input[type=file]").set_input_files({
            "name":"fixture.json","mimeType":"application/json",
            "buffer":b'[{"post_id":"case","text":"Bai thu nghiem"}]'})
        self.page.locator("#import-form button[type=submit]").click()
        expect(self.page.locator("#import-result")).to_contain_text("thêm 1")
        expect(self.page.locator("#imports-table tbody tr")).to_have_count(1)
        self.assertEqual(self.errors,[])

    def test_analysis_has_three_distinct_pages_and_preparation_tools_are_discoverable_elsewhere(self):
        from unittest.mock import patch
        from fb_scraper.analysis.ai import client, config
        db = storage.init_db()
        self.addCleanup(db.close)
        self.enterContext(patch.object(config, "load", return_value={**config.DEFAULTS,
            "api_key": "fake-local-test-key", "key_source": "environment"}))
        provider = self.enterContext(patch.object(client, "request", side_effect=AssertionError("No model calls")))
        base = f"http://127.0.0.1:{self.server.server_port}"
        self.page.goto(base + "/analysis")
        expect(self.page.locator("#ai-post")).to_be_visible()
        self.assertEqual(self.page.url, base + "/analysis/ai")
        expect(self.page.locator("#ai-connection")).not_to_have_attribute("open", "")
        expect(self.page.locator("#ai-batch-panel")).to_be_hidden()
        expect(self.page.locator('.nav-tools a[href="/ai-config"]')).to_be_visible()
        expect(self.page.locator('.nav-tools a[href="/analysis/similar"]')).to_be_visible()
        self.page.locator("#ai-connection > summary").click()
        expect(self.page.locator("#ai-key")).to_be_visible()
        self.page.get_by_role('tab',name='Theo lượt thu thập',exact=True).click()
        expect(self.page.locator("#ai-batch-start")).to_be_visible()
        self.page.goto(base + "/")
        self.page.get_by_role("link", name="Từ khóa tìm kiếm", exact=True).click()
        expect(self.page.locator("#keyword-form")).to_be_visible()
        expect(self.page.locator('.sidebar .nav > a[href="/"]')).to_have_attribute("aria-current", "page")
        self.page.get_by_role("link", name="Nguồn theo dõi", exact=True).click()
        expect(self.page.locator("#source-form")).to_be_visible()
        self.page.goto(base + "/posts")
        self.page.get_by_role("link", name="Nhập dữ liệu", exact=True).click()
        expect(self.page.locator("#import-form")).to_be_visible()
        expect(self.page.locator('.sidebar .nav > a[href="/posts"]')).to_have_attribute("aria-current", "page")
        provider.assert_not_called()
        self.assertEqual(self.errors, [])

    def test_legacy_contact_lookup_redirects_to_posts(self):
        db = storage.init_db()
        self.addCleanup(db.close)
        storage.save_post(db, {"post_id": "original-facebook-key", "text": "Bài viết công khai"})
        base = f"http://127.0.0.1:{self.server.server_port}"
        self.page.goto(base + "/analysis/entities")
        expect(self.page.locator("#queue-list")).to_be_visible()
        self.assertTrue(self.page.url.startswith(base + "/posts"))
        expect(self.page.locator("#entity-form")).to_have_count(0)
        self.assertEqual(self.errors, [])

    def test_history_persisted_runs_filters_pagination_and_errors(self):
        from fb_scraper.storage.crawl_store import CrawlRun
        db = storage.init_db()
        self.addCleanup(db.close)
        for i in range(8):
            run = CrawlRun(db, {'plan':[{'value':f'Nguồn thử {i}'}], 'options':{'max_posts':5,'max_comments':10,'ocr':True}})
            if i == 7:
                run.error('Nguồn thử 7','Lỗi kết nối thử nghiệm')
            run.finish()
        self.page.goto(f"http://127.0.0.1:{self.server.server_port}/history")
        expect(self.page.locator('#run-list tr')).to_have_count(6)
        expect(self.page.locator('#history-detail')).to_contain_text('5 bài / nguồn')
        self.page.get_by_text('Chi tiết lỗi',exact=True).click()
        expect(self.page.locator('#history-detail pre').last).to_contain_text('Lỗi kết nối thử nghiệm')
        self.page.locator('#history-next').click()
        expect(self.page.locator('#run-list tr')).to_have_count(2)
        self.page.locator('#run-status').select_option('failed')
        expect(self.page.locator('#run-list tr')).to_have_count(1)
        self.page.locator('#search-runs').fill('không tồn tại')
        expect(self.page.locator('#history-empty')).to_be_visible()
        self.page.locator('#search-runs').fill('Nguồn thử 7')
        expect(self.page.locator('#run-list tr')).to_have_count(1)
        self.page.locator('#run-period').select_option('1')
        expect(self.page.locator('#run-list tr')).to_have_count(1)
        self.page.locator('#refresh-history').click()
        expect(self.page.locator('#history-detail')).to_contain_text('Đọc chữ trong ảnh')
        self.assertEqual(self.errors, [])


if __name__ == "__main__":
    unittest.main()
