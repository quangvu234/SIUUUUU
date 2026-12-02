"""Luật từ khóa + AI + duyệt, không còn luồng huấn luyện hoặc tìm tương đồng."""
from contextlib import redirect_stderr
import io
import unittest

from fb_scraper.analysis import analytics, cli, pipeline, store
from fb_scraper.storage import database as storage
from fb_scraper.storage import label_store
from fb_scraper.web import analysis_api
from tests.persistence_fixtures import PersistenceFixture


class SimplifiedWorkflowTests(PersistenceFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.db = storage.init_db()
        self.addCleanup(self.db.close)
        self.first = storage.save_post(self.db, {"post_id": "first", "text": "Tuyển CTV, nạp tiền để nhận hoa hồng."})
        self.second = storage.save_post(self.db, {"post_id": "second", "text": "Tuyển CTV, nạp tiền để nhận hoa hồng."})
        pipeline.run_analysis(self.db)

    def test_old_split_metadata_is_retained_but_cannot_block_manual_review(self):
        with self.db:
            self.db.execute("INSERT INTO labels(post_id,label,data_split,labeler,labeled_at) "
                            "VALUES(?,'scam','test','old-reviewer','2026-01-01')", (self.first,))
        label_store.set_label(self.db, self.first, "uncertain", labeler="new-reviewer", note="Cần kiểm tra thêm")
        label_store.set_label(self.db, self.second, "legit", labeler="second-reviewer")
        self.assertEqual(label_store.current_label(self.db, self.first)["label"], "uncertain")
        self.assertNotIn("data_split", label_store.current_label(self.db, self.first))
        self.assertEqual(self.db.execute("SELECT count(*) FROM labels WHERE data_split='test'").fetchone()[0], 1)
        self.assertEqual(self.db.execute("SELECT count(*) FROM labels WHERE data_split IS NULL").fetchone()[0], 2)
        self.assertEqual(len(label_store.history(self.db, self.first)), 2)
        pipeline.run_analysis(self.db, force=True)
        self.assertEqual(label_store.current_label(self.db, self.first)["label"], "uncertain")
        self.assertEqual(self.db.execute("SELECT count(*) FROM groq_assessments").fetchone()[0], 0)

    def test_retired_settings_do_not_leak_into_active_configuration(self):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO analysis_settings(key,value,updated_at) "
                            "VALUES('similarity_threshold','0.9','2026-01-01')")
        self.assertNotIn("similarity_threshold", store.get_settings(self.db))
        with self.assertRaises(ValueError):
            store.set_setting(self.db, "similarity_threshold", 0.5)
        # Không xóa cấu hình lịch sử của người dùng chỉ để gỡ tính năng.
        self.assertIsNotNone(self.db.execute("SELECT value FROM analysis_settings WHERE key='similarity_threshold'").fetchone())
        report = analytics.report(self.db, store.load_rules(self.db), store.get_settings(self.db))
        self.assertEqual(report["overview"]["posts"], 2)
        self.assertNotIn("similarity", report)

    def test_cli_rejects_removed_commands_and_split_options_before_opening_database(self):
        parser = cli.build_parser()
        for args in (("similar",), ("evaluate",), ("label", "1", "--label", "scam", "--split", "test"),
                     ("labels", "--split", "val")):
            with self.subTest(args=args), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                parser.parse_args(args)
        self.assertEqual(parser.parse_args(["label", "1", "--label", "scam"]).command, "label")

    def test_old_review_payload_has_clear_reload_error_and_does_not_write_labels(self):
        result, status = analysis_api.handle_post("/api/analysis/review", {
            "post_id": self.first, "status": "CONFIRMED_SCAM", "data_split": "train"}, None)
        self.assertEqual(status, 400)
        self.assertIn("tải lại trang", result["error"])
        self.assertEqual(self.db.execute("SELECT count(*) FROM labels").fetchone()[0], 0)
