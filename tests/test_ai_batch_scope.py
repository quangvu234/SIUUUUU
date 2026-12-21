"""Chạy bù theo lượt, không gọi lại model cho kết quả đã lưu."""
import unittest
from unittest.mock import patch

from fb_scraper.analysis.ai import batch, batch_scope, client, config, service
from fb_scraper.storage import database as storage
from fb_scraper.storage.crawl_store import CrawlRun
from fb_scraper.web.api import ai
from tests.persistence_fixtures import PersistenceFixture
from tests.test_ai import KEY, TEXT, fake_response
from tests.test_dashboard_ai import assessment


class AIBatchScopeTests(PersistenceFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.db=storage.init_db(); self.addCleanup(self.db.close)
        self.ids=[storage.save_post(self.db,{'post_id':str(i),'text':TEXT}) for i in range(5)]
        self.runs=[CrawlRun(self.db,{}).id for _ in range(2)]
        with self.db:
            for run_id,post_id,key in [(self.runs[0],p,'a') for p in self.ids[:3]] + [(self.runs[0],self.ids[1],'b'),(self.runs[1],self.ids[3],'a')]:
                self.db.execute("INSERT INTO post_hits(run_id,post_id,discovery_key,found_at) VALUES(?,?,?,'2026-12-20')",(run_id,post_id,key))
            self.db.execute("UPDATE crawl_runs SET status='failed' WHERE id=?",(self.runs[0],))
        assessment(self.db,self.ids[0]); assessment(self.db,self.ids[2])
        with self.db:
            self.db.execute('UPDATE posts SET data_version=data_version+1 WHERE id=?',(self.ids[2],))
        self.queue=batch.BatchQueue(self.data/'.scope-batch.json')
        self.addCleanup(self.stop_queue)
        self.enterContext(patch.object(batch,'QUEUE',self.queue))
        self.enterContext(patch.object(config,'load',return_value={**config.DEFAULTS,'api_key':KEY,'gate_enabled':False}))
        self.provider=self.enterContext(patch.object(client,'analyze',side_effect=fake_response))
        self.enterContext(patch.object(client,'build_opener',side_effect=AssertionError('No network')))

    def stop_queue(self):
        self.queue.stop.set()
        if self.queue.thread: self.queue.thread.join(timeout=5)

    def wait(self):
        self.queue.thread.join(timeout=10)
        self.assertFalse(self.queue.active())
        return self.queue.state()

    def test_scope_counts_distinct_members_and_separates_stale_from_unanalysed(self):
        scope=batch_scope.selection(self.db,self.runs[0])
        self.assertEqual((scope['total_posts'],scope['unanalysed_posts'],scope['analysed_posts'],scope['stale_posts']),(3,1,2,1))
        self.assertEqual(batch_scope.candidates(self.db,self.runs[0]),[self.ids[1]])
        self.assertEqual(batch_scope.candidates(self.db,self.runs[0],True),self.ids[1:3])
        self.assertEqual(batch_scope.candidates(self.db),[self.ids[1],*self.ids[3:]])
        runs=batch_scope.runs(self.db)
        self.assertEqual([r['id'] for r in runs],self.runs[::-1])
        self.assertEqual(runs[-1]['unanalysed_posts'],1)
        self.provider.assert_not_called()

    def test_membership_also_covers_saved_observations_before_hit_was_written(self):
        with self.db:
            self.db.execute("INSERT INTO crawl_observations(run_id,post_key,discovery_key,outcome,found_at) VALUES(?,?,'x','existing','2026-12-20')",(self.runs[0],'4'))
        self.assertEqual(batch_scope.candidates(self.db,self.runs[0]),[self.ids[1],self.ids[4]])

    def test_start_processes_only_missing_in_failed_run_and_second_start_makes_no_call(self):
        self.queue.start(interval=0,run_id=self.runs[0])
        state=self.wait()
        self.assertEqual((state['total'],state['done'],state['run_id']),(1,1,self.runs[0]))
        self.assertEqual(self.provider.call_count,1)
        self.assertEqual(self.db.execute('SELECT count(*) FROM groq_assessments WHERE post_id=?',(self.ids[3],)).fetchone()[0],0)
        with self.assertRaises(ValueError): self.queue.start(interval=0,run_id=self.runs[0])
        self.assertEqual(self.provider.call_count,1)

    def test_retry_rechecks_results_added_elsewhere_and_preserves_saved_scope(self):
        batch.write(self.queue._path(),{'status':'paused','interval':0,'tokens':9,'run_id':self.runs[0],
            'items':[{'post_id':self.ids[0],'status':'pending'},{'post_id':self.ids[2],'status':'failed','error':'old error'}]})
        self.queue.retry_failed(); state=self.wait()
        self.assertEqual((state['existing'],state['processed'],state['failed'],state['tokens']),(2,2,0,9))
        self.assertEqual(state['run_id'],self.runs[0])
        self.provider.assert_not_called()

    def test_stale_requires_opt_in_and_valid_saved_result_ignores_model_or_prompt_change(self):
        for post_id in (self.ids[0],self.ids[2]):
            self.assertTrue(service.analyze({'post_id':post_id,'skip_existing':True})['already_analyzed'])
        self.provider.assert_not_called()
        result=service.analyze({'post_id':self.ids[2],'skip_existing':True,'include_stale':True})
        self.assertFalse(result['cached']); self.assertEqual(self.provider.call_count,1)

    def test_api_preview_and_start_validate_scope_without_falling_back_to_all_posts(self):
        result,status=ai.handle_get(ai.PREFIX+'batch',{'run_id':[str(self.runs[0])]})
        self.assertEqual((status,result['available_posts']),(200,1))
        self.provider.assert_not_called()
        for run_id in (True,0,-1,'1',2**63,999):
            with self.subTest(run_id=run_id):
                self.assertEqual(ai.handle_post(ai.PREFIX+'batch/start',{'run_id':run_id})[1],400)
        self.assertEqual(ai.handle_post(ai.PREFIX+'batch/start',{'include_stale':'true'})[1],400)
        self.provider.assert_not_called()
