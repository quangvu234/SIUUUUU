"""Tính toàn vẹn và tái lập của provenance, lịch sử dự đoán và nhãn."""
import json
import sqlite3
import unittest

from fb_scraper.analysis import analytics, evaluation, pipeline, store
from fb_scraper.common.identity import author_key
from fb_scraper.storage import database as storage
from fb_scraper.storage.crawl_store import crawl_run, record_discovery, recover_interrupted
from fb_scraper.storage.entity_store import list_entities
from fb_scraper.storage.label_store import list_labels, set_label
from tests.persistence_fixtures import PersistenceFixture


class ResearchStorageTests(PersistenceFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.db = storage.init_db()
        self.addCleanup(self.db.close)

    def save(self, key="1", text="Tuyển cộng tác viên online, nạp tiền kích hoạt nhiệm vụ nhận hoa hồng."):
        return storage.save_post(self.db, {"post_id": key, "text": text, "author": "A",
                                "author_url": "https://www.facebook.com/profile.php?id=42"})

    def test_each_run_and_query_retains_its_own_discovery_and_null_source_deduplicates(self):
        self.save()
        source = {"name": "kw:tuyển ctv", "url": "https://www.facebook.com/search/posts?q=x"}
        for _ in range(2):
            with crawl_run(self.db, {"sources": [source]}) as run:
                record_discovery(self.db, source, {"post_id": "1"}, "existing")
                record_discovery(self.db, source, {"post_id": "1"}, "existing")
        self.assertEqual(self.db.execute("SELECT count(*) FROM post_hits").fetchone()[0], 2)
        self.assertEqual(self.db.execute("SELECT count(*) FROM crawl_observations").fetchone()[0], 2)
        self.assertEqual(self.db.execute("SELECT posts_found,status FROM crawl_runs WHERE id=?", (run.id,)).fetchone(), (1, "completed"))
        keyword = self.db.execute("SELECT keyword_id FROM post_hits LIMIT 1").fetchone()[0]
        with self.db:
            self.db.execute("DELETE FROM keywords WHERE id=?", (keyword,))
        self.assertEqual(self.db.execute("SELECT count(*) FROM post_hits WHERE keyword_id IS NULL").fetchone()[0], 2)
        self.assertEqual(self.db.execute("SELECT keyword_snapshot FROM post_hits LIMIT 1").fetchone()[0], "tuyển ctv")

    def test_keyword_performance_counts_one_post_for_each_keyword(self):
        self.save()
        for keyword in ("tuyển ctv", "nhận hoa hồng"):
            with crawl_run(self.db, {}):
                record_discovery(self.db, {"name": "kw:" + keyword}, {"post_id": "1"}, "saved")
        pipeline.run_analysis(self.db)
        metrics = analytics.keyword_performance(self.db)
        used = [row for row in metrics if row["keyword"] in {"tuyển ctv", "nhận hoa hồng"}]
        self.assertEqual(len(used), 2)
        self.assertTrue(all(row["collected"] == 1 and row["seen"] == 1 for row in used))
        self.assertEqual(analytics.overview(self.db)["posts"], 1)

    def test_filtered_observation_survives_without_a_post_record(self):
        with crawl_run(self.db, {}) as run:
            record_discovery(self.db, {"name": "kw:x"}, {"post_id": "rejected"}, "filtered", reason="weak")
        self.assertEqual(self.db.execute("SELECT posts_found,posts_filtered FROM crawl_runs WHERE id=?", (run.id,)).fetchone(), (1, 1))
        self.assertEqual(self.db.execute("SELECT count(*) FROM posts").fetchone()[0], 0)

    def test_rescoring_appends_predictions_and_preserves_labels_and_snapshot(self):
        identity = self.save()
        pipeline.run_analysis(self.db)
        pipeline.set_review(self.db, identity, "CONFIRMED_SCAM", "checked", labeler="r1", data_split="val")
        first = self.db.execute("SELECT id,config_snapshot,input_snapshot FROM risk_assessments").fetchone()
        store.update_rule(self.db, "J04", weight=1)
        pipeline.run_analysis(self.db)
        self.assertEqual(self.db.execute("SELECT count(*) FROM risk_assessments").fetchone()[0], 2)
        self.assertEqual(self.db.execute("SELECT count(*) FROM current_risk_assessments").fetchone()[0], 1)
        self.assertEqual(self.db.execute("SELECT config_snapshot,input_snapshot FROM risk_assessments WHERE id=?", (first[0],)).fetchone(), first[1:])
        self.assertEqual(json.loads(first[1])["settings"]["risk_thresholds"], {"medium": 25, "high": 60})
        self.assertEqual(self.db.execute("SELECT review_status FROM current_risk_assessments").fetchone()[0], "CONFIRMED_SCAM")
        self.assertEqual(list_labels(self.db)[0]["data_split"], "val")
        self.assertEqual(len(evaluation.labeled_scores(self.db)), 1)

    def test_exact_duplicates_cannot_cross_splits_and_relabel_keeps_split(self):
        first, second = self.save(), self.save("2")
        pipeline.run_analysis(self.db)
        set_label(self.db, first, "scam", data_split="train")
        with self.assertRaisesRegex(ValueError, "split"):
            set_label(self.db, second, "legit", data_split="test")
        set_label(self.db, first, "uncertain", labeler="r2")
        self.assertEqual(list_labels(self.db)[0]["data_split"], "train")

    def test_duplicates_cannot_cross_splits_before_first_analysis(self):
        first, second = self.save(), self.save("2")
        set_label(self.db, first, "scam", data_split="train")
        with self.assertRaisesRegex(ValueError, "split"):
            set_label(self.db, second, "legit", data_split="test")

    def test_comment_completeness_is_invalidated_when_displayed_count_grows(self):
        identity = self.save()
        with self.db:
            self.db.execute("UPDATE posts SET comments_status='complete',comments_collected=2,comment_count=2 WHERE id=?", (identity,))
        storage.save_post(self.db, {"post_id": "1", "comments": 5})
        self.assertEqual(self.db.execute("SELECT comments_status FROM posts WHERE id=?", (identity,)).fetchone()[0], "partial")

    def test_train_and_test_do_not_choose_thresholds_and_low_threshold_is_valid(self):
        from unittest.mock import patch
        samples = [{"post_id": 1, "score": 5, "label": 1, "source": "review", "data_split": "test"},
                   {"post_id": 2, "score": 0, "label": 0, "source": "review", "data_split": "test"}]
        with patch.object(evaluation, "labeled_scores", return_value=samples):
            self.assertIsNone(evaluation.evaluate(self.db, store.get_settings(self.db))["suggested"])
            for sample in samples:
                sample["data_split"] = "val"
            result = evaluation.evaluate(self.db, store.get_settings(self.db))
        thresholds = result["suggested"]
        self.assertLess(thresholds["medium"], thresholds["high"])
        store.set_setting(self.db, "risk_thresholds", thresholds)

    def test_comment_removal_and_media_only_updates_invalidate_analysis(self):
        identity = self.save()
        storage.save_post(self.db, {"post_id": "1", "top_comments": [{"comment_id": "c", "text": "Lừa đảo"}]})
        pipeline.run_analysis(self.db)
        storage.clear_comments(self.db, "1")
        self.assertEqual(pipeline.run_analysis(self.db)["analyzed"], 1)
        context = self.db.execute("SELECT comment_context FROM post_analysis").fetchone()[0]
        self.assertEqual(json.loads(context)["total"], 0)
        from fb_scraper.storage.media_store import write_media
        with self.db:
            write_media(self.db, [{"ocr_text": "Zalo 0912345678"}], post_id=identity)
        self.assertEqual(pipeline.run_analysis(self.db)["analyzed"], 1)
        self.assertTrue(list_entities(self.db, "phone", "0912345678"))

    def test_entity_owners_constraints_index_and_comment_cascade(self):
        identity = self.save(text="STK: 123456789012. Telegram: @sample_user https://t.me/sample_user")
        storage.save_post(self.db, {"post_id": "1", "top_comments": [{"comment_id": "c", "text": "Zalo: 0912345678"}]})
        pipeline.run_analysis(self.db)
        self.assertTrue(list_entities(self.db, "bank_account", "123456789012"))
        self.assertTrue(list_entities(self.db, "telegram", "sample_user"))
        with self.assertRaises(sqlite3.IntegrityError), self.db:
            self.db.execute("INSERT INTO entities(entity_type,value_norm) VALUES('phone','x')")
        plan = str(self.db.execute("EXPLAIN QUERY PLAN SELECT * FROM entities WHERE entity_type=? AND value_norm=?", ("phone", "0912345678")).fetchall())
        self.assertIn("idx_entities_value", plan)
        storage.clear_comments(self.db, "1")
        self.assertEqual(self.db.execute("SELECT count(*) FROM entities WHERE comment_id IS NOT NULL").fetchone()[0], 0)
        self.assertEqual(self.db.execute("SELECT comments_collected FROM posts WHERE id=?", (identity,)).fetchone()[0], 0)

    def test_author_hmac_is_stable_across_group_member_links(self):
        first = author_key("https://www.facebook.com/profile.php?id=42", "A")
        second = author_key("https://www.facebook.com/groups/g/user/42", "Another name")
        self.assertEqual(first, second)
        self.assertTrue(first.startswith("hmac:"))
        self.assertNotEqual(first, author_key("https://www.facebook.com/profile.php?id=43", "A"))
        self.assertIsNone(author_key("", "Người tham gia ẩn danh"))

    def test_run_errors_and_abrupt_process_exit_are_persistent(self):
        with crawl_run(self.db, {}) as run:
            run.error("x", RuntimeError("blocked"))
        self.assertEqual(self.db.execute("SELECT status,errors FROM crawl_runs WHERE id=?", (run.id,)).fetchone(), ("failed", 1))
        with self.db:
            self.db.execute("UPDATE crawl_runs SET status='running',owner_pid=2147483647 WHERE id=?", (run.id,))
        recover_interrupted(self.db)
        self.assertEqual(self.db.execute("SELECT status FROM crawl_runs WHERE id=?", (run.id,)).fetchone()[0], "interrupted")
