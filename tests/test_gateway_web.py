"""Gateway UI with fake transport and an isolated local server/database."""
import json
import os
import threading
import unittest
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from fb_scraper.analysis.ai import batch, client, config, endpoints, service
from fb_scraper.browser.launcher import find_chrome
from fb_scraper.storage import database as storage
from fb_scraper.web.server import AppServer
from tests.persistence_fixtures import PersistenceFixture
from tests.test_ai import KEY, TEXT, completion
from tests.test_web import FakeJobs


class GatewayWebTests(PersistenceFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ, {"GROQ_API_KEY": "", "FREELLMAPI_API_KEY": ""}))
        self.db = storage.init_db()
        self.addCleanup(self.db.close)
        self.identity = storage.save_post(self.db, {"post_id": "gateway-ui", "text": TEXT})
        config.save({"api_key": KEY})
        self.enterContext(patch.object(AppServer, "browser_ready", return_value=False))
        self.provider = self.enterContext(patch.object(client, "request", side_effect=self.fake_request))
        self.enterContext(patch.object(client, "build_opener", side_effect=AssertionError("No real API")))
        self.enterContext(patch.object(batch, "QUEUE", batch.BatchQueue(self.data / ".ai-batch.json")))
        self.server = AppServer(("127.0.0.1", 0), FakeJobs())
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"
        service.TEXT_CACHE.clear()
        self.addCleanup(service.TEXT_CACHE.clear)

    @staticmethod
    def fake_request(path, settings, payload=None):
        if path.startswith("models"):
            return {"data": [{"id": "auto"}, {"id": "gemini-example"}]}
        segments = json.loads(payload["messages"][1]["content"])["segments"]
        result = completion(segments)
        result["evidence"] = [{"source_id": segments[0]["source_id"],
                               "quote_id": segments[0]["excerpts"][0]["quote_id"]}]
        return {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(result)}}],
                "model": "auto", "usage": {"total_tokens": 123},
                endpoints.INTERNAL: endpoints.route("google/gemini-example", settings.get('provider','freellmapi'))}

    def test_nine_router_save_models_analysis_and_switch_back_preserve_separate_keys(self):
        try:
            chrome=find_chrome()
        except RuntimeError as error:
            self.skipTest(str(error))
        with sync_playwright() as toolkit,toolkit.chromium.launch(executable_path=str(chrome),headless=True) as browser:
            page=browser.new_page(viewport={'width':1440,'height':1050}); errors=[]
            page.on('pageerror',lambda error:errors.append(str(error)))
            page.goto(self.base+'/analysis/ai#connection')
            expect(page.locator('#ai-provider')).to_have_value('freellmapi')
            page.locator('#ai-provider').select_option('9router')
            expect(page.locator('#ai-base-url')).to_have_value('http://127.0.0.1:20128/v1')
            expect(page.locator('#ai-key')).to_have_value('')
            expect(page.locator('#ai-run')).to_be_disabled()
            page.locator('#ai-model').fill('gemini-example')
            page.locator('#ai-key').fill(KEY+'-nine')
            page.get_by_role('button',name='Lưu cấu hình',exact=True).click()
            expect(page.locator('#ai-run')).to_have_text('Phân tích bằng 9Router')
            expect(page.locator('#ai-status')).to_contain_text('Đã cấu hình 9Router')
            page.locator('#ai-test').click()
            expect(page.locator('#ai-status')).to_contain_text('Đã kết nối 9Router')
            self.assertEqual(self.provider.call_args.args[0],'models')
            self.assertEqual(self.provider.call_args.args[1]['api_key'],KEY+'-nine')
            expect(page.locator('#ai-model-picker')).to_be_visible()
            page.locator('#ai-model-picker').select_option('gemini-example')
            expect(page.locator('#ai-run')).to_be_disabled()
            page.get_by_role('button',name='Lưu cấu hình',exact=True).click()
            expect(page.locator('#ai-run')).to_be_enabled()
            page.locator('#ai-run').click()
            expect(page.locator('#ai-result')).to_contain_text('Qua 9Router')
            self.assertEqual(self.db.execute('SELECT provider FROM groq_assessments').fetchone()[0],'9router')
            self.assertNotIn(KEY,page.content())
            page.reload()
            expect(page.locator('#ai-provider')).to_have_value('9router')
            page.locator('#ai-provider').select_option('freellmapi')
            expect(page.locator('#ai-base-url')).to_have_value(endpoints.GATEWAY_URL)
            page.get_by_role('button',name='Lưu cấu hình',exact=True).click()
            expect(page.locator('#ai-status')).to_contain_text('Đã cấu hình FreeLLMAPI')
            self.assertEqual(config.load()['api_key'],KEY)
            page.locator('#ai-provider').select_option('9router')
            expect(page.locator('#ai-model')).to_have_value('gemini-example')
            page.get_by_role('button',name='Lưu cấu hình',exact=True).click()
            expect(page.locator('#ai-status')).to_contain_text('Đã cấu hình 9Router')
            self.assertEqual(config.load()['api_key'],KEY+'-nine')
            page.set_viewport_size({'width':390,'height':844})
            self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'),391)
            self.assertEqual(errors,[])

    def test_gateway_only_save_repair_history_and_mobile(self):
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
                page.goto(self.base + f"/analysis/groq?selected={self.identity}")
                self.assertEqual(page.url, self.base + f"/analysis/ai?selected={self.identity}")
                expect(page.locator("#ai-run")).to_be_enabled()
                expect(page.locator("#ai-provider")).to_have_value('freellmapi')
                expect(page.locator("#ai-base-url")).to_have_value("http://127.0.0.1:31415/v1")
                expect(page.locator("#ai-model")).to_have_value("auto")
                self.provider.assert_not_called()
                expect(page.locator("#ai-connection")).not_to_have_attribute("open", "")
                page.locator("#ai-connection > summary").click()
                page.locator("#ai-key").fill(KEY + "-unified")
                page.get_by_role("button", name="Lưu cấu hình", exact=True).click()
                expect(page.locator("#ai-key")).to_have_value("")
                expect(page.locator("#ai-run")).to_be_enabled()
                self.assertEqual(config.load()["api_key"], KEY + "-unified")
                self.assertNotIn(KEY, page.content())
                page.locator("#ai-test").click()
                expect(page.locator("#ai-status")).to_contain_text("Đã kết nối FreeLLMAPI")
                self.assertEqual(self.provider.call_args.args[0], "models?available=true")
                injected = False
                def first_invalid(path, settings, payload=None):
                    nonlocal injected
                    value = self.fake_request(path, settings, payload)
                    if path == "chat/completions" and not injected:
                        content = json.loads(value["choices"][0]["message"]["content"])
                        content["intent"] = "job_offer"
                        value["choices"][0]["message"]["content"] = json.dumps(content)
                        injected = True
                    return value
                self.provider.side_effect = first_invalid
                page.locator("#ai-run").click()
                expect(page.locator("#ai-result")).to_contain_text("Provider thực tế: google")
                expect(page.locator("#ai-result")).to_contain_text("gemini-example")
                expect(page.locator("#ai-result")).to_contain_text("Yêu cầu: auto")
                expect(page.locator("#ai-result")).to_contain_text("Đã tự hiệu chỉnh phản hồi AI một lần")
                expect(page.locator("#ai-result")).to_contain_text("246 token")
                page.reload()
                expect(page.locator("#ai-model")).to_have_value("auto")
                expect(page.locator("#ai-result")).to_contain_text("Provider thực tế: google")
                self.assertEqual(self.provider.call_count, 3)
                page.set_viewport_size({"width": 390, "height": 844})
                self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 390)
                target = storage.DATA / "gateway-mobile.png"
                page.screenshot(path=str(target), full_page=True)
                self.assertEqual(errors, [])
                self.assertRetiredStorageAbsent(self.db)
            finally:
                browser.close()
