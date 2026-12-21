"""Dấu phương pháp phải theo kết quả thật, độc lập với nhãn và cấu hình đã chọn."""
import unittest
from unittest.mock import patch

from fb_scraper.analysis.ai import client, config, service
from fb_scraper.storage import database as storage
from fb_scraper.web import data
from tests.persistence_fixtures import PersistenceFixture
from tests.test_ai import KEY, TEXT, fake_response


class AssessmentStatusTests(PersistenceFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.db = storage.init_db()
        self.addCleanup(self.db.close)
        self.identity = storage.save_post(self.db, {"post_id": "status", "text": TEXT})
        self.enterContext(patch.object(config, "load", return_value={**config.DEFAULTS, "api_key": KEY}))
        self.enterContext(patch.object(client, "analyze", side_effect=fake_response))
        self.enterContext(patch.object(client, "build_opener", side_effect=AssertionError("No network")))

    def methods(self):
        return {item["method"]: item for item in data.get_post("status")["analysis_methods"]}

    def test_unanalyzed_and_failed_ai_have_no_method_marker(self):
        self.assertEqual(self.methods(), {})
        with patch.object(client, "analyze", side_effect=client.AIError("No result")), self.assertRaises(ValueError):
            service.analyze({"post_id": self.identity})
        self.assertEqual(self.methods(), {})


    def test_ai_only_and_both_methods_come_from_persisted_results_without_duplicates(self):
        service.analyze({"post_id": self.identity})
        self.assertEqual(set(self.methods()), {"ai"})
        service.analyze({"post_id": self.identity, "force": True})
        self.assertEqual(set(self.methods()), {"ai"})
        self.assertEqual(len(data.list_posts()["items"][0]["analysis_methods"]), 1)
        self.assertEqual(len(data.get_post("status")["analysis_methods"]), 1)
        self.assertRetiredStorageAbsent(self.db)

    def test_content_change_marks_both_old_and_rerunning_each_refreshes_its_own_marker(self):
        service.analyze({"post_id": self.identity})
        storage.save_post(self.db, {"post_id": "status", "text": TEXT + " Nội dung cập nhật."})
        self.assertTrue(all(item["stale"] for item in self.methods().values()))
        self.assertTrue(self.methods()["ai"]["stale"])
        service.analyze({"post_id": self.identity})
        self.assertFalse(any(item["stale"] for item in self.methods().values()))

    def test_reading_markers_does_not_write_analysis_or_change_manual_label(self):
        service.analyze({"post_id": self.identity})
        tables = ("groq_assessments", "ai_reviews", "post_versions")
        counts = lambda: [self.db.execute("SELECT count(*) FROM " + table).fetchone()[0] for table in tables]
        before = counts()
        for _ in range(3):
            self.methods()
            data.list_posts()
            data.get_post("status")
        self.assertEqual(counts(), before)
