"""Kiểm tra giao diện hai trục và hiển thị nguồn bằng transport giả."""
import os
import threading
import unittest
from unittest.mock import patch
from playwright.sync_api import sync_playwright,expect
from fb_scraper.analysis.ai import batch,client,config
from fb_scraper.browser.launcher import find_chrome
from fb_scraper.storage import database as storage
from fb_scraper.web.server import AppServer
from tests.persistence_fixtures import PersistenceFixture
from tests.test_web import FakeJobs
from tests.two_axis_fixtures import screen,claims,envelope


class TwoAxisUITests(PersistenceFixture,unittest.TestCase):
    def test_new_result_has_independent_axes_and_old_source_controls_still_work(self):
        try:chrome=find_chrome()
        except RuntimeError as error:self.skipTest(str(error))
        self.enterContext(patch.dict(os.environ,{'FREELLMAPI_API_KEY':''}))
        db=storage.init_db();self.addCleanup(db.close)
        post=storage.save_post(db,{'post_id':'two-axis-ui','text':'Khảo sát có 200 người tham gia.'})
        config.save({'api_key':'fake-two-axis-key','two_axis_enabled':True,'auto_repair':False})
        self.enterContext(patch.object(batch,'QUEUE',batch.BatchQueue(self.data/'.ai-batch.json')))
        self.enterContext(patch.object(AppServer,'browser_ready',return_value=False))
        sender=self.enterContext(patch.object(client,'request',side_effect=[envelope(screen(facts=True)),envelope(claims())]))
        self.enterContext(patch.object(client,'build_opener',side_effect=AssertionError('No network')))
        server=AppServer(('127.0.0.1',0),FakeJobs());self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        base=f'http://127.0.0.1:{server.server_port}'
        with sync_playwright() as toolkit,toolkit.chromium.launch(executable_path=str(chrome),headless=True) as browser:
            page=browser.new_page(viewport={'width':1440,'height':1050});errors=[]
            page.on('pageerror',lambda error:errors.append(str(error)))
            page.goto(base+f'/analysis/ai?selected={post}')
            expect(page.locator('#ai-run')).to_be_enabled()
            expect(page.locator('#ai-two-axis')).to_be_checked()
            page.locator('#ai-run').click()
            panel=page.get_by_role('region',name='Hai trục phân tích')
            expect(panel).to_contain_text('Ưu tiên thấp')
            expect(panel.locator('.two-axis-signal')).to_have_count(6)
            expect(page.locator('#ai-result')).to_contain_text('Đoạn nguồn được trích')
            expect(panel.locator('.ai-checklist')).not_to_have_attribute('open','')
            expect(page.locator('#ai-result .ai-quote:visible')).to_have_count(1)
            expect(page.locator('#ai-result .ai-technical')).not_to_have_attribute('open','')
            expect(page.locator('#ai-result .claim-verification')).to_have_count(0)
            expect(page.locator('#ai-result')).to_contain_text('2 yêu cầu model')
            self.assertEqual(sender.call_count,2)
            page.get_by_role('tab',name='Theo lượt thu thập',exact=True).click()
            expect(page.locator('#ai-single-panel')).to_be_hidden()
            expect(page.locator('#ai-result-panel')).to_be_hidden()
            expect(page.locator('#ai-batch-panel')).to_be_visible()
            page.get_by_role('tab',name='Một bài',exact=True).click()
            expect(page.locator('#ai-result-panel')).to_be_visible()
            # Switching claims reveals the matching proof without duplicating the source list.
            page.evaluate('''async postId=>{
              const data=await (await fetch('/api/analysis/ai/posts/'+postId)).json();
              const record=data.items[0];record.result.claims.push({...record.result.claims[0],statement:'Tuyên bố thứ hai trong cùng nguồn.'});
              const {renderAIResult}=await import('/ai-result.js');renderAIResult(document.getElementById('ai-result'),record);
            }''',post)
            expect(page.locator('#ai-result .claim-verification')).to_have_count(0)
            expect(page.locator('#ai-result .ai-quote:visible')).to_have_count(1)
            page.locator('#ai-result .ai-technical > summary').click()
            expect(page.locator('#ai-result .ai-technical')).to_contain_text('2 yêu cầu model')
            page.goto(base+f'/posts?post_id={post}')
            page.get_by_role('tab',name='Phân tích & bằng chứng',exact=True).click()
            expect(page.get_by_role('region',name='Hai trục phân tích')).to_be_visible()
            page.set_viewport_size({'width':390,'height':844})
            page.wait_for_function('''()=>{
              const tab=document.querySelector('.article-tabs [aria-selected="true"]');
              const box=tab.getBoundingClientRect(),parent=tab.parentElement.getBoundingClientRect();
              return box.left>=parent.left-1&&box.right<=parent.right+1;
            }''')
            self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'),391)
            self.assertEqual(sender.call_count,2)
            self.assertEqual(errors,[])
