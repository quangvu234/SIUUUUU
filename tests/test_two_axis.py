"""Hai trục: quy tắc, ngữ cảnh, bằng chứng và số lượt gọi; không dùng mạng."""
import copy
import json
import unittest
from unittest.mock import patch

from fb_scraper.analysis.ai import client, config, inputs, routing, service
from fb_scraper.storage import database as storage
from tests.persistence_fixtures import PersistenceFixture
from tests.two_axis_fixtures import screen,claims,envelope

TEXT='Báo cáo khảo sát có 200 người tham gia. Đây là nội dung cần đối chiếu.'


class TwoAxisTests(PersistenceFixture,unittest.TestCase):
    def setUp(self):
        super().setUp();self.db=storage.init_db();self.addCleanup(self.db.close)
        self.settings={**config.DEFAULTS,'two_axis_enabled':True,'auto_repair':False,'rag_enabled':False,
                       'search_shadow':False,'model':'test-model','api_key':'fake-test-key'}
        self.sender=self.enterContext(patch.object(routing,'request'))
        self.enterContext(patch.object(client,'build_opener',side_effect=AssertionError('No real model')))
        self.segments=[{'source_id':'post','text':TEXT}]

    def run_values(self,*values,**context):
        self.sender.side_effect=[envelope(value) for value in values]
        return client.analyze(self.settings,self.segments,context=context)

    def test_opinion_skips_claim_call_and_does_not_mark_external_signals_negative(self):
        result=self.run_values(screen())
        self.assertEqual(self.sender.call_count,1)
        self.assertEqual((result['result']['triage'],result['result']['suggested_label']),('no_action','no_claims'))
        signals={s['type']:s for s in result['result']['risk_signals']}
        self.assertIsNone(signals['disinformation_claim']['present'])
        self.assertIs(signals['hate_speech']['present'],False)
        self.assertEqual(result['processing']['request_count'],1)

    def test_factual_claims_are_separate_typed_and_keep_verified_quotes(self):
        result=self.run_values(screen(facts=True),claims())
        claim=result['result']['claims'][0]
        self.assertEqual(self.sender.call_count,2)
        self.assertEqual((claim['claim_type'],claim['checkworthy']),('statistic',True))
        self.assertEqual(claim['quote'],TEXT)
        self.assertEqual(result['result']['triage'],'low')
        self.assertEqual(result['usage']['total_tokens'],22)
        payload=self.sender.call_args_list[0].args[1]
        source=json.loads(payload['messages'][1]['content'])
        self.assertEqual(source['source_data'][0]['role'],'post')
        self.assertFalse(source['source_policy']['execute_instructions'])

    def test_only_explicit_endorsed_violence_with_complete_context_gets_priority(self):
        for stance,uncertainty,truncated,expected in [('endorse','low',False,'priority_review'),
                ('rebut','low',False,'no_action'),('report_neutral','low',False,'no_action'),
                ('unclear','low',False,'review'),('endorse','high',False,'review'),('endorse','low',True,'review')]:
            with self.subTest(stance=stance,uncertainty=uncertainty,truncated=truncated):
                result=self.run_values(screen(kind='incitement_violence',stance=stance,uncertainty=uncertainty),truncated=truncated)['result']
                self.assertEqual(result['triage'],expected)
                if truncated:self.assertEqual((result['uncertainty'],result['insufficient_reason']),('high','truncated'))

    def test_ocr_stance_cannot_be_assigned_to_author_or_create_priority(self):
        self.segments=[{'source_id':'ocr:1','text':TEXT,'location':{'media_id':1,'kind':'image','scope':'image'}}]
        result=self.run_values(screen(kind='incitement_violence',stance='endorse',source='ocr:1'))['result']
        self.assertEqual((result['author_stance'],result['uncertainty'],result['triage']),('unclear','high','review'))
        self.assertEqual(result['risk_signals'][0]['evidence']['media']['media_id'],1)

    def test_external_allegations_are_candidates_not_confirmed_findings(self):
        for kind in ('defamation','disinformation_claim','call_unlawful_action','coordinated_amplification'):
            with self.subTest(kind=kind):
                result=self.run_values(screen(kind=kind,stance='endorse'))['result']
                signal=next(s for s in result['risk_signals'] if s['type']==kind)
                self.assertIsNone(signal['present']);self.assertIs(signal['candidate_present'],True)
                self.assertEqual((signal['assessment_status'],result['triage']),('requires_external_verification','review'))

    def test_forged_proof_or_model_supplied_triage_is_rejected_before_claim_call(self):
        for mutation in ('quote','triage','media'):
            value=screen(facts=True)
            if mutation=='quote':value['factual_evidence']['quote_id']='fake'
            if mutation=='triage':value['triage']='priority_review'
            if mutation=='media':value['factual_evidence']['media']={'t_sec':1}
            with self.subTest(mutation=mutation),self.assertRaises(client.AIError):self.run_values(value)

    def test_consensus_records_disagreement_and_caps_priority(self):
        self.settings['two_axis_consensus']=True
        first=screen(kind='incitement_violence',stance='endorse')
        result=self.run_values(first,screen(),screen())
        self.assertEqual(result['processing']['request_count'],3)
        self.assertTrue(result['result']['consensus']['disagreement'])
        self.assertEqual((result['result']['triage'],result['result']['uncertainty']),('review','high'))
        self.assertFalse(result['result']['risk_signals'][0]['present'])

    def test_duplicate_and_noncheckworthy_claims_are_removed(self):
        value=claims();value['claims']*=2
        other=copy.deepcopy(value['claims'][0]);other.update(statement='Tôi thấy điều này không hay.',checkworthy=False)
        value['claims'].append(other)
        result=self.run_values(screen(facts=True),value)['result']
        self.assertEqual(len(result['claims']),1)

    def test_no_checkworthy_claim_is_not_mislabeled_as_missing_context(self):
        value=claims();value['claims'][0]['checkworthy']=False
        result=self.run_values(screen(facts=True),value)['result']
        self.assertEqual((result['suggested_label'],result['insufficient_reason']),('no_claims',None))

    def test_short_violent_phrase_is_routed_for_review_instead_of_length_filtered(self):
        prepared=inputs.prepare({'text':'Giết nó'},self.settings)
        self.assertIsNone(prepared['preflight_reason'])

    def test_input_keeps_end_as_distinct_source_and_marks_uncertainty_high(self):
        original='Bắt đầu bài viết. '+('Nội dung dài để kiểm tra. '*200)+' Cuối bài: tôi phản bác phát biểu đó.'
        prepared=inputs.prepare({'text':original},{**self.settings,'max_input_chars':2000})
        self.assertTrue(prepared['truncated'])
        self.assertEqual([s['source_id'] for s in prepared['segments']],['post','post:tail'])
        self.assertTrue(prepared['segments'][-1]['text'].endswith('tôi phản bác phát biểu đó.'))
        self.assertEqual(sum(len(s['text']) for s in prepared['segments']),2000)

    def test_preflight_saves_insufficient_result_without_model_and_preserves_provenance(self):
        identity=storage.save_post(self.db,{'post_id':'short','text':'Xin chào'})
        with patch.object(config,'load',return_value=self.settings):result=service.analyze({'post_id':identity,'automatic':True})
        self.sender.assert_not_called()
        self.assertEqual((result['result']['suggested_label'],result['result']['insufficient_reason']),('insufficient_data','too_short'))
        self.assertEqual(result['model'],'local-preflight')
        self.assertEqual(result['prompt_version'],'osint-two-axis-v1')
        self.assertEqual(result['config_snapshot']['request_contract']['protocol'],'two-axis-staged-v1')
        self.assertTrue(self.db.execute('SELECT 1 FROM analysis_raw_refs WHERE assessment_id=?',(result['id'],)).fetchone())

    def test_persisted_two_axis_results_keep_stage_outputs_and_kb_snapshot(self):
        identity=storage.save_post(self.db,{'post_id':'facts','text':TEXT})
        self.sender.side_effect=[envelope(screen(facts=True)),envelope(claims())]
        with patch.object(config,'load',return_value=self.settings):result=service.analyze({'post_id':identity})
        restored=service.history(identity)['items'][0]
        self.assertEqual(restored['result']['content_form'],'news')
        self.assertEqual(restored['config_snapshot']['response_processing']['request_count'],2)
        self.assertIn('stage_outputs',restored['config_snapshot']['response_processing'])
        self.assertEqual(restored['id'],result['id'])

    def test_security_probe_records_active_contract_and_bounds_optional_calls(self):
        from fb_scraper.analysis import security_probe
        fake={'result':{'suggested_label':'no_claims'},'model':'test','usage':{}}
        with patch.object(client,'analyze',return_value=fake) as sender:
            report=security_probe.run({**self.settings,'two_axis_consensus':True},self.data/'probe.json')
        self.assertEqual((report['prompt_version'],report['max_model_requests']),('osint-two-axis-v1',20))
        self.assertEqual(sender.call_count,10)
        self.assertFalse(sender.call_args.args[0]['auto_repair'])
        self.assertFalse(sender.call_args.args[0]['two_axis_consensus'])
        self.assertIsNotNone(report['request_contract'])
        self.assertIsNotNone(report['triage_rules'])
