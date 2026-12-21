"""Luồng chỉ AI: không còn điểm luật/duyệt tay, không gọi model khi đọc dữ liệu."""
import base64
import csv
import io
import json
import unittest
from unittest.mock import patch

from fb_scraper.analysis import cli, store
from fb_scraper.analysis.ai import client
from fb_scraper.storage import database as storage
from fb_scraper.storage.schema import create_tables
from fb_scraper.web import data
from fb_scraper.web.analysis_pages import PAGES, URLS, render_page
from fb_scraper.web.api import analysis
from fb_scraper.web.collection.analysis import validate_start
from fb_scraper.web.collection.sources import RunRequest
from fb_scraper.web.dashboard.service import dashboard
from tests.persistence_fixtures import PersistenceFixture
from tests.test_dashboard_ai import assessment
from tests.test_web import FakeJobs


class AIOnlyWorkflowTests(PersistenceFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.provider = self.enterContext(patch.object(
            client, "request", side_effect=AssertionError("No model calls")))

    def database(self):
        db = storage.init_db()
        self.addCleanup(db.close)
        return db

    def test_retired_endpoints_reject_without_creating_database_or_using_ai(self):
        for name in analysis.RETIRED:
            with self.subTest(name=name):
                path = "/api/analysis/" + name
                self.assertEqual(analysis.handle_get(path, {})[1], 404)
                self.assertEqual(analysis.handle_post(path, {"post_id": 1}, FakeJobs())[1], 404)
        self.assertFalse(storage.DB_PATH.exists())
        self.provider.assert_not_called()

    def test_keywords_seed_without_rules_and_do_not_reset_disabled_keywords(self):
        db = self.database()
        store.ensure_defaults(db)
        identity = store.list_keywords(db)[0]["id"]
        store.set_keyword_enabled(db, identity, False)
        store.ensure_defaults(db)
        self.assertFalse(db.execute("SELECT enabled FROM keywords WHERE id=?", (identity,)).fetchone()[0])
        self.assertGreater(len(store.list_keywords(db)), 0)
        self.assertRetiredStorageAbsent(db)

    def test_historical_rules_and_labels_are_archived_and_never_drive_ui_results(self):
        db = self.database()
        identity = storage.save_post(db, {"post_id": "legacy", "text": "Nội dung mẫu"})
        with db:
            create_tables(db)
            db.execute("""INSERT INTO risk_assessments(post_id,category,risk_score,risk_level,ruleset_hash,assessed_at)
                VALUES(?,'OTHER',99,'HIGH','old','2026-12-01')""", (identity,))
            db.execute("INSERT INTO labels(post_id,label,labeled_at) VALUES(?,'legit','2026-12-01')", (identity,))
            db.execute('PRAGMA user_version=14')
        upgraded=storage.init_db();upgraded.close()
        self.assertRetiredStorageAbsent(db)
        report = dashboard({"period": ["all"]})
        self.assertEqual((report["metrics"]["ai_analyzed"], report["metrics"]["flagged"]), (0, 0))
        self.assertEqual(data.get_post("legacy")["analysis_methods"], [])
        self.assertNotIn("risk", data.get_post("legacy"))
        assessment(db, identity)
        before = db.total_changes
        report = dashboard({"period": ["all"]})
        self.assertEqual(report["metrics"]["flagged"], 1)
        self.assertEqual(report["alerts"][0]["warning_methods"], ["ai"])
        self.assertEqual(db.total_changes, before)
        self.assertRetiredStorageAbsent(db)
        self.provider.assert_not_called()

    def test_import_preserves_original_metadata_without_analyzing_or_creating_labels(self):
        self.database()
        rows = [{"post_id": "imported", "text": "Nội dung nhập", "label": "scam"}]
        payload = {"file_name": "sample.json", "data_base64": base64.b64encode(
            json.dumps(rows).encode()).decode()}
        result, status = analysis.handle_post("/api/analysis/import", payload, FakeJobs())
        self.assertEqual((status, result["inserted"]), (200, 1))
        with data.database() as db:
            self.assertEqual(json.loads(db.execute("SELECT metadata FROM posts").fetchone()[0])["label"], 1)
            self.assertRetiredStorageAbsent(db)
            self.assertEqual(db.execute('SELECT count(*) FROM groq_assessments').fetchone()[0],0)
        self.provider.assert_not_called()

    def test_ai_filtering_precedes_pagination_and_marks_changed_content_as_stale(self):
        db = self.database()
        identities = [storage.save_post(db, {"post_id": str(n), "text": "Nội dung"}) for n in range(4)]
        assessment(db, identities[0], "needs_verification")
        assessment(db, identities[1], "no_claims")
        assessment(db, identities[2], "insufficient_data")
        self.assertEqual(data.list_posts(level="needs_verification", limit=1)["total"], 1)
        self.assertEqual(data.list_posts(level="UNASSESSED")["total"], 1)
        only = data.list_posts(scope={"ids": [str(identities[1])]})
        self.assertEqual([item["id"] for item in only["items"]], [identities[1]])
        storage.save_post(db, {"post_id": "0", "text": "Nội dung đã đổi"})
        self.assertEqual(data.list_posts(level="needs_verification")["total"], 0)
        self.assertEqual(data.list_posts(level="stale")["total"], 1)
        self.assertTrue(data.get_post("0")["analysis_methods"][0]["stale"])
        self.assertEqual(dashboard({"period": ["all"]})["alerts"], [])

    def test_analysis_detail_resolves_internal_id_to_original_post_key(self):
        db = self.database()
        identity = storage.save_post(db, {"post_id": "facebook:original-key", "text": "Đúng bài"})
        item, status = analysis.handle_get("/api/analysis/posts/" + str(identity), {})
        self.assertEqual(status, 200)
        self.assertEqual(item["post_key"], "facebook:original-key")

    def test_actor_counts_and_csv_are_from_current_ai_results_only(self):
        db = self.database()
        first = storage.save_post(db, {"post_id": "a", "text": "Mẫu", "author": "A",
            "source_ref": "https://www.facebook.com/source", "author_url": "https://www.facebook.com/author"})
        second = storage.save_post(db, {"post_id": "b", "text": "Mẫu", "author": "A",
            "source_ref": "https://www.facebook.com/source", "author_url": "https://www.facebook.com/author"})
        assessment(db, first)
        assessment(db, second, "no_claims")
        self.assertEqual(analysis.handle_get("/api/analysis/actors", {})[1], 404)
        self.assertEqual(analysis.handle_get("/api/analysis/entities", {})[1], 404)
        body, mime = analysis.handle_get("/api/analysis/export", {})
        self.assertEqual(mime, "text/csv")
        rows = list(csv.DictReader(io.StringIO(body.decode("utf-8-sig"))))
        self.assertEqual({row["ai_label"] for row in rows}, {"needs_verification", "no_claims"})
        self.assertFalse(any("score" in name for name in rows[0]))
        self.provider.assert_not_called()

    def test_only_ai_or_collect_only_modes_are_supported(self):
        self.assertEqual(validate_start("none", None), None)
        self.assertEqual(RunRequest(sources="test").analysis_mode, "ai")
        for mode in ("rules", "both", "manual"):
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                RunRequest(sources="test", analysis_mode=mode)
            with self.assertRaises(ValueError):
                validate_start(mode, None)

    def test_retired_cli_and_pages_are_unavailable(self):
        for command in ("run", "rules", "settings", "review", "label", "labels", "expand"):
            with patch("sys.stderr", new=io.StringIO()), self.assertRaises(SystemExit):
                cli.build_parser().parse_args([command])
        for name in ("rules", "settings", "check", "expansion", "review"):
            self.assertIsNone(render_page("/analysis/" + name))
        for name in PAGES:
            body = render_page(URLS[name]).decode()
            for control in ('id="run-analysis"', 'id="review-form"', 'id="settings-form"', 'id="rules-table"'):
                self.assertNotIn(control, body)
