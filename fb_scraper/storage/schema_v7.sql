-- v7: nhật ký cào, provenance, nhãn và thực thể có chỉ mục.
CREATE TABLE IF NOT EXISTS crawl_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT UNIQUE,
    owner_pid INTEGER,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    config TEXT NOT NULL CHECK(json_valid(config)),
    posts_found INTEGER NOT NULL DEFAULT 0,
    posts_saved INTEGER NOT NULL DEFAULT 0,
    posts_filtered INTEGER NOT NULL DEFAULT 0,
    comments_found INTEGER NOT NULL DEFAULT 0,
    sources_completed INTEGER NOT NULL DEFAULT 0,
    sources_failed INTEGER NOT NULL DEFAULT 0,
    errors INTEGER NOT NULL DEFAULT 0,
    error_details TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL CHECK(status IN ('running','completed','partial','failed','cancelled','interrupted')),
    stop_reason TEXT
);
CREATE INDEX IF NOT EXISTS crawl_runs_started_idx ON crawl_runs(started_at DESC,id DESC);

CREATE TABLE IF NOT EXISTS post_hits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id INTEGER NOT NULL REFERENCES posts(id),
    post_version_id INTEGER REFERENCES post_versions(id),
    keyword_id INTEGER REFERENCES keywords(id) ON DELETE SET NULL,
    source_id INTEGER REFERENCES sources(id),
    run_id INTEGER NOT NULL REFERENCES crawl_runs(id),
    discovery_key TEXT NOT NULL,
    keyword_snapshot TEXT,
    query_url TEXT,
    position INTEGER,
    found_at TEXT NOT NULL,
    UNIQUE(run_id,post_id,discovery_key)
);
CREATE INDEX IF NOT EXISTS post_hits_post_idx ON post_hits(post_id,run_id);
CREATE INDEX IF NOT EXISTS post_hits_keyword_idx ON post_hits(keyword_id,post_id);
CREATE INDEX IF NOT EXISTS post_hits_discovery_idx ON post_hits(discovery_key,post_id);

-- Bài bị lọc chưa có posts.id: vẫn ghi được mẫu số và lý do loại, không lưu nội dung gốc.
CREATE TABLE IF NOT EXISTS crawl_observations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL REFERENCES crawl_runs(id),
    post_key TEXT NOT NULL,
    discovery_key TEXT NOT NULL,
    outcome TEXT NOT NULL CHECK(outcome IN ('saved','existing','filtered')),
    reason TEXT,
    found_at TEXT NOT NULL,
    UNIQUE(run_id,post_key,discovery_key)
);

