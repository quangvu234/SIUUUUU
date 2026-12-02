"""Một lần bấm = tối đa một yêu cầu; cache và lịch sử AI không tác động nhãn/điểm luật."""
from collections import OrderedDict
from contextlib import closing
import hashlib
import json
import sqlite3
import threading

from fb_scraper.storage import database as storage
from fb_scraper.storage.schema import now
from . import client, config, inputs
from .contracts import PROMPT_VERSION, SYSTEM_PROMPT, response_format

LOCK = threading.Lock()
TEXT_CACHE = OrderedDict()


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def fingerprint(value):
    return hashlib.sha256(encoded(value).encode()).hexdigest()


def _decode(row):
    result = dict(row)
    for key in ("result", "usage", "config_snapshot", "input_snapshot"):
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
        for item in items:
            item["stale"] = item["data_version"] != version[0]
        return {"items": items}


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
        rows = db.execute("SELECT id AS post_id,substr(coalesce(content,''),1,160) AS preview FROM posts "
                          + where + " ORDER BY id DESC LIMIT ? OFFSET ?", (*values, limit, offset))
        return {"items": [dict(row) for row in rows], "total": total, "offset": offset, "limit": limit}


def analyze(payload):
    if not isinstance(payload.get("force", False), bool):
        raise ValueError("force phải là true hoặc false.")
    if not LOCK.acquire(blocking=False):
        raise client.GroqError("Đang có một yêu cầu Groq khác. Hãy chờ kết quả trước khi gửi tiếp.", "busy")
    try:
        settings = config.load()
        prepared = inputs.prepare(payload, settings)
        snapshot = {key: settings[key] for key in config.DEFAULTS}
        prompt_hash = fingerprint({"prompt": SYSTEM_PROMPT, "format": response_format()})
        cache_key = fingerprint({"input": prepared, "config": snapshot, "prompt": prompt_hash})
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
                        return {**_decode(cached), "cached": True, "stale": False}
        response = client.analyze(settings, prepared["segments"])
        record = {**response, "post_id": post_id, "data_version": prepared["data_version"],
                  "created_at": now(), "requested_model": settings["model"], "prompt_version": PROMPT_VERSION,
                  "prompt_hash": prompt_hash, "input_hash": fingerprint(prepared["segments"]),
                  "cache_key": cache_key, "config_snapshot": snapshot, "input_snapshot": prepared}
        stale = False
        if post_id is not None:
            with closing(sqlite3.connect(storage.DB_PATH, timeout=30)) as db, db:
                db.execute("PRAGMA foreign_keys=ON")
                version = db.execute("SELECT data_version FROM posts WHERE id=?", (post_id,)).fetchone()
                if version is None:
                    raise ValueError("Bài đã bị xóa trong lúc chờ Groq. Chưa lưu kết quả.")
                stale = version[0] != prepared["data_version"]
                fields = list(record)
                values = [encoded(value) if isinstance(value, dict) else value for value in record.values()]
                cursor = db.execute(f"INSERT INTO groq_assessments ({','.join(fields)}) "
                                    f"VALUES ({','.join('?' for _ in fields)})", values)
                record["id"] = cursor.lastrowid
        else:
            TEXT_CACHE[cache_key] = record
            while len(TEXT_CACHE) > 32:
                TEXT_CACHE.popitem(last=False)
        return {**record, "cached": False, "stale": stale}
    finally:
        LOCK.release()
