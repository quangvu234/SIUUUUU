-- Một run cũng là một tác vụ bền vững trong hàng đợi; kết quả cũ được giữ nguyên.
CREATE TABLE IF NOT EXISTS media_processing_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    media_id INTEGER NOT NULL REFERENCES media(id),
    status TEXT NOT NULL CHECK(status IN ('queued','running','completed','failed','cancelled','interrupted')),
    stage TEXT NOT NULL DEFAULT 'queued',
    progress REAL NOT NULL DEFAULT 0 CHECK(progress BETWEEN 0 AND 1),
    config TEXT NOT NULL CHECK(json_valid(config)),
    file_hash TEXT NOT NULL,
    result_metadata TEXT NOT NULL DEFAULT '{}' CHECK(json_valid(result_metadata)),
    error TEXT,
    owner_pid INTEGER,
    cancel_requested INTEGER NOT NULL DEFAULT 0 CHECK(cancel_requested IN (0,1)),
    created_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT
);
CREATE INDEX IF NOT EXISTS media_runs_idx ON media_processing_runs(media_id,id DESC);
CREATE UNIQUE INDEX IF NOT EXISTS media_one_active ON media_processing_runs(media_id)
    WHERE status IN ('queued','running');
CREATE TABLE IF NOT EXISTS media_segments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL REFERENCES media_processing_runs(id),
    position INTEGER NOT NULL CHECK(position>=0),
    kind TEXT NOT NULL CHECK(kind IN ('transcript','frame_ocr')),
    start_ms INTEGER NOT NULL CHECK(start_ms>=0),
    end_ms INTEGER NOT NULL CHECK(end_ms>=start_ms),
    text TEXT NOT NULL,
    metadata TEXT NOT NULL DEFAULT '{}' CHECK(json_valid(metadata)),
    UNIQUE(run_id,position)
);
CREATE INDEX IF NOT EXISTS media_segments_run_idx ON media_segments(run_id,start_ms);
-- Chỉ khi publish kết quả hoàn chỉnh mới thay đổi phiên bản đầu vào AI.
CREATE TRIGGER IF NOT EXISTS media_run_publish AFTER UPDATE OF status ON media_processing_runs
WHEN NEW.status='completed' AND OLD.status!='completed' BEGIN
    UPDATE posts SET data_version=data_version+1 WHERE id=(
        SELECT coalesce(m.post_id,c.post_id) FROM media m LEFT JOIN comments c ON c.id=m.comment_id
        WHERE m.id=NEW.media_id
    );
END;
