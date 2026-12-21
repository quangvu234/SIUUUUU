"""Synthetic contract/counting tests, not a gold set or sentiment-accuracy measurement."""
import json
import unittest
from unittest.mock import patch

from fb_scraper.analysis.ai import client, comment_sentiment as mood, config, inputs, service
from fb_scraper.storage import database as storage
from tests.editorial_fixtures import envelope, neutral
from tests.persistence_fixtures import PersistenceFixture

COMMENTS = ['Rất tốt, tôi rất hài lòng.', 'Cảm ơn, thật tuyệt vời.', 'Tôi rất thất vọng.',
            'Sự kiện diễn ra lúc mấy giờ?', 'Ý là sao nhỉ...', '']
LABELS = ['positive','positive','negative','neutral','unclear']


def sentiment_response(payload):
    source=json.loads(payload['messages'][1]['content'])
    items=[{'id':row['id'],'sentiment':LABELS[COMMENTS.index(row['text'])]} for row in source['comments']]
    return {'model':'synthetic-comment-model','choices':[{'finish_reason':'stop','message':{'content':json.dumps({'items':items})}}],
            'usage':{'prompt_tokens':150,'completion_tokens':50,'total_tokens':200}}


def add_comments(db,post_id):
    with db:
        for index,text in enumerate(COMMENTS):
            db.execute('INSERT INTO comments(post_id,comment_key,content,author,author_url) VALUES(?,?,?,?,?)',
                       (post_id,'mood-'+str(index),text,'Không gửi tên này','https://www.facebook.com/test.account'))


