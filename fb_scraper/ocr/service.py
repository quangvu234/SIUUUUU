"""Bổ sung OCR theo ID media; lưu ngay từng ảnh và không xóa chữ cũ khi đọc lỗi."""
import json

from fb_scraper.common.ocr import OCR_VERSION
from fb_scraper.storage.media_store import absolute_path, file_hash
from fb_scraper.storage.schema import json_text, now


def process_media(db, engine, *, post_key=None, force=False):
    if post_key and not db.execute("SELECT 1 FROM posts WHERE post_key=?", (post_key,)).fetchone():
        raise ValueError("Không tìm thấy bài viết cần OCR.")
    rows = db.execute("SELECT m.id,m.file_path,m.metadata,m.ocr_text,coalesce(m.post_id,c.post_id) "
        "FROM media m LEFT JOIN comments c ON c.id=m.comment_id "
        "JOIN posts p ON p.id=coalesce(m.post_id,c.post_id) "
        "WHERE m.media_type IN ('image','gif') AND m.file_path IS NOT NULL "
        + ("AND p.post_key=? " if post_key else "") + "ORDER BY m.id", (post_key,) if post_key else ()).fetchall()
    stats = {"processed": 0, "ok": 0, "empty": 0, "errors": 0, "skipped": 0, "post_ids": []}
    for identity, path, raw, old_text, post_id in rows:
        metadata = json.loads(raw or "{}")
        previous = metadata.get("ocr", {})
        digest = file_hash(path)
        if not force and digest and previous.get("version") == OCR_VERSION and previous.get("file_hash") == digest \
                and previous.get("status") in {"ok", "empty"} and not metadata.get("ocr_last_error") \
                and previous.get("languages") == list(engine.langs) \
                and previous.get("min_confidence") == engine.min_conf:
            stats["skipped"] += 1
            continue
        result = engine.read(absolute_path(path))
        status = result.get("status", "ok" if result.get("text") else "empty")
        stats["processed"] += 1
        stats["errors" if status == "error" else status] += 1
        result["scanned_at"] = now()
        if status == "error":
            metadata["ocr_last_error"] = result
        else:
            metadata["ocr"] = result
            metadata.pop("ocr_last_error", None)
        with db:
            db.execute("UPDATE media SET ocr_text=?,file_hash=coalesce(?,file_hash),metadata=? WHERE id=?",
                       (old_text if status == "error" else result["text"], digest, json_text(metadata), identity))
        if post_id not in stats["post_ids"]:
            stats["post_ids"].append(post_id)
        print(f"OCR media #{identity}: {status}, {len(result.get('text', ''))} ký tự", flush=True)
    return stats
