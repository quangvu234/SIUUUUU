"""Video text joins caption as a separate, timed source; public permalink scope stays exact."""
import asyncio
import hashlib
import io
import json
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock,patch

from playwright.sync_api import sync_playwright,expect
from fb_scraper.analysis.ai import config,inputs,client,service
from fb_scraper.browser.launcher import find_chrome
from fb_scraper.media import store
from fb_scraper.posts import video_download,single
from fb_scraper.posts import video_streams
from fb_scraper.posts.parser import parse_article
from fb_scraper.storage import database as storage
from fb_scraper.storage.crawl_store import crawl_run,record_discovery
from fb_scraper.web.collection import videos
from fb_scraper.web.collection.sources import RunRequest,build_plan
from fb_scraper.web.server import AppServer
from tests.persistence_fixtures import PersistenceFixture
from tests.test_ai import KEY
from tests.test_media_pipeline import wav_bytes
from tests.editorial_fixtures import envelope,neutral
from tests.test_web import FakeJobs

URL='https://www.facebook.com/page/posts/123'
CDN='https://video.example.fbcdn.net/public.mp4'


def article(identity='123',text='Caption của bài viết để kiểm tra.',**values):
    return {'text':text,'author':'Tác giả','imgs':[],'labels':[],'public_post':True,
            'links':[{'href':URL.replace('123',identity),'text':'1 giờ'}],**values}


