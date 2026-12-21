"""Named OpenAI-compatible connections; secrets never enter public projections."""
import os
import re
from uuid import uuid4
from . import config,endpoints

FIELDS=('provider','base_url','model','timeout')


def rows(record):
    if 'profiles' in record:return dict(record['profiles'])
    current=record.get('provider',config.DEFAULTS['provider'])
    result={}
    for provider in endpoints.PROVIDERS:
        saved=record if provider==current else record.get('connections',{}).get(provider)
        if saved is None:continue
        defaults=endpoints.PROVIDERS[provider]
        row={key:saved.get(key,defaults.get(key,config.DEFAULTS.get(key))) for key in FIELDS}
        row['provider']=provider
        row.update(name=defaults['name'],revision=1,use_environment=True)
        if saved.get('secret'):row['secret']=saved['secret']
        result['legacy-'+provider]=row
    return result


def selected(record,identity=None):
    items=rows(record)
    identity=identity if identity is not None else record.get('active_profile_id','legacy-'+record.get('provider',config.DEFAULTS['provider']))
    if not isinstance(identity,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',identity) or identity not in items:
        raise ValueError('Cấu hình AI không tồn tại. Hãy chọn lại cấu hình đã lưu.')
    return identity,items[identity]


def effective(record,identity=None):
    key,row=selected(record,identity)
    effective={**record,**{field:row[field] for field in FIELDS}}
    effective.pop('secret',None)
    if row.get('secret'):effective['secret']=row['secret']
    return effective,{'profile_id':key,'profile_name':row['name'],'profile_revision':row.get('revision',1),
        'use_environment':row.get('use_environment',False),
        '_explicit_profile':identity is not None or bool(record.get('active_profile_id'))}


def public():
    with config.LOCK:
        record=config._read();active,_=selected(record)
        items=[]
        for identity,row in rows(record).items():
            environment=row.get('use_environment') and os.getenv(endpoints.PROVIDERS[row['provider']]['key_env'],'').strip()
            items.append({'id':identity,'name':row['name'],**{key:row[key] for key in FIELDS},
                'revision':row.get('revision',1),'configured':bool(row.get('secret') or environment),
                'key_source':'local' if row.get('secret') else 'environment' if environment else 'none'})
        return {'active_id':active,'items':items,'stage_assignments':record.get('stage_profiles',{})}


def _update(record,payload,identity=None):
    items=rows(record)
    old=items.get(identity,{}) if identity else {}
    if identity is not None and identity not in items:raise ValueError('Cấu hình AI không tồn tại.')
    name=payload.get('name',old.get('name',''))
    if not isinstance(name,str) or not 1<=len(name.strip())<=100:raise ValueError('Tên cấu hình cần từ 1 đến 100 ký tự.')
    provider=endpoints.provider_id(payload.get('provider',old.get('provider','openai')))
    defaults=endpoints.PROVIDERS[provider]
    previous={**record,**old}
    if old.get('provider')!=provider:previous.update({key:defaults.get(key,config.DEFAULTS.get(key)) for key in FIELDS})
    previous['provider']=provider
    validated=config.validated(payload,previous,provider)
    key=config.checked_key(payload.get('api_key',''))
    url=validated['base_url']
    if old and (old['base_url']!=url or old['provider']!=provider) and not key:
        raise ValueError('Địa chỉ hoặc nhà cung cấp đã đổi. Hãy nhập key cho kết nối mới.')
    row={'name':name.strip(),**{field:validated[field] for field in FIELDS},
         'revision':old.get('revision',0)+1,'use_environment':old.get('use_environment',False)}
    if key:row.update(secret=config.protect(key),use_environment=False)
    elif old.get('secret'):row['secret']=old['secret']
    identity=identity or uuid4().hex
    if len(items)>=50 and identity not in items:raise ValueError('Lưu tối đa 50 cấu hình AI.')
    items[identity]=row
    active=record.get('active_profile_id','legacy-'+record.get('provider',config.DEFAULTS['provider']))
    record.update(profiles=items,active_profile_id=active)
    return identity,validated


def _store(record):
    # Once migrated, keep each encrypted secret only in its own connection.
    record.pop('secret',None)
    record.pop('connections',None)
    config._write(record)


def upsert(payload):
    with config.LOCK:
        record=config._read();identity=payload.get('id')
        if identity is not None and not isinstance(identity,str):raise ValueError('ID cấu hình không hợp lệ.')
        identity,values=_update(record,payload,identity)
        record.update({key:value for key,value in values.items() if key not in FIELDS})
        _store(record)
        return {**public(),'saved_id':identity}


def save_current(payload):
    record=config._read();identity,row=selected(record,payload.get('profile_id'))
    identity,values=_update(record,{**payload,'name':row['name']},identity)
    record.update({key:value for key,value in values.items() if key not in FIELDS})
    _store(record)
    return config.public(identity)


def activate(identity):
    with config.LOCK:
        record=config._read();identity,_=selected(record,identity)
        record.update(profiles=rows(record),active_profile_id=identity)
        _store(record)
        return public()


def delete(identity):
    with config.LOCK:
        record=config._read();identity,_=selected(record,identity)
        active,_=selected(record)
        if identity==active:raise ValueError('Hãy chọn cấu hình mặc định khác trước khi xóa cấu hình này.')
        if identity in record.get('stage_profiles',{}).values():raise ValueError('Cấu hình đang được gán cho một bước AI. Hãy đổi phân công trước khi xóa.')
        items=rows(record);del items[identity]
        record.update(profiles=items,active_profile_id=active)
        _store(record)
        return public()


def clear_key(identity=None):
    with config.LOCK:
        record=config._read();identity,_=selected(record,identity)
        items=rows(record);row=dict(items[identity]);row.pop('secret',None)
        row.update(use_environment=False,revision=row.get('revision',1)+1);items[identity]=row
        record.update(profiles=items,active_profile_id=selected(record)[0]);_store(record)
        return config.public(identity)
