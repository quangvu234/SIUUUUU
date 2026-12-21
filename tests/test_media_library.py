"""Media grid, independent multimodal inference and immutable analysis history."""
import base64
import hashlib
import io
import json
import sqlite3
import threading
import unittest
from contextlib import closing
from unittest.mock import patch

from PIL import Image
from playwright.sync_api import sync_playwright, expect

from fb_scraper.analysis.ai import client, config, profiles
from fb_scraper.browser.launcher import find_chrome
from fb_scraper.media import store, visual_analysis as visual
from fb_scraper.media.library import listing
from fb_scraper.storage import database as storage
from fb_scraper.storage.schema import SCHEMA_VERSION
from fb_scraper.web.server import AppServer
from tests.persistence_fixtures import PersistenceFixture
from tests.test_web import FakeJobs


def picture(color='blue'):
    stream=io.BytesIO();Image.new('RGB',(180,120),color).save(stream,format='PNG');return stream.getvalue()


def response(model='vision-served', index=0):
    result={'summary':'Ảnh có một vùng màu xanh.','visible_text':'','observations':[{'description':'Vùng màu trong ảnh.','frame_indices':[index]}], 'limitations':['Chưa xác minh nguồn gốc ảnh.']}
    return {'model':model,'choices':[{'finish_reason':'stop','message':{'content':json.dumps(result)}}], 'usage':{'prompt_tokens':100,'completion_tokens':50,'total_tokens':150}}


