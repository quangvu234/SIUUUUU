"""Phiếu gán nhãn độc lập: không lộ nhãn của người còn lại hoặc gợi ý model."""
import copy
from fb_scraper.analysis.evaluation import read_jsonl
from fb_scraper.analysis.triage_dataset import write_rows
from fb_scraper.analysis.triage_evaluation import validate_rows
from fb_scraper.analysis.ai.two_axis_contract import SIGNALS


def export(dataset,reviewer,output):
    if not isinstance(reviewer,str) or not reviewer.strip():raise ValueError('Cần mã/tên người gán nhãn.')
    rows=read_jsonl(dataset);validate_rows(rows)
    exported=[]
    for row in rows:
        exported.append({key:copy.deepcopy(row[key]) for key in ('sample_id','group_id','split','input_snapshot','input_sha256','guideline_version')})
        exported[-1]['annotation']={'reviewer':reviewer.strip(),'signals':{kind:None for kind in SIGNALS},
                                     'content_form':None,'author_stance':None}
    write_rows(output,exported)
    return {'exported':len(exported),'blind':True,'reviewer':reviewer.strip(),'note':'Không kèm dự đoán model, gold hoặc nhãn của người khác.'}


def merge(dataset,first,second,output):
    rows=read_jsonl(dataset);validate_rows(rows)
    assignments=[]
    for path in (first,second):
        selected={}
        for row in read_jsonl(path):
            identity=row.get('sample_id')
            if identity in selected:raise ValueError('Phiếu có sample_id trùng.')
            selected[identity]=row
        if set(selected)!={row['sample_id'] for row in rows}:raise ValueError('Phiếu thiếu/thừa mẫu so với dataset.')
        assignments.append(selected)
    disagreements=0
    for row in rows:
        labels=[]
        for selected in assignments:
            entry=selected[row['sample_id']]
            if any(entry.get(key)!=row[key] for key in ('input_sha256','group_id','split','input_snapshot','guideline_version')):
                raise ValueError('Phiếu không khớp snapshot, nhóm hoặc split ban đầu.')
            annotation=entry.get('annotation')
            if not isinstance(annotation,dict) or not isinstance(annotation.get('reviewer'),str) or not annotation['reviewer'].strip():raise ValueError('Phiếu thiếu người gán nhãn.')
            if set(annotation.get('signals',{}))!=set(SIGNALS) or any(value is not None and type(value) is not bool for value in annotation['signals'].values()):raise ValueError('Phiếu cần đủ tín hiệu true/false/null.')
            labels.append(annotation)
        if labels[0]['reviewer'].strip()==labels[1]['reviewer'].strip():raise ValueError('Không gộp hai phiếu của cùng người gán nhãn.')
        disagreements+=any(labels[0]['signals'][kind]!=labels[1]['signals'][kind] for kind in SIGNALS)
        row.update(annotations=labels,adjudicated=False,adjudicator=None,gold=None)
    write_rows(output,rows)
    return {'merged':len(rows),'samples_with_disagreement':disagreements,'adjudicated':0,
            'note':'Chưa tự chốt gold, kể cả hai phiếu đồng thuận. Tên người gán nhãn do người vận hành khai báo.'}