class CommentSentimentTests(PersistenceFixture,unittest.TestCase):
    def setUp(self):
        super().setUp();self.db=storage.init_db();self.addCleanup(self.db.close)
        self.post=storage.save_post(self.db,{'post_id':'comment-tone','text':'Thông báo trồng cây tại khu dân cư.'})
        add_comments(self.db,self.post)
        self.settings={**config.DEFAULTS,'editorial_enabled':True,'comment_sentiment_enabled':True,
                       'include_author_comments':False,'rag_enabled':False,'audit_calls':False,'api_key':'synthetic-comment-key'}

    def prepared(self,**overrides):
        return inputs.prepare({'post_id':self.post},{**self.settings,**overrides})

    def test_snapshot_all_participants_is_separate_from_post_evidence_and_anonymous_on_wire(self):
        prepared=self.prepared();snapshot=prepared['comment_sentiment_input']
        self.assertEqual((snapshot['collected'],snapshot['text_comments'],len(snapshot['selected'])),(6,5,5))
        self.assertFalse(any(row['source_id'].startswith('comment:') for row in prepared['segments']))
        with patch.object(client,'request',side_effect=lambda path,settings,payload:sentiment_response(payload)) as sender:
            result=mood.analyze(self.settings,snapshot)
        self.assertEqual(result['counts'],dict(zip(mood.LABELS,(2,1,1,1))))
        self.assertEqual((result['analyzed'],result['unprocessed'],result['status']),(5,0,'complete'))
        self.assertEqual(result['trend'],'positive')
        sent=json.loads(sender.call_args.args[2]['messages'][1]['content'])
        for row in sent['comments']:self.assertEqual(set(row),{'id','text'})
        self.assertNotIn('Không gửi tên này',json.dumps(sent,ensure_ascii=False))
        self.assertNotIn('facebook.com/test.account',json.dumps(sent))
        self.assertEqual(len(result['input_sha256']),64)

    def test_comment_limit_reports_partial_and_does_not_label_unseen_comments(self):
        snapshot=self.prepared(comment_sentiment_max_comments=2)['comment_sentiment_input']
        with patch.object(client,'request',side_effect=lambda path,settings,payload:sentiment_response(payload)):
            result=mood.analyze(self.settings,snapshot)
        self.assertEqual((result['status'],result['analyzed'],result['unprocessed']),('partial',2,3))
        self.assertEqual(sum(result['counts'].values()),2)

    def test_whole_comments_that_exceed_budget_are_not_sent_as_clipped_opinions(self):
        with self.db:self.db.execute("UPDATE comments SET content=? WHERE comment_key='mood-0'",('x'*3000,))
        snapshot=self.prepared(max_input_chars=2000)['comment_sentiment_input']
        self.assertEqual(snapshot['text_comments'],5)
        self.assertEqual(len(snapshot['selected']),4)
        self.assertLessEqual(snapshot['characters']+len(snapshot['post_context']),2000)
        self.assertTrue(all(row['text']!='x'*3000 for row in snapshot['selected']))

    def test_empty_media_only_and_disabled_comments_do_not_call_the_model(self):
        with self.db:self.db.execute("UPDATE comments SET content='' WHERE post_id=?",(self.post,))
        snapshot=self.prepared()['comment_sentiment_input']
        with patch.object(client,'request',side_effect=AssertionError('No model request')):
            result=mood.analyze(self.settings,snapshot)
        self.assertEqual((result['status'],result['collected'],result['analyzed']),('empty',6,0))
        self.assertNotIn('comment_sentiment_input',self.prepared(comment_sentiment_enabled=False))

    def test_duplicate_missing_or_foreign_ids_fail_without_making_up_counts(self):
        snapshot=self.prepared(comment_sentiment_max_comments=2)['comment_sentiment_input']
        for items in ([{'id':'c1','sentiment':'positive'}]*2,
                      [{'id':'c1','sentiment':'positive'}],
                      [{'id':'c1','sentiment':'positive'},{'id':'c999','sentiment':'negative'}]):
            response=envelope({'items':items})
            with self.subTest(items=items),patch.object(client,'request',return_value=response):
                result=mood.analyze(self.settings,snapshot)
            self.assertEqual(result['status'],'failed');self.assertIsNone(result['counts'])
            self.assertEqual(result['analyzed'],0)

    def test_stored_result_cache_tokens_history_and_post_decision_are_independent(self):
        def transport(path,settings,payload):
            source=json.loads(payload['messages'][1]['content'])
            return sentiment_response(payload) if 'comments' in source else envelope(neutral(self.post))
        with patch.object(config,'load',return_value=self.settings),patch.object(client,'request',side_effect=transport) as sender:
            first=service.analyze({'post_id':self.post})
            self.assertEqual(first['result']['alert']['decision'],'NO_ALERT')
            self.assertEqual(first['result']['comment_sentiment']['counts']['negative'],1)
            self.assertEqual(first['usage']['total_tokens'],400)
            self.assertEqual(first['config_snapshot']['response_processing']['request_count'],2)
            again=service.analyze({'post_id':self.post});self.assertTrue(again['cached'])
            self.assertEqual(sender.call_count,2)
        saved=service.history(self.post)['items'][0]
        self.assertEqual(saved['result']['comment_sentiment'],first['result']['comment_sentiment'])
        self.assertIn('comment_sentiment_contract',saved['config_snapshot']['request_contract'])

    def test_comment_failure_keeps_the_successful_post_result(self):
        with patch.object(config,'load',return_value=self.settings),patch.object(client,'request',
                side_effect=[envelope(neutral(self.post)),client.AIError('Quota reached','daily_cap')]):
            saved=service.analyze({'post_id':self.post})
        self.assertEqual(saved['result']['alert']['decision'],'NO_ALERT')
        self.assertEqual(saved['result']['comment_sentiment']['status'],'failed')
        self.assertIsNone(saved['result']['comment_sentiment']['counts'])
        self.assertEqual(self.db.execute('SELECT count(*) FROM groq_assessments').fetchone()[0],1)

    def test_comment_changes_invalidate_snapshot_and_old_snapshot_is_preserved(self):
        first=self.prepared()['comment_sentiment_input']
        with self.db:self.db.execute("UPDATE comments SET content='Bình luận đã đổi.' WHERE comment_key='mood-0'")
        second=self.prepared()['comment_sentiment_input']
        self.assertNotEqual(first['data_version'],second['data_version'])
        self.assertNotEqual(first['selected'],second['selected'])
        with self.assertRaises(ValueError):mood.prepare(self.post,first['data_version'],self.settings)

    def test_configuration_bounds(self):
        for limit in (0,201,True,'100'):
            with self.subTest(limit=limit),self.assertRaises(ValueError):config.save({'comment_sentiment_max_comments':limit})
