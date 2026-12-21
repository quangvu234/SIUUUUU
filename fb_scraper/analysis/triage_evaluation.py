"""Đo trên nhãn con người; κ và mức abstain được báo riêng, không bịa điểm."""
from collections import Counter
import json
from pathlib import Path
from fb_scraper.analysis.evaluation import read_jsonl
from fb_scraper.analysis.triage_dataset import digest,write_rows,groups
from fb_scraper.analysis.fingerprints import normalized
from fb_scraper.analysis.ai.two_axis_contract import SIGNALS


def kappa(pairs):
    if not pairs:return {'n':0,'agreement':None,'kappa':None}
    total=len(pairs);observed=sum(a==b for a,b in pairs)/total
    first=Counter(a for a,b in pairs);second=Counter(b for a,b in pairs)
    expected=sum(first[x]*second[x] for x in (True,False))/total**2
    return {'n':total,'agreement':observed,'kappa':(observed-expected)/(1-expected) if expected<1 else None}


def reviewed(row):
    if row.get('adjudicated') is not True:return False
    annotations=row.get('annotations',[])
    if len(annotations)!=2 or any(not isinstance(a.get('reviewer'),str) or not a['reviewer'].strip() for a in annotations):
        raise ValueError('Mẫu đã duyệt cần hai người gán nhãn có tên.')
    names={a['reviewer'].strip() for a in annotations}
    if len(names)!=2:raise ValueError('Hai người gán nhãn phải độc lập.')
    if not isinstance(row.get('adjudicator'),str) or not row['adjudicator'].strip():raise ValueError('Thiếu người chốt nhãn.')
    gold=row.get('gold')
    if not isinstance(gold,dict) or set(gold.get('signals',{}))!=set(SIGNALS):raise ValueError('Nhãn vàng cần đủ sáu tín hiệu, có thể null khi chưa đủ căn cứ.')
    for kind in SIGNALS:
        label=gold['signals'][kind]
        if label is not None and type(label) is not bool:raise ValueError('Nhãn tín hiệu phải true/false/null.')
        votes=[a.get('signals',{}).get(kind) for a in annotations]
        if any(v is not None and type(v) is not bool for v in votes):raise ValueError('Nhãn của người duyệt không hợp lệ.')
        if label is not None and any(v is None for v in votes):raise ValueError('Chưa đủ hai nhãn độc lập cho tín hiệu đã chốt.')
        if votes[0]!=votes[1] and row['adjudicator'].strip() in names:raise ValueError('Bất đồng cần người thứ ba chốt.')
        if votes[0]==votes[1] and label!=votes[0]:raise ValueError('Nhãn chốt khác hai nhãn đồng thuận.')
    return True


def validate_rows(rows):
    seen=set();splits={};guidelines=set()
    for row in rows:
        identity=row.get('sample_id');group=row.get('group_id');split=row.get('split')
        if not isinstance(identity,str) or not identity or identity in seen:raise ValueError('sample_id bị trùng/thiếu.')
        seen.add(identity)
        guideline=row.get('guideline_version')
        if not isinstance(guideline,str) or not guideline:raise ValueError('Thiếu guideline_version.')
        guidelines.add(guideline)
        snapshot=row.get('input_snapshot')
        if not isinstance(snapshot,dict) or not isinstance(snapshot.get('segments'),list) or any(not isinstance(s,dict) or not isinstance(s.get('text'),str) or not isinstance(s.get('source_id'),str) for s in snapshot['segments']):
            raise ValueError('Snapshot cần danh sách segments có nguồn và văn bản.')
        if not isinstance(group,str) or not group or split not in ('dev','test'):raise ValueError('Thiếu group_id hoặc split hợp lệ.')
        if group in splits and splits[group]!=split:raise ValueError('Bản sao bị rò rỉ giữa dev và test.')
        splits[group]=split
        if row.get('input_sha256')!=digest(row.get('input_snapshot')):raise ValueError('Snapshot đã đổi so với hash của tập gán nhãn.')
    if len(guidelines)>1:raise ValueError('Không chấm gộp các phiên bản guideline khác nhau.')
    clustered=[{'dedup_text':normalized('\n'.join(s['text'] for s in row['input_snapshot'].get('segments',[]))) or 'empty:'+row['sample_id'],
                'split':row['split']} for row in rows]
    if any(len({row['split'] for row in group})>1 for group in groups(clustered)):
        raise ValueError('Nội dung trùng/gần trùng rò rỉ giữa dev và test dù group_id khác nhau.')