class CrawlVideoTests(PersistenceFixture,unittest.TestCase):
    def setUp(self):
        super().setUp();self.db=storage.init_db();self.addCleanup(self.db.close)
        config.save({'provider':'9router','base_url':'http://127.0.0.1:20128/v1','model':'cx/gpt-6-luna',
                     'api_key':KEY,'editorial_enabled':True,'comment_sentiment_enabled':False,'audit_calls':False})
        self.caption='Caption gốc của bài viết để đối chiếu nội dung.'
        self.post=storage.save_post(self.db,{'post_id':'123','url':URL,'text':self.caption})

    def video(self,local=True):
        path=storage.DATA/'media'/'originals'/'sample.wav';path.parent.mkdir(parents=True,exist_ok=True)
        if local:path.write_bytes(wav_bytes(2))
        with self.db:
            return self.db.execute('INSERT INTO media(post_id,media_type,media_url,file_path,file_hash,metadata) VALUES(?,?,?,?,?,?)',
                (self.post,'video',CDN,str(path) if local else None,
                 hashlib.sha256(path.read_bytes()).hexdigest() if local else None,'{}')).lastrowid

    def test_blob_and_short_caption_are_retained_as_video_post(self):
        item=parse_article(article(text='',video_count=1,videos=[]),'kw:test')
        self.assertEqual(item['post_id'],'123');self.assertEqual(item['media'][0]['media_url'],URL)
        self.assertTrue(item['media'][0]['metadata']['public_post'])

    def test_source_plan_selects_one_permalink_and_rejects_ambiguous_scope(self):
        self.assertEqual(build_plan(RunRequest(sources=URL))[0]['kind'],'post')
        for payload in ({'sources':URL+'\n'+URL.replace('123','124'),'mode':'post'},
                        {'sources':'https://www.facebook.com/page','mode':'post'},
                        {'sources':URL,'crawler':'browser_use'}):
            with self.subTest(payload=payload),self.assertRaises(ValueError):build_plan(RunRequest(**payload))

    def test_native_download_is_bounded_and_rejects_partial_or_external_media(self):
        class Response(io.BytesIO):
            status=200
            headers={'Content-Type':'video/mp4','Content-Length':'5'}
            def geturl(self):return CDN
        fake=SimpleNamespace(open=lambda *args,**kwargs:Response(b'video'))
        with patch.object(video_download,'build_opener',return_value=fake):
            path,digest,size=video_download.download(CDN)
        self.assertEqual(path.read_bytes(),b'video');self.assertEqual(size,5)
        self.assertEqual(digest,hashlib.sha256(b'video').hexdigest())
        with patch.object(video_download,'MAX_UPLOAD',2),patch.object(video_download,'build_opener',return_value=fake),self.assertRaises(ValueError):video_download.download(CDN)
        for url in ('http://video.example.fbcdn.net/x','https://fbcdn.net.evil.example/x','https://127.0.0.1/x','file:///video.mp4'):
            with self.subTest(url=url),self.assertRaises(ValueError):video_download.download(url)
        class Partial(Response):
            status=206
            headers={'Content-Type':'video/mp4','Content-Length':'5','Content-Range':'bytes 5-9/10'}
        with patch.object(video_download,'build_opener',return_value=SimpleNamespace(open=lambda *args,**kwargs:Partial(b'video'))),self.assertRaises(ValueError):video_download.download(CDN)
        self.assertEqual(len(list(path.parent.glob('*.mp4'))),1)
        self.assertEqual(list(path.parent.glob('*.part')),[])

    def test_crawl_waits_for_text_then_luna_receives_caption_and_timed_transcript(self):
        media=self.video();real_enqueue=store.enqueue;words='Nội dung lời nói thực tế trích từ video.'
        def processed(identity,payload):
            task=real_enqueue(identity,payload)
            if not task['cached']:
                with store.connect() as db:
                    with db:db.execute("UPDATE media_processing_runs SET status='running' WHERE id=?",(task['run_id'],))
                    store.publish(db,task['run_id'],[{'kind':'transcript','start_ms':100,'end_ms':1500,'text':words}],{'duration_ms':2000})
            return task
        with crawl_run(self.db,{'video_text':True}) as run:
            record_discovery(self.db,{'name':'kw:test','url':URL},{'post_id':'123'},'saved')
            with patch.object(store,'enqueue',side_effect=processed):
                report=asyncio.run(videos.prepare(self.db,SimpleNamespace(),run,lambda **event:None))
                cached=asyncio.run(videos.prepare(self.db,SimpleNamespace(),run,lambda **event:None))
        self.assertEqual(report['completed'],1,report);self.assertTrue(cached['items'][0]['cached'])
        prepared=inputs.prepare({'post_id':self.post},config.load())
        self.assertEqual(prepared['media_coverage']['with_text'],1)
        self.assertEqual(prepared['segments'][0]['text'],self.caption)
        speech=next(item for item in prepared['segments'] if item['source_id'].startswith('transcript:'))
        self.assertEqual(speech['text'],words);self.assertEqual(speech['location']['t_sec'],.1)
        def transport(path,settings,payload):
            wire=json.dumps(payload,ensure_ascii=False)
            self.assertIn(words,wire);self.assertIn(self.caption,wire)
            self.assertEqual(settings['model'],'cx/gpt-6-luna')
            return envelope(neutral(self.post))
        with patch.object(client,'request',side_effect=transport):result=service.analyze({'post_id':self.post})
        self.assertEqual(result['requested_model'],'cx/gpt-6-luna')
        self.assertEqual(self.db.execute('SELECT content FROM posts WHERE id=?',(self.post,)).fetchone()[0],self.caption)

    def test_unavailable_video_preserves_caption_and_marks_analysis_coverage(self):
        self.video(local=False)
        with crawl_run(self.db,{'video_text':True}) as run:
            record_discovery(self.db,{'name':'kw:test','url':URL},{'post_id':'123'},'saved')
            with patch.object(videos,'acquire',new=AsyncMock(side_effect=ValueError('Không tải được video'))):
                report=asyncio.run(videos.prepare(self.db,SimpleNamespace(),run,lambda **event:None))
        self.assertEqual(report['failed'],1);self.assertEqual(run.status,'partial')
        with patch.object(client,'request',return_value=envelope(neutral(self.post))):result=service.analyze({'post_id':self.post})
        self.assertEqual(result['input_snapshot']['media_coverage']['without_text'],1)
        self.assertIn('Còn video',result['result']['limitations'][0])


class SinglePostTests(unittest.IsolatedAsyncioTestCase):
    async def test_single_permalink_never_substitutes_recommendation_or_private_post(self):
        for raw,success in (([article('124'),article()],True),([article('124')],False),([article(public_post=False)],False)):
            page=SimpleNamespace(url=URL,evaluate=AsyncMock(return_value=raw),close=AsyncMock())
            context=SimpleNamespace(new_page=AsyncMock(return_value=page));captured=[]
            async def pipeline(*args,**kwargs):
                async for item in kwargs['post_iterator']:captured.append(item)
            with patch.object(single,'open_page',new=AsyncMock()),patch.object(single,'human_pause',new=AsyncMock()),patch.object(single,'expand_see_more',new=AsyncMock()),patch.object(single,'collect_source_posts',side_effect=pipeline):
                if success:await single.collect(context,None,URL,None,set(),None)
                else:
                    with self.assertRaises(ValueError):await single.collect(context,None,URL,None,set(),None)
            self.assertEqual([item['post_id'] for item in captured],['123'] if success else [])
            page.close.assert_awaited_once()

    async def test_redirect_to_another_post_is_rejected(self):
        page=SimpleNamespace(url=URL.replace('123','124'),evaluate=AsyncMock(),close=AsyncMock())
        context=SimpleNamespace(new_page=AsyncMock(return_value=page))
        async def pipeline(*args,post_iterator,**kwargs):
            async for _ in post_iterator:self.fail('Must not yield another post')
        with patch.object(single,'open_page',new=AsyncMock()),patch.object(single,'human_pause',new=AsyncMock()),patch.object(single,'collect_source_posts',side_effect=pipeline):
            with self.assertRaisesRegex(ValueError,'chuyển sang bài khác'):
                await single.collect(context,None,URL,None,set(),None)
        page.evaluate.assert_not_awaited();page.close.assert_awaited_once()


