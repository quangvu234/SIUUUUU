"""Assign independent connections to content and comment analysis steps."""
from . import config,profiles

LABELS={'post':'Bài viết','comments':'Bình luận','image':'Nội dung từ ảnh (OCR)','video':'Nội dung âm thanh/video (phiên âm, OCR)'}


def assignments():
    with config.LOCK:
        return {key:value for key,value in config._read().get('stage_profiles',{}).items() if key in LABELS and value}


def public():
    return {'assignments':assignments(),'labels':LABELS,'media_input':'ocr_and_transcript'}


def save(payload):
    values=payload.get('assignments')
    if not isinstance(values,dict) or set(values)-set(LABELS):raise ValueError('Danh sách bước AI không hợp lệ.')
    with config.LOCK:
        record=config._read();selected=dict(record.get('stage_profiles',{}))
        available={row['id']:row for row in profiles.public()['items']}
        for key,identity in values.items():
            if identity is None or identity=='':selected.pop(key,None);continue
            if not isinstance(identity,str) or identity not in available:raise ValueError('Cấu hình cho bước AI không tồn tại.')
            if not available[identity]['configured']:raise ValueError('Cấu hình cho bước '+LABELS[key]+' chưa có API key.')
            selected[key]=identity
        record.update(stage_profiles=selected,profiles=profiles.rows(record),active_profile_id=profiles.selected(record)[0])
        profiles._store(record)
        return public()


def metadata(settings):
    return {'id':settings['profile_id'],'revision':settings['profile_revision'],'name':settings['profile_name'],
            'provider':settings['provider'],'model':settings['model']}


def capture(explicit=None):
    with config.LOCK:
        mapping=assignments()
        if not mapping:return None
        identity=explicit if explicit is not None else mapping.get('post')
        base=config.load(identity) if identity is not None else config.load()
        routes={'post':metadata(base)}
        for kind in ('image','video'):
            own=mapping.get(kind) if explicit is None else None
            routes[kind]=metadata(config.load(own)) if own else metadata(base)
        own=mapping.get('comments')
        routes['comments']=metadata(config.load(own)) if own else None
        return {'version':1,'routes':routes}


def connection(entry):
    if not isinstance(entry,dict) or not isinstance(entry.get('id'),str) or type(entry.get('revision')) is not int:
        raise ValueError('Phiên bản cấu hình bước AI không hợp lệ.')
    settings=config.load(entry['id'])
    if settings.get('profile_revision')!=entry['revision']:
        from .client import AIError
        raise AIError('Cấu hình của một bước AI đã thay đổi. Hãy tạo lượt phân tích mới.','configuration_changed')
    return settings


def checked(plan):
    if not isinstance(plan,dict) or plan.get('version')!=1 or not isinstance(plan.get('routes'),dict) or set(plan['routes'])!=set(LABELS):
        raise ValueError('Phân công bước AI không hợp lệ.')
    routes={}
    for key,entry in plan['routes'].items():
        routes[key]=None if key=='comments' and entry is None else metadata(connection(entry))
    return {'version':1,'routes':routes}


def detect(post_id):
    if type(post_id) is not int or post_id<1:return 'post'
    from .inputs import connect
    with connect() as db:
        kinds={row[0] for row in db.execute('SELECT media_type FROM media WHERE post_id=?',(post_id,))}
    return 'video' if kinds & {'audio','video'} else 'image' if kinds & {'image','gif'} else 'post'


def resolve(plan,kind):
    plan=checked(plan)
    main=connection(plan['routes'][kind])
    own=plan['routes']['comments']
    comments=connection(own) if own else dict(main)
    return main,comments,{'version':1,'primary_stage':kind,'primary':metadata(main),'comments':metadata(comments)}
