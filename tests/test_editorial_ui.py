"""Hợp đồng mới xuyên suốt API, bộ lọc, duyệt và giao diện; không gọi model thật."""
import threading
import unittest
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from fb_scraper.analysis.ai import batch, batch_scope, client, config, service
from fb_scraper.browser.launcher import find_chrome
from fb_scraper.common.paths import PROJECT_ROOT
from fb_scraper.storage import database as storage
from fb_scraper.web import data
from fb_scraper.web.dashboard.service import dashboard
from fb_scraper.web.server import AppServer
from tests.editorial_fixtures import TITLE, BODY, envelope, neutral, result
from tests.persistence_fixtures import PersistenceFixture
from tests.test_dashboard_ai import assessment
from tests.test_web import FakeJobs
from tests.test_comment_sentiment import add_comments, sentiment_response


class EditorialIntegrationTests(PersistenceFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.db=storage.init_db();self.addCleanup(self.db.close)
        self.first=storage.save_post(self.db,{'post_id':'editorial-ui','text':TITLE+'\n\n'+BODY})
        self.second=storage.save_post(self.db,{'post_id':'editorial-neutral','text':'Bản tin nói về thời tiết hôm nay.'})
        assessment(self.db,self.first)
        config.save({'api_key':'fake-editorial-local-key','editorial_enabled':True,'rag_enabled':False,'audit_calls':False})
        self.queue=batch.BatchQueue(self.data/'.ai-batch.json')
        self.enterContext(patch.object(batch,'QUEUE',self.queue))

    def test_profile_scope_treats_old_results_as_pending_and_blocks_old_queue_resume(self):
        selected=batch_scope.selection(self.db)
        self.assertEqual(selected['unanalysed_posts'],2)
        self.assertEqual(data.list_posts(level='UNASSESSED')['total'],2)
        self.assertEqual(dashboard({'period':['all']})['metrics']['ai_analyzed'],0)
        self.assertTrue(batch_scope.is_pending(self.db,self.first))
        batch.write(self.queue._path(),{'status':'paused','tokens':0,'items':[{'post_id':self.second,'status':'pending'}]})
        self.assertTrue(self.queue.state()['requires_new_run'])
        with self.assertRaisesRegex(ValueError,'tiêu chí cũ'):
            self.queue.resume()
        with patch.object(client,'request',return_value=envelope(result(self.first))):
            service.analyze({'post_id':self.first})
        self.assertEqual(batch_scope.candidates(self.db),[self.second])
        self.assertEqual(self.db.execute('SELECT count(*) FROM groq_assessments').fetchone()[0],2)
        self.assertEqual(data.list_posts(level='ALERT')['total'],1)
        self.assertEqual(data.list_posts(level='needs_verification')['total'],0)
        report=dashboard({'period':['all']})
        self.assertEqual(report['metrics']['editorial_alert'],1)
        self.assertEqual(report['assessment_groups'][0]['label'],'ALERT')

    def test_read_only_counts_and_lists_do_not_decrypt_the_api_key(self):
        with patch.object(config,'unprotect',side_effect=AssertionError('No API key is needed for reading')):
            self.assertEqual(batch_scope.selection(self.db)['eligible_posts'],2)
            self.assertEqual(data.list_posts(level='UNASSESSED')['total'],2)
            self.assertEqual(dashboard({'period':['all']})['metrics']['unassessed'],2)

    def test_browser_new_alert_title_proof_human_review_neutral_result_and_mobile(self):
        try:chrome=find_chrome()
        except RuntimeError as error:self.skipTest(str(error))
        self.enterContext(patch.object(AppServer,'browser_ready',return_value=False))
        sender=self.enterContext(patch.object(client,'request',return_value=envelope(result(self.first))))
        server=AppServer(('127.0.0.1',0),FakeJobs());self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever,daemon=True).start();base=f'http://127.0.0.1:{server.server_port}'
        with sync_playwright() as p,p.chromium.launch(executable_path=str(chrome),headless=True) as browser:
            page=browser.new_page(viewport={'width':1440,'height':1000});errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
            page.goto(base+f'/analysis/ai?selected={self.first}')
            expect(page.locator('#ai-profile')).to_be_visible()
            expect(page.locator('#ai-legacy-options')).to_be_hidden()
            page.locator('#ai-run').click()
            panel=page.get_by_role('region',name='Phân tích theo tiêu chí nội dung',exact=True)
            expect(panel).to_contain_text('ALERT');expect(panel).to_contain_text('Ưu tiên trung bình')
            expect(panel.locator('.priority-p2')).to_have_text('Ưu tiên trung bình')
            expect(panel.locator('.editorial-counts')).to_contain_text('Phát hiện nội dung')
            alert_color=panel.locator('.editorial-summary').evaluate('(node)=>getComputedStyle(node).backgroundColor')
            expect(panel.locator('.editorial-title')).to_contain_text('Phần thân chưa chứng minh')
            expect(panel.locator('.editorial-title')).to_contain_text('Tiêu đề suy đoán')
            expect(panel.locator('.claim-verification')).to_have_count(0)
            screenshot=PROJECT_ROOT/'data/editorial-checks';screenshot.mkdir(exist_ok=True)
            page.evaluate('document.activeElement.blur();window.scrollTo(0,0)')
            page.screenshot(path=str(screenshot/'analysis-desktop.png'),full_page=True)
            page.set_viewport_size({'width':390,'height':844})
            self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'),390)
            page.screenshot(path=str(screenshot/'analysis-mobile.png'),full_page=True)
            sender.return_value=envelope(neutral(self.second))
            page.goto(base+f'/analysis/ai?selected={self.second}');page.locator('#ai-run').click()
            expect(panel).to_contain_text('NO_ALERT');expect(panel).to_contain_text('Bình thường')
            clear_color=panel.locator('.editorial-summary').evaluate('(node)=>getComputedStyle(node).backgroundColor')
            self.assertNotEqual(alert_color,clear_color)
            expect(panel.locator('.priority-none')).to_have_text('Không xếp ưu tiên')
            page.goto(base+'/dashboard?period=all')
            expect(page.locator('#metrics')).to_contain_text('Cảnh báo')
            expect(page.locator('.dash-metric')).to_have_count(4)
            expect(page.locator('.dash-metric.metric-red .metric-value')).to_have_text('1')
            expect(page.locator('#dashboard-alert-list')).to_contain_text('Ưu tiên trung bình')
            expect(page.locator('#dashboard-alert-list a').first).to_be_visible()
            page.locator('#dashboard-alert-list a').first.click()
            page.get_by_role('tab',name='Phân tích & bằng chứng',exact=True).click()
            expect(page.locator('#queue-decision')).to_contain_text('Tiêu đề quy trách nhiệm')
            self.assertEqual(sender.call_count,2)
            self.assertEqual(errors,[])

    def test_old_backend_is_reported_instead_of_running_an_old_prompt(self):
        try:chrome=find_chrome()
        except RuntimeError as error:self.skipTest(str(error))
        self.enterContext(patch.object(AppServer,'browser_ready',return_value=False))
        sender=self.enterContext(patch.object(client,'request',side_effect=AssertionError('No model request')))
        server=AppServer(('127.0.0.1',0),FakeJobs());self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        with sync_playwright() as p,p.chromium.launch(executable_path=str(chrome),headless=True) as browser:
            page=browser.new_page()
            def old_config(route):
                response=route.fetch();value=response.json();value.pop('editorial_enabled',None)
                route.fulfill(response=response,json=value)
            page.route('**/api/analysis/ai/config',old_config)
            page.goto(f'http://127.0.0.1:{server.server_port}/analysis/ai')
            expect(page.locator('#ai-profile')).to_contain_text('khởi động lại')
            expect(page.locator('#ai-run')).to_be_disabled()
            sender.assert_not_called()

    def test_comment_sentiment_counts_preview_history_and_mobile(self):
        import json
        try:chrome=find_chrome()
        except RuntimeError as error:self.skipTest(str(error))
        add_comments(self.db,self.first)
        config.save({'include_author_comments':False,'comment_sentiment_enabled':True})
        def transport(path,settings,payload):
            source=json.loads(payload['messages'][1]['content'])
            return sentiment_response(payload) if 'comments' in source else envelope(result(self.first))
        sender=self.enterContext(patch.object(client,'request',side_effect=transport))
        self.enterContext(patch.object(AppServer,'browser_ready',return_value=False))
        server=AppServer(('127.0.0.1',0),FakeJobs());self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever,daemon=True).start();base=f'http://127.0.0.1:{server.server_port}'
        with sync_playwright() as p,p.chromium.launch(executable_path=str(chrome),headless=True) as browser:
            page=browser.new_page(viewport={'width':1440,'height':1000});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            page.goto(base+f'/analysis/ai?selected={self.first}')
            page.locator('#ai-preview').click()
            expect(page.locator('#ai-preview-result')).to_contain_text('5 / 5 bình luận văn bản')
            self.assertEqual(sender.call_count,0)
            page.locator('#ai-run').click()
            panel=page.get_by_role('region',name='Thái độ bình luận',exact=True)
            expect(panel.locator('.comment-tone-positive strong')).to_have_text('2')
            expect(panel.locator('.comment-tone-negative strong')).to_have_text('1')
            expect(panel.locator('.comment-coverage')).to_contain_text('Đã đọc 5 / 5')
            expect(panel.locator('.comment-coverage')).to_contain_text('Tổng thu thập: 6')
            panel.locator('details > summary').click()
            expect(panel.locator('.comment-tone-item')).to_have_count(5)
            expect(panel).not_to_contain_text('Không gửi tên này')
            page.reload();expect(panel.locator('.comment-tone-positive strong')).to_have_text('2')
            self.assertEqual(sender.call_count,2)
            panel.scroll_into_view_if_needed()
            target=PROJECT_ROOT/'data/comment-sentiment-checks';target.mkdir(exist_ok=True)
            page.screenshot(path=str(target/'counts-desktop.png'))
            page.set_viewport_size({'width':390,'height':844});panel.scroll_into_view_if_needed()
            self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'),390)
            page.screenshot(path=str(target/'counts-mobile.png'))
            self.assertEqual(errors,[])