class CrawlVideoUITests(PersistenceFixture,unittest.TestCase):
    def test_select_single_post_and_video_text_options_in_browser(self):
        config.save({'api_key':KEY});self.enterContext(patch.object(AppServer,'browser_ready',return_value=False))
        jobs=FakeJobs();server=AppServer(('127.0.0.1',0),jobs);server.daemon_threads=False
        self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        with sync_playwright() as p,p.chromium.launch(executable_path=str(find_chrome()),headless=True) as browser:
            page=browser.new_page(viewport={'width':1440,'height':1100});errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
            page.goto(f'http://127.0.0.1:{server.server_port}/')
            expect(page.locator('[data-collect-kind]')).to_have_count(2)
            expect(page.locator('#source-mode option[value=post]')).to_have_count(0)
            page.get_by_role('button',name='Theo URL',exact=True).click()
            expect(page.locator('#source-mode')).to_have_value('auto')
            expect(page.locator('#source-hint')).to_contain_text('chỉ lấy đúng bài đó')
            page.locator('#sources').fill(URL);page.locator('#open-crawl-config').click()
            page.locator('#video-frame-ocr').check();page.locator('#apply-crawl-config').click();page.locator('#start-button').click()
            expect(page.locator('#job-badge')).to_have_text('Đang thu thập')
            payload=jobs.configs[0]
            self.assertTrue(payload['video_text']);self.assertTrue(payload['video_frame_ocr'])
            self.assertEqual(payload['plan'][0]['kind'],'post')
            page.set_viewport_size({'width':390,'height':844});self.assertTrue(page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
            own={'id':'123','browser_native_sd_url':CDN};other={'id':'124','browser_native_sd_url':'https://video.example.fbcdn.net/wrong.mp4'}
            page.set_content('<script type="application/json">'+json.dumps([other,own])+'</script>')
            self.assertEqual(page.evaluate(video_download.NATIVE_URLS_JS,'123'),[CDN]);self.assertEqual(errors,[])
            page.set_content('<script type="application/json">'+json.dumps([other,{'permalink_url':'https://www.facebook.com/page/posts/pfbidExample123','media':own}])+'</script>')
            self.assertEqual(page.evaluate(video_download.NATIVE_URLS_JS,'pfbidExample123'),[CDN])
            page.set_content('<script type="application/json">'+json.dumps({'id':'123','videoDeliveryResponseFragment':{'videoDeliveryResponseResult':{'dash_manifests':[{'manifest_xml':'<MPD/>'}]}}})+'</script>')
            self.assertEqual(page.evaluate(video_download.NATIVE_URLS_JS,'123'),[{'dash_manifest':'<MPD/>'}])
            public={'id':'123','creation_story':{'privacy_scope':{'label':'Công khai'},
                'message':{'text':'Caption reel công khai'},'actors':[{'name':'Nguồn'}],
                'attachments':[{'media':{'id':'123'}}]}}
            page.set_content('<script type="application/json">'+json.dumps(public)+'</script>')
            raw=page.evaluate(single.PUBLIC_VIDEO_JS,'123')
            self.assertEqual(raw['text'],'Caption reel công khai');self.assertTrue(raw['public_post'])
            self.assertIsNone(page.evaluate(single.PUBLIC_VIDEO_JS,'124'))
            public['creation_story']['privacy_scope']['label']='Friends'
            page.set_content('<script type="application/json">'+json.dumps(public)+'</script>')
            self.assertIsNone(page.evaluate(single.PUBLIC_VIDEO_JS,'123'))
            public['creation_story']['privacy_scope']['label']='Public'
            public['creation_story']['attachments'][0]['media']['id']='124'
            page.set_content('<script type="application/json">'+json.dumps(public)+'</script>')
            self.assertIsNone(page.evaluate(single.PUBLIC_VIDEO_JS,'123'))


class ClearStreamTests(PersistenceFixture,unittest.TestCase):
    def manifest(self,extra=''):
        return '''<MPD xmlns="urn:mpeg:dash:schema:mpd:2011" type="static" mediaPresentationDuration="PT3S"><Period>
        <AdaptationSet mimeType="video/mp4">'''+extra+'''
        <Representation height="360" bandwidth="100000" codecs="avc1"><BaseURL>https://video.example.fbcdn.net/360.mp4</BaseURL><SegmentBase/></Representation>
        <Representation height="720" bandwidth="200000" codecs="avc1"><BaseURL>https://video.example.fbcdn.net/720.mp4</BaseURL><SegmentBase/></Representation>
        </AdaptationSet><AdaptationSet mimeType="audio/mp4"><Representation bandwidth="64000" codecs="mp4a.40.2"><BaseURL>https://video.example.fbcdn.net/audio.mp4</BaseURL><SegmentBase/></Representation></AdaptationSet>
        </Period></MPD>'''

    def test_selects_bounded_clear_streams_and_rejects_unsupported_resources(self):
        tracks=video_streams.select_tracks(self.manifest())
        self.assertEqual([row['kind'] for row in tracks],['video','audio']);self.assertTrue(tracks[0]['url'].endswith('720.mp4'))
        audio_only='<MPD type="static" mediaPresentationDuration="PT3S"><Period>'+self.manifest().split('</AdaptationSet>',1)[1]
        self.assertEqual([r['kind'] for r in video_streams.select_tracks(audio_only)],['audio'])
        for xml in (self.manifest('<ContentProtection/>'),self.manifest().replace('PT3S','PT31M'),
                    self.manifest().replace('video.example.fbcdn.net','127.0.0.1'),self.manifest('<SegmentTemplate/>'),
                    '<!DOCTYPE MPD><MPD/>'):
            with self.subTest(xml=xml[:100]),self.assertRaises(ValueError):video_streams.select_tracks(xml)

    def test_remux_retains_both_streams_and_archives_source_bytes(self):
        import av
        import numpy as np
        from PIL import Image
        from fractions import Fraction
        from fb_scraper.media import engine
        folder=storage.DATA/'media'/'originals';folder.mkdir(parents=True)
        video=folder/'source-video.mp4';audio=folder/'source-audio.m4a'
        with av.open(str(video),'w') as output:
            stream=output.add_stream('libx264',rate=2);stream.codec_context.width=160;stream.codec_context.height=90;stream.codec_context.pix_fmt='yuv420p'
            for index in range(6):
                frame=av.VideoFrame.from_image(Image.new('RGB',(160,90),(index*30,20,20)))
                for packet in stream.encode(frame):output.mux(packet)
            for packet in stream.encode():output.mux(packet)
        with av.open(str(audio),'w') as output:
            stream=output.add_stream('aac',rate=16000);stream.codec_context.layout='mono'
            for index in range(3):
                frame=av.AudioFrame.from_ndarray(np.zeros((1,16000),dtype=np.float32),format='fltp',layout='mono')
                frame.sample_rate=16000;frame.time_base=Fraction(1,16000);frame.pts=index*16000
                for packet in stream.encode(frame):output.mux(packet)
            for packet in stream.encode():output.mux(packet)
        def downloaded(url,**kwargs):
            path=audio if url.endswith('audio.mp4') else video
            return path,hashlib.sha256(path.read_bytes()).hexdigest(),path.stat().st_size
        with patch.object(video_streams,'download',side_effect=downloaded):
            merged,digest,size,metadata=video_streams.download_clear(self.manifest())
        info=engine.probe(merged);self.assertTrue(info['has_audio']);self.assertTrue(info['has_video'])
        self.assertLess(abs(info['duration_ms']-3000),150)
        self.assertEqual(len(metadata['source_tracks']),2);self.assertEqual(digest,hashlib.sha256(merged.read_bytes()).hexdigest())
        db=storage.init_db();self.addCleanup(db.close)
        post=storage.save_post(db,{'post_id':'stream-test','text':'Nội dung nguồn công khai.'})
        with db:
            identity=db.execute('INSERT INTO media(post_id,media_type,media_url,metadata) VALUES(?,?,?,?)',(post,'video',URL,'{}')).lastrowid
        record={'id':identity,'post_id':post,'metadata':{'public_post':True,'video_page_url':URL},'media_url':URL}
        with patch.object(video_download,'resolve',new=AsyncMock(return_value=[{'dash_manifest':self.manifest()}])),patch.object(video_streams,'download_clear',return_value=(merged,digest,size,metadata)):
            asyncio.run(video_download.acquire(SimpleNamespace(),db,record))
        self.assertEqual(db.execute('SELECT count(*) FROM media_blobs WHERE media_id=?',(identity,)).fetchone()[0],2)
