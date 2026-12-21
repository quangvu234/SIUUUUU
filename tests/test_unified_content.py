"""Merged content library filters and separate details; no model/network inference."""
import json
import threading
import unittest
from unittest.mock import patch
from playwright.sync_api import sync_playwright,expect
from fb_scraper.analysis.ai import client,config,batch
from fb_scraper.browser.launcher import find_chrome
from fb_scraper.storage import database as storage,ai_reviews
from fb_scraper.web.work_queues import contents
from fb_scraper.web.server import AppServer
from tests.persistence_fixtures import PersistenceFixture
from tests.test_dashboard_ai import editorial_assessment,assessment
from tests.test_web import FakeJobs

class UnifiedDataTests(PersistenceFixture,unittest.TestCase):
 def setUp(self):
  super().setUp();self.db=storage.init_db();self.addCleanup(self.db.close)
  config.save({'api_key':'synthetic-unified-content-key','editorial_enabled':True})
  self.ids=[storage.save_post(self.db,{'post_id':f'content-{n}','author':f'Nguồn {n}','text':f'Nội dung thử nghiệm {n} để kiểm tra bộ lọc.'}) for n in range(9)]
  self.a={}
  for n,decision in [(0,'ALERT'),(1,'CONTEXT_REVIEW'),(2,'NO_ALERT'),(4,'ALERT'),(5,'NO_ALERT'),(6,'ALERT'),(7,'ALERT')]:
   self.a[n]=editorial_assessment(self.db,self.ids[n],decision,'NONE' if decision=='NO_ALERT' else 'P2')
  for n,verdict in [(4,'correct'),(5,'incorrect'),(6,'needs_evidence'),(7,'correct')]:
   ai_reviews.save({'assessment_id':self.a[n],'expected_review_id':None,'verdict':verdict})
  storage.save_post(self.db,{'post_id':'content-7','text':'Nguồn đã đổi, kết quả cũ không còn hiện hành.'})
  assessment(self.db,self.ids[8])
  self.guard=self.enterContext(patch.object(client,'request',side_effect=AssertionError('No model requests')))
 def ids_for(self,**filters):return {item['post_id'] for item in contents({key:[value] for key,value in filters.items()})['items']}
 def test_independent_filters_current_review_states_and_stale_results(self):
  before=self.db.execute('select * from groq_assessments').fetchall()
  self.assertEqual(contents({})['total'],9)
  self.assertEqual(self.ids_for(review='reviewed'),{self.ids[4],self.ids[5]})
  self.assertEqual(self.ids_for(level='ALERT',review='unreviewed'),{self.ids[0],self.ids[6]})
  self.assertEqual(self.ids_for(level='CONTEXT_REVIEW',analysis='analysed'),{self.ids[1]})
  self.assertEqual(self.ids_for(level='NO_ALERT',review='reviewed'),{self.ids[5]})
  self.assertEqual(self.ids_for(analysis='unanalysed'),{self.ids[3],self.ids[8]})
  self.assertEqual(self.ids_for(review='reviewed',analysis='unanalysed'),set())
  stale=next(item for item in contents({})['items'] if item['post_id']==self.ids[7])
  self.assertFalse(stale['reviewed']);self.assertIsNone(stale['level']);self.assertFalse(stale['ai_current'])
  self.assertEqual(self.db.execute('select * from groq_assessments').fetchall(),before);self.guard.assert_not_called()
 def test_filter_before_pagination_and_invalid_filter_rejection(self):
  result=contents({'analysis':['analysed'],'limit':['2'],'offset':['2']})
  self.assertEqual(result['total'],7);self.assertEqual(len(result['items']),2)
  self.assertEqual(contents({'level':['ALERT'],'limit':['2'],'offset':['999']})['offset'],2)
  for params in [{'review':['bad']},{'level':['bad']},{'analysis':['bad']},{'offset':['-1']},{'limit':['101']}]:
   with self.assertRaises(ValueError):contents(params)

