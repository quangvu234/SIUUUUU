"""Browser checks for keyword management, keyboard access and adaptive layouts."""
import threading
import unittest
from unittest.mock import patch

from playwright.sync_api import sync_playwright, expect

from fb_scraper.analysis.store import ensure_defaults
from fb_scraper.browser.launcher import find_chrome
from fb_scraper.storage import database as storage
from fb_scraper.web.server import AppServer
from tests.persistence_fixtures import PersistenceFixture
from tests.test_web import FakeJobs


class MaterialUITests(PersistenceFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            executable = find_chrome()
        except RuntimeError as error:
            raise unittest.SkipTest(str(error))
        cls.playwright = sync_playwright().start()
        cls.addClassCleanup(cls.playwright.stop)
        cls.browser = cls.playwright.chromium.launch(executable_path=str(executable), headless=True)
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        super().setUp()
        self.db = storage.init_db()
        self.addCleanup(self.db.close)
        ensure_defaults(self.db)
        with self.db:
            for index in range(22):
                self.db.execute("INSERT INTO keywords(keyword,keyword_norm,category,origin,enabled,created_at) VALUES(?,?,'OTHER','user',1,'2026-12-19')",(f'kiểm chứng mẫu {index}',f'kiem chung mau {index}'))
        self.enterContext(patch.object(AppServer, 'browser_ready', return_value=False))
        self.server = AppServer(('127.0.0.1', 0), FakeJobs())
        self.server.daemon_threads = False
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.page = self.browser.new_page(viewport={'width': 1440, 'height': 1000})
        self.addCleanup(self.page.close)
        self.errors = []
        self.page.on('pageerror', lambda error: self.errors.append(str(error)))
        self.base = f'http://127.0.0.1:{self.server.server_port}'

    def test_keyword_search_pages_add_and_toggle(self):
        self.page.goto(self.base + '/collect/keywords')
        expect(self.page.locator('#keywords .kw')).to_have_count(10)
        self.page.locator('#keyword-next').click()
        expect(self.page.locator('#keyword-page')).to_contain_text('11–20')
        self.page.locator('#keyword-search').fill('không có từ khóa này')
        expect(self.page.locator('#keyword-results')).to_have_text('0 từ khóa phù hợp')
        expect(self.page.locator('#keyword-next')).to_be_disabled()
        self.page.locator('#keyword-form input').fill('từ khóa mới cho giao diện')
        self.page.locator('#keyword-form button').click()
        expect(self.page.locator('#keywords .kw')).to_have_count(1)
        expect(self.page.locator('#keywords')).to_contain_text('từ khóa mới cho giao diện')
        self.page.locator('#keyword-state').select_option('on')
        self.page.locator('#keywords input[type=checkbox]').uncheck()
        expect(self.page.locator('#keywords .kw')).to_have_count(0)
        self.page.locator('#keyword-state').select_option('off')
        expect(self.page.locator('#keywords .kw')).to_have_count(1)
        self.page.locator('#keyword-category').select_option('OTHER')
        expect(self.page.locator('#keywords .kw')).to_have_count(1)
        self.assertEqual(self.db.execute("SELECT enabled FROM keywords WHERE keyword=?",
                         ('từ khóa mới cho giao diện',)).fetchone()[0], 0)
        self.assertEqual(self.errors, [])


    def test_adaptive_navigation_and_sidebar_scroll_are_independent(self):
        for width,height in [(1366,768),(390,844),(320,568),(844,390)]:
            with self.subTest(size=(width,height)):
                self.page.set_viewport_size({'width':width,'height':height})
                self.page.goto(self.base+'/analysis/ai')
                expect(self.page.locator('#main-content')).to_be_attached()
                sidebar=self.page.locator('#app-sidebar')
                if width<=800:self.page.get_by_role('button',name='Mở điều hướng',exact=True).click()
                expect(sidebar.locator('a[href="/ai-config"]')).to_have_attribute('aria-current','page')
                self.assertTrue(self.page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
                before=self.page.evaluate('scrollY')
                sidebar.evaluate('e=>e.scrollTop=e.scrollHeight')
                self.assertEqual(self.page.evaluate('scrollY'),before)
                if width<=800:
                    self.page.keyboard.press('Escape')
                    self.assertTrue(sidebar.evaluate('e=>e.inert'))
                    expect(self.page.get_by_role('button',name='Mở điều hướng',exact=True)).to_be_focused()
        self.assertEqual(self.errors,[])

    def test_navigation_preserves_collapsed_rail_across_pages(self):
        self.page.goto(self.base+'/analysis/ai')
        self.page.get_by_role('button',name='Thu gọn điều hướng',exact=True).click()
        expect(self.page.locator('body')).to_have_class('nav-collapsed')
        self.page.locator('.sidebar a[href="/analysis/similar"]').click()
        expect(self.page.locator('#similar-results')).to_be_visible()
        expect(self.page.locator('body')).to_have_class('nav-collapsed')
        self.page.locator('.sidebar a[href="/ai-config"]').click()
        self.page.get_by_role('link',name='Mở công cụ phân tích',exact=True).click()
        expect(self.page.locator('#ai-connection')).to_be_attached()
        self.page.get_by_role('button',name='Thu gọn điều hướng',exact=True).click()
        self.page.reload()
        self.assertNotIn('nav-collapsed',self.page.locator('body').get_attribute('class') or '')
        self.assertEqual(self.errors,[])

    def test_keyboard_navigation_and_mobile_pages(self):
        self.page.goto(self.base+'/')
        self.page.keyboard.press('Tab');expect(self.page.locator('.skip-link')).to_be_focused()
        self.page.keyboard.press('Enter');expect(self.page.locator('#main-content')).to_be_focused()
        self.page.set_viewport_size({'width':390,'height':844})
        self.page.get_by_role('button',name='Mở điều hướng',exact=True).click()
        self.page.get_by_role('button',name='Chuyển sang giao diện tối',exact=True).click()
        expect(self.page.locator('html')).to_have_attribute('data-theme','dark')
        self.page.get_by_role('button',name='Chuyển sang giao diện sáng',exact=True).click()
        expect(self.page.locator('html')).to_have_attribute('data-theme','light')
        self.page.keyboard.press('Escape')
        expect(self.page.get_by_role('button',name='Mở điều hướng',exact=True)).to_be_focused()
        for path in ['/dashboard','/','/posts','/history','/analysis','/collect/keywords','/review','/settings','/posts/media']:
            self.page.goto(self.base+path)
            expect(self.page.locator('#main-content')).to_be_visible()
            self.assertTrue(self.page.evaluate('document.documentElement.scrollWidth<=innerWidth'),path)
        self.assertEqual(self.errors,[])
