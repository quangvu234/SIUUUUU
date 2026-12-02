"""OCR cập nhật đúng media, giữ chữ cũ khi lỗi và làm mới đánh giá/thực thể."""
import hashlib
import json
import unittest
from unittest.mock import Mock

from fb_scraper.analysis.pipeline import run_analysis
from fb_scraper.common.ocr import OCR_VERSION
from fb_scraper.ocr.service import process_media
from fb_scraper.storage import database as storage
from fb_scraper.storage.media_store import write_media
from tests.persistence_fixtures import PersistenceFixture


class OCRStorageTests(PersistenceFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.db = storage.init_db()
        self.addCleanup(self.db.close)
        self.path = storage.IMG_DIR / "mẫu.png"
        self.path.write_bytes(b"image fixture")
        self.post_id = storage.save_post(self.db, {"post_id": "p", "text": "Nội dung trung tính",
            "media": [{"media_type": "image", "file_path": str(self.path)}]})
        self.engine = Mock()
        self.engine.langs, self.engine.min_conf = ("vi", "en"), .35

    def result(self, text="Nạp tiền để nhận hoa hồng"):
        return {"status": "ok" if text else "empty", "text": text, "version": OCR_VERSION,
                "file_hash": hashlib.sha256(self.path.read_bytes()).hexdigest(), "confidence": .9,
                "languages": ["vi", "en"], "min_confidence": .35}

    def test_saved_ocr_updates_risk_and_entities_and_exports(self):
        run_analysis(self.db)
        initial = self.db.execute("SELECT risk_score FROM current_risk_assessments").fetchone()[0]
        self.engine.read.return_value = self.result(
            "Tuyển cộng tác viên làm nhiệm vụ chốt đơn, cần nạp tiền để nhận hoa hồng. Zalo 0912345678.")
        stats = process_media(self.db, self.engine)
        self.assertEqual((stats["ok"], stats["post_ids"]), (1, [self.post_id]))
        self.assertEqual(run_analysis(self.db, post_ids=stats["post_ids"])["analyzed"], 1)
        self.assertGreater(self.db.execute("SELECT risk_score FROM current_risk_assessments").fetchone()[0], initial)
        self.assertEqual(self.db.execute("SELECT count(*) FROM risk_assessments").fetchone()[0], 2)
        self.assertTrue(self.db.execute("SELECT 1 FROM entities WHERE entity_type='phone' AND value_norm='0912345678'").fetchone())
        self.assertTrue(storage.export_jsonl(self.db))
        self.assertIn("0912345678", storage.JSONL_PATH.read_text(encoding="utf-8"))

    def test_same_file_skips_completed_ocr_but_changed_bytes_and_force_read_again(self):
        self.engine.read.return_value = self.result()
        process_media(self.db, self.engine)
        self.assertEqual(process_media(self.db, self.engine)["skipped"], 1)
        self.assertEqual(self.engine.read.call_count, 1)
        self.path.write_bytes(b"new image fixture")
        self.engine.read.return_value = self.result()
        self.assertEqual(process_media(self.db, self.engine)["processed"], 1)
        self.assertEqual(process_media(self.db, self.engine, force=True)["processed"], 1)

    def test_failure_keeps_previous_text_and_records_error(self):
        self.engine.read.return_value = self.result("Đã đọc được chữ")
        process_media(self.db, self.engine)
        self.engine.read.return_value = {"status": "error", "text": "", "error": "bad image"}
        self.assertEqual(process_media(self.db, self.engine, force=True)["errors"], 1)
        text, raw = self.db.execute("SELECT ocr_text,metadata FROM media").fetchone()
        self.assertEqual(text, "Đã đọc được chữ")
        self.assertEqual(json.loads(raw)["ocr_last_error"]["error"], "bad image")

    def test_collector_storage_also_keeps_success_when_a_new_scan_fails(self):
        with self.db:
            write_media(self.db, [{"file_path": str(self.path), "ocr_text": "Keep",
                "metadata": {"ocr": self.result("Keep")}}], post_id=self.post_id)
            write_media(self.db, [{"file_path": str(self.path), "ocr_text": "",
                "metadata": {"ocr": {"status": "error", "error": "cannot decode"}}}], post_id=self.post_id)
        text, raw = self.db.execute("SELECT ocr_text,metadata FROM media").fetchone()
        self.assertEqual(text, "Keep")
        self.assertEqual(json.loads(raw)["ocr"]["text"], "Keep")
        self.assertIn("ocr_last_error", json.loads(raw))

    def test_comment_media_and_empty_results_keep_their_owner(self):
        storage.save_post(self.db, {"post_id": "p", "top_comments": [{"comment_id": "c", "text": "Ảnh",
            "media": [{"media_type": "image", "file_path": "images/comment.png"}]}]})
        self.engine.read.return_value = self.result("")
        stats = process_media(self.db, self.engine, post_key="p")
        self.assertEqual(stats["empty"], 2)
        self.assertEqual(self.db.execute("SELECT count(*) FROM media WHERE comment_id IS NOT NULL").fetchone()[0], 1)
        self.assertEqual(self.db.execute("SELECT count(*) FROM media WHERE ocr_text=''").fetchone()[0], 2)

    def test_unknown_post_does_not_process_other_posts(self):
        with self.assertRaises(ValueError):
            process_media(self.db, self.engine, post_key="missing")
        self.engine.read.assert_not_called()

    def test_changed_configuration_invalidates_completed_result(self):
        self.engine.read.return_value = self.result()
        process_media(self.db, self.engine)
        self.engine.min_conf = .7
        self.assertEqual(process_media(self.db, self.engine)["processed"], 1)
