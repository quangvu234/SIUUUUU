"""Migration v6 giữ dữ liệu/duyệt cũ và rollback khi chuyển đổi thất bại."""
import json
import sqlite3
import unittest
from unittest.mock import patch

from fb_scraper.analysis import pipeline
from fb_scraper.storage import database as storage
from fb_scraper.storage.schema import SCHEMA_VERSION
from tests.persistence_fixtures import PersistenceFixture

V6_RISK = """CREATE TABLE risk_assessments (
post_id INTEGER PRIMARY KEY REFERENCES posts(id),category TEXT NOT NULL,risk_score INTEGER NOT NULL,
risk_level TEXT NOT NULL,matched_rules TEXT NOT NULL,evidence TEXT NOT NULL,explanation TEXT NOT NULL,
context TEXT NOT NULL,review_status TEXT NOT NULL DEFAULT 'PENDING',reviewer_note TEXT,reviewed_at TEXT,
ruleset_hash TEXT NOT NULL,assessed_at TEXT NOT NULL)"""


class ResearchMigrationTests(PersistenceFixture, unittest.TestCase):
    def legacy(self):
        db = storage.init_db()
        storage.save_post(db, {"post_id": "old", "text": "Nạp tiền kích hoạt nhiệm vụ", "author": "Old author"})
        pipeline.run_analysis(db)
        cursor = db.execute("SELECT * FROM risk_assessments")
        record = dict(zip([col[0] for col in cursor.description], cursor.fetchone()))
        with db:
            db.execute("DROP VIEW current_risk_assessments")
            db.execute("DROP VIEW current_labels")
            db.execute("DROP TABLE risk_assessments")
            db.execute(V6_RISK)
            fields = ("post_id", "category", "risk_score", "risk_level", "matched_rules", "evidence", "explanation", "context", "ruleset_hash", "assessed_at")
            db.execute(f"INSERT INTO risk_assessments({','.join(fields)},review_status,reviewer_note) "
                       f"VALUES({','.join('?' for _ in fields)},'CONFIRMED_SCAM','legacy note')", tuple(record[key] for key in fields))
            db.execute("UPDATE posts SET author_key=NULL")
            db.execute("PRAGMA user_version=6")
        db.close()
        return record

    def test_migration_retains_assessment_and_moves_review_to_labels(self):
        old = self.legacy()
        db = storage.init_db()
        self.addCleanup(db.close)
        self.assertEqual(db.execute("SELECT post_id,risk_score,ruleset_hash FROM risk_assessments").fetchone(),
                         (old["post_id"], old["risk_score"], old["ruleset_hash"]))
        self.assertEqual(db.execute("SELECT label,note FROM labels").fetchone(), ("scam", "legacy note"))
        self.assertEqual(db.execute("SELECT review_status FROM current_risk_assessments").fetchone()[0], "CONFIRMED_SCAM")
        self.assertTrue(json.loads(db.execute("SELECT config_snapshot FROM risk_assessments").fetchone()[0])["legacy"])
        self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertTrue(list(self.data.glob(f"posts.before-v{SCHEMA_VERSION}-*.db")))

    def test_failed_migration_rolls_back_original_assessment_table(self):
        self.legacy()
        with patch("fb_scraper.common.identity.author_key", side_effect=RuntimeError("injected failure")):
            with self.assertRaisesRegex(RuntimeError, "injected"):
                storage.init_db()
        db = sqlite3.connect(storage.DB_PATH)
        self.addCleanup(db.close)
        self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 6)
        self.assertEqual(db.execute("SELECT review_status FROM risk_assessments").fetchone()[0], "CONFIRMED_SCAM")
        self.assertNotIn("id", [row[1] for row in db.execute("PRAGMA table_info(risk_assessments)")])