def metrics(pairs):
    tp=sum(g is True and p is True for g,p in pairs);fp=sum(g is False and p is True for g,p in pairs)
    fn=sum(g is True and p is not True for g,p in pairs);tn=sum(g is False and p is False for g,p in pairs)
    precision=tp/(tp+fp) if tp+fp else None;recall=tp/(tp+fn) if tp+fn else None
    f1=2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else None
    matrix={str(g).lower():{str(p).lower() if p is not None else 'abstain':sum(a==g and b is p for a,b in pairs) for p in (False,True,None)} for g in (False,True)}
    return {'n':len(pairs),'precision':precision,'recall':recall,'f1':f1,'tp':tp,'fp':fp,'fn':fn,'tn':tn,
            'abstentions':sum(p is None for g,p in pairs),'coverage':sum(p is not None for g,p in pairs)/len(pairs) if pairs else None,
            'confusion_matrix':matrix}


def report(dataset,output,predictions=None,split='test'):
    if split not in ('dev','test'):raise ValueError('split phải là dev hoặc test.')
    rows=read_jsonl(dataset);validate_rows(rows)
    selected=[r for r in rows if r['split']==split];gold=[r for r in selected if reviewed(r)]
    agreement={}
    for kind in SIGNALS:
        pairs=[]
        for row in selected:
            annotations=row.get('annotations',[])
            if len(annotations)!=2:continue
            names=[a.get('reviewer') for a in annotations]
            if not all(isinstance(name,str) and name.strip() for name in names) or names[0].strip()==names[1].strip():continue
            values=[a.get('signals',{}).get(kind) for a in annotations]
            if all(type(value) is bool for value in values):pairs.append(tuple(values))
        agreement[kind]=kappa(pairs)
    result={'split':split,'samples':len(selected),'reviewed':len(gold),'status':'blocked_pending_labels',
            'scores':None,'agreement':agreement,'guideline_review_required':any(v['kappa'] is not None and v['kappa']<.6 for v in agreement.values()),
            'calibrated':False,'evaluation_population':'stratified_sample_only'}
    if predictions and gold:
        predicted={}
        for row in read_jsonl(predictions):
            if row.get('sample_id') in predicted:raise ValueError('Dự đoán bị trùng sample_id.')
            predicted[row.get('sample_id')]=row
        scores={};low={}
        for kind in SIGNALS:
            pairs=[];low_pairs=[]
            for row in gold:
                pred=predicted.get(row['sample_id'])
                if pred is None or pred.get('input_sha256')!=row['input_sha256']:raise ValueError('Thiếu dự đoán hoặc input hash không khớp.')
                signals=pred.get('signals',{})
                if not isinstance(signals,dict):raise ValueError('signals của dự đoán phải là object.')
                value=signals.get(kind)
                if value is not None and type(value) is not bool:raise ValueError('Dự đoán tín hiệu phải true/false/null.')
                label=row['gold']['signals'][kind]
                if label is None:continue
                pairs.append((label,value))
                if pred.get('uncertainty')=='low':low_pairs.append((label,value))
            scores[kind]=metrics(pairs);low[kind]=metrics(low_pairs)
        f1=[v['f1'] for v in scores.values() if v['f1'] is not None]
        result.update(status='measured_development' if split=='dev' or len(gold)<150 else 'measured_holdout',
                      scores=scores,macro_f1=sum(f1)/len(f1) if f1 else None,low_uncertainty_subset=low)
        result['labelled_decisions']=sum(value['n'] for value in scores.values())
        if not result['labelled_decisions']:result['status']='blocked_no_usable_labels'
    target=Path(output);target.parent.mkdir(parents=True,exist_ok=True)
    with target.open('x',encoding='utf-8') as stream:json.dump(result,stream,ensure_ascii=False,indent=2)
    return result


def training_export(datasets,output,minimum=2000):
    rows=[]
    for dataset in datasets:rows.extend(read_jsonl(dataset))
    validate_rows(rows)
    chosen=[];seen=set()
    for row in rows:
        if row['split']!='dev' or not reviewed(row) or row['group_id'] in seen:continue
        if any(row['gold']['signals'][kind] is None for kind in SIGNALS):continue
        seen.add(row['group_id']);chosen.append({'sample_id':row['sample_id'],'input_snapshot':row['input_snapshot'],'labels':row['gold']['signals']})
    if len(chosen)<minimum:return {'status':'blocked_insufficient_verified_labels','verified_dev_samples':len(chosen),'required':minimum,'exported':0}
    write_rows(output,chosen)
    return {'status':'ready_for_separate_training','exported':len(chosen),'model_trained':False,'holdout_exported':False}
