"""Browser Use chỉ lưu nội dung quan sát được; test dùng agent giả, không gọi LLM."""
import asyncio
from contextlib import asynccontextmanager
import json
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from fb_scraper.browser_use import collector, config, extraction, runtime
from fb_scraper.common.models import CollectionOptions
from fb_scraper.storage import database as storage
from fb_scraper.storage.crawl_store import crawl_run
from tests.persistence_fixtures import PersistenceFixture

URL = "https://www.facebook.com/example/posts/123456789"
TEXT = "Tuyển cộng tác viên. Nạp tiền để nhận hoa hồng."
POST = {"url": URL, "text": TEXT, "author": "Tác giả thử"}
SNAPSHOT = {"url": URL, "text": "Tác giả thử\n" + TEXT, "labels": ["Công khai"], "images": []}


class BrowserUseValidationTests(unittest.TestCase):
    def test_dom_does_not_need_browser_use_or_api_key(self):
        with patch.object(config, "public", side_effect=AssertionError()), patch.object(config.config, "load", side_effect=AssertionError()):
            self.assertIsNone(config.validate_start("dom"))

    def test_wrong_package_missing_key_and_invalid_model_fail_before_crawl(self):
        with patch.object(config, "public", return_value={"ready": False}), self.assertRaises(ValueError):
            config.validate_start("browser_use")
        with patch.object(config, "public", return_value={"ready": True}), patch.object(config.config, "load", return_value={"api_key": ""}):
            with self.assertRaises(ValueError):
                config.validate_start("browser_use")
        with patch.object(config, "public", return_value={"ready": True}), patch.object(config.config, "load", return_value={"api_key": "fake-key"}):
            self.assertEqual(config.validate_start("browser_use"), "auto:browser-agent")
            self.assertEqual(config.validate_start("browser_use", "model-test"), "model-test")
            with self.assertRaises(ValueError):
                config.validate_start("browser_use", "not a model")

    def test_text_must_match_actual_public_permalink_and_cannot_be_invented(self):
        value = extraction.verify(POST, SNAPSHOT)
        self.assertEqual(value["post_id"], "123456789")
        self.assertEqual(value["text"], TEXT)
        for post, snapshot in [({**POST, "text": TEXT + " tự bịa"}, SNAPSHOT),
                               (POST, {**SNAPSHOT, "url": "https://www.facebook.com/search/posts?q=a"}),
                               (POST, {**SNAPSHOT, "url": "https://evil.example/posts/123456789"}),
                               (POST, {**SNAPSHOT, "labels": []}),
                               ({**POST, "author": "Người không có trên trang"}, SNAPSHOT)]:
            with self.subTest(post=post), self.assertRaises(ValueError):
                extraction.verify(post, snapshot)

    def test_only_observed_facebook_images_and_author_links_are_accepted(self):
        image = "https://scontent.example.fbcdn.net/image.jpg"
        bad = "http://127.0.0.1/private"
        value = extraction.verify({**POST, "images": [image, bad], "author_url": "https://www.facebook.com/fake"},
                                {**SNAPSHOT, "images": [image, bad]})
        self.assertEqual(value["images"], [image])
        self.assertEqual(value["author_url"], "")

    def test_public_group_must_match_source_even_without_public_icon(self):
        url = "https://www.facebook.com/groups/123/posts/456789"
        snapshot = {**SNAPSHOT, "url": url, "labels": []}
        self.assertTrue(extraction.verify({**POST, "url": url}, snapshot, public_group=True,
                                       source_url="https://www.facebook.com/groups/123"))
        with self.assertRaises(ValueError):
            extraction.verify({**POST, "url": url}, snapshot, public_group=True,
                            source_url="https://www.facebook.com/groups/999")

    def test_image_only_post_is_supported_but_empty_invented_post_is_rejected(self):
        image = "https://scontent.example.fbcdn.net/banner.jpg"
        self.assertEqual(extraction.verify({**POST, "text": "", "images": [image]},
            {**SNAPSHOT, "images": [image]})["images"], [image])
        with self.assertRaises(ValueError):
            extraction.verify({**POST, "text": ""}, SNAPSHOT)

    def test_profile_permalink_must_belong_to_requested_owner(self):
        self.assertTrue(extraction.verify(POST, SNAPSHOT, source_profile=True, source_url="https://www.facebook.com/example"))
        with self.assertRaises(ValueError):
            extraction.verify(POST, SNAPSHOT, source_profile=True, source_url="https://www.facebook.com/another")


