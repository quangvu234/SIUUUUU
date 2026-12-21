"""Per-step credentials on real pipelines with synthetic responses and isolated data."""
import asyncio
import json
import threading
import unittest
from unittest.mock import patch
from playwright.sync_api import sync_playwright,expect
from fb_scraper.analysis.ai import config,profiles,stages,service,client,batch
from fb_scraper.browser.launcher import find_chrome
from fb_scraper.storage import database as storage
from fb_scraper.storage.crawl_store import crawl_run,record_discovery
from fb_scraper.web.collection import analysis as collection_analysis
from fb_scraper.web.server import AppServer
from fb_scraper.web.api import ai
from tests.persistence_fixtures import PersistenceFixture
from tests.test_ai import KEY
from tests.editorial_fixtures import envelope,neutral
from tests.test_comment_sentiment import add_comments,sentiment_response
from tests.test_web import FakeJobs


class AIStageTests(PersistenceFixture,unittest.TestCase):
    def setUp(self):
        super().setUp();self.db=storage.init_db();self.addCleanup(self.db.close)
        config.save({'api_key':KEY,'editorial_enabled':True,'include_author_comments':False,'audit_calls':False})
        self.ids={}
        for name in ('post','comments','image','video'):
            self.ids[name]=profiles.upsert({'name':name,'provider':'9router','base_url':'http://127.0.0.1:20128/v1',
                'model':'model-'+name,'api_key':KEY+'-'+name})['saved_id']
        self.post=storage.save_post(self.db,{'post_id':'stages-post','text':'Thông báo trồng cây tại khu dân cư.'})
        add_comments(self.db,self.post)

    def assign(self):return stages.save({'assignments':self.ids})

    def test_stage_save_validation_and_assigned_profile_deletion_are_safe(self):
        self.assign();before=config._path().read_bytes()
        for value in ({'unknown':self.ids['post']},{'post':'not-real'},[],{'post':True}):
            with self.subTest(value=value),self.assertRaises(ValueError):stages.save({'assignments':value})
            self.assertEqual(config._path().read_bytes(),before)
        with self.assertRaises(ValueError):profiles.delete(self.ids['comments'])
        self.assertNotIn(KEY,json.dumps(stages.public()))
        with patch.object(batch.QUEUE,'active',return_value=True):
            self.assertEqual(ai.handle_post(ai.PREFIX+'stages',{'assignments':{}})[1],400)
        stages.save({'assignments':{'comments':None}});profiles.delete(self.ids['comments'])

    def test_content_type_and_comments_use_four_distinct_models_and_keys(self):
        self.assign();calls=[]
        def transport(path,settings,payload):
            source=json.loads(payload['messages'][1]['content'])
            kind='comments' if 'comments' in source else stages.detect(self.post)
            calls.append((kind,settings['model'],settings['api_key']))
            return sentiment_response(payload) if kind=='comments' else envelope(neutral(self.post))
        with patch.object(client,'request',side_effect=transport):
            for kind in ('post','image','video'):
                if kind!='post':
                    with self.db:self.db.execute('INSERT INTO media(post_id,media_type,metadata) VALUES(?,?,?)',
                                               (self.post,kind,'{}'))
                result=service.analyze({'post_id':self.post})
                self.assertEqual(result['config_snapshot']['stage_routing']['primary_stage'],kind)
                self.assertEqual(result['result']['comment_sentiment']['profile_id'],self.ids['comments'])
                self.assertEqual(result['result']['comment_sentiment']['requested_model'],'model-comments')
                self.assertNotIn(KEY,json.dumps(result))
        self.assertEqual(calls,[(kind,'model-'+kind,KEY+'-'+kind) for primary in ('post','image','video') for kind in (primary,'comments')])

    def test_manual_override_changes_content_model_but_keeps_comment_assignment(self):
        self.assign();plan=stages.capture(self.ids['post'])
        main,comments,snapshot=stages.resolve(plan,'video')
        self.assertEqual(main['model'],'model-post');self.assertEqual(comments['model'],'model-comments')
        self.assertEqual(snapshot['primary_stage'],'video')
        stages.save({'assignments':{'comments':None}})
        main,comments,_=stages.resolve(stages.capture(),'video')
        self.assertEqual(main['api_key'],comments['api_key'])

    def test_batch_keeps_assigned_steps_when_global_assignment_changes(self):
        self.assign();queue=batch.BatchQueue(self.data/'.stages-batch.json')
        with patch.object(queue,'_launch',side_effect=lambda value:value):state=queue.start()
        self.assertEqual(state['stage_plan']['routes']['video']['id'],self.ids['video'])
        state.update(status='paused');batch.write(queue._path(),state)
        stages.save({'assignments':{'video':self.ids['post']}})
        with patch.object(queue,'_launch',side_effect=lambda value:value):resumed=queue.resume()
        self.assertEqual(resumed['stage_plan']['routes']['video']['id'],self.ids['video'])
        profiles.upsert({'id':self.ids['comments'],'name':'comments','model':'changed'})
        with self.assertRaisesRegex(ValueError,'thay đổi'):queue.resume()
        # Stopping must remain available even if a saved step changed.
        queue.pause()

    def test_batch_without_steps_does_not_adopt_new_assignments_after_pause(self):
        queue=batch.BatchQueue(self.data/'.stages-batch.json')
        with patch.object(queue,'_launch',side_effect=lambda value:value):state=queue.start()
        self.assertIs(state['stage_plan'],False)
        self.assign();batch.write(queue._path(),state);calls=[]
        def transport(path,settings,payload):
            calls.append(settings['api_key'])
            return sentiment_response(payload) if 'comments' in json.loads(payload['messages'][1]['content']) else envelope(neutral(self.post))
        with patch.object(client,'request',side_effect=transport):
            queue._process(0,self.post,profile_id=state['profile_id'],profile_revision=state['profile_revision'],stage_plan=state['stage_plan'])
        self.assertEqual(calls,[KEY,KEY])

    def test_crawl_uses_pinned_video_and_comment_profiles_with_no_model_override(self):
        self.assign();plan=stages.capture();calls=[]
        with self.db:self.db.execute('INSERT INTO media(post_id,media_type,metadata) VALUES(?,?,?)',(self.post,'video','{}'))
        def transport(path,settings,payload):
            calls.append((settings['model'],settings['api_key']))
            return sentiment_response(payload) if settings['model']=='model-comments' else envelope(neutral(self.post))
        self.assertIsNone(collection_analysis.validate_start('ai'))
        with crawl_run(self.db,{'analysis_mode':'ai','ai_stage_plan':plan}) as run:
            record_discovery(self.db,{'name':'test','url':'https://www.facebook.com/search/posts?q=test'},
                             {'post_id':'stages-post'},'saved')
            with patch.object(client,'request',side_effect=transport):
                asyncio.run(collection_analysis.analyze(self.db,run,'ai',lambda **event:None,stage_plan=plan))
        self.assertEqual(calls,[('model-video',KEY+'-video'),('model-comments',KEY+'-comments')])
        self.assertEqual(run.config['analysis']['succeeded'],1)
        self.assertNotIn(KEY,json.dumps(run.config))

    def test_changed_crawl_step_pauses_without_losing_pending_posts(self):
        self.assign();plan=stages.capture()
        profiles.upsert({'id':self.ids['comments'],'name':'comments','model':'changed'})
        with crawl_run(self.db,{'analysis_mode':'ai','ai_stage_plan':plan}) as run:
            record_discovery(self.db,{'name':'test','url':'https://www.facebook.com/search/posts?q=test'},
                             {'post_id':'stages-post'},'saved')
            with patch.object(client,'request',side_effect=AssertionError('No network')):
                asyncio.run(collection_analysis.analyze(self.db,run,'ai',lambda **event:None,stage_plan=plan))
        self.assertEqual(run.config['analysis']['status'],'paused')
        self.assertEqual(run.config['analysis']['pending_post_ids'],[self.post])
        self.assertEqual(run.config['analysis']['failed'],0)

    def test_comment_failure_does_not_discard_post_and_profile_changes_invalidate_cache(self):
        self.assign()
        def transport(path,settings,payload):
            if settings['model']=='model-comments':raise client.AIError('test failure','authentication')
            return envelope(neutral(self.post))
        with patch.object(client,'request',side_effect=transport) as sender:
            first=service.analyze({'post_id':self.post})
            self.assertEqual(first['result']['comment_sentiment']['status'],'failed')
            cached=service.analyze({'post_id':self.post});self.assertTrue(cached['cached'])
            self.assertEqual(sender.call_count,2)
            stages.save({'assignments':{'comments':self.ids['image']}})
            next_result=service.analyze({'post_id':self.post})
            self.assertFalse(next_result['cached']);self.assertEqual(next_result['result']['alert']['decision'],'NO_ALERT')