class MediaLibraryTests(PersistenceFixture,unittest.TestCase):
    def setUp(self):
        super().setUp();self.db=storage.init_db();self.addCleanup(self.db.close)
        config.save({'api_key':'synthetic-media-vision-key','model':'vision-one'})
        self.profile=profiles.public()['active_id']
        data=picture();self.imported=store.ingest(io.BytesIO(data),len(data),'Ảnh mẫu.png')
        self.identity=self.imported['media_id']

    def request(self,**overrides):
        return {'media_id':self.identity,'profile_id':self.profile,'model':'vision-selected',**overrides}

    def test_images_import_catalog_comment_parent_and_pagination_without_inference(self):
        parent=storage.save_post(self.db,{'post_id':'comment-parent','text':'Bài chứa ảnh trong bình luận','top_comments':[{'comment_id':'c1','text':'Ảnh bình luận'}]})
        comment=self.db.execute('SELECT id FROM comments WHERE post_id=?',(parent,)).fetchone()[0]
        with self.db:
            self.db.execute("INSERT INTO media(comment_id,media_type,file_path,metadata) VALUES(?,'image',NULL,'{}')",(comment,))
        with patch.object(client,'request') as sender:
            data=listing({'limit':['1']});self.assertEqual(data['total'],2);self.assertEqual(len(data['items']),1)
            self.assertEqual(data['items'][0]['post_id'],parent)
            self.assertEqual(data['items'][0]['post_url'],'/posts/detail?post_id='+str(parent))
            self.assertFalse(data['items'][0]['available'])
            self.assertEqual(listing({'kind':['video']})['total'],0)
            self.assertEqual(listing({'q':['Ảnh mẫu']})['total'],1)
            sender.assert_not_called()
        for params in ({'kind':['invalid']},{'limit':['999']},{'offset':['-1']}):
            with self.assertRaises(ValueError):listing(params)

    def test_visual_request_selected_model_pixels_history_and_no_post_analysis(self):
        before=self.db.execute('SELECT data_version FROM posts WHERE id=?',(self.imported['post_id'],)).fetchone()
        with patch.object(client,'request',return_value=response()) as sender:
            first=visual.analyze(self.request());visual.analyze(self.request(model='vision-two'))
        settings,payload=sender.call_args.args[1:]
        self.assertEqual(settings['model'],'vision-two');self.assertEqual(payload['model'],'vision-two')
        content=payload['messages'][1]['content'];url=next(item['image_url']['url'] for item in content if item['type']=='image_url')
        image=Image.open(io.BytesIO(base64.b64decode(url.split(',')[1])));self.assertEqual(image.size,(180,120))
        history=visual.history(self.identity)['items'];self.assertEqual(len(history),2)
        self.assertEqual(history[0]['requested_model'],'vision-two');self.assertEqual(history[1]['id'],first['id'])
        self.assertEqual(history[0]['prompt_version'],visual.PROMPT_VERSION)
        self.assertNotIn('api_key',json.dumps(history));self.assertNotIn('data:image',json.dumps(history))
        self.assertEqual(self.db.execute('SELECT count(*) FROM groq_assessments').fetchone()[0],0)
        self.assertEqual(self.db.execute('SELECT data_version FROM posts WHERE id=?',(self.imported['post_id'],)).fetchone(),before)
        self.assertEqual(self.db.execute("SELECT count(*) FROM model_calls WHERE capability='vision' AND status='succeeded'").fetchone()[0],2)

    def test_invalid_frame_rejected_and_model_error_not_retried(self):
        with patch.object(client,'request',return_value=response(index=20)) as sender:
            with self.assertRaises(client.AIError):visual.analyze(self.request())
            sender.assert_called_once()
        self.assertEqual(visual.history(self.identity)['items'],[])
        self.assertEqual(self.db.execute("SELECT status FROM model_calls").fetchone()[0],'failed')
        with patch.object(client,'request',side_effect=client.AIError('Không hỗ trợ hình ảnh','http_error')) as sender:
            with self.assertRaises(client.AIError):visual.analyze(self.request())
            sender.assert_called_once()

    def test_media_merge_keeps_visual_history_and_exports_structured_results(self):
        from fb_scraper.storage.media_store import write_media
        path,digest=self.db.execute('SELECT file_path,file_hash FROM media WHERE id=?',(self.identity,)).fetchone()
        with self.db:
            duplicate=self.db.execute("INSERT INTO media(post_id,media_type,file_path,file_hash,media_url) VALUES(?,'image',?,?,?)",(self.imported['post_id'],path,digest,'https://example.test/photo')).lastrowid
        with patch.object(client,'request',return_value=response()):visual.analyze(self.request(media_id=duplicate))
        with self.db:write_media(self.db,[{'media_type':'image','file_path':path,'media_url':'https://example.test/photo'}],post_id=self.imported['post_id'])
        self.assertEqual(len(visual.history(self.identity)['items']),1)
        self.assertEqual(visual.history(duplicate)['items'],[])
        self.assertTrue(storage.export_jsonl(self.db))
        exported=json.loads((storage.DATA/'media_ai_analyses.jsonl').read_text(encoding='utf-8'))
        self.assertIsInstance(exported['result'],dict);self.assertEqual(exported['media_id'],self.identity)

    def test_missing_changed_external_files_and_invalid_payload_never_call_model(self):
        with patch.object(client,'request') as sender:
            for payload in (self.request(media_id=True),self.request(profile_id=''),self.request(instruction=1),self.request(extra=True)):
                with self.assertRaises(ValueError):visual.analyze(payload)
            row=self.db.execute('SELECT file_path FROM media WHERE id=?',(self.identity,)).fetchone()
            from fb_scraper.storage.media_store import absolute_path
            absolute_path(row[0]).write_bytes(picture('red'))
            with self.assertRaisesRegex(ValueError,'hash'):visual.analyze(self.request())
            with self.db:self.db.execute('UPDATE media SET file_path=? WHERE id=?',(str(self.temporary.name)+'/external.png',self.identity))
            with self.assertRaises(ValueError):visual.analyze(self.request())
            sender.assert_not_called()

    def test_video_analysis_samples_actual_frames_and_reports_audio_coverage(self):
        import av
        path=storage.DATA/'media'/'originals'/'fixture.mp4';path.parent.mkdir(parents=True,exist_ok=True)
        with av.open(str(path),'w') as output:
            stream=output.add_stream('libx264',rate=2);stream.codec_context.width=160;stream.codec_context.height=90;stream.codec_context.pix_fmt='yuv420p'
            for color in ['red','green','blue','white']:
                for packet in stream.encode(av.VideoFrame.from_image(Image.new('RGB',(160,90),color))):output.mux(packet)
            for packet in stream.encode():output.mux(packet)
        with self.db:
            cursor=self.db.execute("INSERT INTO media(post_id,media_type,file_path,file_hash,metadata) VALUES(?,'video',?,?,'{}')",(self.imported['post_id'],str(path),hashlib.sha256(path.read_bytes()).hexdigest()))
        with patch.object(client,'request',return_value=response()) as sender:
            result=visual.analyze(self.request(media_id=cursor.lastrowid))
        snapshot=result['input_snapshot'];self.assertEqual(snapshot['coverage'],'sampled_frames');self.assertFalse(snapshot['audio_included'])
        self.assertGreater(snapshot['duration_sec'],0);self.assertTrue(all(frame['t_sec']>=0 for frame in snapshot['frames']))
        content=sender.call_args.args[2]['messages'][1]['content']
        self.assertEqual(sum(item['type']=='image_url' for item in content),len(snapshot['frames']))

    def test_v15_upgrade_preserves_post_versions_reviews_and_creates_backup(self):
        version=self.db.execute('SELECT data_version FROM posts').fetchall()
        with self.db:self.db.execute('DROP TABLE media_ai_analyses');self.db.execute('PRAGMA user_version=15')
        reopened=storage.init_db();self.addCleanup(reopened.close)
        self.assertEqual(reopened.execute('PRAGMA user_version').fetchone()[0],SCHEMA_VERSION)
        self.assertEqual(reopened.execute('SELECT data_version FROM posts').fetchall(),version)
        self.assertEqual(reopened.execute('PRAGMA foreign_key_check').fetchall(),[])
        backups=list(self.data.glob('posts.before-v16-*.db'));self.assertEqual(len(backups),1)
        with closing(sqlite3.connect(backups[0])) as backup:self.assertEqual(backup.execute('PRAGMA user_version').fetchone()[0],15)