class BrowserUsePipelineTests(PersistenceFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.db = storage.init_db()
        self.addCleanup(self.db.close)
        self.page = SimpleNamespace(close=AsyncMock())
        self.context = SimpleNamespace(new_page=AsyncMock(return_value=self.page))
        self.enterContext(patch("fb_scraper.posts.pipeline.scrape_top_comments", new=AsyncMock(return_value=[])))
        self.enterContext(patch("fb_scraper.posts.pipeline.read_images", new=AsyncMock()))
        self.options = CollectionOptions(max_posts=3, max_comments=0)

    async def test_browser_use_posts_share_storage_hits_and_duplicate_handling(self):
        async def agent(_source, _options, _model, _steps, accept, _emit, **_kw):
            await accept(extraction.verify(POST, SNAPSHOT))
            await accept(extraction.verify(POST, SNAPSHOT))
        with patch.object(runtime, "run", side_effect=agent), crawl_run(self.db, {"crawler": "browser_use"}) as run:
            stats = await collector.collect(self.context, self.db, {"kind": "keyword", "value": "việc làm"},
                self.options, set(), None, "auto:browser-agent", 10, lambda **_: None)
        self.assertEqual((stats["saved"], stats["existing"]), (1, 1))
        self.assertEqual(self.db.execute("SELECT count(*) FROM posts").fetchone()[0], 1)
        self.assertEqual(self.db.execute("SELECT count(*) FROM post_hits WHERE run_id=?", (run.id,)).fetchone()[0], 1)
        self.assertEqual(self.db.execute("SELECT keyword_snapshot FROM post_hits").fetchone()[0], "việc làm")
        self.context.new_page.assert_awaited_once()
        self.page.close.assert_awaited_once()

    async def test_all_comments_option_reaches_shared_comment_reader(self):
        self.options.all_comments = True

        async def agent(_source, _options, _model, _steps, accept, _emit, **_kw):
            await accept(extraction.verify(POST, SNAPSHOT))

        with patch.object(runtime, "run", side_effect=agent), \
             patch("fb_scraper.posts.pipeline.scrape_top_comments", new=AsyncMock(return_value=[])) as comments:
            await collector.collect(self.context, self.db, {"kind": "keyword", "value": "test"},
                self.options, set(), None, "test-model", 10, lambda **_: None)
        comments.assert_awaited_once_with(self.context, URL, None)
        self.assertTrue(storage.load_post(self.db, "123456789")["comments_requested_all"])

    async def test_cancel_preserves_already_saved_posts(self):
        async def agent(_source, _options, _model, _steps, accept, _emit, **_kw):
            await accept(extraction.verify(POST, SNAPSHOT))
            raise asyncio.CancelledError()
        with patch.object(runtime, "run", side_effect=agent), self.assertRaises(asyncio.CancelledError):
            with crawl_run(self.db, {"crawler": "browser_use"}):
                await collector.collect(self.context, self.db, {"kind": "keyword", "value": "test"},
                    self.options, set(), None, "test-model", 10, lambda **_: None)
        self.assertEqual(self.db.execute("SELECT count(*) FROM posts").fetchone()[0], 1)
        self.assertEqual(self.db.execute("SELECT status FROM crawl_runs").fetchone()[0], "cancelled")

    async def test_private_group_never_starts_agent(self):
        with patch.object(collector, "scrape_entity", new=AsyncMock(return_value={"privacy": "private"})), \
             patch.object(runtime, "run", new=AsyncMock()) as agent, self.assertRaises(ValueError):
            await collector.collect(self.context, self.db, {"kind": "group", "value": "https://www.facebook.com/groups/123"},
                self.options, set(), None, "test-model", 10, lambda **_: None)
        agent.assert_not_awaited()

    async def test_worker_routes_browser_use_then_runs_selected_analysis_and_saves_config(self):
        from fb_scraper.browser import connection
        from fb_scraper.web.collection import worker
        browser = AsyncMock()
        browser.__aenter__.return_value = self.context
        async def agent(_source, _options, _model, _steps, accept, _emit, **_kw):
            await accept(extraction.verify(POST, SNAPSHOT))
        with patch.object(connection, "browser_context", return_value=browser), \
             patch.object(runtime, "run", side_effect=agent) as called, \
             patch.object(worker, "watch_stop"), patch.object(worker, "emit"):
            code = await worker.collect({"plan": [{"kind": "keyword", "value": "test"}], "options": {"max_posts": 1},
                "crawler": "browser_use", "browser_use_model": "auto:browser-agent", "browser_use_max_steps": 10,
                "analysis_mode": "none"})
        self.assertEqual(code, 0)
        called.assert_awaited_once()
        self.assertEqual(called.call_args.args[2:4], ("auto:browser-agent", 10))
        self.assertRetiredStorageAbsent(self.db)
        self.assertEqual(self.db.execute("SELECT count(*) FROM groq_assessments").fetchone()[0], 0)
        saved = json.loads(self.db.execute("SELECT config FROM crawl_runs").fetchone()[0])
        self.assertEqual(saved["crawler"], "browser_use")
        self.assertEqual(saved["analysis_mode"], "none")


class BrowserUseRuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def test_agent_gateway_options_capture_and_external_browser_cleanup(self):
        actions, instances, saved = {}, {}, []
        page = SimpleNamespace(evaluate=AsyncMock(side_effect=lambda script: {**SNAPSHOT, 'ready': True}
            if script == runtime.READY_JS else SNAPSHOT), url=URL, goto=AsyncMock(), wait_for_selector=AsyncMock())
        browser = SimpleNamespace(get_current_page=AsyncMock(return_value=page), start=AsyncMock(), stop=AsyncMock())

        class Tools:
            def __init__(self, **kw):
                instances["tools"] = kw
                self.registry = SimpleNamespace(registry=SimpleNamespace(actions={"navigate": object()}))
            def action(self, _description, **_kwargs):
                def register(fn):
                    actions[fn.__name__] = fn
                    return fn
                return register

        class Agent:
            def __init__(self, **kw):
                instances["agent"] = kw
            async def run(self, **kw):
                instances["budget"] = kw
                result = await actions["capture_post"](extraction.ObservedPost(**POST))
                self_result.assertTrue(result.is_done)
                return SimpleNamespace(is_successful=lambda: True)
            async def close(self):
                instances["closed"] = True

        self_result = self
        class LLM:
            def __init__(self, **kw):
                instances["llm"] = kw
        def make_browser(**kw):
            instances["browser"] = kw
            return browser
        settings = {"api_key": "fake-test-key-only", "base_url": "http://127.0.0.1:31415/v1", "timeout": 30}
        async def accept(post):
            saved.append(post)
        @asynccontextmanager
        async def scoped(_context, **kwargs):
            from fb_scraper.browser_use.scope import Endpoint
            yield Endpoint("ws://127.0.0.1:9223/test-scope", AsyncMock(), page=page)
        with patch.object(runtime, "sdk", return_value=(Agent, make_browser, Tools, lambda **kw: SimpleNamespace(**kw), LLM)), \
             patch.object(runtime.config, "load", return_value=settings), patch.object(runtime, "connection", new=scoped):
            await runtime.run({"url": URL}, CollectionOptions(max_posts=1), "auto:browser-agent", 5, accept, lambda **_: None, context=object())
        self.assertEqual(len(saved), 1)
        self.assertEqual(instances["llm"]["base_url"], settings["base_url"])
        self.assertEqual(instances["llm"]["max_retries"], 0)
        self.assertFalse(instances["agent"]["use_judge"])
        self.assertFalse(instances["agent"]["use_vision"])
        self.assertTrue(instances["browser"]["keep_alive"])
        self.assertFalse(instances["browser"]["use_cloud"])
        self.assertIn("evaluate", instances["tools"]["exclude_actions"])
        self.assertTrue(instances["closed"])
        browser.stop.assert_awaited_once()
