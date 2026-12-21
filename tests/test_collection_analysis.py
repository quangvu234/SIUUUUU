"""Phân tích sau crawl: giới hạn theo lượt, lựa chọn riêng, dừng và bảo toàn dữ liệu."""
import asyncio
import json
import threading
import unittest
from unittest.mock import AsyncMock, patch
from types import SimpleNamespace

from fb_scraper.analysis.ai import client, config, service
from fb_scraper.storage import database as storage
from fb_scraper.storage.crawl_store import crawl_run, record_discovery
from fb_scraper.web.collection import analysis
from tests.persistence_fixtures import PersistenceFixture
from tests.test_ai import KEY, TEXT, fake_response


class CollectionAnalysisTests(PersistenceFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.db = storage.init_db()
        self.addCleanup(self.db.close)
        self.outside = storage.save_post(self.db, {"post_id": "outside", "text": TEXT})
        self.identities = [storage.save_post(self.db, {"post_id": str(i), "text": TEXT}) for i in (1, 2)]
        self.enterContext(patch.object(config, "load", return_value={**config.DEFAULTS, "api_key": KEY}))
        self.enterContext(patch.object(analysis, "INTERVAL", 0))
        self.provider = self.enterContext(patch.object(client, "analyze", side_effect=fake_response))
        self.enterContext(patch.object(client, "build_opener", side_effect=AssertionError("No network")))
        self.events = []

    def hits(self):
        for i in (1, 2):
            record_discovery(self.db, {"name": "kw:test", "url": "https://www.facebook.com/search/posts?q=test"},
                             {"post_id": str(i)}, "saved")
        record_discovery(self.db, {"name": "kw:other", "url": "https://www.facebook.com/search/posts?q=other"},
                         {"post_id": "1"}, "existing")

    def emit(self, **event):
        self.events.append(event)


    async def test_ai_only_persists_ai_results_and_reuses_cache_on_recrawl(self):
        for iteration in range(2):
            with crawl_run(self.db, {"analysis_mode": "ai"}) as run:
                self.hits()
                await analysis.analyze(self.db, run, "ai", self.emit)
            report = run.config["analysis"]
            self.assertEqual(report["cached"], 2 if iteration else 0)
            self.assertEqual(report["tokens"], 0 if iteration else 246)
        self.assertEqual(self.provider.call_count, 2)
        self.assertEqual(self.db.execute("SELECT count(*) FROM groq_assessments").fetchone()[0], 2)
        self.assertRetiredStorageAbsent(self.db)
        self.assertNotIn(KEY, json.dumps(run.config))
        self.assertTrue(all("pending_post_ids" not in event["analysis"] for event in self.events))

    async def test_quota_stops_new_calls_preserves_pending_and_collected_posts(self):
        self.provider.side_effect = client.AIError("Đã chạm hạn mức", "rate_limit")
        with crawl_run(self.db, {"analysis_mode": "ai"}) as run:
            self.hits()
            await analysis.analyze(self.db, run, "ai", self.emit)
        self.provider.assert_called_once()
        self.assertEqual(run.status, "partial")
        self.assertEqual(run.config["analysis"]["status"], "paused")
        self.assertEqual(run.config["analysis"]["pending_post_ids"], self.identities)
        self.assertEqual(storage.count_rows(self.db, "posts"), 3)

    async def test_bad_result_is_reported_and_other_posts_continue(self):
        self.provider.side_effect = [client.AIError("Sai intent", "response_schema"),
                                     fake_response(config.DEFAULTS, [{"source_id": "post"}])]
        with crawl_run(self.db, {"analysis_mode": "ai"}) as run:
            self.hits()
            await analysis.analyze(self.db, run, "ai", self.emit)
        self.assertEqual(self.provider.call_count, 2)
        self.assertEqual((run.config["analysis"]["failed"], run.config["analysis"]["succeeded"]), (1, 1))
        self.assertEqual(run.config["analysis"]["status"], "partial")

    async def test_stop_waits_for_inflight_ai_saves_it_and_does_not_send_next_post(self):
        entered, release = threading.Event(), threading.Event()
        self.addCleanup(release.set)
        def delayed(settings, segments):
            entered.set()
            release.wait(timeout=5)
            return fake_response(settings, segments)
        self.provider.side_effect = delayed
        with crawl_run(self.db, {"analysis_mode": "ai"}) as run:
            self.hits()
            task = asyncio.create_task(analysis.analyze(self.db, run, "ai", self.emit))
            self.assertTrue(await asyncio.to_thread(entered.wait, 3))
            task.cancel()
            await asyncio.sleep(0)
            release.set()
            with self.assertRaises(asyncio.CancelledError):
                await task
        self.provider.assert_called_once()
        self.assertEqual(run.config["analysis"]["status"], "cancelled")
        self.assertEqual(run.config["analysis"]["processed"], 1)
        self.assertEqual(run.config["analysis"]["pending_post_ids"], self.identities[1:])
        self.assertEqual(self.db.execute("SELECT count(*) FROM groq_assessments").fetchone()[0], 1)


    async def test_worker_routes_ai_selection_after_collecting_and_saving_post(self):
        from fb_scraper.browser import connection
        from fb_scraper.posts import pipeline as collector
        from fb_scraper.web.collection import worker
        page = SimpleNamespace(close=AsyncMock())
        context = SimpleNamespace(new_page=AsyncMock(return_value=page))
        browser = AsyncMock()
        browser.__aenter__.return_value = context
        async def collected(_page, _context, db, *_args):
            storage.save_post(db, {"post_id": "worker-target", "text": TEXT})
            record_discovery(db, {"name": "kw:test", "url": "https://www.facebook.com/search/posts?q=test"},
                             {"post_id": "worker-target"}, "saved")
        with patch.object(connection, "browser_context", return_value=browser), \
             patch.object(collector, "collect_source_posts", new=collected), \
             patch.object(worker, "watch_stop"), patch.object(worker, "emit"):
            code = await worker.collect({"plan": [{"kind": "keyword", "value": "test"}],
                                         "options": {"max_posts": 1}, "analysis_mode": "ai"})
        self.assertEqual(code, 0)
        self.provider.assert_called_once()
        self.assertRetiredStorageAbsent(self.db)
        self.assertEqual(self.db.execute("SELECT p.post_key FROM posts p JOIN groq_assessments a ON a.post_id=p.id").fetchone()[0], "worker-target")
        saved = json.loads(self.db.execute("SELECT config FROM crawl_runs ORDER BY id DESC LIMIT 1").fetchone()[0])
        self.assertEqual((saved["analysis_mode"], saved["analysis"]["status"]), ("ai", "completed"))



    async def test_model_override_has_separate_cache_and_never_saves_global_config(self):
        identity = self.identities[0]
        service.analyze({"post_id": identity}, model="auto:scam-fast")
        cached = service.analyze({"post_id": identity}, model="auto:scam-fast")
        other = service.analyze({"post_id": identity}, model="auto:scam-deep")
        self.assertTrue(cached["cached"])
        self.assertFalse(other["cached"])
        self.assertEqual(other["requested_model"], "auto:scam-deep")
        self.assertEqual(self.provider.call_count, 2)
        self.assertEqual(config.load()["model"], config.DEFAULTS["model"])
        self.assertFalse((self.data / ".ai-config.json").exists())
