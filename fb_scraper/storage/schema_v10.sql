-- Kết luận kiểm chứng của người dùng cho từng tuyên bố trong một lần phân tích.
CREATE TABLE IF NOT EXISTS claim_verifications (
    id INTEGER PRIMARY KEY,
    assessment_id INTEGER NOT NULL REFERENCES groq_assessments(id) ON DELETE CASCADE,
    claim_index INTEGER NOT NULL CHECK(claim_index >= 0),
    conclusion TEXT NOT NULL CHECK(conclusion IN ('supported','refuted','unresolved')),
    reviewer TEXT NOT NULL CHECK(length(reviewer) BETWEEN 1 AND 100),
    note TEXT NOT NULL DEFAULT '' CHECK(length(note) <= 4000),
    sources TEXT NOT NULL DEFAULT '[]' CHECK(json_valid(sources) AND json_type(sources)='array'),
    reviewed_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_claim_verifications ON claim_verifications(assessment_id,claim_index,id DESC);
