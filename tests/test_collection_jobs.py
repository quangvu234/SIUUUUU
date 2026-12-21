"""Không để AI crawl chạy đua với phân tích riêng hoặc hàng đợi cũ."""
import subprocess
import sys
import time
import unittest
from unittest.mock import patch

from fb_scraper.analysis.ai import batch, client, config, service, stages
from fb_scraper.web.api import ai as ai_api
from fb_scraper.web.collection.jobs import JobManager
from tests.test_web_jobs import FAKE_WORKER


class CollectionJobTests(unittest.TestCase):
    def setUp(self):
        # Unit tests use fake connections; never read the user's real stage assignments.
        self.enterContext(patch.object(stages, 'assignments', return_value={}))
        self.manager = JobManager()
        self.addCleanup(self.manager.close)
        self.settings = self.enterContext(patch.object(config, "load", return_value={**config.DEFAULTS, "api_key": "fake-key-only"}))
        self.enterContext(patch.object(batch.QUEUE, "active", return_value=False))
        self.transport = self.enterContext(patch.object(client, "build_opener", side_effect=AssertionError("No AI")))
        original = subprocess.Popen
        self.launcher = self.enterContext(patch("fb_scraper.web.collection.jobs.subprocess.Popen",
            side_effect=lambda _args, **kwargs: original([sys.executable, "-u", "-c", FAKE_WORKER], **kwargs)))

    def wait(self):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            job = self.manager.snapshot()["current"]
            if job["status"] not in {"running", "stopping"}:
                return job
            time.sleep(.01)
        self.fail("Worker did not exit")

    def test_ai_crawl_reserves_ai_until_worker_stops_and_blocks_other_ai_actions(self):
        self.manager.start({"analysis_mode": "ai", "plan": [{}], "slow": True})
        self.assertTrue(service.LOCK.locked())
        for action in ("config", "analyze", "batch/start", "batch/resume", "batch/retry-failed"):
            value, status = ai_api.handle_post(ai_api.PREFIX + action, {}, self.manager)
            self.assertEqual((status, value["code"]), (409, "crawl_ai_busy"))
        with patch("fb_scraper.web.api.ai.inputs.prepare", return_value={"segments": [],'post_id':None,'truncated':False}):
            self.assertEqual(ai_api.handle_post(ai_api.PREFIX + "preview", {"text": "Preview"}, self.manager)[1], 200)
        self.manager.stop()
        self.assertEqual(self.wait()["status"], "cancelled")
        self.assertFalse(service.LOCK.locked())
        self.transport.assert_not_called()

    def test_collection_only_does_not_load_ai_key_or_reserve_ai(self):
        self.manager.start({"analysis_mode": "none", "plan": [{}]})
        self.assertEqual(self.wait()["status"], "completed")
        self.settings.assert_not_called()
        self.assertFalse(service.LOCK.locked())

    def test_browser_use_without_post_analysis_still_reserves_gateway_and_blocks_config(self):
        with patch("fb_scraper.browser_use.config.public", return_value={"ready": True}):
            self.manager.start({"crawler": "browser_use", "analysis_mode": "none", "plan": [{}], "slow": True})
        self.assertTrue(service.LOCK.locked())
        self.assertEqual(self.manager.snapshot()["current"]["browser_use_model"], "auto:browser-agent")
        self.assertEqual(ai_api.handle_post(ai_api.PREFIX + "config", {}, self.manager)[1], 409)
        self.manager.stop()
        self.wait()
        self.assertFalse(service.LOCK.locked())

    def test_missing_key_and_running_batch_reject_before_starting_worker(self):
        self.settings.return_value["api_key"] = ""
        with self.assertRaises(ValueError):
            self.manager.start({"analysis_mode": "ai", "plan": [{}]})
        self.settings.return_value["api_key"] = "fake-key-only"
        with patch.object(batch.QUEUE, "active", return_value=True), self.assertRaises(RuntimeError):
            self.manager.start({"analysis_mode": "ai", "plan": [{}]})
        self.launcher.assert_not_called()
        self.assertFalse(service.LOCK.locked())

    def test_subprocess_launch_failure_releases_ai_reservation(self):
        self.launcher.side_effect = OSError("Could not launch")
        with self.assertRaises(OSError):
            self.manager.start({"analysis_mode": "ai", "plan": [{}]})
        self.assertFalse(service.LOCK.locked())

    def test_ai_reserves_ai_and_preserves_selected_model(self):
        self.manager.start({"analysis_mode": "ai", "ai_model": "auto:scam-deep", "plan": [{}], "slow": True})
        self.assertTrue(service.LOCK.locked())
        self.assertEqual(self.manager.snapshot()["current"]["ai_model"], "auto:scam-deep")
        self.assertEqual(ai_api.handle_post(ai_api.PREFIX + "analyze", {}, self.manager)[1], 409)
        self.manager.stop()
        self.wait()
        self.assertFalse(service.LOCK.locked())
