"""Kiểm tra phân loại nguồn, HTTP và dữ liệu mà giao diện sử dụng."""
import http.client
import json
import threading
import unittest
from urllib.parse import parse_qs, urlparse
from unittest.mock import patch

from fb_scraper.web.server import AppServer
from fb_scraper.web.collection.sources import RunRequest, build_plan
from fb_scraper.storage import database as storage
from tests.persistence_fixtures import PersistenceFixture


class FakeJobs:
    def __init__(self):
        self.configs = []
        self.current = None

    def snapshot(self):
        return {"current": self.current, "history": [self.current] if self.current else []}

    def start(self, config):
        if self.current and self.current["status"] == "running":
            raise RuntimeError("Đang có một lượt chạy.")
        self.configs.append(config)
        self.current = {"id": "test-job", "status": "running", "action": config.get("action", "collect"),
                        "analysis_mode": config.get("analysis_mode", "none"),
                        "completed": 0, "total": len(config.get("plan", [])), "label": "Nguồn thử nghiệm",
                        "logs": ["Nhật ký thử nghiệm"], "started_at": "2026-11-18T00:00:00Z"}
        return "test-job"

    def stop(self):
        if self.current:
            self.current["status"] = "cancelled"
            return True
        return False

    def close(self):
        pass


class SourcePlanTests(unittest.TestCase):
    def test_mixed_sources_and_canonical_duplicates(self):
        plan = build_plan(RunRequest(sources="việc làm\nhttps://www.facebook.com/zuck?ref=x\n"
                                 "https://www.facebook.com/groups/123\nhttps://www.facebook.com/zuck"))
        self.assertEqual([source["kind"] for source in plan], ["keyword", "profile", "group"])
        self.assertEqual(plan[1]["value"], "https://www.facebook.com/zuck")

    def test_page_uses_profile_collector_and_bare_facebook_url_is_accepted(self):
        plan = build_plan(RunRequest(sources="www.facebook.com/page.example", mode="page"))
        self.assertEqual((plan[0]["mode"], plan[0]["kind"]), ("page", "profile"))

    def test_rejects_foreign_urls_navigation_wrong_kind_and_blank(self):
        for sources, mode in [("https://example.org", "auto"), ("https://www.facebook.com/search/posts?q=x", "auto"),
                              ("https://www.facebook.com/name", "group"), ("   ", "auto"),
                              ("https://www.facebook.com/name", "keyword")]:
            with self.subTest(sources=sources, mode=mode), self.assertRaises(ValueError):
                build_plan(RunRequest(sources=sources, mode=mode))

    def test_limits_and_no_shell_fields(self):
        for kwargs in ({"max_posts": 0}, {"max_posts": "20"}, {"max_comments": -1}, {"command": "anything"}):
            with self.assertRaises(ValueError):
                RunRequest(sources="test", **kwargs)
        for model in ("invalid model", "", ["auto"], "http://localhost:31415/v1?private=key"):
            with self.assertRaises(ValueError):
                RunRequest(sources="test", analysis_mode="ai", ai_model=model)
        self.assertEqual(RunRequest(sources="test", analysis_mode="ai", ai_model="auto:scam-deep").ai_model, "auto:scam-deep")
        with self.assertRaises(ValueError):
            build_plan(RunRequest(sources="\n".join(str(index) for index in range(51))))


