"""Sàng tín hiệu, trích claims có điều kiện, rồi tính ưu tiên bằng quy tắc."""
from collections import Counter
from .two_axis_contract import PROMPT_VERSION,SYSTEM_PROMPT,screen_prompt,CLAIMS_PROMPT,response_format
from .two_axis_inference import stage
from .two_axis_policy import derive,rules,unassessed


def request_contract():
    return {'protocol':'two-axis-staged-v1','temperature':0,'stages':{
        'screen':{'prompt':screen_prompt(),'response_format':response_format('screen'),'max_tokens':2400},
        'claims':{'prompt':CLAIMS_PROMPT,'response_format':response_format('claims'),'max_tokens':1600}},
        'evidence_validator':'media-registry-v1'}


def _disagreement(votes):
    keys=[]
    for screen in votes:
        keys.append((screen['author_stance'],screen['has_factual_claims'],
                     tuple(sorted((s['type'],s['present'],s['explicitness'],s['stance']) for s in screen['risk_signals']))))
    return len(set(keys))>1


def analyze(settings,segments,context=None):
    context=context or {};policy=settings.get('_two_axis_rules') or rules();attempts=[]
    reason=context.get('preflight_reason')
    if reason:
        return {'result':unassessed(reason,policy),'model':'local-preflight','usage':{},
                'processing':{'request_count':0,'pipeline':'two-axis-staged-v1','preflight':True,'attempts':[]}}
    first=stage('screen',settings,segments,attempts);votes=[first];consensus_error=None
    difficult=first['uncertainty']=='high' or any(s['present'] and s['type']=='incitement_violence' for s in first['risk_signals'])
    if settings.get('two_axis_consensus') and difficult:
        from .client import AIError
        for _ in range(2):
            try:votes.append(stage('screen',settings,segments,attempts))
            except AIError as error:
                if error.code in {'authentication','model_access','rate_limit','daily_cap','circuit_open','timeout','connection','upstream_unavailable'}:raise
                consensus_error=error.code;break
    selected=next((s for s in votes if s['has_factual_claims']),first)
    screen={**selected,'risk_signals':[]}
    for kind in [s['type'] for s in first['risk_signals']]:
        observations=[next(s for s in v['risk_signals'] if s['type']==kind) for v in votes]
        keys=[(s['present'],s['explicitness'],s['stance']) for s in observations]
        common,count=Counter(keys).most_common(1)[0]
        chosen=observations[keys.index(common)] if count>len(votes)//2 else next((s for s in observations if s['present']),observations[0])
        screen['risk_signals'].append(dict(chosen))
    disagreement=_disagreement(votes) or bool(consensus_error)
    if disagreement or any(v['uncertainty']=='high' for v in votes):screen['uncertainty']='high'
    if (context.get('post_context') or {}).get('is_shared'):
        screen.update(author_stance='unclear',uncertainty='high',attribution_warning='shared_caption_not_separated')
        for signal in screen['risk_signals']:
            if signal['stance'] in ('endorse','rebut'):signal['stance']='unclear'
    extracted=stage('claims',settings,segments,attempts) if screen['has_factual_claims'] else {'claims':[],'missing_information':[],'reason':''}
    if screen['has_factual_claims'] and not extracted['claims']:
        screen['claim_extraction_status']='no_checkworthy_claims'
    result={**screen,'analysis_version':'two-axis-v1','intent':screen['content_form'],'claims':extracted['claims'],
            'reason':'\n'.join(filter(None,[screen['reason'],extracted['reason']])),
            'missing_information':list(dict.fromkeys([*screen['missing_information'],*extracted['missing_information']]))[:8],
            'evidence':[],'consensus':{'requested_runs':3 if settings.get('two_axis_consensus') and difficult else 1,
                                     'completed_runs':len(votes),'disagreement':disagreement,'error_code':consensus_error}}
    references=[claim['evidence'] for claim in result['claims']]
    references.extend(s['evidence'] for s in result['risk_signals'] if s['evidence'])
    references.extend(s['stance_evidence'] for s in result['risk_signals'] if s['stance_evidence'])
    if result['stance_evidence']:references.append(result['stance_evidence'])
    if result['factual_evidence']:references.append(result['factual_evidence'])
    seen=set()
    for evidence in references:
        key=(evidence['source_id'],evidence['quote'])
        if key not in seen:result['evidence'].append(evidence);seen.add(key)
    served={a['model'] for a in attempts}
    if len(served)>1:result['uncertainty']='high';result['model_consistency']='changed_between_calls'
    if any(segment.get('location') for segment in segments):
        import re
        sources={segment['source_id']:segment for segment in segments}
        result['media_status']='described_unverified';result['media_flags']=[]
        for claim in result['claims']:
            source=sources[claim['source_id']]
            if source.get('location') and set(re.findall(r'\d+(?:[.,]\d+)*',claim['statement']))-set(re.findall(r'\d+(?:[.,]\d+)*',source['text'])):
                result['media_flags'].append('ocr_model_conflict' if source['location']['kind'] in ('image','video_frame') else 'asr_model_conflict')
        result['media_flags']=sorted(set(result['media_flags']))
        if result['media_flags']:result['uncertainty']='high'
    result=derive(result,context,policy)
    if disagreement:
        result['triage']='review';result['triage_reason_codes'].append('consensus_disagreement')
    totals={}
    for attempt in attempts:
        for key,value in attempt['usage'].items():totals[key]=totals.get(key,0)+value
    return {'result':result,'model':attempts[-1]['model'],'usage':totals,
            'routing':attempts[-1]['routing'],'processing':{
                'pipeline':'two-axis-staged-v1','request_count':len(attempts),'repair_attempted':any(a['repair'] for a in attempts),
                'normalized':[],'usage_complete':all('total_tokens' in a['usage'] for a in attempts),
                'attempts':attempts,'stage_outputs':{'screens':votes,'claims':extracted}}}
