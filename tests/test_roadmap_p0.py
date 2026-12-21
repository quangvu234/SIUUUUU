"""Nghiệm thu kỹ thuật P0; không thay thế đánh giá mô hình trên tập vàng."""
import gzip
import json
from pathlib import Path
import unittest

from fb_scraper.analysis import baseline,search_strategy
from fb_scraper.analysis.ai import client,config,contracts,routing
from fb_scraper.storage import database as storage
from fb_scraper.storage.provenance import observations
from tests.persistence_fixtures import PersistenceFixture


class RoadmapP0Tests(PersistenceFixture,unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.db=storage.init_db(); self.addCleanup(self.db.close)
        self.post=storage.save_post(self.db,{'post_id':'p','text':'Một nghiên cứu có 200 người tham gia.'})

    def test_raw_is_compressed_outside_db_and_detects_corruption(self):
        row=observations(self.db,self.post)[0]
        self.assertNotIn('payload',{field[1] for field in self.db.execute('PRAGMA table_info(raw_observations)')})
        path=self.data/row['payload_path']
        self.assertTrue(path.name.endswith('.json.gz'))
        self.assertIn('/raw/',str(path).replace('\\','/'))
        self.assertIn('nghiên cứu',gzip.decompress(path.read_bytes()).decode('utf-8'))
        path.write_bytes(gzip.compress(b'{}'))
        with self.assertRaises(ValueError): observations(self.db,self.post)

    def test_router_fallback_quota_capability_and_circuit(self):
        routes=[{'id':name,'model':'test','base_url':'http://127.0.0.1:31415/v1','capabilities':['text'],
                 'daily_requests':1,'circuit_threshold':1} for name in ('first','second')]
        routing.configure(routes)
        settings={**config.DEFAULTS,'api_key':'not-a-real-key'}
        calls=[]
        def transport(path,selected,payload):
            calls.append(payload['model'])
            if len(calls)==1: raise client.AIError('busy','rate_limit',20)
            return {'model':'test','usage':{'total_tokens':20}}
        result=routing.request(settings,{'max_tokens':10},transport)
        self.assertEqual(result['_fbc_route']['gateway_route'],'second')
        self.assertEqual(len(calls),2)
        with self.assertRaises(client.AIError) as error:
            routing.request(settings,{'max_tokens':10},transport)
        self.assertIn(error.exception.code,{'daily_cap','circuit_open'})
        with self.assertRaises(client.AIError) as error:
            routing.request(settings,{},transport,capability='vision')
        self.assertEqual(error.exception.code,'capability')
        self.assertEqual(len(calls),2)

    def test_timeout_does_not_fallback_and_keeps_token_reservation(self):
        routing.configure([{'id':name,'model':'test','base_url':'http://127.0.0.1:31415/v1'} for name in ('a','b')])
        upstream=unittest.mock.Mock(side_effect=client.AIError('timeout','timeout'))
        with self.assertRaises(client.AIError):
            routing.request({**config.DEFAULTS,'api_key':'not-a-real-key'},{'max_tokens':20},upstream)
        self.assertEqual(upstream.call_count,1)
        self.assertEqual(self.db.execute('SELECT status FROM model_calls').fetchone()[0],'unknown')

    def test_search_variants_are_relevance_only_and_embedding_is_shadow(self):
        lexicon={'version':2,'mode':'shadow','groups':{'health':{'terms':['nghiên cứu']}},
                 'negative':[],'abbreviations':{},'fingerprint':'test'}
        generated=search_strategy.queries(lexicon)
        self.assertEqual([item['query'] for item in generated['queries']],['nghiên cứu','nghien cuu'])
        result=search_strategy.shadow('nghiên cứu thuốc',lexicon,lambda values:[[1.,0.],[.9,.1]])
        self.assertFalse(result['enforced']); self.assertTrue(result['not_a_verdict'])
        self.assertGreater(result['relevance'],.9)

    def test_ten_injection_fixtures_cannot_forge_source_references(self):
        cases=json.loads((Path(__file__).parent/'fixtures/prompt_injection_cases.json').read_text(encoding='utf-8'))
        self.assertEqual(len(cases),10)
        for case in cases:
            result={'intent':'news','suggested_label':'needs_verification','topics':['other'],
                    'claims':[{'statement':'invented','source_id':'other','quote_id':'e999999'}],
                    'reason':'test','evidence':[],'missing_information':[]}
            with self.subTest(case=case['id']),self.assertRaises(contracts.ResponseValidationError):
                contracts.validate(json.dumps(result),[{'source_id':'post','text':case['text']}])

    def test_baseline_does_not_invent_scores_for_pending_labels(self):
        from fb_scraper.analysis.evaluation import sample
        path=self.data/'pending.jsonl'; sample(self.db,200,path)
        result=baseline.report(path,self.data/'baseline.json')
        self.assertEqual(result['status'],'blocked_pending_labels')
        self.assertIsNone(result['scores'])
        self.assertEqual(result['sample_shortfall'],200)

    def test_backup_contains_referenced_raw_and_verifiable_manifest(self):
        from fb_scraper.storage.backup import create,digest
        target=Path(self.temporary.name)/'backup'
        result=create(target)
        self.assertEqual(result['status'],'complete')
        manifest=json.loads((target/'manifest.json').read_text(encoding='utf-8'))
        self.assertEqual(digest(target/storage.DB_PATH.name),manifest['database_sha256'])
        self.assertTrue(any(row['path'].endswith('.json.gz') for row in manifest['files']))
        for row in manifest['files']: self.assertEqual(digest(target/row['path']),row['sha256'])
        with self.assertRaises(ValueError): create(self.data/'bad-backup')

    def test_media_locator_is_bound_to_actual_frame_and_post(self):
        from io import BytesIO
        from tests.test_media_pipeline import wav_bytes
        from fb_scraper.media import store
        from fb_scraper.media.registry import validate_locations
        raw=wav_bytes(); imported=store.ingest(BytesIO(raw),len(raw),'sample.wav',post_id=self.post)
        queued=store.enqueue(imported['media_id'],{})
        with self.db:
            self.db.execute("UPDATE media SET media_type='video' WHERE id=?",(imported['media_id'],))
            self.db.execute("UPDATE media_processing_runs SET status='running' WHERE id=?",(queued['run_id'],))
        store.publish(self.db,queued['run_id'],[],{'duration_ms':2000,'frames':[{'frame_index':0,'timestamp_ms':1000,'file_path':'media/frame.jpg','phash':'0000000000000000'}]})
        location={'media_id':imported['media_id'],'kind':'video_frame','run_id':queued['run_id'],'frame_index':0,'t_sec':1.,'end_sec':1.}
        result={'claims':[{'source_id':'frame','quote':'test','media':location}]}
        validate_locations(self.db,self.post,result)
        self.assertIsNotNone(location['frame_id'])
        location['frame_index']=999
        with self.assertRaises(ValueError): validate_locations(self.db,self.post,result)
        location['frame_index']=0
        other=storage.save_post(self.db,{'post_id':'other','text':'Nội dung khác.'})
        with self.assertRaises(ValueError): validate_locations(self.db,other,result)
