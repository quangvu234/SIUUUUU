"""API và giao diện nghiên cứu dùng database tạm, không truy cập Facebook."""
import http.client
import json
import threading
import unittest
from unittest.mock import patch

from fb_scraper.analysis import pipeline
from fb_scraper.storage import database as storage
from fb_scraper.storage.crawl_store import crawl_run, record_discovery
from fb_scraper.web.server import AppServer
from tests.persistence_fixtures import PersistenceFixture
from tests.test_web import FakeJobs


class ResearchWebTests(PersistenceFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        db = storage.init_db()
        self.post_id = storage.save_post(db, {"post_id": "research", "text": "Nạp tiền kích hoạt nhiệm vụ. Zalo: 0912345678"})
        pipeline.run_analysis(db)
        pipeline.run_analysis(db, force=True)
        with crawl_run(db, {"job_id": "persisted-job", "plan": [{"kind": "keyword", "value": "x"}]}) as run:
            record_discovery(db, {"name": "kw:x"}, {"post_id": "research"}, "saved")
            run.source_finished("x", True)
        db.close()
        self.enterContext(patch.object(AppServer, "browser_ready", return_value=False))
        self.server = AppServer(("127.0.0.1", 0), FakeJobs())
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def request(self, path, payload=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        self.addCleanup(connection.close)
        connection.request("POST" if payload is not None else "GET", path,
            json.dumps(payload) if payload is not None else None,
            {"Content-Type": "application/json", "X-Scraper-Token": self.server.token})
        response = connection.getresponse()
        return response.status, json.loads(response.read())

    def test_latest_counts_history_and_labels_are_separate(self):
        overview = self.request("/api/analysis/overview")[1]["overview"]
        self.assertEqual((overview["posts"], overview["analyzed"]), (1, 1))
        history = self.request(f"/api/analysis/history/{self.post_id}")[1]
        self.assertEqual(len(history["assessments"]), 2)
        self.assertTrue(all(item["config_snapshot"]["rules"] for item in history["assessments"]))
        result = self.request("/api/analysis/review", {"post_id": self.post_id, "status": "CONFIRMED_SCAM",
                              "labeler": "reviewer", "guideline_ver": "2", "data_split": "val"})
        self.assertEqual(result[0], 200)
        labels = self.request("/api/analysis/labels?split=val")[1]["labels"]
        self.assertEqual((labels[0]["label"], labels[0]["labeler"]), ("scam", "reviewer"))
        self.assertEqual(self.request("/api/analysis/labels", {"post_id": self.post_id, "label": "legit", "data_split": "test"})[0], 400)
        detail = self.request(f"/api/analysis/posts/{self.post_id}")[1]
        self.assertEqual((detail["assessment_count"], detail["label"]["data_split"]), (2, "val"))

    def test_persisted_runs_and_indexed_entity_api(self):
        state = self.request("/api/state")[1]
        self.assertEqual(state["history"][0]["id"], "persisted-job")
        run = self.request("/api/analysis/runs")[1]["runs"][0]
        self.assertEqual((run["status"], run["posts_found"]), ("completed", 1))
        self.assertTrue(run["config"]["scraper_version"])
        entities = self.request("/api/analysis/entities?type=phone&value=0912345678")[1]["entities"]
        self.assertEqual(entities[0]["owner_post_id"], self.post_id)

    def test_research_tabs_and_review_form_run_in_browser(self):
        from playwright.sync_api import sync_playwright, expect
        from fb_scraper.browser.launcher import find_chrome
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=str(find_chrome()), headless=True)
            page = browser.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(f"http://127.0.0.1:{self.server.server_port}/analysis#runs")
            expect(page.locator("#runs-table tbody tr")).to_have_count(1)
            page.get_by_role('button', name='Phân tích', exact=True).click()
            page.locator('#analysis-submenu a[href="/analysis/review"]').click()
            page.locator("#risk-list .risk-row").click()
            history = page.locator(".analysis-disclosure > summary").filter(has_text="Lịch sử đánh giá (2)")
            expect(history).to_be_visible()
            history.click()
            expect(page.locator(".assessment-history")).to_contain_text("/100")
            page.locator(".labeling-advanced > summary").click()
            expect(page.get_by_label("Người gán nhãn")).to_be_visible()
            page.locator("#close-dialog").click()
            page.locator('#analysis-submenu a[href="/analysis/entities"]').click()
            page.locator("#entity-type").select_option("phone")
            page.locator("#entity-value").fill("0912345678")
            page.locator("#entity-form button").click()
            expect(page.locator("#entity-results tbody tr")).to_have_count(1)
            self.assertEqual(errors, [])
            browser.close()
