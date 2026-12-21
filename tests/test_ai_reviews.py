"""Xác nhận AI dùng DB tạm; không gọi mạng và không biến thành nhãn/điểm luật."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import sqlite3
import unittest
from unittest.mock import patch

from fb_scraper.analysis.ai import config, service
from fb_scraper.storage import ai_reviews, database as storage
from fb_scraper.storage.schema import SCHEMA_VERSION
from fb_scraper.web.api import ai
from fb_scraper.web.dashboard.service import dashboard
from tests.persistence_fixtures import PersistenceFixture
from tests.test_ai import KEY, TEXT, fake_response
from tests.test_dashboard_ai import assessment


class AIReviewTests(PersistenceFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.db = storage.init_db()
        self.addCleanup(self.db.close)
        self.post = storage.save_post(self.db, {"post_id": "reviewed", "text": TEXT})
        assessment(self.db, self.post)
        self.assessment = self.db.execute("SELECT MAX(id) FROM groq_assessments").fetchone()[0]
        self.provider = self.enterContext(patch("fb_scraper.analysis.ai.client.analyze", side_effect=AssertionError("No API")))

    def save(self, **overrides):
        return ai_reviews.save({"assessment_id": self.assessment, "expected_review_id": None,
                                "verdict": "correct", **overrides})

    def test_single_assessment_api_reads_history_without_decrypting_keys_or_writing(self):
        for _ in range(24):assessment(self.db,self.post)
        self.assertNotIn(self.assessment,[row['id'] for row in service.history(self.post)['items']])
        before=self.db.execute('SELECT * FROM groq_assessments').fetchall()
        with patch.object(config,'unprotect',side_effect=AssertionError('Read must not decrypt credentials')):
            item,status=ai.handle_get(ai.PREFIX+'assessments/'+str(self.assessment))
        self.assertEqual(status,200);self.assertEqual(item['id'],self.assessment)
        self.assertEqual(item['post_id'],self.post);self.assertFalse(item['can_review'])
        self.assertIsNone(item['human_review'])
        self.assertEqual(ai.handle_get(ai.PREFIX+'assessments/999999')[1],404)
        for value in ('0',str(2**63)):
            self.assertEqual(ai.handle_get(ai.PREFIX+'assessments/'+value)[1],400)
        self.assertEqual(self.db.execute('SELECT * FROM groq_assessments').fetchall(),before)
        self.assertEqual(self.db.execute('SELECT count(*) FROM ai_reviews').fetchone()[0],0)
        self.provider.assert_not_called()

    def test_append_history_clear_and_no_changes_to_ai_or_dashboard(self):
        before = self.db.execute("SELECT * FROM groq_assessments").fetchall()
        counts = dashboard({"period": ["all"]})["metrics"]
        first = self.save(reviewer=" An ", note=" Bằng chứng phù hợp ")
        self.assertEqual(first["human_review"]["reviewer"], "An")
        self.assertEqual(first["human_review"]["note"], "Bằng chứng phù hợp")
        second = self.save(verdict="incorrect", expected_review_id=first["human_review"]["id"])
        cleared = self.save(verdict="pending", expected_review_id=second["human_review"]["id"])
        item, = service.history(self.post)["items"]
        self.assertEqual([row["verdict"] for row in item["review_history"]], ["pending", "incorrect", "correct"])
        self.assertEqual(item["human_review"], cleared["human_review"])
        self.assertTrue(item["can_review"])
        self.assertTrue(all(row["reviewed_at"] for row in item["review_history"]))
        self.assertEqual(self.db.execute("SELECT * FROM groq_assessments").fetchall(), before)
        self.assertEqual(dashboard({"period": ["all"]})["metrics"], counts)
        self.assertRetiredStorageAbsent(self.db)
        self.provider.assert_not_called()

    def test_invalid_payloads_never_write(self):
        for value in ({"assessment_id": True}, {"assessment_id": 0}, {"assessment_id": 999},
                      {"expected_review_id": True}, {"expected_review_id": 0},
                      {"verdict": "scam"}, {"verdict": []}, {"reviewer": " "},
                      {"reviewer": "x" * 101}, {"note": "x" * 2001}, {"note": None}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.save(**value)
        with self.assertRaises(ValueError):
            ai_reviews.save({"assessment_id": self.assessment, "verdict": "correct"})
        self.assertEqual(self.db.execute("SELECT count(*) FROM ai_reviews").fetchone()[0], 0)

    def test_unchanged_review_does_not_append_history_but_note_changes_do(self):
        first=self.save(reviewer='An',note='Đã xem nguồn.')
        same=self.save(reviewer=' An ',note=' Đã xem nguồn. ',expected_review_id=first['human_review']['id'])
        self.assertEqual(same['human_review'],first['human_review'])
        self.assertEqual(len(same['review_history']),1)
        changed=self.save(reviewer='An',note='Đã bổ sung nguồn.',expected_review_id=first['human_review']['id'])
        self.assertEqual(len(changed['review_history']),2)
        self.assertNotEqual(changed['human_review']['id'],first['human_review']['id'])
        with self.assertRaises(ai_reviews.ReviewConflict):
            self.save(expected_review_id=first['human_review']['id'])

    def test_needs_evidence_is_explicit_and_distinct_from_unreviewed(self):
        before=self.db.execute('SELECT * FROM groq_assessments').fetchall()
        saved=self.save(verdict='needs_evidence')
        self.assertEqual(saved['human_review']['verdict'],'needs_evidence')
        restored=service.history(self.post)['items'][0]
        self.assertEqual(restored['human_review'],saved['human_review'])
        cleared=self.save(verdict='pending',expected_review_id=saved['human_review']['id'])
        self.assertEqual([item['verdict'] for item in cleared['review_history']],['pending','needs_evidence'])
        self.assertEqual(self.db.execute('SELECT * FROM groq_assessments').fetchall(),before)
        self.provider.assert_not_called()

    def test_v13_migration_preserves_old_reviews_and_adds_needs_evidence(self):
        storage.save_post(self.db,{'post_id':'migration-comment','text':'Nội dung giữ nguyên.',
                                  'top_comments':[{'comment_id':'root','text':'Bình luận giữ nguyên.'}]})
        self.save(reviewer='Người duyệt cũ',note='Giữ nguyên ghi chú.')
        rows=self.db.execute('SELECT * FROM ai_reviews').fetchall()
        original={t:self.db.execute('SELECT * FROM '+t+' ORDER BY id').fetchall()
                  for t in ('posts','comments','media','groq_assessments')}
        sql=self.db.execute("SELECT sql FROM sqlite_master WHERE name='ai_reviews'").fetchone()[0]
        with self.db:
            self.db.execute('ALTER TABLE ai_reviews RENAME TO review_seed')
            self.db.execute(sql.replace("'needs_evidence',",''))
            self.db.execute('INSERT INTO ai_reviews SELECT * FROM review_seed')
            self.db.execute('DROP TABLE review_seed')
            self.db.execute('CREATE INDEX idx_ai_reviews_assessment ON ai_reviews(assessment_id,id DESC)')
            self.db.execute('PRAGMA user_version=13')
        upgraded=storage.init_db();self.addCleanup(upgraded.close)
        self.assertEqual(upgraded.execute('SELECT * FROM ai_reviews').fetchall(),rows)
        for table,values in original.items():
            self.assertEqual(upgraded.execute('SELECT * FROM '+table+' ORDER BY id').fetchall(),values,table)
        self.assertEqual(upgraded.execute('PRAGMA foreign_key_check').fetchall(),[])
        backup,=self.data.glob(f'posts.before-v{SCHEMA_VERSION}-*.db')
        with closing(sqlite3.connect(backup)) as old:
            self.assertEqual(old.execute('PRAGMA user_version').fetchone()[0],13)
            self.assertEqual(old.execute('SELECT * FROM ai_reviews').fetchall(),rows)
        self.save(verdict='needs_evidence',expected_review_id=rows[0][0])

    def test_stale_and_superseded_results_cannot_be_reviewed(self):
        first = self.save()
        assessment(self.db, self.post, "uncertain")
        with self.assertRaises(ai_reviews.ReviewConflict):
            self.save(expected_review_id=first["human_review"]["id"])
        newest, old = service.history(self.post)["items"]
        self.assertTrue(newest["can_review"])
        self.assertIsNone(newest["human_review"])
        self.assertFalse(old["can_review"])
        self.assertEqual(old["human_review"], first["human_review"])
        storage.save_post(self.db, {"post_id": "reviewed", "text": TEXT + " Nội dung mới."})
        with self.assertRaises(ai_reviews.ReviewConflict):
            self.save(assessment_id=newest["id"])
        self.assertTrue(all(item["stale"] and not item["can_review"] for item in service.history(self.post)["items"]))

    def test_concurrent_tabs_cannot_silently_overwrite_confirmation(self):
        def attempt(verdict):
            try:
                return self.save(verdict=verdict)["human_review"]["verdict"]
            except ai_reviews.ReviewConflict:
                return "conflict"
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(attempt, ("correct", "incorrect")))
        self.assertEqual(outcomes.count("conflict"), 1)
        self.assertEqual(self.db.execute("SELECT count(*) FROM ai_reviews").fetchone()[0], 1)

    def test_local_api_works_without_key_during_ai_queue_and_reports_conflict(self):
        with patch.object(ai.batch.QUEUE, "active", return_value=True), patch.object(config, "load", side_effect=AssertionError("No key needed")):
            body = {"assessment_id": self.assessment, "expected_review_id": None, "verdict": "incorrect"}
            result, status = ai.handle_post(ai.PREFIX + "review", body)
            self.assertEqual(status, 200)
            self.assertEqual(result["human_review"]["verdict"], "incorrect")
            conflict, status = ai.handle_post(ai.PREFIX + "review", body)
            self.assertEqual((status, conflict["code"]), (409, "review_conflict"))
        self.provider.assert_not_called()

    def test_cached_responses_read_current_confirmation_and_do_not_inherit_on_reanalysis(self):
        with patch.object(config, "load", return_value={**config.DEFAULTS, "api_key": KEY}):
            self.provider.side_effect = fake_response
            fresh = service.analyze({"post_id": self.post})
            saved = self.save(assessment_id=fresh["id"], verdict="incorrect")
            cached = service.analyze({"post_id": self.post})
            self.assertTrue(cached["cached"])
            self.assertEqual(cached["human_review"], saved["human_review"])
            self.assertEqual(self.provider.call_count, 1)
            newer = service.analyze({"post_id": self.post, "force": True}, model="another-model")
            self.assertIsNone(newer["human_review"])
            old_cached = service.analyze({"post_id": self.post})
            self.assertFalse(old_cached["can_review"])
            self.assertEqual(old_cached["human_review"], saved["human_review"])
            pasted = service.analyze({"text": TEXT})
            self.assertNotIn("can_review", pasted)

    def test_v8_migration_backup_and_export_preserve_data(self):
        original = self.db.execute("SELECT * FROM groq_assessments").fetchall()
        with self.db:
            self.db.execute("DROP TABLE ai_reviews")
            self.db.execute("PRAGMA user_version=8")
        upgraded = storage.init_db()
        self.addCleanup(upgraded.close)
        self.assertEqual(upgraded.execute("PRAGMA user_version").fetchone()[0], SCHEMA_VERSION)
        self.assertEqual(upgraded.execute("SELECT * FROM groq_assessments").fetchall(), original)
        backup, = self.data.glob(f"posts.before-v{SCHEMA_VERSION}-*.db")
        with closing(sqlite3.connect(backup)) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 8)
            self.assertEqual(db.execute("SELECT * FROM groq_assessments").fetchall(), original)
        self.save()
        self.assertTrue(storage.export_jsonl(upgraded))
        exported = [json.loads(line) for line in (self.data / "ai_reviews.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(exported[0]["verdict"], "correct")
        with upgraded:
            upgraded.execute("DELETE FROM groq_assessments WHERE id=?", (self.assessment,))
        self.assertEqual(upgraded.execute("SELECT count(*) FROM ai_reviews").fetchone()[0], 0)