class WebHTTPTests(PersistenceFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.jobs = FakeJobs()
        self.enterContext(patch.object(AppServer, "browser_ready", return_value=False))
        self.server = AppServer(("127.0.0.1", 0), self.jobs)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def request(self, path, payload=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        self.addCleanup(connection.close)
        request_headers = {"Content-Type": "application/json", "X-Scraper-Token": self.server.token}
        request_headers.update(headers or {})
        connection.request("POST" if payload is not None else "GET", path,
                           json.dumps(payload) if payload is not None else None, request_headers)
        response = connection.getresponse()
        return response.status, response.read()

    def test_initial_empty_state_and_static_assets(self):
        status, body = self.request("/api/state")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["stats"]["posts"], 0)
        self.assertFalse(storage.DB_PATH.exists())
        for path in ("/", "/posts", "/history", "/material.css", "/components.css", "/workspaces.css", "/app.js", "/comments.js",
                     "/workspace.js", "/posts.js", "/post-detail.js", "/history.js", "/favicon.svg"):
            self.assertEqual(self.request(path)[0], 200)
        self.assertEqual(json.loads(self.request('/api/analysis/runs')[1]), {'runs': []})
        self.assertFalse(storage.DB_PATH.exists())
        self.assertEqual(self.request("/../.env")[0], 404)

    def test_legacy_analysis_links_redirect_to_the_owning_module_and_keep_filters(self):
        cases = [("/reports", "/dashboard"), ("/analysis", "/analysis/ai"), ("/analysis/overview", "/dashboard"),
                 ("/analysis/results", "/posts"), ("/analysis/review", "/posts"),
                 ("/analysis/runs", "/history"), ("/analysis/tools", "/analysis/ai"),
                 ("/analysis/keywords", "/collect/keywords"),
                 ("/analysis/sources", "/collect/sources"), ("/analysis/import", "/posts/import")]
        for old, new in cases:
            with self.subTest(path=old):
                connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
                try:
                    connection.request("GET", old + "?level=uncertain&ids=1,2&post=17&period=all&origin=kw%3Atest")
                    response = connection.getresponse()
                    self.assertEqual(response.status, 302)
                    target = urlparse(response.getheader("Location"))
                    response.read()
                    self.assertEqual(target.path, new)
                    params = parse_qs(target.query)
                    self.assertEqual(params["origin"], ["kw:test"])
                    self.assertEqual(params["level"], ["uncertain"])
                    self.assertEqual(params["ids"], ["1,2"])
                    if new == "/posts":
                        self.assertEqual(params["post_id"], ["17"])
                        self.assertNotIn("post", params)
                finally:
                    connection.close()
        self.assertFalse(storage.DB_PATH.exists())

    def test_preparation_pages_belong_to_collection_or_posts(self):
        for path, module in (("/collect/keywords", "collect"), ("/collect/sources", "collect"),
                             ("/posts/import", "posts")):
            with self.subTest(path=path):
                status, body = self.request(path)
                self.assertEqual(status, 200)
                self.assertIn(f'data-module="{module}"'.encode(), body)
                self.assertNotIn(b'id="post-dialog"', body)

    def test_start_routes_mixed_sources_and_serializes_runs(self):
        payload = {"analysis_mode": "none", "sources": "Python\nhttps://www.facebook.com/groups/123", "max_posts": 3, "max_comments": 2}
        self.assertEqual(self.request("/api/run", payload)[0], 202)
        self.assertEqual([source["kind"] for source in self.jobs.configs[0]["plan"]], ["keyword", "group"])
        self.assertEqual(self.request("/api/run", payload)[0], 409)
        self.assertEqual(self.request("/api/stop", {})[0], 200)
        self.assertEqual(self.jobs.current["status"], "cancelled")

    def test_all_comments_flag_is_validated_and_forwarded_to_worker(self):
        for value in ("true", 1, None):
            self.assertEqual(self.request("/api/run", {"sources":"test", "analysis_mode":"none", "all_comments":value})[0], 400)
        self.assertEqual(self.jobs.configs, [])
        status, _ = self.request("/api/run", {"sources":"test", "analysis_mode":"none", "max_comments":0, "all_comments":True})
        self.assertEqual(status, 202)
        self.assertTrue(self.jobs.configs[0]["options"]["all_comments"])


    def test_media_route_serves_saved_images_and_rejects_outside_paths(self):
        db = storage.init_db()
        self.addCleanup(db.close)
        image = storage.IMG_DIR / "test.png"
        image.write_bytes(b"saved image bytes")
        storage.save_post(db, {"post_id":"p","image_files":[str(image)]})
        identity = db.execute("SELECT id FROM media").fetchone()[0]
        self.assertEqual(self.request(f"/api/media/{identity}"), (200,b"saved image bytes"))
        secret = self.data / "private.png"
        secret.write_bytes(b"private")
        with db:
            db.execute("UPDATE media SET file_path=? WHERE id=?", (str(secret),identity))
        self.assertEqual(self.request(f"/api/media/{identity}")[0],404)
        self.assertEqual(self.request("/api/media/999999")[0],404)
        self.assertEqual(self.request("/api/media/invalid")[0],400)

    def test_csrf_host_and_validation_reject_before_start(self):
        payload = {"sources": "test"}
        for headers in ({"X-Scraper-Token": "wrong"}, {"Origin": "https://evil.example"}, {"Host": "evil.example"}):
            self.assertEqual(self.request("/api/run", payload, headers)[0], 403)
        self.assertEqual(self.request("/api/run", {"sources": "https://example.org"})[0], 400)
        self.assertEqual(self.request("/api/run", {"sources": "test", "max_posts": -1})[0], 400)
        self.assertEqual(self.jobs.configs, [])

    def test_posts_details_export_and_unicode_search(self):
        db = storage.init_db()
        self.addCleanup(db.close)
        storage.save_post(db, {"post_id": "1", "author": "Người Viết", "text": "TUYỂN DỤNG",
                              "images": ["image"], "top_comments": [
                                  {"comment_id": "10", "text": "Root", "is_reply": False},
                                  {"comment_id": "11", "parent_comment_id": "10", "text": "Reply"}]})
        status, body = self.request("/api/posts?q=tuy%E1%BB%83n")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["total"], 1)
        self.assertEqual(json.loads(self.request("/api/posts/1")[1])["top_comments"][1]["parent_comment_id"], "10")
        self.assertEqual(json.loads(self.request("/api/export")[1])["post_key"], "1")
        self.assertEqual(json.loads(self.request("/api/state")[1])["stats"], {"posts": 1, "comments": 2, "images": 1})
        self.assertEqual(self.request("/api/posts/missing")[0], 404)

    def test_combined_post_filters_apply_before_pagination_and_detail_has_risk(self):
        db = storage.init_db()
        self.addCleanup(db.close)
        for key, source, content in [("a", "nguồn A", "Tuyển cộng tác viên nạp tiền trước để nhận việc"),
                                     ("b", "nguồn B", "Bóng đá hôm nay"),
                                     ("c", "nguồn A", "Bóng đá cuối tuần")]:
            storage.save_post(db, {"post_id": key, "source_ref": "https://www.facebook.com/" + ("exampleA" if source == "nguồn A" else "exampleB"),
                                   "source_label": source, "text": content})
        all_posts = json.loads(self.request("/api/posts")[1])
        self.assertEqual(len(all_posts["sources"]), 2)
        item = next(row for row in all_posts["items"] if row["post_id"] == "c")
        source_id = item["source_id"]
        result = json.loads(self.request(f"/api/posts?source={source_id}&level=UNASSESSED&q=B%C3%B3ng&limit=1")[1])
        self.assertEqual([row["post_id"] for row in result["items"]], ["c"])
        self.assertEqual(result["total"], 1)
        self.assertEqual(json.loads(self.request("/api/posts/c")[1])["analysis_methods"], [])
        self.assertEqual(json.loads(self.request("/api/posts?level=UNASSESSED")[1])["total"], 3)
        for query in ("source=-1", "source=anything", "level=INVALID"):
            self.assertEqual(self.request(f"/api/posts?{query}")[0], 400)


if __name__ == "__main__":
    unittest.main()
