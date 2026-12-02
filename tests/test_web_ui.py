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

    def test_enter_mixed_sources_start_and_stop(self):
        self.open()
        expect(self.page.locator("#start-button")).to_be_disabled()
        self.page.locator("#sources").fill("việc làm\nhttps://www.facebook.com/groups/123")
        expect(self.page.locator("#source-count")).to_have_text("2 nguồn")
        self.page.locator("#max-posts").fill("3")
        self.page.locator("#max-comments").fill("2")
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
            db.execute("""INSERT INTO risk_assessments(post_id,category,risk_score,risk_level,ruleset_hash,assessed_at)
                       VALUES(1,'OTHER',80,'HIGH','a','2026-12-01'),(2,'OTHER',80,'HIGH','a','2026-12-02')""")
        self.page.set_viewport_size({"width":390,"height":844})
        self.open()
        self.page.get_by_role("link",name="Dashboard").click()
        self.page.get_by_role("button",name="Tất cả",exact=True).click()
        expect(self.page.locator(".metric-value").first).to_have_text("2")
        self.page.locator("#origin").select_option("s:1")
        self.page.locator("#custom-period").click()
        self.page.locator("#from-date").fill("2026-12-01")
        self.page.locator("#to-date").fill("2026-12-01")
        self.page.get_by_role("button",name="Áp dụng").click()
        expect(self.page.locator("#dash-state")).to_contain_text("01/12/2026")
        expect(self.page.locator(".metric-value").first).to_have_text("1")
        self.assertTrue(self.page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        with self.page.expect_download() as event:
            self.page.locator("#export-report").click()
        with event.value.path().open(encoding="utf-8-sig",newline="") as handle:
            rows = list(csv.reader(handle))
        self.assertIn(["Thống kê","Bài viết","1",""],rows)
        self.assertIn(["Trang","'=TEST","1","1"],rows)
        self.page.get_by_role("link",name="Duyệt bài").click()
        expect(self.page.locator("#risk-summary")).to_have_text("1 bài phù hợp")
        expect(self.page.locator("#filter-scope")).to_contain_text("=TEST")
        self.assertEqual(self.errors, [])

    def test_page_mode_and_invalid_url_feedback(self):
        self.open()
        self.page.locator("#source-mode").select_option("page")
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
        self.page.locator(".post-row").click()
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
        excerpt = self.page.locator('.post-excerpt')
        expect(excerpt).to_have_text(text)
        self.assertEqual(excerpt.evaluate('el => getComputedStyle(el).webkitLineClamp'), '2')
        self.assertTrue(excerpt.evaluate('el => el.clientHeight < el.scrollHeight'))
        self.page.locator('.post-row').click()
        expect(self.page.locator('.article-content .detail-text')).to_have_text(text)

    def test_posts_filters_pagination_tabs_and_mobile_detail(self):
        db = storage.init_db()
        self.addCleanup(db.close)
        for i in range(8):
            storage.save_post(db, {"post_id": str(i), "author": f"Tác giả {i}", "text": f"Bài thử {i}",
                                  "source_ref": f"https://www.facebook.com/source{i % 2}",
                                  "source_label": f"Nguồn {i % 2}"})
        self.page.goto(f"http://127.0.0.1:{self.server.server_port}/posts")
        expect(self.page.locator('.post-row')).to_have_count(6)
        self.page.locator('#next-page').click()
        expect(self.page.locator('#page-number')).to_have_text('2')
        expect(self.page.locator('.post-row')).to_have_count(2)
        self.page.locator('#source-filter').select_option(label='Nguồn 0')
        expect(self.page.locator('#result-count')).to_have_text('4')
        self.page.locator('#search-posts').fill('Bài thử 2')
        expect(self.page.locator('.post-row')).to_have_count(1)
        self.page.locator('.post-row').click()
        expect(self.page.locator('.article-content .detail-text')).to_have_text('Bài thử 2')
        self.page.get_by_role('tab', name='Ảnh & OCR').click()
        expect(self.page.locator('.article-content')).to_contain_text('Chưa có ảnh')
        self.page.locator('#level-filter').select_option('HIGH')
        expect(self.page.locator('#empty-results')).to_be_visible()
        self.page.locator('#level-filter').select_option('UNASSESSED')
        expect(self.page.locator('.post-row')).to_have_count(1)
        self.page.set_viewport_size({'width':390,'height':844})
        self.page.locator('#close-pane').click()
        expect(self.page.locator('#article-pane')).not_to_be_visible()
        self.page.locator('.post-row').click()
        expect(self.page.locator('#article-pane')).to_be_visible()
        self.page.keyboard.press('Escape')
        expect(self.page.locator('#article-pane')).not_to_be_visible()
        self.assertEqual(self.errors, [])

    def test_analysis_tools_evidence_and_review_save(self):
        from fb_scraper.analysis import pipeline
        db = storage.init_db()
        self.addCleanup(db.close)
        storage.save_post(db, {'post_id':'risk', 'text':'Tuyển cộng tác viên làm nhiệm vụ online. Nạp tiền để nhận việc, cam kết lợi nhuận 50% mỗi tháng. Zalo 0912345678.'})
        pipeline.run_analysis(db)
        self.page.goto(f"http://127.0.0.1:{self.server.server_port}/analysis")
        expect(self.page.locator('#priority .priority-item')).to_have_count(1)
        expect(self.page.locator('.evidence-preview-table tbody tr').first).to_be_visible()
        self.page.get_by_role('button',name='Phân tích',exact=True).click()
        for name in ['check','actors','entities','rules','settings','keywords','expansion','sources','import','runs']:
            self.page.locator(f'#analysis-submenu a[href="/analysis/{name}"]').click()
            expect(self.page.locator(f'#tab-{name}')).to_be_visible()
            expect(self.page.locator('#analysis-submenu a[aria-current=page]')).to_have_attribute('href',f'/analysis/{name}')
            self.assertEqual(self.page.locator('#analysis-tools').count(),0)
            if name!='check':
                self.assertEqual(self.page.locator('#check-form').count(),0)
        self.page.locator('#analysis-submenu a[href="/analysis"]').click()
        self.page.get_by_role('button',name='Duyệt bài & xem đầy đủ').click()
        expect(self.page.locator('#post-dialog')).to_be_visible()
        expect(self.page.locator('.labeling-advanced')).not_to_have_attribute('open','')
        expect(self.page.get_by_label('Người duyệt',exact=True)).not_to_be_visible()
        expect(self.page.get_by_label('Phân chia dữ liệu',exact=True)).to_have_count(0)
        expect(self.page.get_by_label('Phiên bản tiêu chí',exact=True)).to_have_count(0)
        expect(self.page.locator('#analysis-submenu a[href="/analysis/similar"]')).to_have_count(0)
        expect(self.page.locator('#analysis-submenu a[href="/analysis/groq"]')).to_have_count(1)
        self.page.get_by_role('tab',name='Nội dung bài',exact=True).click()
        expect(self.page.locator('.reading-content')).to_contain_text('Tuyển cộng tác viên')
        self.page.get_by_role('tab',name='Bằng chứng',exact=True).click()
        self.page.locator('input[name="status"][value="NEEDS_INFO"]').check()
        self.page.get_by_role('button', name='Lưu kết quả duyệt').click()
        expect(self.page.locator('#post-detail .detail-summary')).to_contain_text('Cần thêm thông tin')
        self.assertEqual(db.execute('SELECT review_status FROM current_risk_assessments').fetchone()[0], 'NEEDS_INFO')
        self.page.keyboard.press('Escape')
        self.page.locator('#kpis .kpi').nth(3).click()
        expect(self.page.locator('#filter-review')).to_have_value('REVIEWED')
        expect(self.page.locator('#risk-summary')).to_have_text('1 bài phù hợp')
        self.page.locator('#theme-toggle').click()
        expect(self.page.locator('html')).to_have_attribute('data-theme','dark')
        self.assertEqual(self.errors, [])
        self.page.set_viewport_size({"width":390,"height":844})
        expect(self.page.locator("#analysis-submenu")).not_to_be_visible()
        self.page.get_by_role("button",name="Phân tích",exact=True).click()
        expect(self.page.locator("#analysis-submenu")).to_be_visible()
        self.page.locator('#analysis-submenu a[href="/analysis/sources"]').click()
        expect(self.page.locator("#tab-sources")).to_be_visible()
        expect(self.page.locator("#analysis-submenu")).not_to_be_visible()

    def test_independent_keyword_source_and_import_forms(self):
        db=storage.init_db()
        self.addCleanup(db.close)
        base=f"http://127.0.0.1:{self.server.server_port}"
        self.page.goto(base+"/analysis/keywords")
        expect(self.page.locator("#kw-count")).to_contain_text("đang bật")
        self.page.locator("#keyword-form input").fill("từ khóa kiểm thử độc lập")
        self.page.locator("#keyword-form button").click()
        expect(self.page.locator("#keywords")).to_contain_text("từ khóa kiểm thử độc lập")
        self.page.goto(base+"/analysis/sources")
        self.page.locator("#source-form input").fill("https://www.facebook.com/test.page")
        self.page.locator("#source-form button").click()
        expect(self.page.locator("#sources-table tbody")).to_contain_text("test.page")
        self.page.locator("#monitor-options input[name=max_posts]").fill("3")
        self.page.locator("#monitor-options input[name=ocr]").check()
        self.page.locator("#collect-monitored").click()
        expect(self.page.locator("#toast")).to_contain_text("nguồn theo dõi")
        self.assertEqual(self.jobs.configs[0]["options"]["max_posts"],3)
        self.assertTrue(self.jobs.configs[0]["options"]["ocr"])
        self.page.goto(base+"/analysis/import")
        self.page.locator("#import-form input[type=file]").set_input_files({
            "name":"fixture.json","mimeType":"application/json",
            "buffer":b'[{"post_id":"case","text":"Bai thu nghiem"}]'})
        self.page.locator("#import-form button[type=submit]").click()
        expect(self.page.locator("#import-result")).to_contain_text("thêm 1")
        expect(self.page.locator("#imports-table tbody tr")).to_have_count(1)
        self.assertEqual(self.errors,[])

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