CREATE TABLE IF NOT EXISTS labels (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id INTEGER NOT NULL REFERENCES posts(id),
    post_version_id INTEGER REFERENCES post_versions(id),
    label TEXT CHECK(label IN ('scam','legit','uncertain') OR label IS NULL),
    labeler TEXT NOT NULL DEFAULT 'local',
    guideline_ver TEXT NOT NULL DEFAULT '1',
    data_split TEXT CHECK(data_split IN ('train','val','test') OR data_split IS NULL),
    origin TEXT NOT NULL DEFAULT 'manual' CHECK(origin IN ('manual','dataset')),
    note TEXT,
    labeled_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS labels_post_idx ON labels(post_id,id DESC);
CREATE INDEX IF NOT EXISTS labels_split_idx ON labels(data_split,label);

CREATE TABLE IF NOT EXISTS entities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id INTEGER REFERENCES posts(id) ON DELETE CASCADE,
    comment_id INTEGER REFERENCES comments(id) ON DELETE CASCADE,
    entity_type TEXT NOT NULL CHECK(entity_type IN ('phone','url','domain','bank_account','zalo','telegram')),
    value_norm TEXT NOT NULL,
    value_raw TEXT,
    evidence_source TEXT NOT NULL DEFAULT 'post',
    extractor_version TEXT NOT NULL DEFAULT '1',
    CHECK((post_id IS NOT NULL AND comment_id IS NULL) OR (post_id IS NULL AND comment_id IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS idx_entities_value ON entities(entity_type,value_norm);
CREATE UNIQUE INDEX IF NOT EXISTS entities_post_unique ON entities(post_id,entity_type,value_norm) WHERE post_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS entities_comment_unique ON entities(comment_id,entity_type,value_norm) WHERE comment_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS entities_comment_idx ON entities(comment_id);
CREATE INDEX IF NOT EXISTS comments_root_idx ON comments(root_comment_key);
CREATE INDEX IF NOT EXISTS media_hash_idx ON media(file_hash);
CREATE INDEX IF NOT EXISTS posts_author_idx ON posts(author_key);
CREATE INDEX IF NOT EXISTS comments_author_idx ON comments(author_key);
CREATE INDEX IF NOT EXISTS assessments_post_idx ON risk_assessments(post_id,id DESC);

-- Chỉ chọn một đánh giá/nhãn hiện hành để JOIN không nhân số bài.
CREATE VIEW IF NOT EXISTS current_labels AS
SELECT l.* FROM labels l WHERE l.id=(SELECT x.id FROM labels x WHERE x.post_id=l.post_id
    ORDER BY CASE x.origin WHEN 'manual' THEN 0 ELSE 1 END,x.id DESC LIMIT 1);
CREATE VIEW IF NOT EXISTS current_risk_assessments AS
SELECT r.*, CASE WHEN l.origin='manual' THEN CASE l.label
    WHEN 'scam' THEN 'CONFIRMED_SCAM' WHEN 'legit' THEN 'FALSE_POSITIVE'
    WHEN 'uncertain' THEN 'NEEDS_INFO' ELSE 'PENDING' END ELSE 'PENDING' END AS review_status,
    CASE WHEN l.origin='manual' THEN l.note END AS reviewer_note,
    CASE WHEN l.origin='manual' THEN l.labeled_at END AS reviewed_at
FROM risk_assessments r LEFT JOIN current_labels l ON l.post_id=r.post_id
WHERE r.id=(SELECT max(x.id) FROM risk_assessments x WHERE x.post_id=r.post_id);

CREATE TRIGGER IF NOT EXISTS posts_analysis_revision AFTER UPDATE OF content,author,source_id,metadata ON posts BEGIN
    UPDATE posts SET data_version=data_version+1 WHERE id=NEW.id;
END;
CREATE TRIGGER IF NOT EXISTS posts_comment_completeness AFTER UPDATE OF comment_count ON posts
WHEN NEW.comments_status='complete' AND NEW.comment_count>NEW.comments_collected BEGIN
    UPDATE posts SET comments_status='partial' WHERE id=NEW.id;
END;
CREATE TRIGGER IF NOT EXISTS comments_revision_insert AFTER INSERT ON comments BEGIN
    UPDATE posts SET data_version=data_version+1,comments_collected=(SELECT count(*) FROM comments WHERE post_id=NEW.post_id) WHERE id=NEW.post_id;
END;
CREATE TRIGGER IF NOT EXISTS comments_revision_update AFTER UPDATE ON comments BEGIN
    UPDATE posts SET data_version=data_version+1,comments_collected=(SELECT count(*) FROM comments WHERE post_id=OLD.post_id) WHERE id=OLD.post_id;
    UPDATE posts SET data_version=data_version+1,comments_collected=(SELECT count(*) FROM comments WHERE post_id=NEW.post_id) WHERE id=NEW.post_id AND NEW.post_id!=OLD.post_id;
END;
CREATE TRIGGER IF NOT EXISTS comments_revision_delete AFTER DELETE ON comments BEGIN
    UPDATE posts SET data_version=data_version+1,comments_collected=(SELECT count(*) FROM comments WHERE post_id=OLD.post_id),comments_status='not_requested',comments_last_scanned_at=NULL WHERE id=OLD.post_id;
END;
CREATE TRIGGER IF NOT EXISTS media_revision_insert AFTER INSERT ON media BEGIN
    UPDATE posts SET data_version=data_version+1 WHERE id=NEW.post_id OR id=(SELECT post_id FROM comments WHERE id=NEW.comment_id);
END;
CREATE TRIGGER IF NOT EXISTS media_revision_update AFTER UPDATE ON media BEGIN
    UPDATE posts SET data_version=data_version+1 WHERE id IN (OLD.post_id,NEW.post_id)
        OR id IN (SELECT post_id FROM comments WHERE id IN (OLD.comment_id,NEW.comment_id));
END;
CREATE TRIGGER IF NOT EXISTS media_revision_delete AFTER DELETE ON media BEGIN
    UPDATE posts SET data_version=data_version+1 WHERE id=OLD.post_id OR id=(SELECT post_id FROM comments WHERE id=OLD.comment_id);
END;
