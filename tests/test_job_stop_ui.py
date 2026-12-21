"""Bấm Dừng trên giao diện thật rồi bắt đầu lượt mới, không gọi AI/Facebook."""
import subprocess
import sys
import threading
import unittest
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from fb_scraper.analysis.ai import client, config, service
from fb_scraper.browser.launcher import find_chrome
from fb_scraper.browser_use import config as browser_config
from fb_scraper.storage import database as storage
from fb_scraper.web.collection.jobs import JobManager
from fb_scraper.web.server import AppServer
from tests.persistence_fixtures import PersistenceFixture

WORKER = '''import json, sys, time
cfg=json.loads(sys.stdin.readline())
print('READY',flush=True)
if cfg['plan'][0]['value']=='hang':
    sys.stdin.readline()
    while True:time.sleep(.1)
'''


class StopUITests(PersistenceFixture, unittest.TestCase):
    def test_stop_unlocks_form_and_next_browser_use_run_can_start(self):
        db = storage.init_db()
        db.close()
        manager = JobManager(stop_timeout=.2)
        self.addCleanup(manager.close)
        self.enterContext(patch.object(config, 'load', return_value={**config.DEFAULTS, 'api_key': 'fake-key-only', 'key_source': 'environment'}))
        self.enterContext(patch.object(browser_config, 'public', return_value={'ready': True,
            'installed_version': browser_config.VERSION, 'required_version': browser_config.VERSION,
            'default_model': browser_config.DEFAULT_MODEL}))
        self.enterContext(patch.object(client, 'build_opener', side_effect=AssertionError('No AI calls')))
        self.enterContext(patch.object(AppServer, 'browser_ready', return_value=False))
        original = subprocess.Popen
        def launch(args, *extra, **kwargs):
            if isinstance(args, list) and 'fb_scraper.web.collection.worker' in args:
                return original([sys.executable, '-u', '-c', WORKER], *extra, **kwargs)
            return original(args, *extra, **kwargs)
        self.enterContext(patch('fb_scraper.web.collection.jobs.subprocess.Popen', side_effect=launch))
        server = AppServer(('127.0.0.1', 0), manager)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            chrome = find_chrome()
        except RuntimeError as error:
            self.skipTest(str(error))
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=str(chrome), headless=True)
            try:
                page = browser.new_page(viewport={'width': 1440, 'height': 1100})
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(f'http://127.0.0.1:{server.server_port}/')
                page.locator('#sources').fill('hang')
                page.locator('#open-crawl-config').click()
                page.locator('input[name="crawler"][value="browser_use"]').check()
                expect(page.locator('#start-button')).to_be_enabled()
                page.locator('#apply-crawl-config').click()
                # Danh sách bài bị chậm không được chặn cập nhật trạng thái worker.
                pending_posts = []
                page.route('**/api/posts?*', lambda route: pending_posts.append(route))
                page.locator('#start-button').click()
                expect(page.locator('#job-badge')).to_have_text('Đang thu thập')
                page.locator('#stop-button').click()
                page.locator('#theme-toggle').click()  # Giao diện vẫn tương tác khi đang dừng.
                expect(page.locator('#job-badge')).to_have_text('Đã dừng', timeout=10000)
                expect(page.locator('#start-button')).to_be_enabled()
                self.assertFalse(service.LOCK.locked())
                page.locator('#sources').fill('fast')
                page.locator('#start-button').click()
                expect(page.locator('#job-badge')).to_have_text('Hoàn tất', timeout=10000)
                self.assertEqual(manager.snapshot()['history'][1]['status'], 'cancelled')
                self.assertEqual(manager.snapshot()['current']['status'], 'completed')
                self.assertFalse(service.LOCK.locked())
                self.assertEqual(errors, [])
                self.assertTrue(pending_posts)
                for route in pending_posts:
                    route.fulfill(json={'total': 0, 'items': [], 'sources': []})
                page.unroute('**/api/posts?*')
                message = page.evaluate('''async () => {
                    const original=window.fetch;
                    window.fetch=(path,options)=>path==='/api/never' ? new Promise((resolve,reject)=>
                        options.signal.addEventListener('abort',()=>reject(new DOMException('Aborted','AbortError')))) : original(path,options);
                    try {const {api}=await import('/shell.js');await api('/api/never',undefined,{timeout:25});}
                    catch(error){return error.message;}finally{window.fetch=original;}
                }''')
                self.assertIn('phản hồi quá chậm', message)
            finally:
                browser.close()
