"""Tập chờ gán nhãn và đánh giá ngoại tuyến; không tự tạo ground truth."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import random

from fb_scraper.analysis.fingerprints import normalized
from fb_scraper.storage.provenance import canonical
from fb_scraper.storage.schema import now

TASKS = {'triage': ('needs_verification', 'no_claims', 'insufficient_data'),
         'verification': ('supported', 'refuted', 'unresolved')}


def sample(db, count, output, *, seed=42):
    if type(count) is not int or not 200 <= count <= 500:
        raise ValueError('Tập mục tiêu cần từ 200 đến 500 mẫu.')
    from fb_scraper.analysis.ai import inputs
    candidates, excluded = [], 0
    seen = set()
    identities = [row[0] for row in db.execute('SELECT id FROM posts ORDER BY id')]
    random.Random(seed).shuffle(identities)
    for identity in identities:
        try:
            prepared = inputs.prepare({'post_id': identity}, {'include_author_comments': True, 'redact_contacts': True,
                                                             'max_input_chars': 20000, 'rag_enabled': False})
        except ValueError:
            excluded += 1
            continue
        text = '\n'.join(segment['text'] for segment in prepared['segments'])
        group = hashlib.sha256(normalized(text).encode()).hexdigest()
        if group in seen:
            continue
        seen.add(group)
        # Không đưa kết quả mô hình hoặc nhãn cũ vào màn hình gán nhãn để tránh gợi ý.
        payload = {'data_version': prepared['data_version'], 'segments': prepared['segments'],
                   'media_sources': prepared.get('media_sources', {}), 'truncated': prepared['truncated']}
        candidates.append({'sample_id': 'post-' + str(identity), 'post_id': identity,
                           'input_snapshot': payload, 'input_sha256': hashlib.sha256(canonical(payload).encode()).hexdigest(),
                           'group_id': group, 'label': None, 'task': 'triage', 'reviewers': [],
                           'adjudicated': False, 'sources': [], 'note': ''})
        if len(candidates) >= count:
            break
    target = Path(output)
    target.parent.mkdir(parents=True, exist_ok=True)
    # Không ghi đè một file đã được con người gán nhãn.
    with target.open('x', encoding='utf-8') as stream:
        for record in candidates:
            stream.write(json.dumps(record, ensure_ascii=False) + '\n')
    manifest = {'created_at': now(), 'requested': count, 'sampled': len(candidates),
                'shortfall': max(0, count - len(candidates)), 'reviewed': 0, 'seed': seed,
                'dedup': 'normalized-text-exact-v1', 'excluded_unreadable': excluded,
                'status': 'awaiting_human_labels', 'not_accuracy_evaluation': True}
    target.with_suffix(target.suffix + '.manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    return manifest


def read_jsonl(path):
    with Path(path).open(encoding='utf-8-sig') as stream:
        rows = [json.loads(line) for line in stream if line.strip()]
    if not all(isinstance(row, dict) for row in rows):
        raise ValueError('Mỗi dòng dataset phải là object JSON.')
    return rows


def sample_media(db,count,output):
    if type(count) is not int or not 20<=count<=30:
        raise ValueError('Tập media mục tiêu từ 20 đến 30 mẫu.')
    from fb_scraper.storage.media_store import file_hash
    records,seen=[],set()
    for identity,kind,path,digest,ocr in db.execute("SELECT id,media_type,file_path,file_hash,ocr_text FROM media WHERE file_path IS NOT NULL ORDER BY id"):
        if not digest or digest in seen or file_hash(path)!=digest:
            continue
        seen.add(digest)
        archive=db.execute('SELECT file_path FROM media_blobs WHERE media_id=? AND file_hash=?',(identity,digest)).fetchone()
        payload={'media_id':identity,'kind':kind,'file_path':archive[0] if archive else path,'file_hash':digest,'ocr_text':ocr}
        run=db.execute("SELECT id FROM media_processing_runs WHERE media_id=? AND status='completed' ORDER BY id DESC LIMIT 1",(identity,)).fetchone()
        if run:
            payload['run_id']=run[0]
            payload['frames']=[dict(zip(['frame_index','t_ms','file_path','phash'],row)) for row in db.execute('SELECT frame_index,t_ms,file_path,phash FROM media_frames WHERE run_id=? ORDER BY frame_index',(run[0],))]
            payload['transcripts']=[dict(zip(['t_start','t_end','text'],row)) for row in db.execute('SELECT t_start,t_end,text FROM media_transcripts WHERE run_id=? ORDER BY t_start',(run[0],))]
        records.append({'sample_id':'media-'+str(identity),'input_snapshot':payload,
                        'input_sha256':hashlib.sha256(canonical(payload).encode()).hexdigest(),
                        'label':None,'expected_evidence':[],'flags':None,'reviewers':[],'adjudicated':False})
        if len(records)>=count: break
    target=Path(output); target.parent.mkdir(parents=True,exist_ok=True)
    with target.open('x',encoding='utf-8') as stream:
        for row in records: stream.write(json.dumps(row,ensure_ascii=False)+'\n')
    manifest={'requested':count,'sampled':len(records),'shortfall':max(0,count-len(records)),
              'reviewed':0,'status':'awaiting_human_labels','synthetic':False,
              'kind_counts':dict(Counter(row['input_snapshot']['kind'] for row in records))}
    target.with_suffix(target.suffix+'.manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    return manifest


def score(gold_path, predictions_path, *, task='triage'):
    if task not in TASKS:
        raise ValueError('Chọn task triage hoặc verification.')
    labels = TASKS[task]
    rows = read_jsonl(gold_path)
    reviewed, seen = [], set()
    for row in rows:
        identity = row.get('sample_id')
        if not isinstance(identity, str) or not identity or identity in seen:
            raise ValueError('sample_id phải duy nhất và không rỗng.')
        seen.add(identity)
        if row.get('adjudicated') is not True:
            if row.get('adjudicated') is not False and row.get('adjudicated') is not None:
                raise ValueError('adjudicated phải là true hoặc false trong JSON.')
            continue
        reviewers = row.get('reviewers')
        if not isinstance(reviewers, list) or len({who.strip().casefold() for who in reviewers if isinstance(who, str) and who.strip()}) < 2:
            raise ValueError('Mẫu đã phân xử cần hai người duyệt khác nhau.')
        if row.get('task', 'triage') != task or row.get('label') not in labels:
            raise ValueError('Nhãn hoặc task tập vàng không hợp lệ.')
        snapshot = row.get('input_snapshot')
        if task == 'verification' and (not isinstance(snapshot, dict) or not isinstance(snapshot.get('claim_statement'), str) or not snapshot['claim_statement'].strip()):
            raise ValueError('Đánh giá verification cần một claim_statement trong snapshot cho mỗi mẫu, không gán một nhãn cho cả bài nhiều tuyên bố.')
        expected = hashlib.sha256(canonical(snapshot).encode()).hexdigest()
        if row.get('input_sha256') != expected:
            raise ValueError('Đầu vào mẫu vàng đã thay đổi sau khi lấy mẫu.')
        if task == 'verification' and row['label'] in {'supported', 'refuted'} and not row.get('sources'):
            raise ValueError('Nhãn hỗ trợ/bác bỏ cần nguồn đối chiếu đã kiểm tra.')
        reviewed.append(row)
    if not reviewed:
        raise ValueError('Chưa có mẫu được gán nhãn và phân xử; không tính độ chính xác.')
    predictions = {}
    for row in read_jsonl(predictions_path):
        identity = row.get('sample_id')
        if identity in predictions or identity not in seen:
            raise ValueError('Dự đoán trùng hoặc không thuộc dataset.')
        if row.get('label') not in labels:
            raise ValueError('Nhãn dự đoán không hợp lệ.')
        if not all(isinstance(row.get(field), str) and row[field].strip() for field in ('provider', 'model', 'prompt_version')):
            raise ValueError('Dự đoán phải có provider, model, prompt_version.')
        predictions[identity] = row
    matrix = {label: Counter({other: 0 for other in labels}) for label in labels}
    for row in reviewed:
        prediction = predictions.get(row['sample_id'])
        if prediction is None or prediction.get('input_sha256') != row['input_sha256']:
            raise ValueError('Thiếu dự đoán hoặc phiên bản đầu vào không khớp mẫu vàng.')
        matrix[row['label']][prediction['label']] += 1
    per_class = {}
    for label in labels:
        tp = matrix[label][label]
        support = sum(matrix[label].values())
        predicted = sum(matrix[other][label] for other in labels)
        precision, recall = tp / predicted if predicted else 0., tp / support if support else 0.
        per_class[label] = {'precision': precision, 'recall': recall,
                            'f1': 2 * precision * recall / (precision + recall) if precision + recall else 0., 'support': support}
    traces = {(predictions[row['sample_id']]['provider'], predictions[row['sample_id']]['model'],
               predictions[row['sample_id']]['prompt_version']) for row in reviewed}
    if len(traces) != 1:
        raise ValueError('Không gộp điểm của các model/prompt khác nhau trong một lần đo.')
    return {'task': task, 'reviewed': len(reviewed), 'pending': len(rows) - len(reviewed),
            'target_met': 200 <= len(reviewed) <= 500, 'confusion_matrix': {key: dict(value) for key, value in matrix.items()},
            'per_class': per_class, 'macro_f1': sum(item['f1'] for item in per_class.values()) / len(labels),
            'accuracy': sum(matrix[label][label] for label in labels) / len(reviewed),
            'provider': next(iter(traces))[0], 'model': next(iter(traces))[1], 'prompt_version': next(iter(traces))[2],
            'note': 'Đo nhãn của task đã chọn, không phải độ chính xác phát hiện mọi loại thông tin sai.'}
