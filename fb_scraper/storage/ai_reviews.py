"""Xác nhận đúng/sai của con người, độc lập với nhận định và bằng chứng AI."""
from contextlib import closing
import sqlite3

from . import database as storage
from .schema import now


class ReviewConflict(ValueError):
    """Nội dung, lần phân tích hoặc xác nhận đã đổi từ khi mở màn hình."""


def attach(db, records):
    """Đọc xác nhận cho các kết quả đã lưu; không đọc cấu hình/gọi mô hình."""
    for record in records:
        if not record.get("id") or not record.get("post_id"):
            continue
        current = db.execute(
            "SELECT p.data_version,(SELECT MAX(id) FROM groq_assessments WHERE post_id=p.id) "
            "FROM posts p WHERE p.id=?", (record["post_id"],)).fetchone()
        record["stale"] = current is None or record["data_version"] != current[0]
        record["can_review"] = bool(current and not record["stale"] and record["id"] == current[1])
        rows = db.execute("SELECT * FROM ai_reviews WHERE assessment_id=? ORDER BY id DESC",
                          (record["id"],))
        names = [column[0] for column in rows.description]
        history = [dict(zip(names, row)) for row in rows]
        record["human_review"] = history[0] if history else None
        record["review_history"] = history
    return records


def save(payload):
    assessment_id = payload.get("assessment_id")
    expected = payload.get("expected_review_id")
    if type(assessment_id) is not int or assessment_id < 1:
        raise ValueError("Lần phân tích AI không hợp lệ.")
    if "expected_review_id" not in payload or (expected is not None and (type(expected) is not int or expected < 1)):
        raise ValueError("Thiếu phiên bản xác nhận. Hãy tải lại kết quả AI.")
    verdict = payload.get("verdict")
    if not isinstance(verdict, str) or verdict not in {"correct", "needs_evidence", "incorrect", "pending"}:
        raise ValueError("Chỉ chấp nhận chính xác, cần thêm bằng chứng, không chính xác hoặc bỏ xác nhận.")
    reviewer, note = payload.get("reviewer", "Người dùng"), payload.get("note", "")
    if not isinstance(reviewer, str) or not reviewer.strip() or len(reviewer) > 100:
        raise ValueError("Người xác nhận phải có từ 1 đến 100 ký tự.")
    if not isinstance(note, str) or len(note) > 2000:
        raise ValueError("Ghi chú tối đa 2000 ký tự.")
    # BEGIN IMMEDIATE giữ kiểm tra phiên bản và ghi xác nhận trong cùng giao dịch.
    with closing(sqlite3.connect(storage.DB_PATH, timeout=10)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT a.post_id,a.data_version,p.data_version,"
            "(SELECT MAX(id) FROM groq_assessments WHERE post_id=a.post_id) "
            "FROM groq_assessments a JOIN posts p ON p.id=a.post_id WHERE a.id=?", (assessment_id,)).fetchone()
        if row is None:
            raise ValueError("Lần phân tích AI không tồn tại.")
        if row[1] != row[2] or assessment_id != row[3]:
            raise ReviewConflict("Bài viết hoặc kết quả AI đã thay đổi. Hãy tải lại kết quả trước khi xác nhận.")
        latest = db.execute("SELECT MAX(id) FROM ai_reviews WHERE assessment_id=?", (assessment_id,)).fetchone()[0]
        if latest != expected:
            raise ReviewConflict("Đã có xác nhận mới từ màn hình khác. Hãy tải lại kết quả trước khi lưu.")
        record = {"id": assessment_id, "post_id": row[0], "data_version": row[1]}
        previous = db.execute('SELECT verdict,reviewer,note FROM ai_reviews WHERE id=?', (latest,)).fetchone()
        if previous == (verdict, reviewer.strip(), note.strip()):
            return attach(db, [record])[0]
        db.execute("INSERT INTO ai_reviews(assessment_id,verdict,reviewer,note,reviewed_at) VALUES(?,?,?,?,?)",
                   (assessment_id, verdict, reviewer.strip(), note.strip(), now()))
        return attach(db, [record])[0]
