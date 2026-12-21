"""Cache và lịch sử AI riêng; có thể hiệu chỉnh một lần khi người dùng bật tùy chọn."""
from collections import OrderedDict
from contextlib import closing
import hashlib
import json
import sqlite3
import threading

from fb_scraper.storage import database as storage
from fb_scraper.storage import ai_reviews
from fb_scraper.storage.schema import now
from . import client, config, endpoints, inputs, gate, stages
from .contracts import PROMPT_VERSION, SYSTEM_PROMPT, response_format
from .responses import catalog

LOCK = threading.Lock()
TEXT_CACHE = OrderedDict()


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def fingerprint(value):
    return hashlib.sha256(encoded(value).encode()).hexdigest()


def _decode(row):
    result = dict(row)
    for key in ("result", "usage", "config_snapshot", "input_snapshot", "kb_snapshot"):
        result[key] = json.loads(result[key])
    return result


def history(post_id):
    if type(post_id) is not int or post_id < 1:
        raise ValueError("ID bài viết không hợp lệ.")
    with inputs.connect() as db:
        db.row_factory = sqlite3.Row
        version = db.execute("SELECT data_version FROM posts WHERE id=?", (post_id,)).fetchone()
        if version is None:
            raise ValueError("Bài viết không tồn tại.")
        rows = db.execute("SELECT * FROM groq_assessments WHERE post_id=? ORDER BY id DESC LIMIT 20", (post_id,))
        items = [_decode(row) for row in rows]
        ai_reviews.attach(db, items)
        return {"items": items}


def assessment(identity):
    """Đọc đúng một kết quả và quyền duyệt, kể cả ngoài trang danh sách hiện tại."""
    if type(identity) is not int or not 0 < identity < 2**63:
        raise ValueError('Lần phân tích AI không hợp lệ.')
    with inputs.connect() as db:
        db.row_factory = sqlite3.Row
        row = db.execute('SELECT * FROM groq_assessments WHERE id=?', (identity,)).fetchone()
        if row is None:
            return None
        record = _decode(row)
        ai_reviews.attach(db, [record])
        return record


def list_posts(params):
    query = params.get("q", [""])[0][:200].casefold()
    selected = params.get("ids", [""])[0]
    offset = max(0, int(params.get("offset", ["0"])[0]))
    limit = max(1, min(100, int(params.get("limit", ["50"])[0])))
    with inputs.connect() as db:
        db.create_function("casefold", 1, lambda value: (value or "").casefold())
        db.row_factory = sqlite3.Row
        where, values = "", []
        if selected:
            if not selected.isdigit():
                raise ValueError("ID bài viết không hợp lệ.")
            where, values = "WHERE id=?", [int(selected)]
        elif query:
            where, values = "WHERE instr(casefold(coalesce(content,'')||' '||coalesce(author,'')),?)>0", [query]
        total = db.execute("SELECT count(*) FROM posts " + where, values).fetchone()[0]
        rows = db.execute("SELECT id AS post_id,coalesce(nullif(substr(coalesce(content,''),1,160),''),"
                          "(SELECT json_extract(m.metadata,'$.original_name') FROM media m WHERE m.post_id=posts.id "
                          "AND m.media_type IN ('audio','video') ORDER BY m.id LIMIT 1),'') AS preview FROM posts "
                          + where + " ORDER BY id DESC LIMIT ? OFFSET ?", (*values, limit, offset))
        return {"items": [dict(row) for row in rows], "total": total, "offset": offset, "limit": limit}


