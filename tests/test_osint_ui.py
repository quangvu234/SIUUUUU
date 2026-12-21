"""Neutral OSINT read paths and human source-based verification, no provider calls."""
import json
import threading
import unittest
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from fb_scraper.analysis.ai import batch, client
from fb_scraper.browser.launcher import find_chrome
from fb_scraper.storage import database as storage
from fb_scraper.web import data
from fb_scraper.web.api import analysis
from fb_scraper.web.dashboard.service import dashboard
from fb_scraper.web.server import AppServer
from tests.persistence_fixtures import PersistenceFixture
from tests.test_web import FakeJobs


def neutral_assessment(db, post_id, label='needs_verification'):
    result={'intent':'news','suggested_label':label,'topics':['health'],
            'reason':'Có tuyên bố về một nghiên cứu cần đối chiếu tài liệu gốc.',
            'evidence':[{'source_id':'post','quote':'Một nghiên cứu có 200 người tham gia.'}],
            'claims':[{'statement':'Nghiên cứu có 200 người tham gia.','source_id':'post',
                       'quote':'Một nghiên cứu có 200 người tham gia.'}] if label=='needs_verification' else [],
            'missing_information':['Cần xem tài liệu nghiên cứu gốc.']}
    with db:
        cursor=db.execute("""INSERT INTO groq_assessments(post_id,data_version,created_at,requested_model,model,
            prompt_version,prompt_hash,input_hash,cache_key,config_snapshot,input_snapshot,result,usage)
            SELECT id,data_version,'2026-12-19','auto','test','osint-verification-v1','hash','input','cache',
            '{}','{}',?,'{}' FROM posts WHERE id=?""",(json.dumps(result),post_id))
    return cursor.lastrowid


class OSINTUITests(PersistenceFixture,unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.db=storage.init_db();self.addCleanup(self.db.close)
        self.identity=storage.save_post(self.db,{'post_id':'claim-ui','text':'Một nghiên cứu có 200 người tham gia.'})
        self.assessment=neutral_assessment(self.db,self.identity)
        self.provider=self.enterContext(patch.object(client,'analyze',side_effect=AssertionError('No inference')))

    def test_neutral_dashboard_excludes_legacy_classifications_and_profile_routes(self):
        other=storage.save_post(self.db,{'post_id':'legacy-ui','text':'Nội dung cũ'})
        neutral_assessment(self.db,other,'scam')
        report=dashboard({'period':['all']})
        self.assertEqual(report['metrics']['ai_analyzed'],1)
        self.assertEqual(report['metrics']['ai_scam'],1)
        self.assertEqual([group['label'] for group in report['assessment_groups']],
                         ['needs_verification','insufficient_data','no_claims'])
        self.assertEqual(data.list_posts(level='needs_verification')['total'],1)
        self.assertEqual(data.list_posts(level='stale')['total'],1)
        for path in ('/api/analysis/actors','/api/analysis/entities'):
            self.assertEqual(analysis.handle_get(path,{})[1],404)
        self.provider.assert_not_called()

    def test_dashboard_no_longer_reports_claim_verification_counters(self):
        report=dashboard({'period':['all']})
        self.assertFalse(any(key.startswith('claims_') for key in report['metrics']))
        self.provider.assert_not_called()

    def test_browser_evidence_dashboard_and_small_viewport(self):
        try:chrome=find_chrome()
        except RuntimeError as error:self.skipTest(str(error))
        self.enterContext(patch.object(AppServer,'browser_ready',return_value=False))
        queue=batch.BatchQueue(self.data/'.ai-batch.json')
        self.enterContext(patch.object(batch,'QUEUE',queue))
        server=AppServer(('127.0.0.1',0),FakeJobs())
        self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        base=f'http://127.0.0.1:{server.server_port}'
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path=str(chrome),headless=True)
            try:
                page=browser.new_page(viewport={'width':1440,'height':1000})
                errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
                page.goto(base+f'/analysis/ai?selected={self.identity}')
                expect(page.locator('#ai-result')).to_contain_text('Một nghiên cứu có 200 người tham gia.')
                expect(page.locator('.claim-verification')).to_have_count(0)
                page.goto(base+f'/posts?post_id={self.identity}')
                page.get_by_role('tab',name='Phân tích & bằng chứng',exact=True).click()
                expect(page.locator('#queue-decision')).to_contain_text('Một nghiên cứu có 200 người tham gia.')
                expect(page.locator('.claim-verification')).to_have_count(0)
                page.set_viewport_size({'width':390,'height':844})
                self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'),391)
                page.goto(base+'/dashboard?period=all')
                expect(page.locator('#report')).to_be_visible()
                expect(page.locator('#dashboard-alert-list')).to_contain_text('Không còn công việc chờ xử lý')
                self.assertNotIn('Tác giả & nơi đăng',page.locator('#app-sidebar').inner_text())
                page.goto(base+'/analysis/similar')
                expect(page.locator('#similar-status')).to_contain_text('Đã so sánh')
                self.assertEqual(errors,[])
                self.provider.assert_not_called()
            finally:browser.close()
