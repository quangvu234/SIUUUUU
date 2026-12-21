"""Material workspace workflows against isolated data; no external model requests."""
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright
from fb_scraper.analysis.ai import batch, client, config
from fb_scraper.browser.launcher import find_chrome
from fb_scraper.storage import ai_reviews, database as storage
from fb_scraper.web.server import AppServer
from fb_scraper.web.work_queues import listing
from tests.persistence_fixtures import PersistenceFixture
from tests.test_dashboard_ai import editorial_assessment
from tests.test_web import FakeJobs


class MaterialDataTests(PersistenceFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.db=storage.init_db();self.addCleanup(self.db.close)
        self.ids=[storage.save_post(self.db,{'post_id':f'material-{i}','author':'Nguồn công khai',
            'text':f'Phản ánh việc chậm xử lý hồ sơ số {i}.'}) for i in range(4)]
        self.assessments=[editorial_assessment(self.db,p) for p in self.ids[:3]]
        for identity in self.assessments:
            value=json.loads(self.db.execute('SELECT result FROM groq_assessments WHERE id=?',(identity,)).fetchone()[0])
            value['claims']=[{'statement':'Hồ sơ bị chậm xử lý.','source_id':'post','quote':'chậm xử lý hồ sơ','claim_type':'factual','verification_status':'unverified'}]
            value['reviewer_questions']=['Câu hỏi bổ sung trong dữ liệu gốc.']
            value['limitations']=['Giới hạn bổ sung trong dữ liệu gốc.']
            with self.db:self.db.execute('UPDATE groq_assessments SET result=? WHERE id=?',(json.dumps(value),identity))
        self.provider=self.enterContext(patch.object(client,'analyze',side_effect=AssertionError('No model calls')))

    def test_queue_respects_final_verdict_filters_and_source_revisions(self):
        before=self.db.total_changes
        self.assertEqual(listing({})['total'],3)
        self.assertEqual(self.db.total_changes,before)
        ai_reviews.save({'assessment_id':self.assessments[0],'expected_review_id':None,'verdict':'correct'})
        ai_reviews.save({'assessment_id':self.assessments[1],'expected_review_id':None,'verdict':'needs_evidence'})
        self.assertEqual(listing({})['total'],2)
        self.assertEqual(listing({'status':['reviewed']})['total'],1)
        self.assertEqual(listing({'status':['needs_evidence']})['total'],1)
        storage.save_post(self.db,{'post_id':'material-2','text':'Nội dung đã cập nhật.'})
        self.assertEqual(listing({})['total'],1)
        for params in ({'post_id':['-1']},{'limit':['200']},{'status':['bad']}):
            with self.assertRaises(ValueError):listing(params)
        self.provider.assert_not_called()

    def test_selected_batch_cannot_expand_into_other_posts_or_repeat_assessed_posts(self):
        queue=batch.BatchQueue(self.data/'.selected.json')
        with patch.object(config,'load',return_value={**config.DEFAULTS,'api_key':'test-key'}),patch.object(queue,'_launch',side_effect=lambda state:state):
            state=queue.start(post_ids=[self.ids[0],self.ids[3]])
            self.assertEqual([item['post_id'] for item in state['items']],[self.ids[3]])
            for bad in ([],[True],['1'],[-1],[2**63],list(range(1,202))):
                with self.assertRaises(ValueError):queue.start(post_ids=bad)
        self.provider.assert_not_called()


class MaterialBrowserTests(MaterialDataTests):
    @classmethod
    def setUpClass(cls):
        cls.playwright=sync_playwright().start();cls.addClassCleanup(cls.playwright.stop)
        cls.browser=cls.playwright.chromium.launch(executable_path=str(find_chrome()),headless=True)
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(AppServer,'browser_ready',return_value=False))
        self.server=AppServer(('127.0.0.1',0),FakeJobs());self.server.daemon_threads=False
        self.addCleanup(self.server.server_close);self.addCleanup(self.server.shutdown)
        threading.Thread(target=self.server.serve_forever,daemon=True).start()
        self.page=self.browser.new_page(viewport={'width':1600,'height':1100})
        self.addCleanup(self.page.close);self.errors=[]
        self.page.on('pageerror',lambda error:self.errors.append(str(error)))
        self.base=f'http://127.0.0.1:{self.server.server_port}'

    def test_all_workspaces_desktop_mobile_dark_and_navigation(self):
        paths=['/dashboard','/','/posts','/review','/settings','/analysis/ai','/posts/media','/history','/collect/sources','/collect/keywords','/posts/import','/analysis/similar']
        for width in (1600,390):
            self.page.set_viewport_size({'width':width,'height':1100})
            for path in paths:
                with self.subTest(width=width,path=path):
                    self.page.goto(self.base+path)
                    expect(self.page.locator('.brand-name')).to_have_text('ContentLens')
                    expect(self.page.locator('#app-sidebar a[href="/reports"]')).to_have_count(0)
                    self.page.wait_for_timeout(120)
                    self.assertTrue(self.page.evaluate('document.documentElement.scrollWidth<=innerWidth'),path)
                    self.assertEqual(self.errors,[],path)
                    if path=='/dashboard':
                        expect(self.page.locator('.dash-metric')).to_have_count(4)
                        self.page.screenshot(path=str(Path(tempfile.gettempdir())/f'contentlens-dashboard-{width}.png'),full_page=True)
                    if path=='/review':self.page.screenshot(path=str(Path(tempfile.gettempdir())/f'contentlens-review-{width}.png'),full_page=True)
            self.page.goto(self.base+'/dashboard')
            if width==390:self.page.get_by_role('button',name='Mở điều hướng',exact=True).click()
            self.page.get_by_role('button',name='Chuyển sang giao diện tối',exact=True).click()
            self.assertEqual(self.page.locator('html').get_attribute('data-theme'),'dark')
            self.page.screenshot(path=str(Path(tempfile.gettempdir())/f'contentlens-dark-{width}.png'),full_page=True)
            self.page.get_by_role('button',name='Chuyển sang giao diện sáng',exact=True).click()
        self.provider.assert_not_called()

    def test_alert_list_opens_separate_detail_and_saves_one_review(self):
        requested=[];self.page.on('request',lambda request:requested.append(request.url))
        self.page.goto(self.base+'/posts?review=unreviewed&level=ALERT')
        expect(self.page.locator('.queue-item')).to_have_count(3)
        expect(self.page.locator('#queue-content,#queue-decision')).to_have_count(0)
        self.assertFalse(any('/api/analysis/posts/' in url or '/api/analysis/ai/assessments/' in url for url in requested))
        selected_id=int(self.page.locator('.queue-item').first.get_attribute('data-key'))
        selected_post=self.db.execute('SELECT post_id FROM groq_assessments WHERE id=?',(selected_id,)).fetchone()[0]
        self.page.locator('.queue-item').first.click()
        self.assertIn('/posts/detail?',self.page.url)
        expect(self.page.locator('#queue-content')).to_contain_text('hồ sơ')
        expect(self.page.locator('#queue-decision')).to_be_hidden()
        self.page.get_by_role('tab',name='Phân tích & bằng chứng',exact=True).click()
        for label in ['Trích dẫn nguồn','Câu hỏi cho người duyệt','Giới hạn phân tích']:
            expect(self.page.locator('#queue-decision summary').filter(has_text=label)).to_have_count(0)
        self.page.get_by_role('tab',name='Đánh giá',exact=True).click()
        self.page.get_by_role('button',name='Chính xác',exact=True).click()
        expect(self.page.locator('#detail-saved')).to_be_visible()
        expect(self.page.locator('#detail-review .alert-review-actions')).to_be_hidden()
        self.page.reload();expect(self.page.locator('#detail-review .alert-review-actions')).to_be_hidden()
        self.page.locator('#detail-back').click()
        expect(self.page.locator('.queue-item')).to_have_count(2)
        self.page.reload();expect(self.page.locator('.queue-item')).to_have_count(2)
        self.assertEqual(self.db.execute('SELECT count(*) FROM ai_reviews').fetchone()[0],1)
        self.page.goto(self.base+f'/posts?post_id={selected_post}')
        self.page.get_by_role('tab',name='Phân tích & bằng chứng',exact=True).click()
        expect(self.page.locator('#post-detail .editorial-result')).to_be_visible()
        for label in ['Trích dẫn nguồn','Câu hỏi cho người duyệt','Giới hạn phân tích']:
            expect(self.page.locator('#post-detail summary').filter(has_text=label)).to_have_count(0)
        saved=json.loads(self.db.execute('SELECT result FROM groq_assessments WHERE id=?',(selected_id,)).fetchone()[0])
        self.assertTrue(saved['evidence']);self.assertTrue(saved['reviewer_questions']);self.assertTrue(saved['limitations'])
        self.assertRetiredStorageAbsent(self.db)
        self.assertEqual(self.errors,[]);self.provider.assert_not_called()

    def test_library_selection_filters_and_export(self):
        self.page.goto(self.base+'/posts')
        expect(self.page.locator('.content-row')).to_have_count(4)
        self.page.locator('#select-all-posts').check();expect(self.page.locator('#bulk-count')).to_have_text('4')
        with self.page.expect_download() as download:self.page.locator('#bulk-export').click()
        self.assertEqual(len(json.loads(download.value.path().read_text(encoding='utf-8'))),4)
        self.page.locator('#bulk-clear').click();expect(self.page.locator('#bulk-toolbar')).to_be_hidden()
        editorial_assessment(self.db,self.ids[1],'CONTEXT_REVIEW','P3');editorial_assessment(self.db,self.ids[2],'NO_ALERT','NONE')
        for level,label,key in [('ALERT','Cảnh báo','material-0'),('CONTEXT_REVIEW','Cần thêm bằng chứng','material-1'),('NO_ALERT','Bình thường','material-2')]:
            self.page.locator('#queue-level').select_option(level);expect(self.page.locator('.content-row')).to_have_count(1)
            expect(self.page.locator('.content-row')).to_have_attribute('data-post-id',key)
            expect(self.page.locator('.content-row')).to_contain_text(label)
        self.page.locator('#queue-reset').click();self.page.locator('#queue-analysis').select_option('unanalysed')
        expect(self.page.locator('.content-row')).to_have_count(1);self.page.locator('.queue-item').click()
        expect(self.page.locator('#queue-content .detail-text')).to_contain_text('hồ sơ')
        self.assertEqual(self.errors,[]);self.provider.assert_not_called()

    def test_claim_verification_is_retired_and_evidence_remains_readable(self):
        self.page.goto(self.base+'/verify')
        expect(self.page).to_have_url(self.base+'/posts')
        expect(self.page.locator('.sidebar a[href="/verify"]')).to_have_count(0)
        expect(self.page.locator('a.inspector-verify-link')).to_have_count(0)
        self.assertEqual(self.page.request.get(self.base+'/api/analysis/claim-queue').status,404)
        response=self.page.request.post(self.base+'/api/analysis/ai/verify',
            headers={'X-Scraper-Token':self.server.token},data={
                'assessment_id':self.assessments[0],'claim_index':0,
                'expected_review_id':None,'conclusion':'unresolved'})
        self.assertEqual(response.status,404)
        self.assertRetiredStorageAbsent(self.db)
        self.page.goto(self.base+'/analysis/ai?selected='+str(self.ids[0]))
        expect(self.page.locator('.editorial-result')).to_be_visible()
        expect(self.page.locator('.claim-verification')).to_have_count(0)
        expect(self.page.locator('.editorial-result .ai-quote').first).to_be_attached()
        self.page.goto(self.base+'/dashboard')
        expect(self.page.locator('#metrics')).to_contain_text('Tổng số bài viết')
        expect(self.page.locator('#report')).not_to_contain_text('Chờ xác minh')
        self.assertEqual(self.errors,[]);self.provider.assert_not_called()

    def test_settings_save_preserves_secret_when_key_field_is_empty(self):
        config.save({'provider':'9router','base_url':'http://127.0.0.1:20128/v1',
            'api_key':'synthetic-test-only-key','model':'test-model'})
        self.page.goto(self.base+'/settings')
        expect(self.page.locator('#settings-url')).to_have_value('http://127.0.0.1:20128/v1')
        expect(self.page.locator('#settings-key')).to_have_value('')
        self.page.locator('#settings-model').fill('another-test-model')
        self.page.locator('#settings-save').click()
        expect(self.page.locator('#settings-status')).to_contain_text('another-test-model')
        self.assertEqual(config.load()['api_key'],'synthetic-test-only-key')
        self.assertEqual(config.load()['model'],'another-test-model')
        self.assertNotIn('synthetic-test-only-key',self.page.content())
        self.provider.assert_not_called();self.assertEqual(self.errors,[])