def analyze(payload, *, model=None):
    for flag in ('skip_existing', 'include_stale'):
        if type(payload.get(flag, False)) is not bool:
            raise ValueError(flag + ' phải là true hoặc false.')
    if type(payload.get('automatic', False)) is not bool:
        raise ValueError('automatic phải là true hoặc false.')
    if not isinstance(payload.get("force", False), bool):
        raise ValueError("force phải là true hoặc false.")
    if not LOCK.acquire(blocking=False):
        raise client.AIError("Đang có một yêu cầu AI khác. Hãy chờ kết quả trước khi gửi tiếp.", "busy")
    try:
        if payload.get('skip_existing'):
            from . import batch_scope
            post_id = payload.get('post_id')
            if type(post_id) is not int or post_id < 1:
                raise ValueError('ID bài viết không hợp lệ.')
            with inputs.connect() as db:
                if not batch_scope.is_pending(db, post_id, payload.get('include_stale',False)):
                    return {'cached':True, 'already_analyzed':True, 'usage':{}, 'post_id':post_id}
        selected=payload['stage_plan'] if 'stage_plan' in payload else stages.capture(payload.get('profile_id'))
        stage_snapshot=None
        if selected:
            settings,comment_settings,stage_snapshot=stages.resolve(selected,stages.detect(payload.get('post_id')))
            if not settings['api_key']:
                raise client.AIError('Cấu hình cho bước phân tích nội dung chưa có API key.','authentication')
        else:
            settings = config.load(payload['profile_id']) if payload.get('profile_id') is not None else config.load()
            comment_settings=settings
        if not selected and payload.get('profile_revision') is not None and payload['profile_revision']!=settings.get('profile_revision'):
            raise client.AIError('Cấu hình AI của hàng đợi đã thay đổi. Hãy tạo lượt mới để chọn cấu hình hiện tại.','configuration_changed')
        if model is not None:
            settings = {**settings, "model": endpoints.model_id(settings['provider'], model)}
            if not selected or selected['routes']['comments'] is None:
                comment_settings={**comment_settings,'model':settings['model']}
            if stage_snapshot:
                stage_snapshot={**stage_snapshot,'primary':stages.metadata(settings),'comments':stages.metadata(comment_settings)}
        prepared = inputs.prepare(payload, settings)
        protocol=None
        if settings.get('editorial_enabled'):
            from . import editorial, editorial_inputs
            protocol=editorial
            plan=protocol.request_contract()
            if settings.get('comment_sentiment_enabled',True):
                from . import comment_sentiment
                plan['comment_sentiment_contract']=comment_sentiment.contract()
            active_rules=plan['rules']
            prepared=editorial_inputs.prepare(prepared,payload,settings)
            settings={**settings,'_editorial_contract':plan}
            system_prompt=plan['system_prompt']+'\n'+plan['wire_instructions']
        elif settings.get('two_axis_enabled'):
            from . import two_axis
            from .two_axis_policy import rules
            protocol=two_axis
            active_rules=rules()
            plan=protocol.request_contract()
            settings={**settings,'_two_axis_contract':plan,'_two_axis_rules':active_rules,'_two_axis_context':prepared.get('post_context')}
            system_prompt=protocol.SYSTEM_PROMPT
        decision = gate.decide(prepared, settings)
        if payload.get('automatic') and decision['decision'] != 'skip':
            with closing(sqlite3.connect(storage.DB_PATH, timeout=30)) as db:
                gate.record(db, prepared, fingerprint(prepared['segments']), decision)
        if payload.get('automatic') and decision['decision'] == 'skip':
            with closing(sqlite3.connect(storage.DB_PATH, timeout=30)) as db:
                gate.record(db, prepared, fingerprint(prepared['segments']), decision)
            if not protocol:
                return {'cached': True, 'skipped': True, 'gate': decision, 'usage': {}, 'post_id': prepared['post_id']}
        snapshot = {key: settings[key] for key in config.DEFAULTS}
        if settings.get('_explicit_profile'):
            snapshot.update({key:settings[key] for key in ('profile_id','profile_name','profile_revision') if key in settings})
        if stage_snapshot:snapshot['stage_routing']=stage_snapshot
        cache_settings = snapshot
        prompt_hash = fingerprint({'prompt':system_prompt,'contract':plan,'rules':active_rules}) if protocol else fingerprint({"prompt": SYSTEM_PROMPT, "format": response_format()})
        cache_key = fingerprint({"input": prepared, "config": cache_settings, "prompt": prompt_hash,
                                 'evidence_validator':'media-registry-v1'})
        post_id = prepared["post_id"]
        if not payload.get("force"):
            if post_id is None and cache_key in TEXT_CACHE:
                return {**TEXT_CACHE[cache_key], "cached": True}
            if post_id is not None:
                with inputs.connect() as db:
                    db.row_factory = sqlite3.Row
                    cached = db.execute("SELECT * FROM groq_assessments WHERE post_id=? AND cache_key=? "
                                        "ORDER BY id DESC LIMIT 1", (post_id, cache_key)).fetchone()
                    if cached:
                        record = {**_decode(cached), "cached": True}
                        ai_reviews.attach(db, [record])
                        return record
        response = client.analyze(settings,prepared['segments'],context=prepared) if protocol else client.analyze(settings, prepared["segments"])
        if settings.get('editorial_enabled') and settings.get('comment_sentiment_enabled',True):
            response=comment_sentiment.attach(response,comment_settings,prepared,plan['comment_sentiment_contract'])
        if not protocol:
            snapshot = {**snapshot, 'request_contract': {
            'protocol': 'source-quotes-untrusted-v2', 'evidence_validator':'media-registry-v1',
            'temperature': 0, 'max_tokens': 4096,
            'response_format': client.output_format(settings,catalog(prepared['segments']))}}
        if not protocol and settings['provider']=='9router':
            snapshot['request_contract']['response_schema']=response_format(catalog(prepared['segments']))['json_schema']['schema']
        if protocol:
            snapshot['request_contract']=dict(plan)
            if not settings.get('editorial_enabled'):
                snapshot['request_contract'].update(triage_rules=active_rules,consensus_enabled=settings.get('two_axis_consensus',False))
        if response.get("routing"):
            snapshot = {**snapshot, "routing": response["routing"]}
        if response.get("processing"):
            snapshot = {**snapshot, "response_processing": response["processing"]}
        record = {**{key: response[key] for key in ("result", "model", "usage")},
                  "post_id": post_id, "data_version": prepared["data_version"],
                  "created_at": now(), "requested_model": settings["model"], "prompt_version": protocol.PROMPT_VERSION if protocol else PROMPT_VERSION,
                  "prompt_hash": prompt_hash, "input_hash": fingerprint(prepared["segments"]),
                  "cache_key": cache_key, "config_snapshot": snapshot, "input_snapshot": prepared,
                  "provider": settings['provider'], "served_provider": response.get('routing', {}).get('served_provider'),
                  "prompt_text": system_prompt if protocol else SYSTEM_PROMPT, 'kb_snapshot': prepared.get('kb_snapshot', {}),
                  'lexicon_version': prepared.get('lexicon_version'), 'supersedes_id': None}
        stale = False
        if post_id is not None:
            with closing(sqlite3.connect(storage.DB_PATH, timeout=30)) as db, db:
                db.execute("PRAGMA foreign_keys=ON")
                db.execute('BEGIN IMMEDIATE')
                version = db.execute("SELECT data_version FROM posts WHERE id=?", (post_id,)).fetchone()
                if version is None:
                    raise ValueError("Bài đã bị xóa trong lúc chờ AI. Chưa lưu kết quả.")
                from fb_scraper.media.registry import validate_locations, save_evidence
                validate_locations(db, post_id, record['result'])
                previous = db.execute('SELECT max(id) FROM groq_assessments WHERE post_id=?', (post_id,)).fetchone()[0]
                record['supersedes_id'] = previous
                stale = version[0] != prepared["data_version"]
                fields = list(record)
                values = [encoded(value) if isinstance(value, dict) else value for value in record.values()]
                cursor = db.execute(f"INSERT INTO groq_assessments ({','.join(fields)}) "
                                    f"VALUES ({','.join('?' for _ in fields)})", values)
                record["id"] = cursor.lastrowid
                save_evidence(db, record['id'], record['result'])
                for (observation,) in db.execute('SELECT id FROM raw_observations WHERE post_id=?', (post_id,)).fetchall():
                    db.execute('INSERT INTO analysis_raw_refs VALUES(?,?)', (record['id'], observation))
                ai_reviews.attach(db, [record])
        else:
            TEXT_CACHE[cache_key] = record
            while len(TEXT_CACHE) > 32:
                TEXT_CACHE.popitem(last=False)
        return {**record, "cached": False, "stale": stale}
    finally:
        LOCK.release()
