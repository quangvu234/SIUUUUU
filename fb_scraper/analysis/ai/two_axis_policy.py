"""Ưu tiên người duyệt theo quy tắc, không đánh giá con người hoặc quan điểm."""
import hashlib
import json
from fb_scraper.common.paths import PROJECT_ROOT
from .two_axis_contract import EXTERNAL,SIGNALS


def rules():
    raw=(PROJECT_ROOT/'config/triage_rules.json').read_bytes()
    value=json.loads(raw)
    if (set(value)!= {'version','priority_signals','require_explicit','require_endorsement','high_uncertainty_cap','claims_only'}
            or not isinstance(value['version'],str) or not value['version'] or not isinstance(value['priority_signals'],list)
            or set(value['priority_signals'])-{'incitement_violence'}
            or value['require_explicit'] is not True or value['require_endorsement'] is not True
            or value['high_uncertainty_cap']!='review' or value['claims_only'] not in ('no_action','low')):
        raise ValueError('Quy tắc triage không hợp lệ; chưa chạy AI.')
    return {**value,'sha256':hashlib.sha256(raw).hexdigest()}


def derive(result,context,policy=None):
    policy=policy or rules()
    reasons=[]; triage='low' if result['claims'] else 'no_action'
    if result['claims']:triage=policy['claims_only'];reasons.append('checkworthy_claims')
    for signal in result['risk_signals']:
        if signal['type'] in EXTERNAL:
            signal['candidate_present']=signal['present']
            signal['present']=None
            signal['assessment_status']='requires_external_verification'
            if signal['candidate_present'] and signal['stance'] not in ('rebut','report_neutral'):
                if triage!='priority_review':triage='review'
                reasons.append('external_evidence_required:'+signal['type'])
            continue
        signal['assessment_status']='content_observation'
        if not signal['present'] or signal['stance'] in ('rebut','report_neutral'):continue
        if triage!='priority_review':triage='review'
        reasons.append('content_signal:'+signal['type'])
        if (signal['type'] in policy['priority_signals'] and signal['explicitness']=='explicit'
                and signal['stance']=='endorse' and signal.get('stance_evidence')
                and signal['stance_evidence']['source_id'] in ('post','post:tail')
                and result['uncertainty']!='high' and not context.get('truncated')):
            triage='priority_review'
    if context.get('truncated'):
        result.update(uncertainty='high',insufficient_reason='truncated');reasons.append('input_truncated')
        if triage=='priority_review':triage='review'
    if result.get('insufficient_reason'):
        result['uncertainty']='high'
        if triage=='priority_review':triage='review'
        if result['insufficient_reason'] not in ('too_short','ocr_unreadable'):triage='review'
    result['triage']=triage
    result['triage_reason_codes']=sorted(set(reasons)) or ['no_supported_actionable_signal']
    result['triage_rules']={key:policy[key] for key in ('version','sha256')}
    result['suggested_label']='insufficient_data' if result.get('insufficient_reason') else 'needs_verification' if result['claims'] else 'no_claims'
    return result


def unassessed(reason,policy=None):
    result={'analysis_version':'two-axis-v1','content_form':'mixed_unknown','intent':'mixed_unknown',
            'author_stance':'unclear','stance_evidence':None,'topics':['other'],'claims':[],'evidence':[],
            'risk_signals':[{'type':kind,'present':None,'candidate_present':None,'explicitness':None,
                             'evidence':None,'stance':'unclear','stance_evidence':None,'assessment_status':'not_assessed'} for kind in SIGNALS],
            'uncertainty':'high','insufficient_reason':reason,'reason':'Chưa đủ văn bản nguồn để chạy phân tích hai trục.',
            'missing_information':['Bổ sung nội dung/ngữ cảnh hoặc xử lý OCR/phiên âm trước khi phân tích.'],
            'suggested_label':'insufficient_data','triage':'low','triage_reason_codes':['input_quality:'+reason]}
    policy=policy or rules()
    result['triage_rules']={key:policy[key] for key in ('version','sha256')}
    return result
