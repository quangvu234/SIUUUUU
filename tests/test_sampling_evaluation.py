"""Báo cáo đánh giá phải thể hiện nguồn mẫu và chặn hiệu chỉnh trên mẫu chỉ qua bộ lọc."""
import unittest

from fb_scraper.analysis import evaluation, pipeline, store
from fb_scraper.storage import database as storage
from fb_scraper.storage.crawl_store import crawl_run, record_discovery
from fb_scraper.storage.label_store import set_label
from tests.persistence_fixtures import PersistenceFixture


class SamplingEvaluationTests(PersistenceFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.db = storage.init_db()
        self.addCleanup(self.db.close)
        for key, text, label in (("a", "Tuyển CTV làm nhiệm vụ, nạp tiền để nhận hoa hồng", "scam"),
                                 ("b", "Bài chia sẻ kinh nghiệm nấu ăn tại gia đình vào cuối tuần", "legit")):
            identity = storage.save_post(self.db, {"post_id": key, "text": text})
            set_label(self.db, identity, label, data_split="val")
        pipeline.run_analysis(self.db)

    def discover(self, config):
        with crawl_run(self.db, config):
            for key in ("a", "b"):
                record_discovery(self.db, {"name": "kw:test"}, {"post_id": key}, "existing")

    def evaluate(self):
        return evaluation.evaluate(self.db, store.get_settings(self.db))

    def test_filtered_samples_do_not_produce_metrics_or_threshold_suggestion(self):
        self.discover({"options": {"scam_filter": True}})
        result = self.evaluate()
        self.assertEqual(result["sampling"]["filtered_only"], 2)
        self.assertEqual(result["curve"], [])
        self.assertIsNone(result["suggested"])
        self.assertEqual(result["at_current"], {})
        self.assertIn("bộ lọc", result["note"])

    def test_filter_snapshot_is_detected_in_legacy_config(self):
        self.discover({"filter_snapshot": {"rules": []}})
        self.assertEqual(self.evaluate()["sampling"]["filtered_only"], 2)

    def test_unfiltered_rediscovery_can_supply_evaluation_samples(self):
        self.discover({"options": {"scam_filter": True}})
        self.discover({"options": {"scam_filter": False}})
        result = self.evaluate()
        self.assertEqual(result["sampling"], {"filtered_only": 0, "unfiltered": 2, "mixed": 2, "unknown": 0})
        self.assertTrue(result["curve"])
        self.assertIsNotNone(result["suggested"])

    def test_imported_or_old_samples_with_unknown_provenance_are_identified(self):
        result = self.evaluate()
        self.assertEqual(result["sampling"]["unknown"], 2)
        self.assertIn("chưa có cấu hình", result["sampling_note"])
        self.assertTrue(result["curve"])
