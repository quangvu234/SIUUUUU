"""Phản hồi tổng hợp để kiểm tra hợp đồng, không phải tập vàng model."""
import json
from fb_scraper.analysis.ai.two_axis_contract import SIGNALS


def screen(*,facts=False,kind=None,stance='unclear',uncertainty='low',source='post',explicitness='explicit'):
    proof={'source_id':source,'quote_id':'e1'}
    signals=[]
    for signal in SIGNALS:
        present=signal==kind
        signals.append({'type':signal,'present':present,'evidence':proof if present else None,
                        'explicitness':explicitness if present else None,'stance':stance if present else 'unclear',
                        'stance_evidence':proof if present and stance in ('endorse','rebut') else None})
    return {'content_form':'news' if facts else 'opinion','author_stance':stance,
            'stance_evidence':proof if stance in ('endorse','rebut') else None,'topics':['society'],
            'has_factual_claims':facts,'factual_evidence':proof if facts else None,'risk_signals':signals,
            'uncertainty':uncertainty,'insufficient_reason':None,'reason':'Cần đọc đúng ngữ cảnh nguồn.',
            'missing_information':[]}


def claims(source='post'):
    return {'claims':[{'statement':'Khảo sát có 200 người tham gia.','claim_type':'statistic','checkworthy':True,
                       'evidence':{'source_id':source,'quote_id':'e1'}}],
            'reason':'Đối chiếu báo cáo khảo sát gốc.','missing_information':['Báo cáo gốc.']}


def envelope(value,model='test-model'):
    return {'model':model,'usage':{'total_tokens':11},'choices':[{'finish_reason':'stop',
            'message':{'content':json.dumps(value,ensure_ascii=False)}}]}
