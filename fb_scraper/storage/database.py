"""SQLite chuẩn hóa: sources → posts → comments/media (+ post_versions, search_hits).

SQLite là nơi lưu chính, commit sau từng bài; JSONL chỉ là snapshot xuất khi kết thúc lượt.
"""
import sqlite3

from fb_scraper.common.paths import PROJECT_ROOT
from fb_scraper.storage.comment_store import delete_comments
from fb_scraper.storage.files import export_rows
from fb_scraper.storage.migration import upgrade
from fb_scraper.storage.post_store import write_post
from fb_scraper.storage.records import load_post, post_record  # noqa: F401  (load_post: API cho collector)
from fb_scraper.storage.schema import TABLES
# save_entity được dùng qua storage.save_entity bởi entities/collector.py.
from fb_scraper.storage.source_store import save_entity, write_search_result  # noqa: F401

DATA = PROJECT_ROOT / "data" / "osint"
IMG_DIR = DATA / "images"
DB_PATH = DATA / "osint.db"
JSONL_PATH = DATA / "posts.jsonl"


def configure(db):
    """Thiết lập cho mọi kết nối ghi.

    WAL: giao diện web đọc được trong lúc worker đang ghi, không bị khóa/503.
    synchronous=NORMAL: an toàn với WAL (không hỏng DB khi mất điện, chỉ có thể mất
    giao dịch cuối) và commit sau từng bài nhanh hơn nhiều so với FULL.
    """
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA synchronous=NORMAL")


def init_db():
    IMG_DIR.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB_PATH, timeout=30)
    try:
        configure(db)
        upgrade(db, DB_PATH, DATA)
        from fb_scraper.storage.crawl_store import recover_interrupted
        recover_interrupted(db)
        from fb_scraper.analysis.store import ensure_defaults
        ensure_defaults(db)
    except BaseException:
        db.close()
        raise
    return db


def save_post(db, post):
    """Thêm/cập nhật bài; trường bị bỏ qua giữ nguyên, danh sách rỗng không xóa dữ liệu."""
    with db:
        identity = write_post(db, post)
        from fb_scraper.storage.entity_store import refresh_entities
        refresh_entities(db, identity)
        return identity


def clear_comments(db, post_key):
    """Xóa toàn bộ bình luận (và media của bình luận) của một bài. Chỉ gọi khi thật sự muốn xóa."""
    with db:
        row = db.execute("SELECT id FROM posts WHERE post_key=?", (post_key,)).fetchone()
        if row is None:
            return 0
        return delete_comments(db, row[0])


def mark_comments_scanned(db, post_key, version):
    """Ghi phiên bản cách đọc bình luận đã dùng cho bài, để lần sau biết có cần quét lại không."""
    with db:
        db.execute("UPDATE posts SET metadata=json_set(metadata, '$.comment_scan_version', ?) WHERE post_key=?",
                   (version, post_key))


def known_ids(db):
    return {row[0] for row in db.execute("SELECT post_key FROM posts")}


def save_search_result(db, result):
    with db:
        return write_search_result(db, result)


# Các bảng được xuất thành data/<bảng>.jsonl bởi export_jsonl().
EXPORTED_TABLES = ("posts", "sources", "comments", "media", "post_versions", "search_hits",
                   "crawl_runs", "post_hits", "crawl_observations", "entities", "groq_assessments", "ai_reviews",
                   "media_processing_runs", "media_segments", "raw_observations", "content_fingerprints",
                   "analysis_gate_events", "media_blobs",
                   "analysis_raw_refs","comment_fingerprints","media_frames","analysis_media_evidence","model_calls","provider_circuits","media_ai_analyses")


def count_rows(db, table):
    if table not in TABLES:
        raise ValueError("Bảng không thuộc schema hiện tại.")
    return db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def export_sources(db):
    return export_rows(db, DATA / "sources.jsonl", "SELECT * FROM sources ORDER BY id", ("metadata",))


def export_jsonl(db):
    """Xuất mỗi bảng một file JSONL; posts.jsonl kèm bình luận/media/lịch sử để đọc một dòng là đủ."""
    statuses = [export_rows(db, JSONL_PATH, "SELECT * FROM posts ORDER BY id", ("metadata",),
                            transform=lambda row: post_record(db, row["post_key"], media_history=True))]
    statuses.append(export_sources(db))
    statuses.append(export_rows(db, DATA / "comments.jsonl", "SELECT * FROM comments ORDER BY id"))
    statuses.append(export_rows(db, DATA / "media.jsonl", "SELECT * FROM media ORDER BY id", ("metadata",)))
    statuses.append(export_rows(db, DATA / "post_versions.jsonl", "SELECT * FROM post_versions ORDER BY id"))
    statuses.append(export_rows(db, DATA / "search_hits.jsonl", "SELECT * FROM search_hits ORDER BY id"))
    for table in ("crawl_runs", "post_hits", "crawl_observations", "entities"):
        json_fields = ("config", "error_details") if table == "crawl_runs" else ()
        statuses.append(export_rows(db, DATA / (table + ".jsonl"), f"SELECT * FROM {table} ORDER BY id", json_fields))
    statuses.append(export_rows(db, DATA / "groq_assessments.jsonl", "SELECT * FROM groq_assessments ORDER BY id",
                                ("result", "usage", "config_snapshot", "input_snapshot")))
    statuses.append(export_rows(db, DATA / "ai_reviews.jsonl", "SELECT * FROM ai_reviews ORDER BY id"))
    statuses.append(export_rows(db, DATA / 'media_processing_runs.jsonl', 'SELECT * FROM media_processing_runs ORDER BY id',
                                ('config', 'result_metadata')))
    statuses.append(export_rows(db, DATA / 'media_segments.jsonl', 'SELECT * FROM media_segments ORDER BY id', ('metadata',)))
    statuses.append(export_rows(db, DATA / 'media_ai_analyses.jsonl', 'SELECT * FROM media_ai_analyses ORDER BY id',
                                ('input_snapshot', 'result', 'usage')))
    for table, fields in {'raw_observations': (), 'content_fingerprints': ('metadata',),
                          'analysis_gate_events': ('config_snapshot',), 'media_blobs': ()}.items():
        statuses.append(export_rows(db, DATA / (table + '.jsonl'), 'SELECT * FROM ' + table + ' ORDER BY id', fields))
    for table in ('analysis_raw_refs','comment_fingerprints','media_frames','analysis_media_evidence','model_calls','provider_circuits'):
        statuses.append(export_rows(db, DATA / (table + '.jsonl'), 'SELECT * FROM ' + table))
    return all(statuses)


def print_storage_paths():
    print("Thư mục dữ liệu:", DATA, flush=True)
    print("JSONL:", JSONL_PATH, flush=True)
    print("SQLite (sources/posts/comments/media/post_versions/search_hits):", DB_PATH, flush=True)