class UnifiedBrowserTests(UnifiedDataTests):
 def setUp(self):
  super().setUp();self.enterContext(patch.object(AppServer,'browser_ready',return_value=False))
  self.server=AppServer(('127.0.0.1',0),FakeJobs());self.server.daemon_threads=False
  self.addCleanup(self.server.server_close);self.addCleanup(self.server.shutdown)
  threading.Thread(target=self.server.serve_forever,daemon=True).start();self.base=f'http://127.0.0.1:{self.server.server_port}'
  self.p=self.enterContext(sync_playwright());self.browser=self.p.chromium.launch(executable_path=str(find_chrome()),headless=True);self.addCleanup(self.browser.close)
  self.page=self.browser.new_page(viewport={'width':1440,'height':1000});self.errors=[];self.page.on('pageerror',lambda error:self.errors.append(str(error)))
 def test_merged_rows_three_filters_normal_and_unanalysed_details(self):
  page=self.page;page.goto(self.base+'/posts');expect(page.locator('.content-row')).to_have_count(9)
  expect(page.locator('#app-sidebar a[href="/review"]')).to_have_count(0)
  expect(page.locator('#app-sidebar a[href="/posts"]')).to_have_count(1)
  self.assertEqual(page.locator('#queue-status option').all_text_contents(),['Tất cả kiểm duyệt','Đã kiểm duyệt','Chưa kiểm duyệt'])
  self.assertEqual(page.locator('#queue-level option').all_text_contents(),['Tất cả mức độ','Cảnh báo','Cần thêm bằng chứng','Bình thường'])
  page.locator('#queue-status').select_option('reviewed');expect(page.locator('.content-row')).to_have_count(2)
  page.locator('#queue-level').select_option('NO_ALERT');expect(page.locator('.content-row')).to_have_count(1)
  page.locator('.queue-item').click();expect(page.locator('#detail-level')).to_have_text('Bình thường')
  page.locator('#detail-back').click();expect(page.locator('#queue-status')).to_have_value('reviewed');expect(page.locator('#queue-level')).to_have_value('NO_ALERT')
  page.locator('#queue-reset').click();page.locator('#queue-analysis').select_option('unanalysed');expect(page.locator('.content-row')).to_have_count(2)
  page.locator('.queue-item').filter(has_text='thử nghiệm 3').click()
  expect(page.locator('#detail-level')).to_have_text('Chưa phân tích')
  page.get_by_role('tab',name='Phân tích & bằng chứng',exact=True).click();expect(page.locator('#queue-decision')).to_contain_text('chưa có kết quả')
  expect(page.locator('#queue-decision a')).to_have_attribute('href','/analysis/ai?selected='+str(self.ids[3]))
  page.locator('#detail-back').click();expect(page.locator('#queue-analysis')).to_have_value('unanalysed')
  page.locator('#select-all-posts').check()
  with page.expect_download() as event:page.locator('#bulk-export').click()
  self.assertEqual(len(json.loads(event.value.path().read_text(encoding='utf-8'))),2)
  page.set_viewport_size({'width':390,'height':844});self.assertTrue(page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
  self.assertEqual(self.errors,[]);self.guard.assert_not_called()
 def test_review_completion_and_missing_evidence_remain_filterable(self):
  page=self.page;page.goto(self.base+'/posts?level=ALERT&review=unreviewed');expect(page.locator('.content-row')).to_have_count(2)
  page.locator('.queue-item').filter(has_text='thử nghiệm 0').click();page.get_by_role('tab',name='Đánh giá',exact=True).click()
  page.get_by_role('button',name='Cần thêm bằng chứng',exact=True).click();expect(page.locator('#detail-review-status')).to_contain_text('Chưa kiểm duyệt')
  page.get_by_role('button',name='Chính xác',exact=True).click();expect(page.locator('#detail-review-status')).to_contain_text('Đã kiểm duyệt')
  page.locator('#detail-back').click();expect(page.locator('.content-row')).to_have_count(1)
  page.locator('#queue-status').select_option('reviewed');expect(page.locator('.content-row')).to_have_count(2)
  self.assertEqual(self.errors,[]);self.guard.assert_not_called()

 def test_selected_analysis_keeps_scope_and_skips_existing_results(self):
  queue=batch.BatchQueue(self.data/'.unified-batch.json')
  self.enterContext(patch.object(batch,'QUEUE',queue));launcher=self.enterContext(patch.object(queue,'_launch',side_effect=lambda state:state))
  self.page.goto(self.base+'/posts');self.page.locator('#select-all-posts').check()
  expect(self.page.locator('#bulk-count')).to_have_text('9');self.page.locator('#bulk-analyze').click()
  expect(self.page).to_have_url(self.base+'/analysis/ai#batch')
  selected=launcher.call_args.args[0]['items'];self.assertEqual({item['post_id'] for item in selected},{self.ids[3],self.ids[8]})
  self.assertEqual(self.errors,[]);self.guard.assert_not_called()
