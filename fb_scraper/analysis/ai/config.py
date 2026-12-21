"""Cấu hình gateway, tách khóa theo kết nối và bảo vệ bằng Windows DPAPI."""
import base64
import ctypes
import json
import os
import tempfile
import threading
from ctypes import wintypes

from fb_scraper.storage import database as storage
from fb_scraper.analysis.ai import endpoints


MODELS = ("auto",)
DEFAULTS = {"model": "auto", "timeout": 90, "max_input_chars": 12000,
            "redact_contacts": True, "include_author_comments": True, "auto_repair": True,
            "provider": "freellmapi", "base_url": endpoints.GATEWAY_URL,
            "gate_enabled": True, "rag_enabled": False, "require_kb": False,
            "audit_calls": True, "search_shadow": True,
            'two_axis_enabled':False,'two_axis_consensus':False,'editorial_enabled':True,
            'comment_sentiment_enabled':True,'comment_sentiment_max_comments':100}
LOCK = threading.RLock()


class Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]


def _dpapi(raw, decrypt=False):
    buffer = ctypes.create_string_buffer(raw)
    source = Blob(len(raw), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))
    target = Blob()
    library = ctypes.WinDLL("crypt32", use_last_error=True)
    function = library.CryptUnprotectData if decrypt else library.CryptProtectData
    function.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p,
                         ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
    function.restype = wintypes.BOOL
    if not function(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(target)):
        raise ValueError("Không mở/lưu được key bằng tài khoản Windows hiện tại.")
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    try:
        return ctypes.string_at(target.data, target.size)
    finally:
        kernel.LocalFree(target.data)


def protect(key):
    if os.name == "nt":
        return {"kind": "dpapi", "value": base64.b64encode(_dpapi(key.encode())).decode()}
    return {"kind": "private-file", "value": key}


def unprotect(record):
    if record["kind"] == "dpapi" and os.name == "nt":
        return _dpapi(base64.b64decode(record["value"]), decrypt=True).decode()
    if record["kind"] == "private-file":
        return record["value"]
    raise ValueError("Key này thuộc tài khoản/hệ điều hành khác. Hãy nhập lại key.")





def _path():
    return storage.DATA / ".ai-config.json"


def _json(path):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(value, dict):
            raise ValueError()
        return value
    except (OSError, ValueError):
        raise ValueError("Không đọc được cấu hình AI cục bộ.") from None


def _legacy(record):
    value = {key: record.get(key, default) for key, default in DEFAULTS.items()
             if key not in {"model", "timeout", "base_url", "provider"}}
    connection = record.get("connections", {}).get("freellmapi", {})
    if not connection and record.get("provider") == "freellmapi":
        connection = record
    value.update({key: connection.get(key, DEFAULTS[key]) for key in ("model", "timeout", "base_url")})
    value["provider"] = "freellmapi"
    secret = record.get("secrets", {}).get("freellmapi")
    if secret:
        value["secret"] = secret
    return value


def _read():
    legacy = storage.DATA / ".groq-config.json"
    if _path().exists():
        value = _json(_path())
        if legacy.exists():
            legacy.unlink()
        return value
    if legacy.exists():
        value = _legacy(_json(legacy))
        _write(value)
        legacy.unlink()
        return value
    return {}


def _write(value):
    storage.DATA.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(prefix=".ai-", dir=storage.DATA)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            json.dump(value, file, ensure_ascii=False)
        os.chmod(name, 0o600)
        os.replace(name, _path())
    finally:
        if os.path.exists(name):
            os.unlink(name)


def load(profile_id=None):
    with LOCK:
        record = _read()
        from .profiles import effective
        record, metadata = effective(record,profile_id)
        settings = {key: record.get(key, value) for key, value in DEFAULTS.items()}
        settings.update(rag_enabled=False,require_kb=False)  # Retired; old config files cannot reactivate it.
        provider = endpoints.provider_id(settings["provider"])
        settings["base_url"] = endpoints.base_url(provider, settings["base_url"])
        settings["model"] = endpoints.model_id(provider, settings["model"])
        secret = record.get("secret")
        fallback = os.getenv(endpoints.PROVIDERS[provider]['key_env'], "").strip() if metadata.get('use_environment') else ''
        settings["api_key"] = unprotect(secret) if secret else fallback
        settings["key_source"] = "local" if secret else "environment" if fallback else "none"
        return {**settings,**{key:value for key,value in metadata.items() if key!='use_environment'}}


