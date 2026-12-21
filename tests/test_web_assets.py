"""Duyệt đồ thị tài nguyên qua HTTP để bắt URL/import hỏng sau khi chuyển file."""
from html.parser import HTMLParser
import http.client
import re
import threading
import unittest
from urllib.parse import urljoin

from fb_scraper.web.analysis_pages import PAGES, URLS
from fb_scraper.web.assets import ASSETS, STATIC
from fb_scraper.web.server import AppServer
from tests.test_web import FakeJobs


class Resources(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = []

    def handle_starttag(self, tag, attributes):
        attributes = dict(attributes)
        if tag == "script" and attributes.get("src"):
            self.urls.append(attributes["src"])
        if tag == "link" and attributes.get("rel") in {"stylesheet", "icon"}:
            self.urls.append(attributes["href"])


class WebAssetsTests(unittest.TestCase):
    def test_all_pages_and_transitive_module_imports_resolve_without_missing_assets(self):
        server = AppServer(("127.0.0.1", 0), FakeJobs())
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        pending = ["/", "/posts", "/history", "/dashboard", "/posts/detail", "/settings", "/ai-config", *(URLS[key] for key in PAGES)]
        seen = set()
        while pending:
            path = pending.pop()
            if path in seen:
                continue
            seen.add(path)
            connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
            try:
                connection.request("GET", path)
                response = connection.getresponse()
                text = response.read().decode("utf-8")
                self.assertEqual(response.status, 200, path)
                mime = response.getheader("Content-Type")
            finally:
                connection.close()
            if mime.startswith("text/html"):
                parser = Resources()
                parser.feed(text)
                pending.extend(urljoin(path, url) for url in parser.urls)
            elif mime.startswith("text/javascript"):
                modules = re.findall(r"(?:\bfrom\s+|\bimport\s*\(\s*)['\"]([^'\"]+)['\"]", text)
                pending.extend(urljoin(path, module) for module in modules)
        self.assertLessEqual(set(ASSETS), seen, "A declared resource is unreachable from the UI")
        exposed = {path.resolve() for path, _mime in ASSETS.values()}
        self.assertEqual({p.resolve() for p in STATIC.rglob("*") if p.is_file() and p.suffix != ".pyc"},
                         {p for p in exposed if p.is_relative_to(STATIC.resolve())})