class AIStageBrowserTests(AIStageTests):
    def test_assign_models_in_ui_and_automatic_mode_is_used_for_jobs(self):
        self.enterContext(patch.object(AppServer,'browser_ready',return_value=False))
        jobs=FakeJobs();server=AppServer(('127.0.0.1',0),jobs);server.daemon_threads=False
        self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever,daemon=True).start();base=f'http://127.0.0.1:{server.server_port}'
        with sync_playwright() as p,p.chromium.launch(executable_path=str(find_chrome()),headless=True) as browser:
            page=browser.new_page(viewport={'width':1440,'height':1100});errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
            page.goto(base+'/ai-config')
            for key,identity in self.ids.items():page.locator('#stage-'+key).select_option(identity)
            page.locator('#stage-save').click();expect(page.locator('#stage-status')).to_contain_text('Đã lưu')
            self.assertEqual(stages.assignments(),self.ids)
            page.reload();expect(page.locator('#stage-video')).to_have_value(self.ids['video'])
            page.set_viewport_size({'width':390,'height':844})
            self.assertTrue(page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
            page.goto(base+'/analysis/ai?selected='+str(self.post))
            expect(page.locator('#ai-profile-picker')).to_have_value('')
            expect(page.locator('#ai-run')).to_have_text('Phân tích theo từng bước')
            def transport(path,settings,payload):
                return sentiment_response(payload) if settings['model']=='model-comments' else envelope(neutral(self.post))
            with patch.object(client,'request',side_effect=transport):
                page.locator('#ai-run').click()
                expect(page.locator('#ai-result .comment-sentiment')).to_contain_text('model-comments')
                expect(page.locator('#ai-result .ai-technical')).to_contain_text('model-post')
                expect(page.locator('#ai-result .ai-technical')).to_contain_text('model-comments')
            page.get_by_role('tab',name='Theo lượt thu thập',exact=True).click()
            expect(page.locator('#ai-batch-profile')).to_have_value('')
            page.goto(base+'/')
            expect(page.locator('#crawl-ai-profile')).to_have_value('')
            expect(page.locator('#crawl-ai-model')).to_be_disabled()
            page.locator('#sources').fill('nội dung công khai');page.locator('#start-button').click()
            expect(page.locator('#job-badge')).to_have_text('Đang thu thập')
            self.assertIsNone(jobs.configs[0]['ai_profile_id']);self.assertIsNone(jobs.configs[0]['ai_model'])
            self.assertEqual(errors,[])