def public(profile_id=None):
    with LOCK:
        settings = load(profile_id) if profile_id is not None else load()
        from .profiles import public as profile_list
        return {**{key: settings[key] for key in DEFAULTS}, "configured": bool(settings["api_key"]),
                "key_source": settings["key_source"], "models": list(MODELS) if settings['provider']=='freellmapi' else [],
                "key_storage": "Windows DPAPI" if os.name == "nt" else "File riêng (không mã hóa)",
                'providers': _profiles(_read()),'connection_profiles':profile_list(),
                **{key:settings[key] for key in ('profile_id','profile_name','profile_revision') if key in settings}}


def _profiles(record):
    profiles=[]
    active=record.get('provider',DEFAULTS['provider'])
    for provider,defaults in endpoints.PROVIDERS.items():
        saved=record if active==provider else record.get('connections',{}).get(provider,{})
        if 'profiles' in record:
            candidates=[row for row in record['profiles'].values() if row.get('provider')==provider]
            current=record['profiles'].get(record.get('active_profile_id'),{})
            saved=current if current.get('provider')==provider else next(iter(candidates),{})
        environment=('profiles' not in record or saved.get('use_environment')) and os.getenv(defaults['key_env'],'').strip()
        source='local' if saved.get('secret') else 'environment' if environment else 'none'
        profiles.append({'id':provider,'name':defaults['name'], 'configured':source!='none','key_source':source,
                         **{key:saved.get(key,defaults[key]) for key in ('base_url','model')}})
    return profiles


def save(payload):
    with LOCK:
        if payload.get('profile_id') is not None or _read().get('active_profile_id'):
            from .profiles import save_current
            return save_current(payload)
        return _save_legacy(payload)


def _save_legacy(payload):
    with LOCK:
        record = _read()
        new_key=payload.get('api_key','')
        if not isinstance(new_key,str):
            raise ValueError('API key không hợp lệ.')
        previous=record.get('provider',DEFAULTS['provider'])
        provider=endpoints.provider_id(payload.get('provider',previous))
        if provider!=previous:
            connections=dict(record.get('connections',{}))
            connections[previous]={key:record[key] for key in ('model','base_url','timeout','secret') if key in record}
            chosen=connections.get(provider,{})
            record={key:value for key,value in record.items() if key not in ('model','base_url','timeout','secret')}
            record.update({**{key:value for key,value in endpoints.PROVIDERS[provider].items() if key in ('model','base_url')},**chosen})
            record['connections']=connections
        record['provider']=provider
        current_url=record.get('base_url',endpoints.PROVIDERS[provider]['base_url'])
        if (record.get('secret') and endpoints.base_url(provider,payload.get('base_url',current_url))!=endpoints.base_url(provider,current_url)
                and not new_key.strip()):
            raise ValueError('Base URL đã đổi. Hãy nhập lại API key cho địa chỉ mới trước khi lưu.')
        record.update(validated(payload,record,provider))
        key = checked_key(new_key)
        if key:
            record["secret"] = protect(key)
        _write(record)
        return public()


def checked_key(value):
    if not isinstance(value,str):raise ValueError('API key không hợp lệ.')
    key=value.strip()
    if key and (not 10<=len(key)<=512 or any(not 33<=ord(char)<=126 for char in key)):
        raise ValueError('API key không hợp lệ; kiểm tra khoảng trắng hoặc ký tự xuống dòng.')
    return key


def validated(payload,record,provider):
    result={}
    for key, default in DEFAULTS.items():
        value = payload.get(key, record.get(key, default))
        if key in {'rag_enabled','require_kb'}:
            value=False
        if key == "provider":
            value = endpoints.provider_id(value)
        if key == "model":
            value = endpoints.model_id(provider, value)
        if key == "base_url":
            value = endpoints.base_url(provider, value)
        if isinstance(default, bool) and not isinstance(value, bool):
            raise ValueError("Tùy chọn AI phải là true hoặc false.")
        if key in ("timeout", "max_input_chars"):
            lower, upper = (5, 90) if key == "timeout" else (2000, 20000)
            if type(value) is not int or not lower <= value <= upper:
                raise ValueError(f"{key} phải nằm trong khoảng {lower}–{upper}.")
        if key=='comment_sentiment_max_comments' and (type(value) is not int or not 1<=value<=200):
            raise ValueError('Giới hạn bình luận phải từ 1 đến 200.')
        result[key] = value
    return result

def clear_key(profile_id=None):
    with LOCK:
        record = _read()
        if profile_id is not None or record.get('active_profile_id'):
            from .profiles import clear_key as clear_profile_key
            return clear_profile_key(profile_id)
        record.pop("secret", None)
        connections=record.get('connections',{})
        if record.get('provider',DEFAULTS['provider']) in connections:
            connections[record.get('provider',DEFAULTS['provider'])].pop('secret',None)
        _write(record)
        return public()
