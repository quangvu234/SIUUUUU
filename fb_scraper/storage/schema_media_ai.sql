-- Independent visual analysis never changes a post assessment or human review.
CREATE TABLE IF NOT EXISTS media_ai_analyses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    media_id INTEGER NOT NULL REFERENCES media(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    provider TEXT NOT NULL,
    requested_model TEXT NOT NULL,
    model TEXT NOT NULL,
    profile_id TEXT NOT NULL,
    profile_revision INTEGER NOT NULL,
    prompt_version TEXT NOT NULL,
    prompt_hash TEXT NOT NULL,
    file_hash TEXT NOT NULL,
    input_snapshot TEXT NOT NULL,
    result TEXT NOT NULL,
    usage TEXT NOT NULL,
    call_id TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS media_ai_history_idx ON media_ai_analyses(media_id,id DESC);
