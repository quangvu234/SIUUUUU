"""Đánh giá hai người gán nhãn và chống rò rỉ bản sao; fixture tổng hợp."""
import copy
import json
import unittest
from fb_scraper.analysis import triage_dataset as dataset,triage_evaluation as evaluation
from fb_scraper.analysis.ai.two_axis_contract import SIGNALS
from fb_scraper.storage import database as storage
from tests.persistence_fixtures import PersistenceFixture


def row(index,label=None,split='test'):
    snapshot={'segments':[{'source_id':'post','text':f'Sự kiện mẫu số {index}.'}]}
    signals={kind:None for kind in SIGNALS};signals['incitement_violence']=label
    return {'sample_id':str(index),'group_id':'group-'+str(index),'split':split,'input_snapshot':snapshot,'guideline_version':'two-axis-guidelines-v1',
            'input_sha256':dataset.digest(snapshot),'adjudicated':label is not None,
            'annotations':[{'reviewer':name,'signals':dict(signals)} for name in ('Người A','Người B')],
            'adjudicator':'Người C' if label is not None else None,'gold':{'signals':signals} if label is not None else None}


class TriageEvaluationTests(PersistenceFixture,unittest.TestCase):
    def test_pending_labels_produce_no_scores_and_training_stays_blocked(self):
        path=self.data/'pending.jsonl';dataset.write_rows(path,[row(1),row(2)])
        result=evaluation.report(path,self.data/'report.json')
        self.assertEqual((result['status'],result['reviewed'],result['scores']),('blocked_pending_labels',0,None))
        result=evaluation.training_export([path],self.data/'training.jsonl')
        self.assertEqual((result['status'],result['exported']),('blocked_insufficient_verified_labels',0))
        self.assertFalse((self.data/'training.jsonl').exists())

    def test_metrics_and_kappa_use_two_humans_and_match_known_confusion_matrix(self):
        rows=[row(i,label) for i,label in enumerate((True,True,False,False))]
        predictions=[{'sample_id':r['sample_id'],'input_sha256':r['input_sha256'],
                      'signals':{'incitement_violence':prediction},'uncertainty':'low'} for r,prediction in zip(rows,(True,False,True,False))]
        gold=self.data/'gold.jsonl';pred=self.data/'pred.jsonl'
        dataset.write_rows(gold,rows);dataset.write_rows(pred,predictions)
        result=evaluation.report(gold,self.data/'metrics.json',pred)
        score=result['scores']['incitement_violence']
        self.assertEqual((score['tp'],score['fp'],score['fn'],score['tn']),(1,1,1,1))
        self.assertEqual((score['precision'],score['recall'],score['f1']),(.5,.5,.5))
        self.assertEqual(result['agreement']['incitement_violence']['kappa'],1)
        self.assertIsNone(result['scores']['hate_speech']['f1'])

    def test_abstention_on_positive_is_not_excluded_to_inflate_recall(self):
        score=evaluation.metrics([(True,True),(True,None),(False,False)])
        self.assertEqual((score['recall'],score['fn'],score['abstentions']),(.5,1,1))
        self.assertEqual(score['confusion_matrix']['true']['abstain'],1)
        self.assertIsNone(evaluation.kappa([(True,True),(True,True)])['kappa'])

    def test_duplicate_content_cannot_cross_split_even_with_forged_group_id(self):
        first=row(1,True,'dev');second=copy.deepcopy(first)
        second.update(sample_id='2',group_id='other-group',split='test')
        with self.assertRaises(ValueError):evaluation.validate_rows([first,second])

    def test_single_reviewer_and_nonindependent_adjudication_are_rejected(self):
        value=row(1,True)
        value['annotations'][1]['reviewer']='Người A'
        with self.assertRaises(ValueError):evaluation.reviewed(value)
        value=row(1,True);value['annotations'][1]['signals']['incitement_violence']=False
        value['adjudicator']='Người A'
        with self.assertRaises(ValueError):evaluation.reviewed(value)
        value['adjudicator']='Người C'
        self.assertTrue(evaluation.reviewed(value))

    def test_real_sample_has_no_prefilled_labels_and_clones_stay_in_one_group(self):
        db=storage.init_db();self.addCleanup(db.close)
        for index,text in enumerate(('Cùng một nội dung khảo sát có 200 người.','Cùng một nội dung khảo sát có 200 người.','Một sự kiện khác.')):
            storage.save_post(db,{'post_id':str(index),'text':text})
        path=self.data/'sample.jsonl'
        manifest=dataset.sample(db,400,path)
        self.assertEqual((manifest['source_posts'],manifest['sampled'],manifest['shortfall']),(3,2,398))
        rows=[json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
        self.assertTrue(all(not r['adjudicated'] and r['gold'] is None for r in rows))
        self.assertTrue(all(all(label is None for label in a['signals'].values()) for r in rows for a in r['annotations']))
        self.assertEqual(sorted(len(r['duplicate_post_ids']) for r in rows),[1,2])
        evaluation.validate_rows(rows)

    def test_blind_annotation_exports_and_merge_preserve_hashes_without_promoting_to_gold(self):
        from fb_scraper.analysis import triage_annotation as annotation
        path=self.data/'dataset.jsonl';dataset.write_rows(path,[row(1),row(2)])
        first=self.data/'a.jsonl';second=self.data/'b.jsonl'
        annotation.export(path,'Người A',first);annotation.export(path,'Người B',second)
        exported=[json.loads(line) for line in first.read_text(encoding='utf-8').splitlines()]
        self.assertNotIn('annotations',exported[0]);self.assertNotIn('gold',exported[0])
        result=annotation.merge(path,first,second,self.data/'merged.jsonl')
        self.assertEqual((result['merged'],result['adjudicated']),(2,0))
        with self.assertRaises(ValueError):annotation.merge(path,first,first,self.data/'invalid.jsonl')
