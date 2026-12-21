-- Xác nhận của con người gắn với đúng một lần phân tích AI; giữ lịch sử sửa đổi.
CREATE TABLE IF NOT EXISTS ai_reviews (
    id INTEGER PRIMARY KEY,
    assessment_id INTEGER NOT NULL REFERENCES groq_assessments(id) ON DELETE CASCADE,
    verdict TEXT NOT NULL CHECK(verdict IN ('correct','needs_evidence','incorrect','pending')),
    reviewer TEXT NOT NULL CHECK(length(reviewer) BETWEEN 1 AND 100),
    note TEXT NOT NULL DEFAULT '' CHECK(length(note) <= 2000),
    reviewed_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ai_reviews_assessment ON ai_reviews(assessment_id,id DESC);
