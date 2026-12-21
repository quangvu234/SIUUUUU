CREATE TABLE IF NOT EXISTS raw_observations (
    id INTEGER PRIMARY KEY,
    -- Giữ quan sát sau khi projection bị xóa; không cascade làm mất raw.
    post_id INTEGER NOT NULL,
    post_key TEXT NOT NULL,
    crawl_run_id INTEGER,
    kind TEXT NOT NULL CHECK(kind IN ('dom_record','storage_input','legacy_projection')),
    collected_at TEXT NOT NULL,
    payload TEXT NOT NULL CHECK(json_valid(payload)),
    payload_sha256 TEXT NOT NULL,
    collector_version TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS raw_post_idx ON raw_observations(post_id,id);
CREATE TRIGGER IF NOT EXISTS raw_immutable_update BEFORE UPDATE ON raw_observations BEGIN
    SELECT RAISE(ABORT,'Raw observations are immutable');
END;
CREATE TRIGGER IF NOT EXISTS raw_immutable_delete BEFORE DELETE ON raw_observations BEGIN
    SELECT RAISE(ABORT,'Raw observations require an explicit retention migration');
END;
CREATE TABLE IF NOT EXISTS content_fingerprints (
    id INTEGER PRIMARY KEY,
    post_id INTEGER REFERENCES posts(id) ON DELETE CASCADE,
    media_id INTEGER REFERENCES media(id) ON DELETE CASCADE,
    algorithm TEXT NOT NULL,
    value TEXT NOT NULL,
    locator TEXT NOT NULL DEFAULT '',
    metadata TEXT NOT NULL DEFAULT '{}' CHECK(json_valid(metadata)),
    created_at TEXT NOT NULL,
    CHECK((post_id IS NULL)!=(media_id IS NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS fingerprint_post_unique ON content_fingerprints(post_id,algorithm,value,locator) WHERE post_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS fingerprint_media_unique ON content_fingerprints(media_id,algorithm,value,locator) WHERE media_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS fingerprint_lookup ON content_fingerprints(algorithm,value);
CREATE TABLE IF NOT EXISTS media_blobs (
    id INTEGER PRIMARY KEY,
    media_id INTEGER NOT NULL,
    file_hash TEXT NOT NULL,
    file_path TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(media_id,file_hash)
);
CREATE TRIGGER IF NOT EXISTS media_blobs_immutable BEFORE UPDATE ON media_blobs BEGIN
    SELECT RAISE(ABORT,'Media blob manifests are immutable');
END;
CREATE TABLE IF NOT EXISTS kb_documents (
    id INTEGER PRIMARY KEY,
    document_key TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS kb_versions (
    id INTEGER PRIMARY KEY,
    document_id INTEGER NOT NULL REFERENCES kb_documents(id),
    revision INTEGER NOT NULL,
    title TEXT NOT NULL,
    source_url TEXT NOT NULL,
    published_at TEXT,
    content TEXT NOT NULL,
    content_sha256 TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(document_id,revision)
);
CREATE TABLE IF NOT EXISTS kb_chunks (
    id INTEGER PRIMARY KEY,
    version_id INTEGER NOT NULL REFERENCES kb_versions(id),
    position INTEGER NOT NULL,
    text TEXT NOT NULL,
    text_sha256 TEXT NOT NULL,
    UNIQUE(version_id,position)
);
CREATE VIRTUAL TABLE IF NOT EXISTS kb_search USING fts5(text, tokenize='unicode61 remove_diacritics 2');
CREATE TABLE IF NOT EXISTS kb_reviews (
    id INTEGER PRIMARY KEY,
    version_id INTEGER NOT NULL REFERENCES kb_versions(id),
    action TEXT NOT NULL CHECK(action IN ('approve','withdraw')),
    reviewer TEXT NOT NULL,
    reviewed_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS kb_review_version ON kb_reviews(version_id,id DESC);
CREATE TRIGGER IF NOT EXISTS kb_version_immutable BEFORE UPDATE ON kb_versions BEGIN
    SELECT RAISE(ABORT,'KB versions are immutable; import a new revision');
END;
CREATE TRIGGER IF NOT EXISTS kb_chunk_immutable BEFORE UPDATE ON kb_chunks BEGIN
    SELECT RAISE(ABORT,'KB chunks are immutable');
END;
CREATE TABLE IF NOT EXISTS analysis_gate_events (
    id INTEGER PRIMARY KEY,
    post_id INTEGER REFERENCES posts(id),
    data_version INTEGER,
    input_hash TEXT NOT NULL,
    decision TEXT NOT NULL,
    config_snapshot TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS posts_posted_idx ON posts(posted_at);
