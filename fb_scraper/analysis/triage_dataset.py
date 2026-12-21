"""Lấy mẫu phân tầng, gom bản sao và chia nhóm trước khi con người gán nhãn."""
from collections import Counter,defaultdict,deque
import hashlib
import json
from pathlib import Path
import random

from fb_scraper.analysis.fingerprints import normalized,simhash
from fb_scraper.analysis.ai import config,inputs
from fb_scraper.analysis.ai.two_axis_contract import SIGNALS
from fb_scraper.storage.schema import now
from fb_scraper.storage.provenance import canonical


def write_rows(output,rows):
    path=Path(output);path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('x',encoding='utf-8') as stream:
        for row in rows:stream.write(json.dumps(row,ensure_ascii=False)+'\n')


def digest(value):return hashlib.sha256(canonical(value).encode()).hexdigest()


def groups(records):
    """Exact + SimHash <=3 bits; 4 band để tìm ứng viên, không suy ra phối hợp."""
    parents=list(range(len(records)));bands=defaultdict(list);exact={}
    def root(index):
        while parents[index]!=index:
            parents[index]=parents[parents[index]];index=parents[index]
        return index
    for index,row in enumerate(records):
        text=row['dedup_text'];value=simhash(text);key=digest(text)
        if key in exact:parents[root(index)]=root(exact[key])
        else:exact[key]=index
        if value is None or len(text.split())<12:continue
        number=int(value,16);candidates=set()
        for band in range(4):candidates.update(bands[(band,(number>>(16*band))&65535)])
        for other in candidates:
            older=records[other]
            if min(len(text),len(older['dedup_text']))/max(1,len(text),len(older['dedup_text']))<.6:continue
            if (number^int(simhash(older['dedup_text']),16)).bit_count()<=3:parents[root(index)]=root(other)
        for band in range(4):bands[(band,(number>>(16*band))&65535)].append(index)
    result=defaultdict(list)
    for index,row in enumerate(records):result[root(index)].append(row)
    return list(result.values())


def sample(db,count,output,seed=42):
    if type(count) is not int or not 1<=count<=5000:raise ValueError('Số mẫu phải từ 1 đến 5000; mục tiêu tập vàng 300–500.')
    settings={**config.DEFAULTS,'two_axis_enabled':True,'redact_contacts':True,'rag_enabled':False,'require_kb':False,'search_shadow':False}
    records=[]
    for post_id,content,result in db.execute('''SELECT p.id,p.content,a.result FROM posts p LEFT JOIN groq_assessments a
        ON a.id=(SELECT max(x.id) FROM groq_assessments x WHERE x.post_id=p.id) ORDER BY p.id LIMIT 10000'''):
        prepared=inputs.prepare({'post_id':post_id},settings)
        prediction=json.loads(result) if result else {}
        form=prediction.get('content_form',prediction.get('intent','unanalysed'))
        triage=prediction.get('triage','unassessed');uncertainty=prediction.get('uncertainty','unassessed')
        media=bool(db.execute('SELECT 1 FROM media WHERE post_id=? LIMIT 1',(post_id,)).fetchone())
        stratum=(form,','.join(sorted(prediction.get('topics',[]))),triage,uncertainty,media)
        priority=(4 if prediction.get('consensus',{}).get('disagreement') else 0)+(3 if uncertainty=='high' else 0)+(2 if not result else 0)+(2 if triage=='priority_review' else 0)
        text='\n'.join(s['text'] for s in prepared['segments'])
        if not text.strip():text='media-only-post:'+str(post_id)
        records.append({'post_id':post_id,'snapshot':prepared,'dedup_text':normalized(text),'stratum':stratum,'priority':priority})
    clusters=groups(records);buckets=defaultdict(list)
    for cluster in clusters:
        representative=max(cluster,key=lambda row:(row['priority'],-row['post_id']))
        representative={**representative,'members':[r['post_id'] for r in cluster],
                        'group_id':digest(sorted(digest(r['dedup_text']) for r in cluster))[:20]}
        buckets[representative['stratum']].append(representative)
    rng=random.Random(seed)
    for bucket in buckets.values():rng.shuffle(bucket);bucket.sort(key=lambda row:-row['priority'])
    order=list(buckets);rng.shuffle(order);pending={key:deque(buckets[key]) for key in order};chosen=[]
    while pending and len(chosen)<count:
        for key in list(pending):
            chosen.append(pending[key].popleft())
            if not pending[key]:del pending[key]
            if len(chosen)>=count:break
    rng.shuffle(chosen);rows=[]
    for index,row in enumerate(chosen):
        rows.append({'sample_id':'post-'+str(row['post_id']),'group_id':row['group_id'],'duplicate_post_ids':row['members'],
                     'split':'dev' if index%2==0 else 'test','input_snapshot':row['snapshot'],
                     'input_sha256':digest(row['snapshot']),'guideline_version':'two-axis-guidelines-v1',
                     'annotations':[{'reviewer':None,'signals':{kind:None for kind in SIGNALS},'content_form':None,'author_stance':None} for _ in range(2)],
                     'adjudicated':False,'adjudicator':None,'gold':None})
    write_rows(output,rows)
    manifest={'created_at':now(),'requested':count,'sampled':len(rows),'independent_groups':len(clusters),
              'source_posts':len(records),'target_minimum':300,'shortfall':max(0,count-len(rows)),
              'reviewed':0,'synthetic':False,'status':'awaiting_two_independent_reviewers',
              'split_counts':dict(Counter(r['split'] for r in rows)),
              'selection':'stratified_round_robin_then_uncertainty_and_disagreement',
              'stratum_counts':{str(key):len(value) for key,value in buckets.items()},
              'note':'Bản sao giữ cùng nhóm; mỗi nhóm lấy một đại diện. Không phải mẫu ngẫu nhiên đại diện dân số. Không có nhãn do model điền.'}
    Path(str(output)+'.manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    return manifest


def feedback(db,output):
    rows=[]
    for assessment_id,post_id,snapshot,result,verdict,reviewer,note in db.execute('''SELECT a.id,a.post_id,a.input_snapshot,a.result,r.verdict,r.reviewer,r.note
        FROM groq_assessments a JOIN ai_reviews r ON r.id=(SELECT max(x.id) FROM ai_reviews x WHERE x.assessment_id=a.id)
        WHERE r.verdict IN ('correct','incorrect') ORDER BY a.id'''):
        result=json.loads(result)
        rows.append({'assessment_id':assessment_id,'post_id':post_id,'input_snapshot':json.loads(snapshot),
                     'model_result':result,'human_quality_feedback':{'verdict':verdict,'reviewer':reviewer,'note':note},
                     'gold_signal_labels':None,'training_eligible':False})
    write_rows(output,rows)
    summary=defaultdict(Counter)
    for row in rows:
        result=row['model_result'];form=result.get('content_form',result.get('intent','unknown'))
        summary['content_form:'+form][row['human_quality_feedback']['verdict']]+=1
        for topic in result.get('topics',[]):summary['topic:'+topic][row['human_quality_feedback']['verdict']]+=1
    return {'exported':len(rows),'breakdown':{key:dict(value) for key,value in summary.items()},
            'note':'Đánh giá đúng/sai toàn bài của người duyệt chưa phải nhãn từng tín hiệu hoặc bằng chứng chân lý.'}
