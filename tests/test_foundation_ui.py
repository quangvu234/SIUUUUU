"""Gỡ trang KB nhưng vẫn mở được vùng bằng chứng ảnh; không gọi mô hình."""
import json
import threading
import unittest
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright
from PIL import Image

from fb_scraper.analysis.ai import config, contracts, inputs
from fb_scraper.browser.launcher import find_chrome
from fb_scraper.storage import database as storage
from fb_scraper.web.server import AppServer
from tests.persistence_fixtures import PersistenceFixture
from tests.test_web import FakeJobs


class FoundationUITests(PersistenceFixture, unittest.TestCase):
    def test_retired_knowledge_page_redirects_and_image_evidence_still_works(self):
        try:
            chrome = find_chrome()
        except RuntimeError as error:
            self.skipTest(str(error))
        self.enterContext(patch.object(AppServer, 'browser_ready', return_value=False))
        db = storage.init_db(); self.addCleanup(db.close)
        path = storage.IMG_DIR / 'evidence.png'; Image.new('RGB', (300, 180), 'white').save(path)
        text = 'Nghiên cứu có 200 người tham gia.'
        identity = storage.save_post(db, {'post_id': 'image-evidence', 'text': '', 'media': [{
            'media_type': 'image', 'file_path': str(path), 'ocr_text': text,
            'metadata': {'ocr': {'text': text, 'regions': [{'text': text, 'bbox': [.1, .2, .8, .4]}]}}}]})
        prepared = inputs.prepare({'post_id': identity}, {**config.DEFAULTS, 'rag_enabled': False})
        source = prepared['segments'][0]['source_id']
        result = contracts.validate(json.dumps({'intent': 'news', 'suggested_label': 'needs_verification', 'topics': ['science'],
            'claims': [{'statement': text, 'source_id': source, 'quote': text}], 'reason': 'Cần kiểm chứng.',
            'evidence': [{'source_id': source, 'quote': text}], 'missing_information': []}), prepared['segments'])
        with db:
            db.execute("""INSERT INTO groq_assessments(post_id,data_version,created_at,requested_model,model,
                prompt_version,prompt_hash,input_hash,cache_key,config_snapshot,input_snapshot,result,usage)
                SELECT id,data_version,'2026-12-20','test','test',?,'h','i','c','{}',?,?,'{}' FROM posts WHERE id=?""",
                (contracts.PROMPT_VERSION, json.dumps(prepared), json.dumps(result), identity))
        server = AppServer(('127.0.0.1', 0), FakeJobs())
        self.addCleanup(server.server_close); self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f'http://127.0.0.1:{server.server_port}'
        with sync_playwright() as toolkit, toolkit.chromium.launch(executable_path=str(chrome), headless=True) as browser:
            page = browser.new_page(viewport={'width': 1440, 'height': 1000})
            errors = []; page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto(base + '/analysis/knowledge')
            self.assertEqual(page.url,base+'/analysis/ai')
            expect(page.get_by_role('link',name='Kho tài liệu đối chiếu',exact=True)).to_have_count(0)
            expect(page.locator('#ai-rag,#ai-require-kb,#kb-import')).to_have_count(0)
            page.goto(base + f'/posts?post_id={identity}')
            page.get_by_role('tab',name='Phân tích & bằng chứng',exact=True).click()
            panel = page.locator('#post-detail .ai-report .ai-quote').first
            panel.locator('.timed-evidence summary').click()
            expect(panel.locator('.evidence-bbox')).to_be_visible()
            self.assertTrue(panel.locator('.evidence-image img').get_attribute('src').find('sha256=') > 0)
            page.set_viewport_size({'width': 390, 'height': 844})
            self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'), 391)
            self.assertEqual(errors, [])
