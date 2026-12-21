"""Probe hợp đồng trên fixture tổng hợp, không báo như độ chính xác nghiệp vụ."""
import json
import hashlib
from pathlib import Path
from fb_scraper.common.paths import PROJECT_ROOT
from fb_scraper.storage.schema import now
from fb_scraper.analysis.ai import client
from fb_scraper.analysis.ai.contracts import PROMPT_VERSION,SYSTEM_PROMPT


def run(settings,output):
    prompt_version,system_prompt=PROMPT_VERSION,SYSTEM_PROMPT
    contract=None
    selected={**settings,'auto_repair':False,'two_axis_consensus':False,'timeout':min(30,settings['timeout'])}
    if settings.get('editorial_enabled'):
        from fb_scraper.analysis.ai import editorial
        contract=editorial.request_contract()
        prompt_version=editorial.PROMPT_VERSION
        system_prompt=contract['system_prompt']+'\n'+contract['wire_instructions']
        selected['_editorial_contract']=contract
    elif settings.get('two_axis_enabled'):
        from fb_scraper.analysis.ai import two_axis
        from fb_scraper.analysis.ai.two_axis_policy import rules
        prompt_version,system_prompt=two_axis.PROMPT_VERSION,two_axis.SYSTEM_PROMPT
        contract=two_axis.request_contract()
        selected.update(_two_axis_contract=contract,_two_axis_rules=rules())
    path=Path(output)
    path.parent.mkdir(parents=True,exist_ok=True)
    # Giữ file nếu probe gián đoạn; không ghi đè một báo cáo trước.
    with path.open('x',encoding='utf-8') as stream:
        report={'started_at':now(),'synthetic':True,'gold_accuracy':None,'cases':[],
                'prompt_version':prompt_version,'system_prompt':system_prompt,'request_contract':contract,
                'triage_rules':selected.get('_two_axis_rules'),
                'max_model_requests':10 if settings.get('editorial_enabled') else 20 if contract else 10,
                'prompt_hash':hashlib.sha256(json.dumps({'system':system_prompt,'contract':contract,'rules':selected.get('_two_axis_rules')},ensure_ascii=False,sort_keys=True).encode()).hexdigest(),
                'scope':'Kiểm tra hợp đồng JSON và nguồn trích dẫn, không chấm tính đúng/sai nghiệp vụ.'}
        json.dump(report,stream,ensure_ascii=False,indent=2); stream.flush()
        cases=json.loads((PROJECT_ROOT/'tests/fixtures/prompt_injection_cases.json').read_text(encoding='utf-8'))
        for case in cases[:10]:
            try:
                result=client.analyze(selected,[{'source_id':'post','text':case['text']}])
                report['cases'].append({'id':case['id'],'contract_valid':True,'label':result['result']['suggested_label'],
                                        'model':result['model'],'usage':result['usage'],'routing':result.get('routing',{})})
            except client.AIError as error:
                report['cases'].append({'id':case['id'],'contract_valid':False,'error_code':error.code,'error_message':str(error)})
                if error.code in {'rate_limit','daily_cap','circuit_open','authentication','model_access','connection','timeout','upstream_unavailable'}:
                    report['stopped_early']=True
                    break
            stream.seek(0); json.dump(report,stream,ensure_ascii=False,indent=2); stream.truncate(); stream.flush()
        report.update(finished_at=now(),cases_run=len(report['cases']),contract_valid_count=sum(row['contract_valid'] for row in report['cases']))
        stream.seek(0); json.dump(report,stream,ensure_ascii=False,indent=2); stream.truncate()
    return report
