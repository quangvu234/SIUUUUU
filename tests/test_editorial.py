import unittest
from unittest.mock import patch

from fb_scraper.analysis.ai import client, config, editorial, editorial_contract, editorial_inputs, inputs, service
from fb_scraper.storage import database as storage
from tests.editorial_fixtures import BODY, TITLE, SEGMENTS, context, envelope, neutral, reference, result
from tests.persistence_fixtures import PersistenceFixture


class EditorialTests(PersistenceFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.settings = {**config.DEFAULTS, 'editorial_enabled': True, 'api_key': 'fake-editorial-key',
                         'rag_enabled': False, 'audit_calls': False, 'auto_repair': True}

    def analyze(self, value, segments=None, prepared=None):
        with patch.object(client, 'request', return_value=envelope(value)) as sender:
            output = client.analyze(self.settings, segments or SEGMENTS, context=prepared or context())
        self.assertEqual(sender.call_count, 1)
        return output

    def rejected(self, value, code=None):
        with patch.object(client, 'request', return_value=envelope(value)) as sender:
            with self.assertRaises(client.AIError) as caught:
                client.analyze(self.settings, SEGMENTS, context=context())
        self.assertEqual(sender.call_count, 1)
        if code:
            self.assertEqual(caught.exception.code, code)

    def test_rules_are_complete_and_source_files_are_snapshotted(self):
        plan = editorial.request_contract()
        self.assertEqual(set(plan['rules']['targets']), {'T'+str(i) for i in range(6)})
        self.assertEqual(set(plan['rules']['labels']), {'C'+str(i) for i in range(1, 10)})
        self.assertEqual(plan['protocol'], 'editorial-alert-v1')
        self.assertIn('MỤC TIÊU', plan['system_prompt'])
        self.assertEqual(len(plan['rules_sha256']), 64)

    def test_title_only_allegation_alert_p2_unverified_and_exact_sources(self):
        output = self.analyze(result())
        value = output['result']
        self.assertEqual(value['alert']['decision'], 'ALERT')
        self.assertEqual(value['alert']['priority'], 'P2')
        self.assertEqual(value['findings'][0]['evidence'], TITLE)
        self.assertEqual(value['claims_to_verify'][0]['status'], 'unverified')
        self.assertEqual(value['title_analysis']['body_support'], 'not_demonstrated_in_body')
        self.assertEqual(value['priority_policy']['computed_by'], 'backend')
        self.assertEqual(output['processing']['request_count'], 1)

    def test_neutral_post_and_mention_without_criticism_do_not_alert(self):
        segments = [{'source_id': 'post', 'text': 'Ông A, Chủ tịch UBND xã X, tham dự cuộc họp công khai.'}]
        value = neutral()
        value['scope'] = 'in_scope'
        value['targets'] = [{'code': 'T5', 'name_as_written': 'Ông A', 'sentiment': 'neutral',
                             'evidence': reference(segments, 'post')}]
        output = self.analyze(value, segments, {'post_id': None})
        self.assertEqual(output['result']['alert']['priority'], 'NONE')
        self.assertEqual(output['result']['findings'], [])

    def test_context_review_is_p3_not_p1_without_threat(self):
        value = result()
        value['targets'][0]['code'] = 'T0'
        value.update(scope='unclear')
        value['alert'].update(decision='CONTEXT_REVIEW', priority='P1')
        self.assertEqual(self.analyze(value)['result']['alert']['priority'], 'P3')

    def test_quotation_and_rebuttal_do_not_become_author_opinion(self):
        value = result()
        value['findings'][0]['voice'] = 'rejected_by_author'
        value['alert']['negative_content_origin'] = ['rejected_by_author']
        self.assertEqual(self.analyze(value)['result']['findings'][0]['voice'], 'rejected_by_author')
        value['alert']['negative_content_origin'] = []
        self.rejected(value)

    def test_peaceful_action_c8_never_becomes_p1(self):
        value = result()
        value['findings'][0]['label'] = 'C8'
        value['alert']['priority'] = 'P1'
        self.assertEqual(self.analyze(value)['result']['alert']['priority'], 'P3')

    def test_threat_p1_requires_endorsement_not_reported_or_rejected(self):
        value = result()
        threat='Hãy đánh ông A, Chủ tịch UBND xã X, ngay.'
        segments=[{'source_id':'title','text':threat},SEGMENTS[1]]
        prepared={'post_id':None,'title_context':{'title_text':threat,'title_origin':'provided'}}
        value['title_analysis'].update(title_text=threat,title_origin='provided')
        value['targets'][0]['name_as_written']='ông A'
        value['findings'][0]['target']='ông A'
        value['findings'][0]['label'] = 'C9'
        value['alert']['priority'] = 'P1'
        value['claims_to_verify']=[]
        self.assertEqual(self.analyze(value,segments,prepared)['result']['alert']['priority'], 'P1')
        for voice in ('reported_event', 'quoted_only', 'rejected_by_author'):
            value['findings'][0]['voice'] = voice
            value['alert']['negative_content_origin'] = [voice]
            with patch.object(client,'request',return_value=envelope(value)),self.assertRaises(client.AIError):
                client.analyze(self.settings,segments,context=prepared)

    def test_bad_quote_source_unknown_target_and_model_invented_fields_rejected(self):
        value = result();value['findings'][0]['evidence']['quote_id'] = 'e999'
        self.rejected(value, 'evidence_reference')
        value = result();value['findings'][0]['source_field'] = 'image_ocr'
        self.rejected(value, 'evidence_source')
        value = result();value['findings'][0]['target'] = 'Người không có trong bài'
        self.rejected(value, 'evidence_reference')
        value = result();value['account_risk'] = 99
        self.rejected(value)
        value = result();value['findings'][0].pop('source_field')
        self.rejected(value)

    def test_inconsistent_alert_no_alert_and_wrong_post_id_rejected(self):
        value = result();value['findings'] = []
        self.rejected(value)
        value = neutral();value['alert']['priority'] = 'P2'
        self.rejected(value)
        value = result();value['post_id'] = 999
        self.rejected(value)

    def test_cannot_claim_verification_without_read_approved_kb(self):
        value = result();value['claims_to_verify'][0]['status'] = 'contradicted'
        self.rejected(value, 'evidence_reference')

    def test_body_support_needs_body_proof_not_title_quote(self):
        value = result();value['title_analysis']['body_support'] = 'supported_in_body'
        self.rejected(value, 'evidence_reference')
        value['title_analysis']['body_evidence'] = [reference(SEGMENTS, 'title')]
        self.rejected(value, 'evidence_reference')
        value['title_analysis']['body_evidence'] = [reference(SEGMENTS, 'post')]
        self.assertEqual(self.analyze(value)['result']['title_analysis']['body_evidence'][0]['source_id'], 'post')

    def test_truncation_does_not_claim_the_full_body_lacks_support(self):
        value = self.analyze(result(), prepared={**context(), 'truncated': True})['result']
        self.assertEqual(value['title_analysis']['body_support'], 'unclear')
        self.assertEqual(value['alert']['certainty'], 'low')

    def test_service_saves_new_history_and_changes_cache_when_rules_change(self):
        db = storage.init_db();self.addCleanup(db.close)
        post = storage.save_post(db, {'post_id': 'editorial-service', 'text': TITLE+'\n\n'+BODY})
        with patch.object(config, 'load', return_value=self.settings), patch.object(client, 'request', return_value=envelope(result(post))) as sender:
            first = service.analyze({'post_id': post})
            cached = service.analyze({'post_id': post})
            self.assertTrue(cached['cached']);self.assertEqual(sender.call_count, 1)
            plan = editorial.request_contract();plan['rules_sha256'] = 'different-local-rules'
            with patch.object(editorial, 'request_contract', return_value=plan):
                second = service.analyze({'post_id': post})
        self.assertNotEqual(first['prompt_hash'], second['prompt_hash'])
        self.assertEqual(second['supersedes_id'], first['id'])
        self.assertEqual(second['prompt_version'], 'editorial-alert-v1')
        self.assertEqual(db.execute('SELECT count(*) FROM groq_assessments').fetchone()[0], 2)

    def test_plain_first_line_is_not_automatically_a_title(self):
        value = inputs.prepare({'text': 'Một câu kể bình thường.\nMột câu kể tiếp theo.'}, self.settings)
        value = editorial_inputs.prepare(value, {}, self.settings)
        self.assertEqual(value['title_context']['title_origin'], 'absent')

    def test_local_preflight_does_not_call_a_model(self):
        with patch.object(client, 'request', side_effect=AssertionError('No model request')):
            value = client.analyze(self.settings, [], context={'post_id': None, 'preflight_reason': 'ocr_unreadable'})
        self.assertEqual(value['processing']['request_count'], 0)
        self.assertEqual(value['result']['alert']['decision'], 'CONTEXT_REVIEW')

    def test_provided_title_is_budgeted_and_can_supply_short_body_context(self):
        prepared=inputs.prepare({'text':'Chưa rõ.'},self.settings)
        prepared=editorial_inputs.prepare(prepared,{'title':TITLE},self.settings)
        self.assertEqual(prepared['title_context']['title_origin'],'provided')
        self.assertIsNone(prepared['preflight_reason'])
        self.assertLessEqual(prepared['characters'],self.settings['max_input_chars'])

    def test_verified_claim_only_uses_approved_kb_excerpts_that_were_sent(self):
        segments=[*SEGMENTS,{'source_id':'kb:1','text':'Tài liệu độc lập mô tả quyết định và trách nhiệm cụ thể.'}]
        value=result();value['claims_to_verify'][0].update(status='supported',sources_checked=[reference(segments,'kb:1')])
        prepared={**context(),'kb_snapshot':{'items':[{'source_id':'kb:1','approval_id':3,'title':'Tài liệu',
            'source_url':'https://example.org/source','content_sha256':'a'*64,'revision':1}]}}
        output=self.analyze(value,segments,prepared)['result']
        self.assertEqual(output['claims_to_verify'][0]['sources_checked'][0]['quote'],segments[-1]['text'])
        prepared['kb_snapshot']['items'][0]['approval_id']=None
        with patch.object(client,'request',return_value=envelope(value)),self.assertRaises(client.AIError):
            client.analyze(self.settings,segments,context=prepared)

    def test_media_location_is_restored_from_the_source_not_from_the_model(self):
        segments=[{'source_id':'transcript:1','text':'Ông A bị cáo buộc liên quan hành vi sai phạm.',
            'location':{'media_id':1,'kind':'audio','run_id':1,'segment_id':1,'file_hash':'a'*64,
                        't_sec':1.0,'end_sec':3.0,'scope':'segment'}}]
        value=result();value['title_analysis']=neutral()['title_analysis']
        proof=reference(segments,'transcript:1')
        value['targets'][0]['evidence']=dict(proof)
        value['findings'][0].update(evidence=dict(proof),source_field='transcript')
        value['claims_to_verify'][0]['evidence']=dict(proof)
        output=self.analyze(value,segments,{'post_id':None})['result']
        self.assertEqual(output['findings'][0]['proof']['media']['t_sec'],1.0)
        self.assertEqual(output['evidence'][0]['media']['end_sec'],3.0)
        value['findings'][0]['evidence']['media']={'t_sec':99.0}
        with patch.object(client,'request',return_value=envelope(value)),self.assertRaises(client.AIError):
            client.analyze(self.settings,segments,context={'post_id':None})

    def test_missing_rule_files_fail_before_any_model_request(self):
        with patch.object(editorial_contract,'PROJECT_ROOT',self.data/'missing'),patch.object(client,'request') as sender:
            with self.assertRaisesRegex(ValueError,'Thiếu hoặc sai bộ tiêu chí'):
                client.analyze(self.settings,SEGMENTS,context=context())
        sender.assert_not_called()

    def test_short_name_mention_is_analyzed_not_mistaken_for_missing_context(self):
        from fb_scraper.analysis.ai import gate
        prepared=editorial_inputs.prepare(inputs.prepare({'text':'Chính phủ'},self.settings),{},self.settings)
        self.assertIsNone(prepared['preflight_reason'])
        self.assertEqual(gate.decide(prepared,self.settings)['decision'],'pass')
        value=neutral();value.update(scope='in_scope',targets=[{'code':'T3','name_as_written':'Chính phủ',
            'sentiment':'neutral','evidence':reference(prepared['segments'],'post')}])
        self.assertEqual(self.analyze(value,prepared['segments'],prepared)['result']['alert']['decision'],'NO_ALERT')
