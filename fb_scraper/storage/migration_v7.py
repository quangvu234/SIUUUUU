"""v6 → v7: giữ đánh giá/duyệt cũ, chuyển sang lịch sử và nhãn riêng trong transaction."""
import json

from fb_scraper.storage.schema import columns, create_tables, json_text, now


def upgrade_v7(db):
    old = "id" not in columns(db, "risk_assessments")
    if old:
        db.execute("ALTER TABLE risk_assessments RENAME TO risk_assessments_v6")
        db.execute("DROP INDEX IF EXISTS risk_level_idx")
        create_tables(db)
        settings = dict(db.execute("SELECT key,value FROM analysis_settings"))
        rules = [dict(zip([col[1] for col in db.execute('PRAGMA table_info(detection_rules)')], row))
                 for row in db.execute("SELECT * FROM detection_rules")]
        snapshot = json_text({"legacy": True, "settings": {key: json.loads(value) for key, value in settings.items()},
                              "rules": rules})
        cursor = db.execute("SELECT * FROM risk_assessments_v6")
        names = [col[0] for col in cursor.description]
        for values in cursor.fetchall():
            row = dict(zip(names, values))
            fields = ("post_id", "category", "risk_score", "risk_level", "matched_rules", "evidence",
                      "explanation", "context", "ruleset_hash", "assessed_at")
            db.execute(f"INSERT INTO risk_assessments({','.join(fields)},config_snapshot,model_version) "
                       f"VALUES({','.join('?' for _ in fields)},?,'legacy-v6')", (*[row[key] for key in fields], snapshot))
            status = row.get("review_status", "PENDING")
            if status != "PENDING" or row.get("reviewer_note"):
                label = {"CONFIRMED_SCAM": "scam", "FALSE_POSITIVE": "legit", "NEEDS_INFO": "uncertain"}.get(status)
                db.execute("INSERT INTO labels(post_id,label,labeler,guideline_ver,note,labeled_at) "
                           "VALUES(?,?,'legacy','legacy-v6',?,?)",
                           (row["post_id"], label, row.get("reviewer_note"), row.get("reviewed_at") or now()))
        db.execute("DROP TABLE risk_assessments_v6")
    # Nhãn dataset cũ vẫn giữ provenance; nhãn duyệt thủ công được ưu tiên bởi current_labels.
    for post_id, label in db.execute("SELECT id,json_extract(metadata,'$.label') FROM posts "
                                     "WHERE json_extract(metadata,'$.label') IN (0,1)").fetchall():
        if not db.execute("SELECT 1 FROM labels WHERE post_id=? AND origin='dataset'", (post_id,)).fetchone():
            db.execute("INSERT INTO labels(post_id,label,labeler,guideline_ver,origin,labeled_at) "
                       "VALUES(?,?,'legacy-dataset','legacy-v6','dataset',?)", (post_id, "scam" if label else "legit", now()))
    from fb_scraper.common.identity import author_key
    for table in ("posts", "comments"):
        for identity, url, name in db.execute(f"SELECT id,author_url,author FROM {table} WHERE author_key IS NULL").fetchall():
            db.execute(f"UPDATE {table} SET author_key=? WHERE id=?", (author_key(url, name), identity))
    db.execute("UPDATE posts SET comments_collected=(SELECT count(*) FROM comments WHERE post_id=posts.id)")
    db.execute("UPDATE posts SET comments_status='partial' WHERE comments_collected>0 AND comments_status='not_requested'")
