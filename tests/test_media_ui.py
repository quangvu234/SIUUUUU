"""Kiểm tra thao tác nhập, tìm lời thoại, tua và xem bằng chứng trên trình duyệt."""
import json
import hashlib
import os
import threading
import unittest
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from fb_scraper.analysis.ai import inputs
from fb_scraper.browser.launcher import find_chrome
from fb_scraper.media import store
from fb_scraper.storage import database as storage
from fb_scraper.web.server import AppServer
from tests.persistence_fixtures import PersistenceFixture
from tests.test_media_pipeline import wav_bytes
from tests.test_web import FakeJobs


class MediaUITests(PersistenceFixture, unittest.TestCase):
    def test_upload_transcript_seek_inline_evidence_and_mobile(self):
        try:
            chrome = find_chrome()
        except RuntimeError as error:
            self.skipTest(str(error))
        self.enterContext(patch.object(AppServer, 'browser_ready', return_value=False))
        server = AppServer(('127.0.0.1', 0), FakeJobs())
        self.enterContext(patch.object(server.media_manager, 'start'))
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f'http://127.0.0.1:{server.server_port}'
        with sync_playwright() as toolkit, toolkit.chromium.launch(executable_path=str(chrome), headless=True) as browser:
            page = browser.new_page(viewport={'width': 1440, 'height': 1000})
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto(base + '/posts/media')
            page.locator('.media-extraction > summary').click()
            page.locator('input[name=file]').set_input_files({'name': 'Bản ghi thử.wav', 'mimeType': 'audio/wav', 'buffer': wav_bytes(3)})
            page.get_by_role('button', name='Nhập và xử lý', exact=True).click()
            expect(page.locator('#media-message')).to_contain_text('Đã xếp hàng')
            expect(page.locator('#media-detail')).to_contain_text('Bản ghi thử.wav')
            with store.connect() as db:
                media_id, post_id = db.execute('SELECT id,post_id FROM media').fetchone()
                run_id = db.execute('SELECT id FROM media_processing_runs').fetchone()[0]
                with db:
                    db.execute("UPDATE media_processing_runs SET status='running',owner_pid=? WHERE id=?", (os.getpid(), run_id))
                store.publish(db, run_id, [{'kind': 'transcript', 'start_ms': 1000, 'end_ms': 2000,
                                           'text': 'Một nghiên cứu có 200 người tham gia.'}], {'duration_ms': 3000})
            expect(page.locator('.media-segment')).to_contain_text('200 người', timeout=12000)
            page.get_by_label('Tìm trong bằng chứng').fill('không xuất hiện')
            expect(page.locator('.media-transcript')).to_contain_text('Không có đoạn khớp')
            page.get_by_label('Tìm trong bằng chứng').fill('200')
            page.locator('.media-segment button').click()
            page.wait_for_function("document.querySelector('#media-detail audio').currentTime >= 1")
            settings = {'include_author_comments': False, 'redact_contacts': False, 'max_input_chars': 10000}
            prepared = inputs.prepare({'post_id': post_id}, settings)
            source = prepared['segments'][0]['source_id']
            result = {'intent': 'news', 'suggested_label': 'needs_verification', 'topics': ['science'],
                      'claims': [{'statement': 'Nghiên cứu có 200 người tham gia.', 'source_id': source, 'quote': prepared['segments'][0]['text']}],
                      'reason': 'Cần đối chiếu nghiên cứu.', 'evidence': [{'source_id': source, 'quote': prepared['segments'][0]['text']}], 'missing_information': []}
            with store.connect() as db, db:
                db.execute("""INSERT INTO groq_assessments(post_id,data_version,created_at,requested_model,model,
                    prompt_version,prompt_hash,input_hash,cache_key,config_snapshot,input_snapshot,result,usage)
                    SELECT id,data_version,'2026-12-20','test','test','osint-verification-v1','h','i','c','{}',?,?,'{}'
                    FROM posts WHERE id=?""", (json.dumps(prepared), json.dumps(result), post_id))
            page.goto(base + f'/posts?post_id={post_id}')
            page.get_by_role('tab',name='Phân tích & bằng chứng',exact=True).click()
            panel = page.locator('#post-detail .ai-report .ai-quote').first
            expect(panel.locator('.timed-evidence summary')).to_contain_text('00:00:01–00:00:02')
            panel.locator('.timed-evidence summary').click()
            expect(panel.locator('audio')).to_have_count(1)
            page.get_by_role('tab',name='Bài viết',exact=True).click()
            expect(page.locator('.media-post-panel audio')).to_have_count(1)
            expect(page.get_by_role('link',name='Thêm âm thanh/video vào bài này',exact=True)).to_have_count(0)
            page.goto(base + f'/posts/media?media_id={media_id}')
            expect(page.locator('.media-segment')).to_have_count(1)
            page.set_viewport_size({'width': 390, 'height': 844})
            self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'), 391)
            self.assertEqual(errors, [])

    def test_article_embeds_only_its_existing_images_and_video_without_upload_controls(self):
        import av
        from PIL import Image
        db=storage.init_db();self.addCleanup(db.close)
        image_path=storage.IMG_DIR/'inline.jpg';image_path.parent.mkdir(parents=True,exist_ok=True)
        Image.new('RGB',(160,90),'blue').save(image_path)
        video_path=storage.DATA/'media'/'originals'/'inline.mp4';video_path.parent.mkdir(parents=True,exist_ok=True)
        with av.open(str(video_path),'w') as output:
            stream=output.add_stream('libx264',rate=2)
            stream.codec_context.width,stream.codec_context.height,stream.codec_context.pix_fmt=160,90,'yuv420p'
            for packet in stream.encode(av.VideoFrame.from_image(Image.new('RGB',(160,90),'green'))):output.mux(packet)
            for packet in stream.encode():output.mux(packet)
        cases=[([],0,0),(['image'],1,0),(['video'],0,1),(['image','video'],1,1),(['missing_video'],0,0)]
        for index,(types,_,_) in enumerate(cases):
            identity=storage.save_post(db,{'post_id':'inline-'+str(index),'text':'Bài có media thực tế để kiểm tra hiển thị.',
                'url':'https://www.facebook.com/page/posts/'+str(100+index)})
            for kind in types:
                path=image_path if kind=='image' else video_path if kind=='video' else None
                with db:db.execute('INSERT INTO media(post_id,media_type,media_url,file_path,file_hash,metadata) VALUES(?,?,?,?,?,?)',
                    (identity,'video' if kind=='missing_video' else kind,f'https://example.test/{index}/{kind}',
                     str(path) if path else None,hashlib.sha256(path.read_bytes()).hexdigest() if path else None,'{}'))
        self.enterContext(patch.object(AppServer,'browser_ready',return_value=False))
        server=AppServer(('127.0.0.1',0),FakeJobs());server.daemon_threads=False
        self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        with sync_playwright() as toolkit,toolkit.chromium.launch(executable_path=str(find_chrome()),headless=True) as browser:
            page=browser.new_page(viewport={'width':1440,'height':1000});errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
            for index,(_,images,videos) in enumerate(cases):
                page.goto(f'http://127.0.0.1:{server.server_port}/posts?post=inline-{index}')
                expect(page.locator('#post-detail .detail-text')).to_be_visible()
                expect(page.locator('#post-detail .article-content .collected-image')).to_have_count(images)
                expect(page.locator('#post-detail .article-content video')).to_have_count(videos)
                expect(page.get_by_role('link',name='Thêm âm thanh/video vào bài này',exact=True)).to_have_count(0)
                self.assertEqual(page.locator('#queue-content [role=tab]').all_text_contents(),['Nội dung','Bình luận (0)'])
                if images:page.wait_for_function('document.querySelector(".collected-image").naturalWidth>0')
                if videos:page.wait_for_function('document.querySelector("#post-detail video").readyState>=1')
                if index==4:expect(page.locator('#post-detail')).to_contain_text('Video chưa tải được về máy.')
                page.set_viewport_size({'width':390,'height':844})
                self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'),390)
            self.assertEqual(errors,[])


if __name__ == '__main__':
    unittest.main()
