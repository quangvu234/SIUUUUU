"""Cấu hình riêng tư, không lưu API key trong SQLite hoặc gửi lại trình duyệt."""
import json
import os
import tempfile
import threading

from fb_scraper.storage import database as storage
from .secrets import protect, unprotect

MODELS = ("openai/gpt-oss-20b", "openai/gpt-oss-120b")
DEFAULTS = {"model": MODELS[0], "timeout": 45, "max_input_chars": 12000,
            "redact_contacts": True, "include_author_comments": True}
LOCK = threading.RLock()


def _path():
    return storage.DATA / ".groq-config.json"


def _read():
    try:
        value = json.loads(_path().read_text(encoding="utf-8"))
        if not isinstance(value, dict):
            raise ValueError()
        return value
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        raise ValueError("Không đọc được cấu hình Groq cục bộ.") from None


def _write(value):
    storage.DATA.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(prefix=".groq-", dir=storage.DATA)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            json.dump(value, file, ensure_ascii=False)
        os.chmod(name, 0o600)
        os.replace(name, _path())
    finally:
        if os.path.exists(name):
            os.unlink(name)


def load():
    with LOCK:
        record = _read()
        settings = {key: record.get(key, value) for key, value in DEFAULTS.items()}
        settings["api_key"] = (unprotect(record["secret"]) if record.get("secret")
                               else os.getenv("GROQ_API_KEY", "").strip())
        settings["key_source"] = "local" if record.get("secret") else "environment" if settings["api_key"] else "none"
        return settings


def public():
    settings = load()
    return {**{key: settings[key] for key in DEFAULTS}, "configured": bool(settings["api_key"]),
            "key_source": settings["key_source"], "models": list(MODELS),
            "key_storage": "Windows DPAPI" if os.name == "nt" else "File riêng (không mã hóa)"}


def save(payload):
    with LOCK:
        record = _read()
        for key, default in DEFAULTS.items():
            value = payload.get(key, record.get(key, default))
            if key == "model" and value not in MODELS:
                raise ValueError("Model Groq không được hỗ trợ.")
            if isinstance(default, bool) and not isinstance(value, bool):
                raise ValueError("Tùy chọn Groq phải là true hoặc false.")
            if key in ("timeout", "max_input_chars"):
                lower, upper = (5, 90) if key == "timeout" else (2000, 20000)
                if type(value) is not int or not lower <= value <= upper:
                    raise ValueError(f"{key} phải nằm trong khoảng {lower}–{upper}.")
            record[key] = value
        key = payload.get("api_key", "")
        if not isinstance(key, str):
            raise ValueError("API key không hợp lệ.")
        key = key.strip()
        if key:
            if not 10 <= len(key) <= 512 or any(ord(char) < 33 or ord(char) > 126 for char in key):
                raise ValueError("API key không hợp lệ; kiểm tra khoảng trắng hoặc ký tự xuống dòng.")
            record["secret"] = protect(key)
        _write(record)
        return public()


def clear_key():
    with LOCK:
        record = _read()
        record.pop("secret", None)
        _write(record)
        return public()
