CREATE INDEX IF NOT EXISTS raw_post_idx ON raw_observations(post_id,id);
CREATE TRIGGER IF NOT EXISTS raw_immutable_update BEFORE UPDATE ON raw_observations BEGIN
    SELECT RAISE(ABORT,'Raw observations are immutable');
END;
CREATE TRIGGER IF NOT EXISTS raw_immutable_delete BEFORE DELETE ON raw_observations BEGIN
    SELECT RAISE(ABORT,'Raw observations require an explicit retention migration');
END;
CREATE TABLE IF NOT EXISTS analysis_raw_refs (
    assessment_id INTEGER NOT NULL REFERENCES groq_assessments(id),
    observation_id INTEGER NOT NULL REFERENCES raw_observations(id),
    PRIMARY KEY(assessment_id,observation_id)
);
CREATE TABLE IF NOT EXISTS comment_fingerprints (
    comment_id INTEGER NOT NULL REFERENCES comments(id) ON DELETE CASCADE,
    algorithm TEXT NOT NULL,value TEXT NOT NULL,created_at TEXT NOT NULL,
    PRIMARY KEY(comment_id,algorithm,value)
);
CREATE INDEX IF NOT EXISTS comment_fp_lookup ON comment_fingerprints(algorithm,value);
CREATE TABLE IF NOT EXISTS media_frames (
    id INTEGER PRIMARY KEY,media_id INTEGER NOT NULL REFERENCES media(id),
    run_id INTEGER NOT NULL REFERENCES media_processing_runs(id),
    frame_index INTEGER NOT NULL CHECK(frame_index>=0),t_ms INTEGER NOT NULL CHECK(t_ms>=0),
    file_path TEXT NOT NULL,phash TEXT,ocr_text TEXT NOT NULL DEFAULT '',
    regions TEXT NOT NULL DEFAULT '[]',UNIQUE(run_id,frame_index)
);
CREATE INDEX IF NOT EXISTS media_frame_owner ON media_frames(media_id,run_id,t_ms);
CREATE VIEW IF NOT EXISTS media_transcripts AS SELECT s.id,r.media_id,s.run_id,
    s.start_ms/1000.0 AS t_start,s.end_ms/1000.0 AS t_end,s.text,'asr' AS source,
    s.metadata FROM media_segments s JOIN media_processing_runs r ON r.id=s.run_id
    WHERE s.kind='transcript';
CREATE TABLE IF NOT EXISTS analysis_media_evidence (
    id INTEGER PRIMARY KEY,assessment_id INTEGER NOT NULL REFERENCES groq_assessments(id),
    source_id TEXT NOT NULL,media_id INTEGER NOT NULL REFERENCES media(id),
    frame_id INTEGER REFERENCES media_frames(id),quote TEXT NOT NULL,location TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS model_calls (
    id TEXT PRIMARY KEY,route_id TEXT NOT NULL,day TEXT NOT NULL,capability TEXT NOT NULL,
    requested_model TEXT NOT NULL,served_model TEXT,status TEXT NOT NULL,
    reserved_tokens INTEGER NOT NULL DEFAULT 0,total_tokens INTEGER,
    started_at TEXT NOT NULL,finished_at TEXT,error_code TEXT,elapsed_ms INTEGER,
    estimated_cost REAL
);
CREATE INDEX IF NOT EXISTS model_call_quota ON model_calls(route_id,day,status);
CREATE TABLE IF NOT EXISTS provider_circuits (
    route_id TEXT PRIMARY KEY,failures INTEGER NOT NULL DEFAULT 0,open_until REAL NOT NULL DEFAULT 0
);
