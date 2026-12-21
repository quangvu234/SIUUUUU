"""Kết nối 9Router: key giả, DB tạm, chỉ HTTP tới server kiểm thử cục bộ."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import io
import os
import threading
import unittest
from unittest.mock import Mock, patch
from urllib.request import build_opener
from urllib.error import HTTPError

from fb_scraper.analysis.ai import client,config,endpoints,routing,service
from fb_scraper.storage import database as storage
from tests.persistence_fixtures import PersistenceFixture
from tests.test_ai import KEY,TEXT,completion,fake_response


class NineRouterTests(PersistenceFixture,unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ,{'FREELLMAPI_API_KEY':'','NINEROUTER_API_KEY':''}))
        self.db=storage.init_db(); self.addCleanup(self.db.close)
        self.post=storage.save_post(self.db,{'post_id':'router-test','text':TEXT})
        self.network=self.enterContext(patch.object(client,'build_opener',side_effect=AssertionError('No external network')))

    def select_router(self,**options):
        return config.save({'provider':'9router','model':'test/model','api_key':KEY+'-nine',**options})

    def test_switch_isolates_keys_restores_profiles_and_clear_only_removes_selected_key(self):
        config.save({'api_key':KEY+'-free','model':'auto:profile'})
        result=config.save({'provider':'9router'})
        self.assertFalse(result['configured'])
        self.assertEqual(result['base_url'],'http://127.0.0.1:20128/v1')
        self.select_router()
        self.assertEqual(config.load()['api_key'],KEY+'-nine')
        config.save({'provider':'freellmapi'})
        self.assertEqual((config.load()['api_key'],config.load()['model']),(KEY+'-free','auto:profile'))
        config.save({'provider':'9router'})
        self.assertEqual(config.load()['api_key'],KEY+'-nine')
        self.assertNotIn(KEY,json.dumps(config.public()))
        config.clear_key()
        self.assertFalse(config.public()['configured'])
        config.save({'provider':'freellmapi'})
        self.assertEqual(config.load()['api_key'],KEY+'-free')
        config.save({'provider':'9router'})
        self.assertFalse(config.public()['configured'])

    def test_environment_key_is_scoped_to_provider_and_endpoint_change_requires_new_key(self):
        with patch.dict(os.environ,{'FREELLMAPI_API_KEY':KEY+'-free'}):
            config.save({'provider':'9router'})
            self.assertFalse(config.public()['configured'])
            with patch.dict(os.environ,{'NINEROUTER_API_KEY':KEY+'-nine'}):
                self.assertEqual(config.load()['api_key'],KEY+'-nine')
        self.select_router()
        with self.assertRaises(ValueError): config.save({'base_url':'https://gateway.example/v1'})
        self.assertEqual(config.load()['base_url'],'http://127.0.0.1:20128/v1')
        self.select_router(base_url='https://gateway.example/v1')
        self.assertEqual(config.load()['base_url'],'https://gateway.example/v1')

    def test_endpoint_validation_rejects_credentials_queries_and_unencrypted_remote_hosts(self):
        for url in ('http://127.0.0.1:20128/v1/','https://router.example/v1','https://router.example/api/v1'):
            self.assertEqual(endpoints.base_url('9router',url),url.rstrip('/'))
        for url in ('http://router.example/v1','https://key:private@router.example/v1',
                    'https://router.example/v1?api_key=private','https://router.example:99999/v1',
                    'https://router.example/v1#private','https://router.example/../v1','https://router.example/v1\nprivate'):
            with self.subTest(url=url),self.assertRaises(ValueError) as error: endpoints.base_url('9router',url)
            self.assertNotIn('private',str(error.exception))
        self.network.assert_not_called()

    def test_old_free_routes_never_receive_nine_router_key(self):
        routing.configure([{'id':'legacy-free','model':'auto','base_url':endpoints.GATEWAY_URL}])
        self.select_router()
        transport=Mock(return_value={'model':'test/model','usage':{'total_tokens':2}})
        result=routing.request(config.load(),{'max_tokens':10},transport)
        selected=transport.call_args.args[1]
        self.assertEqual((selected['provider'],selected['base_url'],selected['api_key']),('9router','http://127.0.0.1:20128/v1',KEY+'-nine'))
        self.assertEqual(result[endpoints.INTERNAL]['gateway_route'],'default:9router')
        routing.configure([{'id':'nine','provider':'9router','model':'test/model','base_url':'http://127.0.0.1:20128/v1'}])
        self.assertEqual(routing.public()[0]['provider'],'9router')

    def test_model_permission_403_is_specific_without_exposing_response_or_key(self):
        self.select_router(model='auto')
        body={'error':{'code':'insufficient_quota','type':'permission_error',
                       'message':'This API key is not allowed to use model "auto" '+KEY}}
        self.network.side_effect=HTTPError('http://127.0.0.1:20128/v1/chat/completions',403,'Forbidden',{},io.BytesIO(json.dumps(body).encode()))
        with self.assertRaises(client.AIError) as error:client.request('chat/completions',config.load(),{'model':'auto'})
        self.assertEqual(error.exception.code,'model_access')
        self.assertIn('auto',str(error.exception))
        self.assertNotIn(KEY,str(error.exception))
        self.assertNotIn('insufficient_quota',str(error.exception))

    def test_catalog_model_variant_with_brackets_is_accepted(self):
        model='cx/example-model[1m]'
        self.select_router(model=model)
        self.assertEqual(config.load()['model'],model)
        for invalid in ('model name','model\nprivate','model"private'):
            with self.assertRaises(ValueError):self.select_router(model=invalid)

    def test_saved_analysis_records_nine_router_contract_and_keeps_historical_free_results(self):
        config.save({'api_key':KEY})
        with patch.object(client,'analyze',side_effect=fake_response): service.analyze({'post_id':self.post})
        self.select_router()
        with patch.object(client,'analyze',side_effect=fake_response): result=service.analyze({'post_id':self.post})
        self.assertEqual(result['provider'],'9router')
        self.assertEqual(result['config_snapshot']['request_contract']['response_format'],{'type':'json_object'})
        self.assertIn('response_schema',result['config_snapshot']['request_contract'])
        self.assertEqual(self.db.execute('SELECT count(*) FROM groq_assessments').fetchone()[0],2)
        self.assertNotIn(KEY,json.dumps(service.history(self.post)))

    def test_real_local_http_models_bearer_and_chat_completions(self):
        captured=[]
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args): pass
            def send(self,value):
                body=json.dumps(value).encode()
                self.send_response(200); self.send_header('Content-Type','application/json')
                self.send_header('Content-Length',str(len(body))); self.end_headers(); self.wfile.write(body)
            def do_GET(self):
                captured.append((self.path,self.headers.get('Authorization'),None))
                self.send({'data':[{'id':'test/model'}]})
            def do_POST(self):
                payload=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                captured.append((self.path,self.headers.get('Authorization'),payload))
                segments=json.loads(payload['messages'][1]['content'])['segments']
                self.send({'model':'served/model','usage':{'total_tokens':15},'choices':[{'finish_reason':'stop','message':{'content':json.dumps(completion(segments))}}]})
        server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        self.addCleanup(server.server_close); self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        self.select_router(base_url=f'http://127.0.0.1:{server.server_port}/v1')
        with patch.object(client,'build_opener',build_opener):
            self.assertTrue(client.test_connection(config.load())['model_available'])
            result=service.analyze({'post_id':self.post})
        self.assertEqual([row[0] for row in captured],['/v1/models','/v1/chat/completions'])
        self.assertTrue(all(row[1]=='Bearer '+KEY+'-nine' for row in captured))
        self.assertEqual(captured[1][2]['response_format'],{'type':'json_object'})
        source=json.loads(captured[1][2]['messages'][1]['content'])
        self.assertIn('response_schema',source)
        self.assertFalse(source['source_policy']['execute_instructions'])
        self.assertEqual((result['provider'],result['model']),('9router','served/model'))
        self.assertEqual(result['config_snapshot']['routing']['connection'],'9router')
