"""Bình luận cùng định danh được giảm trọng số, các bình luận khác giữ vai trò ngữ cảnh."""
import json
import unittest

from fb_scraper.analysis import pipeline, store
from fb_scraper.analysis.author_comments import account_identity
from fb_scraper.storage import database as storage
from tests.persistence_fixtures import PersistenceFixture


MAIN = "Tuyển CTV làm nhiệm vụ online."
PAYMENT = "Nạp tiền để làm nhiệm vụ nhận hoa hồng. Liên hệ Zalo 0912345678."


class AuthorCommentTests(PersistenceFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.db = storage.init_db()
        self.addCleanup(self.db.close)

    def save(self, author_url, commenter_url, *, text=PAYMENT, media=None):
        storage.save_post(self.db, {"post_id": "p", "text": MAIN, "author": "Cùng tên", "author_url": author_url,
            "top_comments": [{"comment_id": "c", "author": "Cùng tên", "author_url": commenter_url,
                              "text": text, "media": media or []}]})
        pipeline.run_analysis(self.db)
        row = self.db.execute("SELECT risk_score,evidence,input_snapshot FROM current_risk_assessments").fetchone()
        return row[0], json.loads(row[1]), json.loads(row[2])

    def test_group_member_and_numeric_profile_are_the_same_account(self):
        score, matches, snapshot = self.save("https://www.facebook.com/groups/100/user/42/",
                                             "https://www.facebook.com/profile.php?id=42&ref=comment")
        self.assertGreaterEqual(score, 25)
        counted = [item for item in matches if item["group"] == "payment_request" and item["counted"]]
        self.assertEqual(counted[0]["source_multiplier"], .7)
        evidence = counted[0]["evidence"][0]
        self.assertEqual(evidence["source"], "author_comment")
        self.assertEqual(evidence["comment_id"], self.db.execute("SELECT id FROM comments").fetchone()[0])
        self.assertEqual(snapshot["author_comments"][0]["identity_basis"], "facebook_account_url")

    def test_same_display_name_and_different_accounts_do_not_contribute(self):
        score, matches, snapshot = self.save("https://www.facebook.com/profile.php?id=42",
                                             "https://www.facebook.com/profile.php?id=43")
        self.assertEqual(score, 8)
        self.assertEqual(snapshot["author_comments"], [])
        self.assertFalse(any(item["group"] == "payment_request" for item in matches))

    def test_missing_urls_do_not_use_name_based_author_hash(self):
        score, _, snapshot = self.save("", None)
        self.assertEqual(score, 8)
        self.assertEqual(snapshot["features"]["author_comment_count"], 0)

    def test_matching_vanity_urls_and_comment_ocr_are_supported(self):
        score, matches, _ = self.save("https://www.facebook.com/Example.Page?ref=post",
            "https://m.facebook.com/example.page", text="", media=[{"media_type": "image", "ocr_text": PAYMENT}])
        self.assertGreaterEqual(score, 25)
        self.assertTrue(any(ev["source"] == "author_comment_ocr" for item in matches for ev in item["evidence"]))

    def test_new_verified_comment_reassesses_without_overwriting_history(self):
        storage.save_post(self.db, {"post_id": "p", "text": MAIN, "author_url": "https://www.facebook.com/42"})
        pipeline.run_analysis(self.db)
        self.save("https://www.facebook.com/42", "https://www.facebook.com/profile.php?id=42")
        self.assertEqual(self.db.execute("SELECT count(*) FROM risk_assessments").fetchone()[0], 2)
        self.assertEqual(pipeline.run_analysis(self.db)["analyzed"], 0)
        store.set_setting(self.db, "author_comment_factor", 0)
        self.assertEqual(pipeline.run_analysis(self.db)["analyzed"], 1)
        self.assertEqual(self.db.execute("SELECT risk_score FROM current_risk_assessments").fetchone()[0], 8)

    def test_invalid_or_non_account_urls_and_anonymous_names_are_rejected(self):
        for url in ("https://example.com/alice", "https://www.facebook.com/photo.php?fbid=42",
                    "https://www.facebook.com/me", "https://[", "https://www.facebook.com/profile.php?id=abc"):
            self.assertIsNone(account_identity(url), url)
        self.assertIsNone(account_identity("https://www.facebook.com/42", "Anonymous participant"))

    def test_custom_weights_and_switches_survive_default_rule_upgrade(self):
        store.ensure_defaults(self.db)
        store.update_rule(self.db, "X01", weight=19)
        store.update_rule(self.db, "J04", enabled=False)
        store.ensure_defaults(self.db)
        rules = {item["rule_id"]: item for item in store.load_rules(self.db, enabled_only=False)}
        self.assertEqual(rules["X01"]["weight"], 19)
        self.assertFalse(rules["J04"]["enabled"])
        self.assertEqual(rules["J04"]["group"], "payment_request")
        self.assertIn("X02", rules)
