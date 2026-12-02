"""Nhãn độc lập với dự đoán, có lịch sử và phân chia dữ liệu ổn định."""
from fb_scraper.storage.schema import as_dict, now

REVIEW_LABELS = {"CONFIRMED_SCAM": "scam", "FALSE_POSITIVE": "legit", "NEEDS_INFO": "uncertain", "PENDING": None}


def _group(db, post_id):
    from fb_scraper.analysis.pipeline import text_hash
    from fb_scraper.analysis.text import fold, normalize
    def digest(identity, content):
        ocr = [row[0] for row in db.execute("SELECT ocr_text FROM media WHERE post_id=? AND ocr_text IS NOT NULL "
                                           "ORDER BY position,id", (identity,))]
        return text_hash(fold("\n".join(normalize(value) for value in [content or "", *ocr])))
    row = db.execute("SELECT p.content,a.text_hash,a.data_version,p.data_version FROM posts p "
                     "LEFT JOIN post_analysis a ON a.post_id=p.id WHERE p.id=?", (post_id,)).fetchone()
    target = row[1] if row[1] and row[2] == row[3] else digest(post_id, row[0])
    group = {item[0] for item in db.execute("SELECT a.post_id FROM post_analysis a JOIN posts p ON p.id=a.post_id "
                                           "WHERE a.text_hash=? AND a.data_version=p.data_version", (target,))}
    for identity, content in db.execute("SELECT p.id,p.content FROM posts p LEFT JOIN post_analysis a ON a.post_id=p.id "
                                        "WHERE a.post_id IS NULL OR a.data_version!=p.data_version"):
        if digest(identity, content) == target:
            group.add(identity)
    return sorted(group | {post_id})


def set_label(db, post_id, label, *, labeler="local", guideline_ver="1", data_split=None,
              origin="manual", note=None):
    if label not in {None, "scam", "legit", "uncertain"}:
        raise ValueError("Nhãn phải là scam, legit, uncertain hoặc null.")
    if data_split not in {None, "train", "val", "test"} or origin not in {"manual", "dataset"}:
        raise ValueError("Phân chia hoặc nguồn nhãn không hợp lệ.")
    if not str(labeler).strip() or not str(guideline_ver).strip():
        raise ValueError("Cần người gán nhãn và phiên bản tiêu chí.")
    with db:
        if not db.execute("SELECT 1 FROM posts WHERE id=?", (post_id,)).fetchone():
            raise ValueError("Bài viết không tồn tại.")
        has_splits = db.execute("SELECT 1 FROM labels WHERE data_split IS NOT NULL LIMIT 1").fetchone()
        group = _group(db, post_id) if data_split or has_splits else [post_id]
        marks = ",".join("?" * len(group))
        splits = {row[0] for row in db.execute(
            f"SELECT DISTINCT data_split FROM labels WHERE post_id IN ({marks}) AND data_split IS NOT NULL", group)}
        if len(splits) > 1 or (data_split and splits and data_split not in splits):
            raise ValueError("Bài hoặc bản trùng đã thuộc split khác; không tự đổi train/val/test.")
        data_split = data_split or next(iter(splits), None)
        version = db.execute("SELECT max(id) FROM post_versions WHERE post_id=?", (post_id,)).fetchone()[0]
        previous = db.execute("SELECT label,labeler,guideline_ver,data_split,note,post_version_id FROM labels "
                              "WHERE post_id=? AND origin=? ORDER BY id DESC LIMIT 1", (post_id, origin)).fetchone()
        values = (label, str(labeler).strip()[:120], str(guideline_ver).strip()[:80], data_split, note, version)
        if previous and tuple(previous) == values:
            return db.execute("SELECT max(id) FROM labels WHERE post_id=? AND origin=?", (post_id, origin)).fetchone()[0]
        return db.execute("INSERT INTO labels(post_id,label,labeler,guideline_ver,data_split,note,post_version_id,"
                          "origin,labeled_at) VALUES(?,?,?,?,?,?,?,?,?)",
                          (post_id, *values, origin, now())).lastrowid


def list_labels(db, *, split=None):
    cursor = db.execute("SELECT * FROM current_labels" + (" WHERE data_split=?" if split else "") + " ORDER BY post_id",
                        (split,) if split else ())
    return [as_dict(cursor, row) for row in cursor]


def current_label(db, post_id):
    cursor = db.execute("SELECT * FROM current_labels WHERE post_id=?", (post_id,))
    row = cursor.fetchone()
    return as_dict(cursor, row) if row else None


def is_stale(db, label):
    if not label or not label.get("post_version_id"):
        return False
    row = db.execute("SELECT old.content_sha256,(SELECT content_sha256 FROM post_versions "
                     "WHERE post_id=? ORDER BY id DESC LIMIT 1) FROM post_versions old WHERE old.id=?",
                     (label["post_id"], label["post_version_id"])).fetchone()
    return bool(row and row[0] != row[1])


def history(db, post_id):
    cursor = db.execute("SELECT * FROM labels WHERE post_id=? ORDER BY id DESC", (post_id,))
    return [as_dict(cursor, row) for row in cursor]
