"""Chọn crawler độc lập với phương pháp/model phân tích; không crawl Facebook thật."""
import http.client
import json
import threading
import unittest
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from fb_scraper.analysis.ai import client, config
from fb_scraper.browser.launcher import find_chrome
from fb_scraper.browser_use import config as crawler_config
from fb_scraper.web.server import AppServer
from fb_scraper.web.collection.sources import RunRequest
from tests.persistence_fixtures import PersistenceFixture
from tests.test_web import FakeJobs


class BrowserUseWebTests(PersistenceFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.jobs = FakeJobs()
        self.settings = self.enterContext(patch.object(config, "load", return_value={**config.DEFAULTS,
            "api_key": "fake-test-key-only", "key_source": "environment"}))
        self.provider = self.enterContext(patch.object(client, "request", side_effect=AssertionError("No AI calls")))
        self.enterContext(patch.object(crawler_config, "public", return_value={"ready": True,
            "required_version": "0.13.11", "installed_version": "0.13.11", "default_model": "auto:browser-agent"}))
        self.enterContext(patch.object(AppServer, "browser_ready", return_value=False))
        self.server = AppServer(("127.0.0.1", 0), self.jobs)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def request(self, payload=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port)
        self.addCleanup(connection.close)
        connection.request("POST" if payload is not None else "GET", "/api/run" if payload is not None else "/api/collectors",
                           json.dumps(payload) if payload is not None else None,
                           {"Content-Type": "application/json", "X-Scraper-Token": self.server.token})
        response = connection.getresponse()
        return response.status, json.loads(response.read())

    def test_bad_engine_budget_and_missing_key_reject_before_worker_start(self):
        for payload in ({"crawler": "other"}, {"browser_use_max_steps": 0}, {"browser_use_max_steps": 201},
                        {"browser_use_model": "not a model"}):
            with self.assertRaises(ValueError):
                RunRequest(sources="test", **payload)
        self.settings.return_value["api_key"] = ""
        status, error = self.request({"sources": "test", "crawler": "browser_use"})
        self.assertEqual(status, 400)
        self.assertIn("API key", error["error"])
        self.assertEqual(self.jobs.configs, [])
        self.assertEqual(self.request()[0], 200)
        self.assertEqual(self.request({"sources": "test", "crawler": "dom", "analysis_mode": "none"})[0], 202)
        self.provider.assert_not_called()

    def test_browser_choose_engine_model_and_analysis_independently(self):
        try:
            chrome = find_chrome()
        except RuntimeError as error:
            self.skipTest(str(error))
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=str(chrome), headless=True)
            try:
                page = browser.new_page(viewport={"width": 1440, "height": 1100})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(self.base)
                page.locator("#sources").fill("việc làm online")
                expect(page.locator('input[name="crawler"][value="dom"]')).to_be_checked()
                expect(page.locator("#browser-use-options")).to_be_hidden()
                page.locator('#open-crawl-config').click()
                page.locator('input[name="crawler"][value="browser_use"]').check()
                expect(page.locator("#browser-use-status")).to_contain_text("đã sẵn sàng")
                expect(page.locator('input[name="crawler"]:checked')).to_have_count(1)
                expect(page.locator("#browser-use-model")).to_have_value("auto:browser-agent")
                page.locator("#browser-use-model").fill("browser-test-model")
                page.locator("#browser-use-steps").fill("12")
                page.locator('input[name="analysis_mode"][value="ai"]').check()
                expect(page.locator("#crawl-ai-model-status")).to_contain_text("Đang dùng cấu hình")
                page.locator("#crawl-ai-model").fill("analysis-test-model")
                page.set_viewport_size({"width": 390, "height": 844})
                self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 390)
                target = self.data / "ui-preview/browser-use-mobile.png"
                target.parent.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(target), full_page=True)
                page.locator('#apply-crawl-config').click()
                page.locator("#start-button").click()
                expect(page.locator("#job-badge")).to_have_text("Đang thu thập")
                sent, = self.jobs.configs
                self.assertEqual((sent["crawler"], sent["browser_use_model"], sent["browser_use_max_steps"]),
                                 ("browser_use", "browser-test-model", 12))
                self.assertEqual((sent["analysis_mode"], sent["ai_model"]), ("ai", "analysis-test-model"))
                expect(page.locator('input[name="crawler"][value="dom"]')).to_be_disabled()
                page.locator("#stop-button").click()
                expect(page.locator('input[name="crawler"][value="dom"]')).to_be_enabled()
                self.provider.assert_not_called()
                self.assertNotIn("fake-test-key-only", str(sent))
                self.assertEqual(errors, [])
            finally:
                browser.close()
