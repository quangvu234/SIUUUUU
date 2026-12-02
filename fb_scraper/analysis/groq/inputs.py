"""Đọc nội dung, che thông tin liên hệ và giới hạn đầu vào trước khi gửi Groq."""
import re
from contextlib import contextmanager, closing
import sqlite3
import unicodedata
from urllib.parse import urlsplit

from fb_scraper.analysis.author_comments import from_database
from fb_scraper.storage import database as storage


@contextmanager
def connect():
    with closing(sqlite3.connect(storage.DB_PATH.resolve().as_uri() + "?mode=ro", uri=True, timeout=15)) as db:
        yield db


def redact(text):
    text = re.sub(r"[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}", "[EMAIL]", text)
    text = re.sub(r"(?i)\b(?:https?://|www\.)[^\s<>]+", _domain, text)
    text = re.sub(r"(?<!\w)(?:\+?84|0)(?:[ .()-]*\d){8,10}(?!\d)", "[SĐT]", text)
    text = re.sub(r"(?i)((?:stk|số tài khoản|tài khoản ngân hàng)\s*[:=-]?\s*)(?:\d[ .-]*){6,20}",
                  r"\1[STK]", text)
    return text


def _domain(match):
    try:
        value = match.group(0)
        host = urlsplit(value if "://" in value else "https://" + value).hostname
        return "[LINK:" + (host or "không rõ") + "]"
    except ValueError:
        return "[LINK]"


def prepare(payload, settings):
    identity = payload.get("post_id")
    text = payload.get("text", "")
    if identity is not None and text:
        raise ValueError("Chọn một bài đã lưu hoặc dán nội dung, không chọn đồng thời.")
    segments, version = [], None
    if identity is not None:
        if type(identity) is not int or identity < 1:
            raise ValueError("ID bài viết không hợp lệ.")
        with connect() as db:
            row = db.execute("SELECT content,data_version FROM posts WHERE id=?", (identity,)).fetchone()
            if row is None:
                raise ValueError("Bài viết không tồn tại.")
            version = row[1]
            segments.append(("post", row[0] or ""))
            segments.extend((f"ocr:{key}", value) for key, value in db.execute(
                "SELECT id,ocr_text FROM media WHERE post_id=? AND ocr_text IS NOT NULL ORDER BY position,id", (identity,)))
            if settings["include_author_comments"]:
                for comment in from_database(db, identity):
                    prefix = f"comment:{comment['id']}"
                    segments.append((prefix, comment["text"]))
                    segments.extend((f"{prefix}:ocr:{index}", value)
                                    for index, value in enumerate(comment["ocr_texts"]))
    else:
        if not isinstance(text, str) or not text.strip() or len(text) > 20000:
            raise ValueError("Nhập nội dung cần phân tích (tối đa 20.000 ký tự).")
        segments.append(("post", text))
    output, remaining, truncated = [], settings["max_input_chars"], False
    for source, value in segments:
        value = unicodedata.normalize("NFC", value).strip()
        if settings["redact_contacts"]:
            value = redact(value)
        if not value:
            continue
        if len(value) > remaining:
            truncated = True
        if remaining:
            output.append({"source_id": source, "text": value[:remaining]})
            remaining -= min(remaining, len(value))
    if not output:
        raise ValueError("Bài chưa có văn bản hoặc chữ OCR để phân tích.")
    return {"post_id": identity, "data_version": version, "segments": output,
            "truncated": truncated, "characters": settings["max_input_chars"] - remaining}
