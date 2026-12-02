"""Toàn bộ bài, khôi phục hàng đợi và hạn mức; không gọi mạng hoặc dùng key thật."""
import json
import threading
import unittest
from unittest.mock import patch

from fb_scraper.analysis.groq import batch, batch_file, client, config, service
from fb_scraper.storage import database as storage
from tests.persistence_fixtures import PersistenceFixture


class GroqBatchTests(PersistenceFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.db = storage.init_db()
        self.addCleanup(self.db.close)
        self.identities = [storage.save_post(self.db, {"post_id": str(index), "text": "Bài mẫu"}) for index in range(64)]
        self.queue = batch.BatchQueue(self.data / ".groq-batch.json")
        self.addCleanup(self.stop_queue)
        self.enterContext(patch.object(config, "load", return_value={"api_key": "fake-local-test-key"}))
        self.provider = self.enterContext(patch.object(service, "analyze", side_effect=self.result))
        self.enterContext(patch.object(client, "build_opener", side_effect=AssertionError("No network")))

    @staticmethod
    def result(payload):
        return {"cached": payload["post_id"] % 2 == 0, "id": 1, "usage": {"total_tokens": 10}}

    def stop_queue(self):
        self.queue.stop.set()
        if self.queue.thread:
            self.queue.thread.join(timeout=5)

    def wait(self):
        self.queue.thread.join(timeout=5)
        self.assertFalse(self.queue.active())
        return self.queue.state()

    def keep_one(self):
        with self.db:
            self.db.execute("DELETE FROM post_versions WHERE post_id!=?", (self.identities[0],))
            self.db.execute("DELETE FROM posts WHERE id!=?", (self.identities[0],))

    def test_pagination_reaches_oldest_post_and_batch_covers_all_not_just_first_page(self):
        first = service.list_posts({})
        second = service.list_posts({"offset": ["50"]})
        self.assertEqual((first["total"], len(first["items"]), len(second["items"])), (64, 50, 14))
        self.assertEqual(second["items"][-1]["post_id"], self.identities[0])
        self.queue.start(interval=0)
        state = self.wait()
        self.assertEqual([call.args[0]["post_id"] for call in self.provider.call_args_list], self.identities)
        self.assertEqual((state["status"], state["total"], state["processed"]), ("completed", 64, 64))
        self.assertEqual((state["done"], state["cached"], state["pending"], state["tokens"]), (32, 32, 0, 320))
        self.assertNotIn("fake-local-test-key", (self.data / ".groq-batch.json").read_text(encoding="utf-8"))

    def test_pause_resume_does_not_repeat_done_posts_and_allows_only_one_worker(self):
        entered, release = threading.Event(), threading.Event()
        self.addCleanup(release.set)
        def delayed(payload):
            entered.set()
            release.wait(timeout=5)
            return self.result(payload)
        self.provider.side_effect = delayed
        self.queue.start(interval=0)
        self.assertTrue(entered.wait(timeout=3))
        with self.assertRaises(ValueError):
            self.queue.start(interval=0)
        self.assertEqual(self.queue.pause()["status"], "pausing")
        release.set()
        paused = self.wait()
        self.assertEqual((paused["status"], paused["processed"], paused["pending"]), ("paused", 1, 63))
        self.provider.side_effect = self.result
        self.queue.resume()
        self.assertEqual(self.wait()["processed"], 64)
        self.assertEqual(self.provider.call_count, 64)

    def test_short_rate_limit_waits_by_header_and_keeps_current_item(self):
        self.keep_one()
        self.provider.side_effect = [client.GroqError("Hạn mức", "rate_limit", retry_after=7), self.result({"post_id": 1})]
        with patch.object(self.queue, "_wait") as wait:
            self.queue.start(interval=0)
            state = self.wait()
            wait.assert_called_once_with(7)
        self.assertEqual((state["status"], state["processed"], self.provider.call_count), ("completed", 1, 2))

    def test_long_or_unknown_quota_and_auth_pause_without_losing_pending(self):
        self.keep_one()
        for error in (client.GroqError("Hạn mức ngày", "rate_limit", 3600),
                      client.GroqError("Hạn mức", "rate_limit"),
                      client.GroqError("Sai key", "authentication"), client.GroqError("Timeout", "timeout")):
            with self.subTest(code=error.code):
                self.provider.side_effect = error
                previous = self.provider.call_count
                self.queue.start(interval=0)
                state = self.wait()
                self.assertEqual((state["status"], state["pending"], state["failed"]), ("paused", 1, 0))
                self.assertEqual(self.provider.call_count, previous + 1)

    def test_invalid_response_fails_one_item_but_keeps_processing_others(self):
        def mixed(payload):
            if payload["post_id"] == self.identities[0]:
                raise client.GroqError("Bằng chứng không khớp", "evidence_quote")
            return self.result(payload)
        self.provider.side_effect = mixed
        self.queue.start(interval=0)
        state = self.wait()
        self.assertEqual((state["status"], state["processed"], state["failed"]), ("completed", 64, 1))
        self.assertEqual(state["errors"][0]["post_id"], self.identities[0])

    def test_restart_recovers_as_paused_and_get_state_never_calls_ai(self):
        batch_file.write(self.queue._path(), {"status": "running", "interval": 0, "tokens": 0,
            "items": [{"post_id": self.identities[0], "status": "pending"}]})
        restored = batch.BatchQueue(self.queue._path())
        self.assertEqual(restored.state()["status"], "paused")
        self.provider.assert_not_called()
        self.queue = restored
        self.queue.resume()
        self.assertEqual(self.wait()["status"], "completed")

    def test_repeated_429_is_bounded(self):
        self.keep_one()
        self.provider.side_effect = client.GroqError("Hạn mức", "rate_limit", 1)
        with patch.object(self.queue, "_wait"):
            self.queue.start(interval=0)
            state = self.wait()
        self.assertEqual(self.provider.call_count, 4)
        self.assertEqual((state["status"], state["pending"]), ("paused", 1))
