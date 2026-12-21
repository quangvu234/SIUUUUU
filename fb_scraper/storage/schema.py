"""Tạo schema mà không implicit commit; mọi kết nối ghi đều bật khóa ngoại."""
from pathlib import Path
import json
import sqlite3
from datetime import datetime, timezone

TABLES = ("sources", "posts", "comments", "media", "post_versions", "search_hits",
          "keywords", "import_batches", "crawl_runs", "post_hits",
          "crawl_observations", "entities", "groq_assessments", "ai_reviews",
          "media_processing_runs", "media_segments", "raw_observations", "content_fingerprints",
          "analysis_gate_events", "media_blobs",
          "analysis_raw_refs", "comment_fingerprints", "media_frames", "analysis_media_evidence", "model_calls", "provider_circuits", "media_ai_analyses")
# v4: thêm post_versions, search_hits; đường dẫn media tương đối so với data/.
# v5: nguồn 'dataset', theo dõi nguồn, bảng từ khóa/rule/tiền xử lý/điểm rủi ro/nhập dữ liệu.
# v6: keywords.stats — thống kê hiệu quả từng từ khóa (đã thấy/đã lưu/bị bộ lọc loại).
# v9: ai_reviews — lịch sử con người xác nhận đúng/sai cho từng kết quả AI.
# v16: lịch sử vision độc lập cho ảnh/video, tách khỏi đánh giá bài viết.
SCHEMA_VERSION = 16
EXTRA_COLUMNS = {
    "sources": {"metadata": "TEXT NOT NULL DEFAULT '{}'",
                "monitor_enabled": "INTEGER NOT NULL DEFAULT 0 CHECK(monitor_enabled IN (0,1))",
                "collection_status": "TEXT", "last_error": "TEXT"},
    "posts": {"url": "TEXT", "author": "TEXT", "author_url": "TEXT", "posted_raw": "TEXT",
              "reaction_count": "INTEGER", "comment_count": "INTEGER", "share_count": "INTEGER",
              "metadata": "TEXT NOT NULL DEFAULT '{}'", "author_key": "TEXT",
              "data_version": "INTEGER NOT NULL DEFAULT 0",
              "comments_collected": "INTEGER NOT NULL DEFAULT 0",
              "comments_requested": "INTEGER NOT NULL DEFAULT 0",
              "comments_status": "TEXT NOT NULL DEFAULT 'not_requested'",
              "comments_last_scanned_at": "TEXT",
              "is_available": "INTEGER CHECK(is_available IN (0,1) OR is_available IS NULL)",
              "availability_checked_at": "TEXT", "availability_reason": "TEXT"},
    "comments": {"author": "TEXT", "author_url": "TEXT", "url": "TEXT", "created_raw": "TEXT",
                 "parent_comment_key": "TEXT", "root_comment_key": "TEXT",
                 "is_reply": "INTEGER CHECK(is_reply IN (0,1) OR is_reply IS NULL)", "author_key": "TEXT"},
    "media": {"media_url": "TEXT", "metadata": "TEXT NOT NULL DEFAULT '{}'"},
    "keywords": {"stats": "TEXT NOT NULL DEFAULT '{}'"},
    "post_analysis": {"data_version": "INTEGER NOT NULL DEFAULT -1"},
    "search_hits": {"run_id": "INTEGER REFERENCES crawl_runs(id)"},
}


def now():
    return datetime.now(timezone.utc).isoformat()


def json_text(value):
    return json.dumps(value, ensure_ascii=False)


def execute_schema(db, filename):
    pending = ""
    for line in Path(__file__).with_name(filename).read_text(encoding="utf-8").splitlines(True):
        pending += line
        if sqlite3.complete_statement(pending):
            db.execute(pending)
            pending = ""
    if pending.strip():
        raise RuntimeError("Schema SQL chưa hoàn chỉnh.")


def create_tables(db):
    for table, extra in EXTRA_COLUMNS.items():
        existing = columns(db, table)
        if existing and (table != "posts" or "post_key" in existing):
            for name, definition in extra.items():
                if name not in existing:
                    db.execute(f'ALTER TABLE "{table}" ADD COLUMN "{name}" {definition}')
    # SQLite không hỗ trợ ALTER CHECK; dựng lại media trong transaction migration.
    from fb_scraper.storage.migration_v11 import allow_audio
    allow_audio(db)
    execute_schema(db, "schema.sql")
    execute_schema(db, "schema_media_ai.sql")
    # Bảng mới cũng cần các cột mở rộng; vòng đầu chỉ thêm cột cho bảng cũ đã tồn tại.
    for table, extra in EXTRA_COLUMNS.items():
        existing = columns(db, table)
        for name, definition in extra.items():
            if name not in existing:
                db.execute(f'ALTER TABLE "{table}" ADD COLUMN "{name}" {definition}')
    if "id" in columns(db, "risk_assessments"):
        execute_schema(db, "schema_v7.sql")
    execute_schema(db, "schema_v8.sql")
    execute_schema(db, "schema_v9.sql")
    execute_schema(db, "schema_v10.sql")
    execute_schema(db, "schema_v11.sql")
    from fb_scraper.storage.migration_v12 import extend_assessments
    extend_assessments(db)
    execute_schema(db, "schema_v12.sql")
    from fb_scraper.storage.migration_v13 import extend
    extend(db)
    execute_schema(db, 'schema_v13.sql')
    from fb_scraper.storage.migration_v13 import backfill_frames
    backfill_frames(db)
    from fb_scraper.storage.migration_v14 import extend_reviews
    extend_reviews(db)


def columns(db, table):
    return {row[1] for row in db.execute(f'PRAGMA table_info("{table}")')}


def as_dict(cursor, row):
    return dict(zip((column[0] for column in cursor.description), row))
