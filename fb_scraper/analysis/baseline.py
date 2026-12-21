"""Báo cáo nghiệm thu từ mẫu đã duyệt; không bịa baseline khi thiếu ground truth."""
import json
from collections import Counter
from pathlib import Path
from fb_scraper.analysis import evaluation
from fb_scraper.storage.schema import now


def report(dataset, output, predictions=None, media_dataset=None):
    rows = evaluation.read_jsonl(dataset)
    reviewed = [row for row in rows if row.get('adjudicated') is True]
    media = evaluation.read_jsonl(media_dataset) if media_dataset else []
    reviewed_media = [row for row in media if row.get('adjudicated') is True]
    result = {'created_at': now(), 'dataset': str(dataset), 'samples': len(rows),
              'reviewed': len(reviewed), 'required_samples': 200, 'sample_shortfall': max(0, 200-len(reviewed)),
              'media_samples': len(media), 'reviewed_media': len(reviewed_media), 'media_shortfall': max(0, 20-len(reviewed_media)),
              'status': 'blocked_pending_labels', 'scores': None, 'gate_acceptance': None,
              'note': 'Kiểm thử mã và fixture tổng hợp không phải tập vàng nghiệp vụ.'}
    result.update(uncollected_samples=max(0,200-len(rows)),pending_review=len(rows)-len(reviewed))
    kinds=Counter(row.get('input_snapshot',{}).get('kind','unknown') for row in media)
    result['media_kind_counts']=dict(kinds)
    result['missing_media_kinds']=sorted({'image','video'}-set(kinds))
    if predictions and reviewed:
        result['scores'] = evaluation.score(dataset, predictions)
        result['status'] = 'development_only' if len(reviewed) < 200 or len(reviewed_media) < 20 or result['missing_media_kinds'] else 'measured'
        predicted = {row['sample_id']: row for row in evaluation.read_jsonl(predictions)}
        selected = [(row, predicted[row['sample_id']]) for row in reviewed]
        high = [(row, pred) for row, pred in selected if isinstance(pred.get('confidence'), (int, float))
                and not isinstance(pred.get('confidence'), bool) and .8 <= pred['confidence'] <= 1]
        result['precision_at_high_confidence'] = {'threshold': .8, 'count': len(high),
            'accuracy_on_selected': sum(row['label'] == pred['label'] for row, pred in high) / len(high) if high else None,
            'calibrated': False, 'note': 'Điểm model tự báo chưa được coi là xác suất hiệu chỉnh.'}
        from fb_scraper.analysis.ai.responses import source_quote
        citations=[]
        for row,prediction in selected:
            sources={segment['source_id']:segment for segment in row['input_snapshot']['segments']}
            for citation in prediction.get('evidence',[]):
                segment=sources.get(citation.get('source_id'))
                valid=bool(segment and isinstance(citation.get('quote'),str) and source_quote(citation['quote'],segment['text']) is not None)
                if valid and citation.get('media'):
                    from fb_scraper.analysis.ai.media_evidence import locate
                    try:
                        expected=locate(segment,citation['quote'])
                        valid=expected is not None and expected.model_dump(exclude_none=True)==citation['media']
                    except ValueError: valid=False
                citations.append(valid)
        result['unsupported_citation_rate'] = sum(not value for value in citations)/len(citations) if citations else None
        if all(type(pred.get('gate_pass')) is bool for _, pred in selected):
            positives = [(row, pred) for row, pred in selected if row['label'] == 'needs_verification']
            rate = sum(not pred['gate_pass'] for _, pred in selected) / len(selected)
            retained = sum(pred['gate_pass'] for _, pred in positives) / len(positives) if positives else None
            before=sum(pred.get('baseline_label')=='needs_verification' for _,pred in positives)/len(positives) if positives and all(pred.get('baseline_label') in evaluation.TASKS['triage'] for _,pred in selected) else None
            after=sum(pred['gate_pass'] and pred['label']=='needs_verification' for _,pred in positives)/len(positives) if positives else None
            loss=before-after if before is not None and after is not None else None
            result['gate_acceptance'] = {'blocked_fraction': rate, 'positive_retention': retained,
                'baseline_recall':before,'gated_recall':after,'recall_loss':loss,
                'accepted':len(reviewed)>=200 and rate>=.8 and loss is not None and loss<=.05,
                'note':'Chỉ nghiệm thu khi có nhãn nền baseline_label và đủ tập vàng; không suy ra từ quota tiết kiệm.'}
    target = Path(output)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open('x', encoding='utf-8') as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
    return result
