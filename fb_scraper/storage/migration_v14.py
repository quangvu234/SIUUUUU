"""Allow an explicit needs-evidence review without changing existing review meanings."""


def extend_reviews(db):
    row = db.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='ai_reviews'").fetchone()
    if row is None or 'needs_evidence' in row[0]:
        return
    db.execute("""CREATE TABLE ai_reviews_v14 (
        id INTEGER PRIMARY KEY,
        assessment_id INTEGER NOT NULL REFERENCES groq_assessments(id) ON DELETE CASCADE,
        verdict TEXT NOT NULL CHECK(verdict IN ('correct','needs_evidence','incorrect','pending')),
        reviewer TEXT NOT NULL CHECK(length(reviewer) BETWEEN 1 AND 100),
        note TEXT NOT NULL DEFAULT '' CHECK(length(note) <= 2000),
        reviewed_at TEXT NOT NULL
    )""")
    db.execute('INSERT INTO ai_reviews_v14 SELECT id,assessment_id,verdict,reviewer,note,reviewed_at FROM ai_reviews')
    db.execute('DROP TABLE ai_reviews')
    db.execute('ALTER TABLE ai_reviews_v14 RENAME TO ai_reviews')
    db.execute('CREATE INDEX idx_ai_reviews_assessment ON ai_reviews(assessment_id,id DESC)')
