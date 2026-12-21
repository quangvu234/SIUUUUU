"""Multiple independent AI credentials, redacted projections and pinned queues."""
import json
import threading
import unittest
from unittest.mock import patch
from playwright.sync_api import sync_playwright,expect
from fb_scraper.analysis.ai import config,profiles,service,client,batch,routing
from fb_scraper.browser.launcher import find_chrome
from fb_scraper.storage import database as storage
from fb_scraper.web.api import ai
from fb_scraper.web.server import AppServer
from tests.persistence_fixtures import PersistenceFixture
from tests.test_ai import KEY,TEXT,fake_response
from tests.test_web import FakeJobs


class AIProfilesTests(PersistenceFixture,unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.db=storage.init_db();self.addCleanup(self.db.close)
        self.post=storage.save_post(self.db,{'post_id':'profiles-post','text':TEXT})
        config.save({'api_key':KEY})

    def connection(self,name='Model A',key=KEY+'-A',model='same-model'):
        result=profiles.upsert({'name':name,'provider':'9router','base_url':'http://127.0.0.1:20128/v1','model':model,'api_key':key})
        return result['saved_id']

    def test_multiple_keys_same_provider_are_isolated_and_never_public(self):
        a=self.connection();b=self.connection('Model B',KEY+'-B')
        self.assertEqual(config.load(a)['api_key'],KEY+'-A')
        self.assertEqual(config.load(b)['api_key'],KEY+'-B')
        self.assertEqual(config.load()['api_key'],KEY)
        for projection in (profiles.public(),config.public(a),config.public(b)):
            self.assertNotIn(KEY,json.dumps(projection));self.assertNotIn('secret',json.dumps(projection))
        profiles.upsert({'id':a,'name':'Model A đổi tên','model':'changed-model','api_key':''})
        self.assertEqual(config.load(a)['api_key'],KEY+'-A')
        self.assertEqual(config.load(b)['model'],'same-model')
        profiles.activate(b);self.assertEqual(config.load()['api_key'],KEY+'-B')
        profiles.delete(a)
        with self.assertRaises(ValueError):config.load(a)
        with self.assertRaises(ValueError):profiles.delete(b)

    def test_new_unconfigured_connection_cannot_inherit_another_key(self):
        identity=profiles.upsert({'name':'Chưa có key','provider':'openai','base_url':'https://example.org/compatible/api','model':'example-model'})['saved_id']
        self.assertEqual(config.load(identity)['api_key'],'')
        self.assertEqual(config.load(identity)['base_url'],'https://example.org/compatible/api')
        self.assertFalse(config.public(identity)['configured'])
        self.assertEqual(config.load()['api_key'],KEY)

    def test_existing_provider_keys_migrate_without_duplicate_secret_copies(self):
        config.save({'provider':'9router','base_url':'http://127.0.0.1:20128/v1','model':'existing-model','api_key':KEY+'-existing'})
        self.connection()
        self.assertEqual(config.load('legacy-freellmapi')['api_key'],KEY)
        self.assertEqual(config.load('legacy-9router')['api_key'],KEY+'-existing')
        self.assertEqual(config.load()['model'],'existing-model')
        saved=json.loads(config._path().read_text(encoding='utf-8'))
        self.assertNotIn('secret',saved);self.assertNotIn('connections',saved)
        config.clear_key('legacy-freellmapi')
        self.assertEqual(config.load('legacy-freellmapi')['api_key'],'')
        self.assertEqual(config.load('legacy-9router')['api_key'],KEY+'-existing')

    def test_endpoint_changes_need_new_credentials_and_invalid_saves_are_atomic(self):
        identity=self.connection();before=config._path().read_bytes()
        for payload in ({'base_url':'https://other.example/v1'},{'provider':'openai','base_url':'https://example.org/v1'},
                        {'api_key':'bad key'},{'timeout':True},{'name':''},{'base_url':'https://user:password@example.org/v1'}):
            with self.subTest(payload=payload),self.assertRaises(ValueError):profiles.upsert({'id':identity,'name':'Model A',**payload})
            self.assertEqual(config._path().read_bytes(),before)
        with self.assertRaises(ValueError):config.load('unknown')

    def test_analysis_uses_selected_key_and_separates_its_cache_and_audit(self):
        a=self.connection();b=self.connection('Model B',KEY+'-B');seen=[]
        def infer(settings,segments):
            seen.append((settings['profile_id'],settings['api_key'],settings['model']))
            return fake_response(settings,segments)
        with patch.object(client,'analyze',side_effect=infer):
            first=service.analyze({'post_id':self.post,'profile_id':a})
            second=service.analyze({'post_id':self.post,'profile_id':b})
            cached=service.analyze({'post_id':self.post,'profile_id':a})
        self.assertEqual(seen,[(a,KEY+'-A','same-model'),(b,KEY+'-B','same-model')])
        self.assertFalse(first['cached']);self.assertFalse(second['cached']);self.assertTrue(cached['cached'])
        self.assertEqual(first['config_snapshot']['profile_id'],a)
        self.assertNotIn(KEY,json.dumps(first))

    def test_explicit_connection_cannot_be_replaced_by_an_unrelated_router(self):
        identity=self.connection()
        settings=config.load(identity);settings['audit_calls']=True
        def transport(path,chosen,payload):
            self.assertEqual(chosen['api_key'],KEY+'-A');self.assertEqual(chosen['model'],'same-model')
            self.assertEqual(chosen['base_url'],'http://127.0.0.1:20128/v1')
            return {'model':'same-model','usage':{'total_tokens':2}}
        with patch.object(routing,'load',side_effect=AssertionError('Unrelated routing must not override this key')):
            routing.request(settings,{'model':'same-model','messages':[]},transport)
        self.assertEqual(self.db.execute('SELECT route_id FROM model_calls').fetchone()[0],'profile:'+identity)

    def test_batch_pins_profile_and_rejects_resume_after_its_revision_changes(self):
        identity=self.connection();queue=batch.BatchQueue(self.data/'.profile-batch.json')
        with patch.object(queue,'_launch',side_effect=lambda state:state):state=queue.start(profile_id=identity)
        self.assertEqual(state['profile_id'],identity)
        state.update(status='paused');batch.write(queue._path(),state)
        profiles.upsert({'id':identity,'name':'Model A','model':'changed-model'})
        with self.assertRaisesRegex(ValueError,'thay đổi'):queue.resume()
        with patch.object(batch.QUEUE,'active',return_value=True):
            self.assertEqual(ai.handle_post(ai.PREFIX+'profiles',{'action':'delete','id':identity})[1],400)

    def test_background_batch_uses_its_profile_when_another_is_default(self):
        a=self.connection();b=self.connection('Model B',KEY+'-B');profiles.activate(b)
        queue=batch.BatchQueue(self.data/'.run-profile.json');seen=[]
        def infer(settings,segments):seen.append(settings['api_key']);return fake_response(settings,segments)
        with patch.object(client,'analyze',side_effect=infer):
            queue.start(interval=0,profile_id=a);queue.thread.join(timeout=10)
        self.assertFalse(queue.active());self.assertEqual(seen,[KEY+'-A'])
        self.assertEqual(queue.state()['profile_id'],a)


class AIProfilesBrowserTests(PersistenceFixture,unittest.TestCase):
    def test_create_select_keys_and_use_connection_for_analysis_and_crawl(self):
        db=storage.init_db();self.addCleanup(db.close)
        post=storage.save_post(db,{'post_id':'profile-browser','text':TEXT})
        config.save({'api_key':KEY})
        self.enterContext(patch.object(AppServer,'browser_ready',return_value=False))
        from fb_scraper.browser_use import config as browser_config
        self.enterContext(patch.object(browser_config,'public',return_value={'ready':True,'installed_version':'test','required_version':'test','default_model':'auto:browser-agent'}))
        seen=[]
        def infer(settings,segments):seen.append((settings['api_key'],settings['model']));return fake_response(settings,segments)
        self.enterContext(patch.object(client,'analyze',side_effect=infer))
        jobs=FakeJobs();server=AppServer(('127.0.0.1',0),jobs);server.daemon_threads=False
        self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever,daemon=True).start();base=f'http://127.0.0.1:{server.server_port}'
        with sync_playwright() as p,p.chromium.launch(executable_path=str(find_chrome()),headless=True) as browser:
            page=browser.new_page(viewport={'width':1440,'height':1050});errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
            page.goto(base+'/ai-config')
            expect(page.locator('#profile-list button')).to_have_count(1)
            for name,key,model in [('Model A',KEY+'-A','model-a'),('Model B',KEY+'-B','model-b')]:
                page.locator('#profile-new').click();page.locator('#profile-name').fill(name)
                page.locator('#settings-provider').select_option('9router');page.locator('#settings-model').fill(model)
                page.locator('#settings-key').fill(key);page.locator('#settings-save').click()
                expect(page.locator('#settings-status')).to_contain_text(model)
                expect(page.locator('#settings-key')).to_have_value('')
            saved=profiles.public();a=next(row['id'] for row in saved['items'] if row['name']=='Model A');b=next(row['id'] for row in saved['items'] if row['name']=='Model B')
            expect(page.locator('#profile-list button')).to_have_count(3)
            page.goto(base+f'/analysis/ai?selected={post}')
            page.locator('#ai-profile-picker').select_option(a)
            expect(page.locator('#ai-model')).to_have_value('model-a')
            page.locator('#ai-run').click();expect(page.locator('#ai-result')).to_contain_text('Có tuyên bố cần kiểm chứng')
            page.locator('#ai-profile-picker').select_option(b)
            expect(page.locator('#ai-model')).to_have_value('model-b')
            page.locator('#ai-run').click();expect(page.locator('#ai-status')).to_contain_text('Đã nhận')
            self.assertEqual(seen,[(KEY+'-A','model-a'),(KEY+'-B','model-b')])
            page.goto(base+'/');page.locator('#sources').fill('nội dung công khai')
            page.locator('#open-crawl-config').click();page.locator('#crawl-ai-profile').select_option(a)
            expect(page.locator('#crawl-ai-model')).to_have_value('model-a')
            page.locator('#apply-crawl-config').click();page.locator('#start-button').click()
            expect(page.locator('#job-badge')).to_have_text('Đang thu thập')
            self.assertEqual(jobs.configs[0]['ai_profile_id'],a)
            self.assertNotIn(KEY,json.dumps(jobs.configs[0]))
            page.locator('#stop-button').click();expect(page.locator('#job-badge')).to_have_text('Đã dừng')
            page.locator('#open-crawl-config').click()
            page.locator('input[name="crawler"][value="browser_use"]').check()
            page.locator('#browser-use-profile').select_option(b)
            expect(page.locator('#browser-use-model')).to_have_value('model-b')
            page.locator('#apply-crawl-config').click();page.locator('#start-button').click();expect(page.locator('#job-badge')).to_have_text('Đang thu thập')
            self.assertEqual(jobs.configs[1]['browser_use_profile_id'],b)
            self.assertEqual(jobs.configs[1]['ai_profile_id'],a)
            page.goto(base+'/ai-config');page.set_viewport_size({'width':390,'height':844})
            self.assertTrue(page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
            self.assertEqual(errors,[])
