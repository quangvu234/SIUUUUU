-- AI hỗ trợ duyệt: không trộn với kết quả luật hoặc ground truth.
CREATE TABLE IF NOT EXISTS groq_assessments (
    id INTEGER PRIMARY KEY,
    post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
    data_version INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    requested_model TEXT NOT NULL,
    model TEXT NOT NULL,
    prompt_version TEXT NOT NULL,
    prompt_hash TEXT NOT NULL,
    input_hash TEXT NOT NULL,
    cache_key TEXT NOT NULL,
    config_snapshot TEXT NOT NULL,
    input_snapshot TEXT NOT NULL,
    result TEXT NOT NULL,
    usage TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_groq_post ON groq_assessments(post_id,id DESC);
CREATE INDEX IF NOT EXISTS idx_groq_cache ON groq_assessments(post_id,cache_key);
