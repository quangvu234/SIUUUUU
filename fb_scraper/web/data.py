"""Đọc 4 bảng chuẩn hóa; API dùng projection cho giao diện và xuất bản ghi theo schema."""
from contextlib import contextmanager
import json
import sqlite3
import mimetypes

from fb_scraper.storage import database as storage
from fb_scraper.storage.records import post_record, post_view


@contextmanager
def database():
    if not storage.DB_PATH.exists():
        yield None
        return
    db = sqlite3.connect(storage.DB_PATH.resolve().as_uri() + "?mode=ro", uri=True, timeout=3)
    db.create_function("casefold", 1, lambda value: (value or "").casefold())
    try:
        yield db
    finally:
        db.close()


def has_posts(db):
    return db is not None and db.execute("SELECT 1 FROM sqlite_master WHERE name='posts'").fetchone()


def summary():
    with database() as db:
        if not has_posts(db):
            return {"posts": 0, "comments": 0, "images": 0}
        return {"posts": db.execute("SELECT COUNT(*) FROM posts").fetchone()[0],
                "comments": db.execute("SELECT COUNT(*) FROM comments").fetchone()[0],
                "images": db.execute("SELECT COUNT(*) FROM media WHERE media_type IN ('image','gif')").fetchone()[0]}


def list_posts(query="", offset=0, limit=12, *, level="", source=""):
    if level not in {"", "HIGH", "MEDIUM", "LOW", "UNASSESSED"}:
        raise ValueError("Mức rủi ro không hợp lệ.")
    if source and (not source.isdigit() or int(source) < 1):
        raise ValueError("Nguồn không hợp lệ.")
    with database() as db:
        if not has_posts(db):
            return {"items": [], "total": 0}
        where = "WHERE instr(casefold(coalesce(p.content,'') || ' ' || coalesce(p.author,'') || ' ' || s.source_label || ' ' || p.metadata), ?) > 0"
        params = [query.casefold()]
        if level:
            where += " AND r.post_id IS NULL" if level == "UNASSESSED" else " AND r.risk_level=?"
            if level != "UNASSESSED":
                params.append(level)
        if source:
            where += " AND p.source_id=?"
            params.append(int(source))
        base = "FROM posts p JOIN sources s ON s.id=p.source_id LEFT JOIN current_risk_assessments r ON r.post_id=p.id " + where
        total = db.execute("SELECT COUNT(*) " + base, params).fetchone()[0]
        keys = db.execute("SELECT p.post_key " + base + " ORDER BY p.last_seen_at DESC,p.id DESC LIMIT ? OFFSET ?",
                          (*params, limit, offset)).fetchall()
        items = [post_view(post_record(db, key[0])) for key in keys]
        _attach_risk(db, items)
        sources = [{"id": identity, "label": label, "type": kind} for identity, label, kind in db.execute(
            "SELECT DISTINCT s.id,s.source_label,s.source_type FROM sources s JOIN posts p ON p.source_id=s.id ORDER BY s.source_label")]
        return {"items": items, "total": total, "sources": sources}


def _attach_risk(db, items):
    """Gắn điểm rủi ro (nếu bài đã được phân tích) để bảng bài viết hiện mức rủi ro ngay."""
    if not items or not db.execute("SELECT 1 FROM sqlite_master WHERE name='current_risk_assessments'").fetchone():
        return
    marks = ",".join("?" * len(items))
    risks = {row[0]: row[1:] for row in db.execute(
        f"SELECT post_id, risk_score, risk_level,review_status FROM current_risk_assessments WHERE post_id IN ({marks})",
        [item["id"] for item in items])}
    for item in items:
        if item["id"] in risks:
            item["risk"] = {"score": risks[item["id"]][0], "level": risks[item["id"]][1], "review_status": risks[item["id"]][2]}


def get_post(identity):
    with database() as db:
        post = storage.load_post(db, identity) if has_posts(db) else None
        if post:
            _attach_risk(db, [post])
        return post


def media_file(identity):
    """Chỉ phục vụ ảnh đã ghi trong database và nằm trong thư mục ảnh của dự án."""
    from fb_scraper.storage.media_store import absolute_path
    with database() as db:
        row = db.execute("SELECT file_path FROM media WHERE id=? AND media_type IN ('image','gif')",
                         (identity,)).fetchone() if has_posts(db) else None
    if not row or not row[0]:
        return None
    path = absolute_path(row[0]).resolve()
    mime = mimetypes.guess_type(path.name)[0]
    if not path.is_relative_to(storage.IMG_DIR.resolve()) or not path.is_file() or mime not in {
            "image/jpeg", "image/png", "image/webp", "image/gif", "image/bmp", "image/tiff"}:
        return None
    return path.read_bytes(), mime


def export_lines():
    with database() as db:
        if has_posts(db):
            for (key,) in db.execute("SELECT post_key FROM posts ORDER BY id"):
                yield json.dumps(post_record(db, key), ensure_ascii=False) + "\n"


def crawl_history():
    with database() as db:
        if db is None or not db.execute("SELECT 1 FROM sqlite_master WHERE name='crawl_runs'").fetchone():
            return []
        rows = db.execute("SELECT id,job_id,status,started_at,finished_at,posts_found,errors,config "
                          "FROM crawl_runs ORDER BY id DESC LIMIT 20")
        result = []
        for identity, job_id, status, started, finished, found, errors, raw_config in rows:
            config = json.loads(raw_config)
            total = len(config.get("plan", config.get("sources", []))) or 1
            result.append({"id": job_id or f"crawl:{identity}", "run_id": identity, "status": status,
                           "started_at": started, "finished_at": finished, "action": "collect",
                           "completed": total if status != "running" else 0, "total": total,
                           "posts_found": found, "errors": errors})
        return result
