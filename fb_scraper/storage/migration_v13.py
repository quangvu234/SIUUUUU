"""Raw JSON nén ngoài DB; giữ nguyên ID, hash và loại quan sát lịch sử."""
from fb_scraper.storage.schema import columns


def extend(db):
    from fb_scraper.storage.provenance import write_blob
    if 'payload' in columns(db, 'raw_observations'):
        db.execute('CREATE TABLE raw_v13(id INTEGER PRIMARY KEY,post_id INTEGER NOT NULL,post_key TEXT NOT NULL,'
                   'crawl_run_id INTEGER,kind TEXT NOT NULL,collected_at TEXT NOT NULL,payload_path TEXT NOT NULL,'
                   'payload_sha256 TEXT NOT NULL,collector_version TEXT NOT NULL)')
        for row in db.execute('SELECT id,post_id,post_key,crawl_run_id,kind,collected_at,payload,payload_sha256,collector_version FROM raw_observations').fetchall():
            path = write_blob(row[6], row[5])
            db.execute('INSERT INTO raw_v13 VALUES(?,?,?,?,?,?,?,?,?)', (*row[:6], path, *row[7:]))
        db.execute('DROP TABLE raw_observations')
        db.execute('ALTER TABLE raw_v13 RENAME TO raw_observations')
    existing = columns(db, 'groq_assessments')
    for name, definition in {'lexicon_version': 'TEXT', 'kb_snapshot': "TEXT NOT NULL DEFAULT '{}'",
                             'supersedes_id': 'INTEGER REFERENCES groq_assessments(id)'}.items():
        if name not in existing:
            db.execute(f'ALTER TABLE groq_assessments ADD COLUMN {name} {definition}')


def backfill_frames(db):
    import json
    from fb_scraper.media.registry import register_frames
    for identity, media_id, metadata in db.execute("SELECT id,media_id,result_metadata FROM media_processing_runs WHERE status='completed'").fetchall():
        cursor = db.execute('SELECT kind,start_ms,text,metadata FROM media_segments WHERE run_id=?', (identity,))
        segments = [{'kind': kind, 'start_ms': start, 'text': text, 'metadata': json.loads(raw)} for kind, start, text, raw in cursor]
        register_frames(db, identity, media_id, json.loads(metadata), segments)
