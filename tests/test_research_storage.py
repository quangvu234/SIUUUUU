"""Tính toàn vẹn và tái lập của provenance, lịch sử dự đoán và nhãn."""
import sqlite3
import unittest

from fb_scraper.analysis import store
from fb_scraper.common.identity import author_key
from fb_scraper.storage import database as storage
from fb_scraper.storage.crawl_store import crawl_run, record_discovery, recover_interrupted
from fb_scraper.storage.entity_store import list_entities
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
        metrics = store.keyword_performance(self.db)
        norms = {store.keyword_norm(word) for word in ("tuyển ctv", "nhận hoa hồng")}
        used = [row for row in metrics if store.keyword_norm(row["keyword"]) in norms]
        self.assertEqual(len(used), 2)
        self.assertTrue(all(row["collected"] == 1 and row["runs"] == 1 for row in used))

    def test_filtered_observation_survives_without_a_post_record(self):
        with crawl_run(self.db, {}) as run:
            record_discovery(self.db, {"name": "kw:x"}, {"post_id": "rejected"}, "filtered", reason="weak")
        self.assertEqual(self.db.execute("SELECT posts_found,posts_filtered FROM crawl_runs WHERE id=?", (run.id,)).fetchone(), (1, 1))
        self.assertEqual(self.db.execute("SELECT count(*) FROM posts").fetchone()[0], 0)




    def test_comment_completeness_is_invalidated_when_displayed_count_grows(self):
        identity = self.save()
        with self.db:
            self.db.execute("UPDATE posts SET comments_status='complete',comments_collected=2,comment_count=2 WHERE id=?", (identity,))
        storage.save_post(self.db, {"post_id": "1", "comments": 5})
        self.assertEqual(self.db.execute("SELECT comments_status FROM posts WHERE id=?", (identity,)).fetchone()[0], "partial")



    def test_entity_owners_constraints_index_and_comment_cascade(self):
        identity = self.save(text="STK: 123456789012. Telegram: @sample_user https://t.me/sample_user")
        storage.save_post(self.db, {"post_id": "1", "top_comments": [{"comment_id": "c", "text": "Zalo: 0912345678"}]})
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
