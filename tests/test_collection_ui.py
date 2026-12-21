"""Chọn cách phân tích trước crawl và hiển thị tiến độ/kết quả AI bằng dữ liệu giả."""
import threading
import unittest
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from fb_scraper.analysis.ai import client, config, service
from fb_scraper.browser.launcher import find_chrome
from fb_scraper.storage import database as storage
from fb_scraper.web.server import AppServer
from tests.persistence_fixtures import PersistenceFixture
from tests.test_ai import KEY, TEXT, fake_response
from tests.test_web import FakeJobs


class CollectionUITests(PersistenceFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.jobs = FakeJobs()
        self.settings = self.enterContext(patch.object(config, "load", return_value={**config.DEFAULTS, "api_key": KEY, "key_source": "environment"}))
        self.enterContext(patch.object(client, "build_opener", side_effect=AssertionError("No AI network")))
        self.enterContext(patch.object(AppServer, "browser_ready", return_value=False))
        self.server = AppServer(("127.0.0.1", 0), self.jobs)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"
        self.playwright = self.enterContext(sync_playwright())
        try:
            chrome = find_chrome()
        except RuntimeError as error:
            self.skipTest(str(error))
        self.browser = self.playwright.chromium.launch(executable_path=str(chrome), headless=True)
        self.addCleanup(self.browser.close)
        self.page = self.browser.new_page(viewport={"width": 1440, "height": 1100})
        self.errors = []
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))

    def open(self):
        self.page.goto(self.base)
        self.page.locator(".collection-preview > summary").click()
        self.page.locator("#sources").fill("thông báo công khai")
        expect(self.page.locator("#start-button")).to_be_enabled()

    def test_collect_only_is_available_without_an_ai_key(self):
        self.settings.return_value["api_key"] = ""
        self.open()
        expect(self.page.locator('input[name="analysis_mode"]')).to_have_count(1)
        expect(self.page.locator('input[name="analysis_mode"][value="ai"]')).to_be_checked()
        self.page.locator("#start-button").click()
        expect(self.page.locator("#form-error")).to_contain_text("API key")
        self.assertEqual(self.jobs.configs, [])
        self.page.locator('#open-crawl-config').click()
        self.page.locator('input[name="analysis_mode"][value="ai"]').uncheck()
        expect(self.page.locator("#crawl-ai-options")).to_be_hidden()
        self.page.locator('#apply-crawl-config').click()
        self.page.locator("#start-button").click()
        expect(self.page.locator("#job-badge")).to_have_text("Đang thu thập")
        self.assertEqual(self.jobs.configs[0]["analysis_mode"], "none")
        self.assertNotIn("scam_filter", self.jobs.configs[0]["options"])
        self.assertEqual(self.errors, [])

    def test_configuration_modal_keeps_choices_validates_and_only_starts_from_main_form(self):
        self.open()
        dialog=self.page.get_by_role('dialog',name='Cấu hình thu thập',exact=True)
        expect(dialog).to_be_hidden();expect(self.page.locator('#max-posts')).to_be_hidden()
        expect(self.page.locator('#collect-form input[type=checkbox],#collect-form input[type=radio]')).to_have_count(0)
        self.page.get_by_role('button',name='Cấu hình',exact=True).click()
        expect(dialog).to_be_visible()
        self.assertEqual(dialog.locator('legend').all_text_contents(),
                         ['Phạm vi thu thập','Công cụ thu thập · chọn một','Trích xuất nội dung','Phân tích sau khi thu thập'])
        self.page.locator('#max-posts').fill('7');self.page.locator('#max-comments').fill('4')
        self.page.locator('#ocr').check();self.page.locator('#video-frame-ocr').check()
        self.page.locator('#crawl-ai-model').fill('dialog-test-model')
        self.page.locator('#apply-crawl-config').focus();self.page.keyboard.press('Tab')
        expect(self.page.locator('#close-crawl-config')).to_be_focused()
        self.page.keyboard.press('Shift+Tab');expect(self.page.locator('#apply-crawl-config')).to_be_focused()
        self.page.keyboard.press('Escape');expect(dialog).to_be_hidden()
        expect(self.page.locator('#open-crawl-config')).to_be_focused()
        expect(self.page.locator('#crawl-config-summary')).to_contain_text('7 bài/nguồn')
        expect(self.page.locator('#crawl-config-summary-details')).to_contain_text('OCR ảnh')
        self.assertEqual(self.jobs.configs,[])
        self.page.locator('#open-crawl-config').click();expect(self.page.locator('#ocr')).to_be_checked()
        self.page.locator('#max-posts').fill('0');self.page.locator('#apply-crawl-config').click()
        expect(dialog).to_be_visible();self.assertEqual(self.jobs.configs,[])
        self.page.locator('#close-crawl-config').click();self.page.locator('#start-button').click()
        expect(dialog).to_be_visible();self.assertEqual(self.jobs.configs,[])
        self.page.locator('#max-posts').fill('7')
        self.page.set_viewport_size({'width':390,'height':844})
        self.assertTrue(dialog.evaluate('(node)=>node.scrollWidth<=node.clientWidth'))
        self.assertTrue(self.page.locator('.crawl-config-body').evaluate('(node)=>node.scrollWidth<=node.clientWidth'))
        self.assertTrue(dialog.evaluate('(node)=>node.getBoundingClientRect().bottom<=innerHeight'))
        self.page.locator('#apply-crawl-config').click();expect(dialog).to_be_hidden();self.assertEqual(self.jobs.configs,[])
        self.page.locator('#start-button').click();expect(self.page.locator('#job-badge')).to_have_text('Đang thu thập')
        sent,=self.jobs.configs
        self.assertEqual(sent['options']['max_posts'],7);self.assertEqual(sent['options']['max_comments'],4)
        self.assertTrue(sent['options']['ocr']);self.assertTrue(sent['video_text']);self.assertTrue(sent['video_frame_ocr'])
        self.assertEqual(sent['ai_model'],'dialog-test-model')
        self.page.locator('#open-crawl-config').click()
        for selector in ['#ocr','#recent-first','#max-posts','#video-text','#crawl-ai-model','input[name=crawler][value=dom]']:
            expect(self.page.locator(selector)).to_be_disabled()
        self.page.locator('#apply-crawl-config').click();expect(dialog).to_be_hidden()
        self.assertEqual(len(self.jobs.configs),1);self.assertEqual(self.errors,[])

    def test_all_comments_option_disables_numeric_limit_and_preserves_it_when_unchecked(self):
        self.open()
        self.page.locator('#open-crawl-config').click()
        limit = self.page.locator("#max-comments")
        choice = self.page.locator("#all-comments")
        limit.fill("22")
        choice.check()
        expect(limit).to_be_disabled()
        expect(self.page.locator("#comments-help")).to_contain_text("phản hồi")
        self.page.locator('#apply-crawl-config').click()
        self.page.locator("#start-button").click()
        expect(self.page.locator("#job-badge")).to_have_text("Đang thu thập")
        self.assertTrue(self.jobs.configs[0]["options"]["all_comments"])
        self.assertEqual(self.jobs.configs[0]["options"]["max_comments"], 0)
        expect(choice).to_be_disabled()
        self.page.locator("#stop-button").click()
        expect(choice).to_be_enabled()
        self.page.locator('#open-crawl-config').click()
        choice.uncheck()
        expect(limit).to_be_enabled()
        expect(limit).to_have_value("22")
        self.page.locator('#apply-crawl-config').click()
        self.page.set_viewport_size({"width":390,"height":844})
        self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"), 390)
        self.assertEqual(self.errors, [])


    def test_ai_choice_progress_and_mobile_layout(self):
        self.open()
        self.page.locator('#open-crawl-config').click()
        self.page.locator('input[name="analysis_mode"][value="ai"]').check()
        expect(self.page.locator("#analysis-mode-help")).to_contain_text("token")
        expect(self.page.locator("#crawl-ai-config")).to_be_visible()
        self.page.locator('#apply-crawl-config').click()
        self.page.locator("#start-button").click()
        expect(self.page.locator("#job-badge")).to_have_text("Đang thu thập")
        self.assertEqual(self.jobs.configs[0]["analysis_mode"], "ai")
        self.jobs.current.update(phase="analysis", analysis={"mode": "ai", "total": 3, "processed": 1,
            "succeeded": 1, "cached": 0, "failed": 0, "tokens": 123, "status": "running"})
        expect(self.page.locator("#job-badge")).to_have_text("Đang phân tích", timeout=10000)
        expect(self.page.locator("#progress-count")).to_have_text("1 / 3")
        expect(self.page.locator("#crawl-analysis-results")).to_have_attribute("href", "/analysis/ai")
        expect(self.page.locator("#stop-button")).to_have_text("Dừng phân tích")
        self.page.set_viewport_size({"width": 390, "height": 844})
        self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"), 390)
        self.page.locator("#stop-button").click()
        expect(self.page.locator("#job-badge")).to_have_text("Đã dừng")
        self.assertEqual(self.errors, [])

    def test_ai_only_post_shows_ai_result_instead_of_unassessed_rule_score(self):
        db = storage.init_db()
        self.addCleanup(db.close)
        identity = storage.save_post(db, {"post_id": "ai-only", "text": TEXT})
        with patch.object(client, "analyze", side_effect=fake_response):
            service.analyze({"post_id": identity})
        self.open()
        expect(self.page.locator("#post-list")).to_contain_text("AI: Có tuyên bố cần kiểm chứng")
        expect(self.page.locator("#post-list .analysis-method-badge")).to_have_text("AI")
        expect(self.page.locator("#post-list")).not_to_contain_text("Chưa phân tích")
        self.page.locator(".post-row-main").click()
        expect(self.page.get_by_role("link", name="Xem kết quả AI", exact=True)).to_have_attribute(
            "href", f"/analysis/ai?selected={identity}")
        self.assertRetiredStorageAbsent(db)
        self.assertEqual(self.errors, [])

    def test_ai_method_badges_and_outdated_results_on_mobile(self):
        db = storage.init_db()
        self.addCleanup(db.close)
        identity = storage.save_post(db, {"post_id": "both", "text": TEXT})
        with patch.object(client, "analyze", side_effect=fake_response):
            service.analyze({"post_id": identity})
        self.open()
        expect(self.page.locator("#post-list .analysis-method-badge")).to_have_text(["AI"])
        self.page.locator(".post-row-main").click()
        expect(self.page.locator("#post-detail > .analysis-methods .analysis-method-badge")).to_have_text(["AI"])
        self.page.keyboard.press("Escape")
        storage.save_post(db, {"post_id": "both", "text": TEXT + " Mới."})
        self.page.set_viewport_size({"width": 390, "height": 844})
        self.page.reload()
        expect(self.page.locator("#post-list .method-stale")).to_have_count(1)
        expect(self.page.locator("#post-list .method-stale")).to_have_text(
            ["AI · Cần phân tích lại"])
        self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"), 390)
        self.assertEqual(self.errors, [])

    def test_choose_both_and_model_for_this_run_only(self):
        self.open()
        self.page.locator('#open-crawl-config').click()
        self.page.locator('input[name="analysis_mode"][value="ai"]').check()
        expect(self.page.locator('input[name="analysis_mode"][value="rules"]')).to_have_count(0)
        expect(self.page.locator("#crawl-ai-options")).to_be_visible()
        expect(self.page.locator("#crawl-ai-model-status")).to_contain_text("Đang dùng cấu hình")
        with patch.object(client, "request", return_value={"data": [{"id": "auto"}, {"id": "chosen-model"}]}) as models:
            self.page.locator("#crawl-ai-load-models").click()
            expect(self.page.locator("#crawl-ai-model-status")).to_contain_text("Đã đọc 2 model")
            models.assert_called_once()
            self.assertEqual(models.call_args.args[0], "models?available=true")
        self.page.locator("#crawl-ai-model").fill("chosen-model")
        self.page.locator('#apply-crawl-config').click()
        self.page.locator("#start-button").click()
        expect(self.page.locator("#job-badge")).to_have_text("Đang thu thập")
        self.assertEqual(self.jobs.configs[0]["analysis_mode"], "ai")
        self.assertEqual(self.jobs.configs[0]["ai_model"], "chosen-model")
        self.assertEqual(config.load()["model"], "auto")
        self.assertFalse((self.data / ".ai-config.json").exists())
        self.assertEqual(self.errors, [])
