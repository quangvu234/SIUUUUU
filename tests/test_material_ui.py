"""Browser checks for keyword management, keyboard access and adaptive layouts."""
import threading
import unittest
from unittest.mock import patch

from playwright.sync_api import sync_playwright, expect

from fb_scraper.analysis.pipeline import run_analysis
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
        run_analysis(self.db)
        self.enterContext(patch.object(AppServer, 'browser_ready', return_value=False))
        self.server = AppServer(('127.0.0.1', 0), FakeJobs())
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.page = self.browser.new_page(viewport={'width': 1440, 'height': 1000})
        self.addCleanup(self.page.close)
        self.errors = []
        self.page.on('pageerror', lambda error: self.errors.append(str(error)))
        self.base = f'http://127.0.0.1:{self.server.server_port}'

    def test_keyword_search_pages_add_and_toggle(self):
        self.page.goto(self.base + '/analysis/keywords')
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
        self.page.locator('#keyword-category').select_option('INVESTMENT')
        expect(self.page.locator('#keywords .kw')).to_have_count(0)
        self.assertEqual(self.db.execute("SELECT enabled FROM keywords WHERE keyword=?",
                         ('từ khóa mới cho giao diện',)).fetchone()[0], 0)
        self.assertEqual(self.errors, [])

    def test_settings_preview_and_advanced_controls(self):
        self.page.goto(self.base + '/analysis/settings')
        expect(self.page.locator('input[name=medium]')).to_have_value('25')
        expect(self.page.locator('input[name=author_comment_factor]')).not_to_be_visible()
        self.page.locator('input[name=medium]').fill('35')
        self.page.locator('input[name=high]').fill('70')
        expect(self.page.locator('#risk-ranges .medium')).to_have_text('Trung bình: 35–69')
        self.page.locator('.settings-advanced summary').click()
        expect(self.page.locator('input[name=author_comment_factor]')).to_be_visible()
        expect(self.page.locator('#evaluation')).to_contain_text('Chưa đủ dữ liệu đánh giá')
        expect(self.page.locator('#evaluation a')).to_have_attribute('href', '/analysis/review')
        self.page.locator('input[name=medium]').fill('105')
        self.page.locator('#settings-form').evaluate('(form)=>form.reportValidity()')
        expect(self.page.locator('input[name=medium]')).to_have_attribute('aria-invalid', 'true')
        self.assertEqual(self.errors, [])

    def test_analysis_menu_expands_sidebar_and_pushes_later_items_down(self):
        for width, height in [(1366, 768), (390, 844), (320, 568), (844, 390)]:
            with self.subTest(size=(width, height)):
                self.page.set_viewport_size({'width': width, 'height': height})
                self.page.goto(self.base + '/analysis')
                expect(self.page.locator('#main-content')).to_be_attached()
                history = self.page.locator('.sidebar .nav>a[href="/history"]')
                before = history.evaluate('(e)=>e.getBoundingClientRect().top+scrollY')
                toggle = self.page.get_by_role('button', name='Phân tích', exact=True)
                toggle.click()
                menu = self.page.locator('#analysis-submenu')
                expect(menu.locator('a')).to_have_count(14)
                in_flow = menu.evaluate("e=>getComputedStyle(e).position==='static' && e.scrollHeight<=e.clientHeight+1")
                self.assertTrue(in_flow)
                after = history.evaluate('(e)=>e.getBoundingClientRect().top+scrollY')
                self.assertGreater(after, before)
                self.assertTrue(history.evaluate("e=>e.getBoundingClientRect().top>=document.getElementById('analysis-submenu').getBoundingClientRect().bottom"))
                self.assertTrue(self.page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
                sidebar = self.page.locator('#app-sidebar')
                self.assertEqual(sidebar.evaluate('(e)=>getComputedStyle(e).position'), 'fixed')
                before_scroll = self.page.evaluate('scrollY')
                heading_top = self.page.locator('h1').evaluate('(e)=>e.getBoundingClientRect().top')
                self.page.mouse.move(100, height // 2)
                self.page.mouse.wheel(0, 500)
                self.page.wait_for_function('document.getElementById("app-sidebar").scrollTop > 0')
                self.assertEqual(self.page.evaluate('scrollY'), before_scroll)
                self.assertEqual(self.page.locator('h1').evaluate('(e)=>e.getBoundingClientRect().top'), heading_top)
                sidebar.evaluate('(e)=>e.scrollTop=e.scrollHeight')
                self.page.mouse.wheel(0, 500)
                self.page.wait_for_timeout(100)
                self.assertEqual(self.page.evaluate('scrollY'), before_scroll)
                self.page.keyboard.press('Escape')
                expect(menu).not_to_be_visible()
                expect(toggle).to_be_focused()
        self.assertEqual(self.errors, [])

    def test_navigation_keeps_desktop_menu_open_and_remembers_collapse(self):
        self.page.goto(self.base + '/analysis')
        toggle=self.page.get_by_role('button', name='Phân tích', exact=True)
        toggle.click()
        self.page.locator('#analysis-submenu a[href="/analysis/rules"]').click()
        expect(self.page.locator('#tab-rules')).to_be_visible()
        expect(toggle).to_have_attribute('aria-expanded', 'true')
        expect(self.page.locator('#analysis-submenu')).to_be_visible()
        self.page.wait_for_function('document.getElementById("app-sidebar").scrollTop>0')
        self.page.locator('#analysis-submenu a[href="/analysis/settings"]').click()
        expect(self.page.locator('#tab-settings')).to_be_visible()
        expect(toggle).to_have_attribute('aria-expanded', 'true')
        toggle.click()
        expect(self.page.locator('#analysis-submenu')).not_to_be_visible()
        self.page.reload()
        expect(toggle).to_have_attribute('aria-expanded', 'false')
        self.assertEqual(self.errors, [])

    def test_keyboard_navigation_and_mobile_pages(self):
        self.page.goto(self.base + '/')
        self.page.keyboard.press('Tab')
        expect(self.page.locator('.skip-link')).to_be_focused()
        self.page.keyboard.press('Enter')
        expect(self.page.locator('#main-content')).to_be_focused()
        self.page.set_viewport_size({'width': 390, 'height': 844})
        self.page.locator('.mobile-theme-toggle').click()
        expect(self.page.locator('html')).to_have_attribute('data-theme', 'dark')
        self.page.locator('.mobile-theme-toggle').click()
        expect(self.page.locator('html')).to_have_attribute('data-theme', 'light')
        self.page.get_by_role('button', name='Phân tích', exact=True).click()
        expect(self.page.locator('#analysis-submenu')).to_be_visible()
        self.page.keyboard.press('Escape')
        expect(self.page.locator('#analysis-submenu')).not_to_be_visible()
        expect(self.page.get_by_role('button', name='Phân tích', exact=True)).to_be_focused()
        for path in ['/dashboard', '/', '/posts', '/history', '/analysis', '/analysis/keywords',
                     '/analysis/settings', '/analysis/review', '/analysis/rules', '/analysis/sources']:
            with self.subTest(path=path):
                self.page.goto(self.base + path)
                expect(self.page.locator('#main-content')).to_be_visible()
                self.assertTrue(self.page.evaluate('document.documentElement.scrollWidth <= innerWidth'))
        self.assertEqual(self.errors, [])
