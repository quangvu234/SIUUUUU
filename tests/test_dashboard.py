"""Dashboard, phân bổ theo nguồn và bộ lọc khi chuyển sang duyệt bài."""
import unittest

from fb_scraper.storage import database as storage
from fb_scraper.web import analysis_api
from fb_scraper.web.dashboard import dashboard
from fb_scraper.web.dashboard_scope import Scope, timeline
from tests.persistence_fixtures import PersistenceFixture


class DashboardTests(PersistenceFixture, unittest.TestCase):
    def test_missing_database(self):
        r = dashboard({})
        self.assertEqual(sum(r["metrics"].values()), 0)
        self.assertEqual(len(r["timeline"]), 7)
        self.assertEqual(r["ranking"], [])
        with self.assertRaises(ValueError):
            dashboard({"period": ["custom"], "from": ["2026-12-01"], "to": ["2026-11-01"]})

    def test_scope_applies_once_per_post_and_matches_review(self):
        db = storage.init_db()
        self.addCleanup(db.close)
        with db:
            db.execute("INSERT INTO sources(id,source_type,source_label) VALUES(1,'group','A'),(2,'group','B')")
            db.execute("""INSERT INTO posts(id,post_key,source_id,collected_at) VALUES
                       (1,'a',1,'2026-11-30T17:00:00Z'),(2,'b',2,'2026-12-01T17:00:00Z')""")
            db.execute("""INSERT INTO crawl_runs(id,started_at,config,status) VALUES
                       (1,'2026-12-01','{}','completed'),
                       (2,'2026-12-01','{"plan":[{"kind":"keyword","value":"ABC"}]}','failed')""")
            db.execute("""INSERT INTO post_hits(run_id,post_id,source_id,found_at,discovery_key,keyword_snapshot)
                       VALUES(1,1,1,'2026-12-01','source:a',NULL),(1,1,NULL,'2026-12-01','kw:abc','ABC'),
                       (2,1,1,'2026-12-01','source:a',NULL)""")
            db.execute("""INSERT INTO risk_assessments(post_id,category,risk_score,risk_level,ruleset_hash,assessed_at)
                       VALUES(1,'OTHER',10,'LOW','a','2026-12-01'),(1,'OTHER',90,'HIGH','b','2026-12-02')""")
            db.execute("INSERT INTO comments(id,post_id,comment_key) VALUES(1,1,'a'),(2,1,'b'),(3,2,'c')")
            db.execute("""INSERT INTO media(post_id,comment_id,media_type,metadata) VALUES
                       (1,NULL,'image','{"ocr":{"status":"empty"}}'),(NULL,1,'gif','{"ocr":{"status":"error"}}'),
                       (NULL,1,'video','{}'),(2,NULL,'image','{}')""")
        params = {"period": ["custom"], "from": ["2026-12-01"], "to": ["2026-12-01"], "origin": ["kw:abc"]}
        r = dashboard(params)
        m = r["metrics"]
        self.assertEqual([m[k] for k in ("posts","comments","images","ocr","high","low","pending","runs","error_runs")],
                         [1,2,2,1,1,0,1,2,1])
        self.assertEqual([item["posts"] for item in r["ranking"]], [1,1])
        self.assertEqual(r["timeline"][0]["posts"], 1)
        review = analysis_api.list_posts(db, {**params, "level": ["FLAGGED"], "review": ["PENDING"]})
        self.assertEqual(review["total"], m["pending"])
        self.assertEqual(dashboard({**params, "origin": ["s:2"]})["metrics"]["posts"], 0)
        with db:
            db.execute("INSERT INTO labels(post_id,label,labeled_at) VALUES(1,'uncertain','2026-12-02')")
        self.assertEqual(dashboard(params)["metrics"]["pending"], 0)

    def test_long_range_keeps_empty_months_and_last_day(self):
        unit, points = timeline({"2025-01-01": 2, "2025-12-31": 3}, Scope("", "", ""))
        self.assertEqual((unit, len(points)), ("month", 12))
        self.assertEqual(sum(item["posts"] for item in points), 5)
        self.assertEqual(points[-1]["to"], "2025-12-31")
