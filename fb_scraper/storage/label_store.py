"""Kết quả duyệt thủ công độc lập với điểm luật và AI, giữ lịch sử người duyệt."""
from fb_scraper.storage.schema import as_dict, now

REVIEW_LABELS = {"CONFIRMED_SCAM": "scam", "FALSE_POSITIVE": "legit", "NEEDS_INFO": "uncertain", "PENDING": None}


def set_label(db, post_id, label, *, labeler="local", guideline_ver="1",
              origin="manual", note=None):
    if label not in {None, "scam", "legit", "uncertain"}:
        raise ValueError("Nhãn phải là scam, legit, uncertain hoặc null.")
    if origin not in {"manual", "dataset"}:
        raise ValueError("Nguồn kết quả duyệt không hợp lệ.")
    if not str(labeler).strip() or not str(guideline_ver).strip():
        raise ValueError("Cần người gán nhãn và phiên bản tiêu chí.")
    with db:
        if not db.execute("SELECT 1 FROM posts WHERE id=?", (post_id,)).fetchone():
            raise ValueError("Bài viết không tồn tại.")
        version = db.execute("SELECT max(id) FROM post_versions WHERE post_id=?", (post_id,)).fetchone()[0]
        previous = db.execute("SELECT label,labeler,guideline_ver,note,post_version_id FROM labels "
                              "WHERE post_id=? AND origin=? ORDER BY id DESC LIMIT 1", (post_id, origin)).fetchone()
        values = (label, str(labeler).strip()[:120], str(guideline_ver).strip()[:80], note, version)
        if previous and tuple(previous) == values:
            return db.execute("SELECT max(id) FROM labels WHERE post_id=? AND origin=?", (post_id, origin)).fetchone()[0]
        return db.execute("INSERT INTO labels(post_id,label,labeler,guideline_ver,note,post_version_id,"
                          "origin,labeled_at) VALUES(?,?,?,?,?,?,?,?)",
                          (post_id, *values, origin, now())).lastrowid


def _view(cursor, row):
    value = as_dict(cursor, row)
    value.pop("data_split", None)  # Giữ cột lịch sử trong DB, không dùng trong nghiệp vụ hiện tại.
    return value


def list_labels(db):
    cursor = db.execute("SELECT * FROM current_labels ORDER BY post_id")
    return [_view(cursor, row) for row in cursor]


def current_label(db, post_id):
    cursor = db.execute("SELECT * FROM current_labels WHERE post_id=?", (post_id,))
    row = cursor.fetchone()
    return _view(cursor, row) if row else None


def is_stale(db, label):
    if not label or not label.get("post_version_id"):
        return False
    row = db.execute("SELECT old.content_sha256,(SELECT content_sha256 FROM post_versions "
                     "WHERE post_id=? ORDER BY id DESC LIMIT 1) FROM post_versions old WHERE old.id=?",
                     (label["post_id"], label["post_version_id"])).fetchone()
    return bool(row and row[0] != row[1])


def history(db, post_id):
    cursor = db.execute("SELECT * FROM labels WHERE post_id=? ORDER BY id DESC", (post_id,))
    return [_view(cursor, row) for row in cursor]
