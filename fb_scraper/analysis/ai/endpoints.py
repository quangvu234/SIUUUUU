"""Gateway tương thích OpenAI: kiểm tra endpoint/model và ghi nhận tuyến thực tế."""
import re
from urllib.parse import urlsplit


GATEWAY_URL = "http://127.0.0.1:31415/v1"
PROVIDERS = {
    'freellmapi': {'name':'FreeLLMAPI','base_url':GATEWAY_URL,'model':'auto','key_env':'FREELLMAPI_API_KEY'},
    '9router': {'name':'9Router','base_url':'http://127.0.0.1:20128/v1','model':'auto','key_env':'NINEROUTER_API_KEY'},
    'openai': {'name':'OpenAI compatible','base_url':'https://api.openai.com/v1','model':'','key_env':'OPENAI_API_KEY'},
}


def provider_id(value):
    if not isinstance(value,str) or value not in PROVIDERS:
        raise ValueError("Chọn kết nối FreeLLMAPI, 9Router hoặc OpenAI compatible.")
    return value


def base_url(provider, value):
    provider_id(provider)
    if not isinstance(value, str):
        raise ValueError("Base URL không hợp lệ.")
    value = value.strip().rstrip("/")
    try:
        parsed = urlsplit(value)
        port = parsed.port
        local = parsed.hostname in {"127.0.0.1", "localhost", "::1"}
        local_http = parsed.scheme == 'http' and local and port is not None and 1 <= port <= 65535
        remote_https = provider != 'freellmapi' and parsed.scheme == 'https' and bool(parsed.hostname)
        path_valid = parsed.path == '/v1' if provider == 'freellmapi' else bool(re.fullmatch(r'(?:/[A-Za-z0-9_~-][A-Za-z0-9._~-]*)*/v1',parsed.path))
        if provider=='openai':
            path_valid=bool(re.fullmatch(r'(?:/[A-Za-z0-9_~-][A-Za-z0-9._~-]*)*',parsed.path))
        valid = ((local_http or remote_https) and path_valid
                 and not parsed.username and not parsed.password and not parsed.query and not parsed.fragment
                 and not any(ord(char) < 33 or ord(char) > 126 for char in value))
    except ValueError:
        valid = False
    if not valid:
        name = PROVIDERS[provider]['name']
        if provider=='openai':raise ValueError('API tương thích OpenAI cần Base URL HTTPS hoặc HTTP cục bộ, không kèm key hay tham số.')
        raise ValueError(f"{name} cần Base URL dạng http://127.0.0.1:CỔNG/v1"+
                         (' hoặc https://tên-miền/v1' if provider!='freellmapi' else '')+", không kèm key hoặc tham số.")
    return value


def model_id(provider, value):
    provider_id(provider)
    pattern=r'[A-Za-z0-9@._:/+\[\]-]{1,150}' if provider=='9router' else r'[A-Za-z0-9@._:/+-]{1,150}'
    if not isinstance(value, str) or not re.fullmatch(pattern, value):
        raise ValueError("Model không hợp lệ. Nhập ID model hoặc tên combo/profile từ gateway đã chọn.")
    return value


INTERNAL = "_fbc_route"


def route(value, provider):
    result = {"connection": provider_id(provider)}
    if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9@._:/+-]{1,240}", value):
        result["routed_via"] = value
        if "/" in value:
            result["served_provider"], result["served_model"] = value.split("/", 1)
    return result