class MediaGridUITests(PersistenceFixture,unittest.TestCase):
    def test_grid_links_select_upload_model_analysis_history_and_mobile(self):
        super().setUp()
        db=storage.init_db();self.addCleanup(db.close)
        config.save({'api_key':'synthetic-media-grid-key','model':'vision-default'})
        profile=profiles.upsert({'name':'Vision độc lập','provider':'9router','base_url':'http://127.0.0.1:20128/v1','model':'vision-custom','api_key':'synthetic-grid-other-key'})['saved_id']
        for n in range(26):
            image=picture();store.ingest(io.BytesIO(image),len(image),f'Ảnh {n}.png')
        self.enterContext(patch.object(AppServer,'browser_ready',return_value=False))
        server=AppServer(('127.0.0.1',0),FakeJobs());self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever,daemon=True).start();base=f'http://127.0.0.1:{server.server_port}'
        sender=self.enterContext(patch.object(client,'request',side_effect=lambda path,settings,payload=None: {'data':[{'id':'vision-custom'},{'id':'vision-overridden'}]} if path=='models' else response()))
        with sync_playwright() as p,p.chromium.launch(executable_path=str(find_chrome()),headless=True) as browser:
            page=browser.new_page(viewport={'width':1440,'height':1000});errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
            page.goto(base+'/posts/media');expect(page.locator('#page-title')).to_have_text('Media')
            expect(page.locator('.media-grid-card')).to_have_count(24)
            expect(page.locator('#app-sidebar a[href="/posts/media"]')).to_have_text('Media')
            self.assertGreaterEqual(page.locator('.media-grid-card').nth(1).bounding_box()['x']-page.locator('.media-grid-card').first.bounding_box()['x'],150)
            page.get_by_role('button',name='Sau',exact=True).click();expect(page.locator('.media-grid-card')).to_have_count(2)
            page.locator('.media-grid-link').first.click();expect(page.locator('#detail-body')).to_be_visible();self.assertIn('/posts/detail?',page.url)
            page.go_back();expect(page.locator('.media-grid-card')).to_have_count(2)
            page.goto(base+'/posts/media');page.locator('.media-grid-select').first.check();expect(page.locator('#media-ai-panel')).to_be_visible()
            expect(page.locator('#media-selection-count')).to_have_text('Đã chọn 1 media')
            page.locator('#media-ai-profile').select_option(profile);expect(page.locator('#media-ai-model')).to_have_value('vision-custom')
            page.locator('#media-ai-load-models').click();expect(page.locator('#media-ai-message')).to_contain_text('Đã tải 2 model')
            expect(page.locator('#media-model-options option')).to_have_count(2)
            guarded=page.request.post(base+'/api/av/analyze',data={'media_id':1,'profile_id':profile})
            self.assertEqual(guarded.status,403)
            page.locator('#media-ai-model').fill('vision-overridden')
            page.locator('#media-ai-start').click();expect(page.locator('#media-ai-message')).to_have_text('Hoàn tất 1 media.')
            expect(page.locator('#media-ai-results')).to_contain_text('Ảnh có một vùng màu xanh.')
            self.assertEqual(sender.call_args.args[1]['model'],'vision-overridden')
            self.assertEqual(sender.call_args.args[1]['profile_id'],profile)
            page.locator('.media-grid-card').first.get_by_role('button',name='Kết quả (1)').click()
            expect(page.locator('#media-ai-results .media-ai-result')).to_have_count(1)
            page.locator('#media-ai-clear').click();page.locator('#media-ai-files').set_input_files({'name':'Ảnh mới.png','mimeType':'image/png','buffer':picture('green')})
            page.locator('#media-ai-start').click();expect(page.locator('#media-ai-message')).to_have_text('Hoàn tất 1 media.')
            expect(page.locator('#media-total')).to_have_text('27 media');self.assertEqual(sender.call_count,3)
            page.set_viewport_size({'width':390,'height':844});self.assertTrue(page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
            self.assertEqual(errors,[])
