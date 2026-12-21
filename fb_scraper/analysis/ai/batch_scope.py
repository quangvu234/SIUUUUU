"""Chọn bài chưa phân tích theo provenance của lượt thu thập, không suy đoán theo ngày."""

LATEST = 'LEFT JOIN groq_assessments a ON a.id=(SELECT max(x.id) FROM groq_assessments x WHERE x.post_id=p.id)'
MEMBERSHIP = '''SELECT run_id,post_id FROM post_hits
    UNION SELECT crawl_run_id,post_id FROM raw_observations WHERE crawl_run_id IS NOT NULL AND post_id IS NOT NULL
    UNION SELECT o.run_id,p.id FROM crawl_observations o JOIN posts p ON p.post_key=o.post_key
          WHERE o.outcome IN ('saved','existing')'''


def active_profile():
    from . import config
    # Read-only lists and counters need the profile flag, never the API secret.
    with config.LOCK:
        path=config._path()
        record=config._json(path) if path.exists() else {}
        enabled=record.get('editorial_enabled',config.DEFAULTS.get('editorial_enabled',True))
    return 'editorial-alert-v1' if enabled else None


def latest():
    if active_profile():
        return "LEFT JOIN groq_assessments a ON a.id=(SELECT max(x.id) FROM groq_assessments x WHERE x.post_id=p.id AND x.prompt_version='editorial-alert-v1')"
    return LATEST


def validate(run_id=None, include_stale=False):
    if run_id is not None and (type(run_id) is not int or not 0 < run_id < 2**63):
        raise ValueError('Lượt thu thập không hợp lệ.')
    if type(include_stale) is not bool:
        raise ValueError('include_stale phải là true hoặc false.')


def _scope(db, run_id):
    if run_id is None:
        return '1=1', ()
    if not db.execute('SELECT 1 FROM crawl_runs WHERE id=?', (run_id,)).fetchone():
        raise ValueError('Lượt thu thập không tồn tại.')
    return f'p.id IN (SELECT post_id FROM ({MEMBERSHIP}) WHERE run_id=?)', (run_id,)


def selection(db, run_id=None, include_stale=False):
    validate(run_id, include_stale)
    where, values = _scope(db, run_id)
    total, pending, stale = db.execute(f'''SELECT count(*),
        coalesce(sum(a.id IS NULL),0),
        coalesce(sum(a.id IS NOT NULL AND a.data_version IS NOT p.data_version),0)
        FROM posts p {latest()} WHERE {where}''', values).fetchone()
    return {'run_id': run_id, 'include_stale': include_stale, 'total_posts': total,
            'unanalysed_posts': pending, 'analysed_posts': total-pending, 'stale_posts': stale,
            'eligible_posts': pending + (stale if include_stale else 0), 'analysis_profile': active_profile()}


def candidates(db, run_id=None, include_stale=False):
    validate(run_id, include_stale)
    where, values = _scope(db, run_id)
    condition = '(a.id IS NULL OR a.data_version IS NOT p.data_version)' if include_stale else 'a.id IS NULL'
    return [row[0] for row in db.execute(f'SELECT p.id FROM posts p {latest()} WHERE {where} AND {condition} ORDER BY p.id', values)]


def is_pending(db, post_id, include_stale=False):
    row = db.execute(f'SELECT a.id,a.data_version,p.data_version FROM posts p {latest()} WHERE p.id=?', (post_id,)).fetchone()
    if row is None:
        raise ValueError('Bài viết không tồn tại.')
    return row[0] is None or (include_stale and row[1] != row[2])


def runs(db):
    rows = db.execute(f'''WITH membership AS ({MEMBERSHIP})
        SELECT r.id,r.started_at,r.status,count(p.id),coalesce(sum(p.id IS NOT NULL AND a.id IS NULL),0),
               coalesce(sum(p.id IS NOT NULL AND a.id IS NOT NULL AND a.data_version IS NOT p.data_version),0)
        FROM crawl_runs r LEFT JOIN membership m ON m.run_id=r.id LEFT JOIN posts p ON p.id=m.post_id
        {latest()} GROUP BY r.id ORDER BY r.id DESC LIMIT 1000''')
    return [dict(zip(('id','started_at','status','total_posts','unanalysed_posts','stale_posts'), row)) for row in rows]
