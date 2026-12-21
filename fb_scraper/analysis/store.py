"""Từ khóa phục vụ tìm kiếm/thu thập; không có luật chấm điểm."""
from fb_scraper.analysis.text import keyword_norm
from fb_scraper.storage.schema import as_dict, now
# Người dùng chủ động chọn chủ đề nghiên cứu, không có danh sách theo dõi chính trị.
DEFAULT_KEYWORDS = {'OTHER': ['thông tin đính chính', 'kiểm chứng thông tin', 'thông báo công khai']}
OPERATIONAL_KEYWORDS = {}
CATEGORIES = {'JOB', 'INVESTMENT', 'OTHER'}

def _rows(db, query, params=()):
    cursor = db.execute(query, params)
    return [as_dict(cursor, row) for row in cursor]

def list_keywords(db, *, enabled_only=False, category=None):
    query = 'SELECT * FROM keywords WHERE 1=1'
    params = []
    if enabled_only:
        query += ' AND enabled=1'
    if category:
        query += ' AND category=?'
        params.append(category)
    return _rows(db, query + ' ORDER BY category, id', params)

def add_keyword(db, keyword, category='OTHER', origin='user'):
    keyword = ' '.join((keyword or '').split())
    if not keyword or len(keyword) > 120:
        raise ValueError('Từ khóa phải có 1–120 ký tự.')
    if category not in CATEGORIES:
        raise ValueError('Nhóm từ khóa phải là JOB, INVESTMENT hoặc OTHER.')
    norm = keyword_norm(keyword)
    if not norm:
        raise ValueError('Từ khóa phải chứa chữ hoặc số.')
    with db:
        existing = db.execute('SELECT id FROM keywords WHERE keyword_norm=?', (norm,)).fetchone()
        if existing:
            db.execute('UPDATE keywords SET enabled=1 WHERE id=?', (existing[0],))
            return (existing[0], False)
        cursor = db.execute('INSERT INTO keywords(keyword,keyword_norm,category,origin,enabled,created_at) VALUES(?,?,?,?,1,?)', (keyword, norm, category, origin, now()))
        return (cursor.lastrowid, True)

def remove_keyword(db, identity):
    """Xóa từ khóa người dùng/mở rộng. Từ khóa mặc định chỉ bị TẮT (nếu xóa, lần khởi động sau sẽ nạp lại)."""
    where, value = ('id=?', int(identity)) if str(identity).isdigit() else ('keyword_norm=?', keyword_norm(identity))
    with db:
        disabled = db.execute(f"UPDATE keywords SET enabled=0 WHERE origin='default' AND {where}", (value,)).rowcount
        deleted = db.execute(f"DELETE FROM keywords WHERE origin!='default' AND {where}", (value,)).rowcount
    return deleted + disabled

def set_keyword_enabled(db, keyword_id, enabled):
    with db:
        return db.execute('UPDATE keywords SET enabled=? WHERE id=?', (int(bool(enabled)), keyword_id)).rowcount

def ensure_defaults(db):
    """Chỉ bổ sung từ khóa tìm kiếm mặc định; giữ các lựa chọn bật/tắt hiện có."""
    with db:
        for group in (DEFAULT_KEYWORDS, OPERATIONAL_KEYWORDS):
            for category, words in group.items():
                for word in words:
                    db.execute("INSERT OR IGNORE INTO keywords(keyword,keyword_norm,category,origin,enabled,created_at) VALUES(?,?,?,'default',1,?)", (word, keyword_norm(word), category, now()))

def keyword_performance(db):
    from collections import defaultdict
    posts = defaultdict(lambda: {'ids': set(), 'flagged': 0})
    query = """WITH discoveries(post_id,keyword) AS (
      SELECT DISTINCT post_id,keyword_snapshot FROM post_hits WHERE keyword_snapshot IS NOT NULL
      UNION SELECT p.id,substr(json_extract(p.metadata,'$.source'),4) FROM posts p
      WHERE json_extract(p.metadata,'$.source') LIKE 'kw:%' AND NOT EXISTS(SELECT 1 FROM post_hits h WHERE h.post_id=p.id))
      SELECT d.post_id,d.keyword,a.result,a.data_version,p.data_version FROM discoveries d JOIN posts p ON p.id=d.post_id
      LEFT JOIN groq_assessments a ON a.id=(SELECT max(x.id) FROM groq_assessments x WHERE x.post_id=p.id)"""
    import json
    for identity, word, raw, version, current in db.execute(query):
        item = posts[keyword_norm(word)]
        if identity in item['ids']:
            continue
        item['ids'].add(identity)
        try:
            item['flagged'] += bool(version == current and json.loads(raw or '{}').get('suggested_label') == 'needs_verification')
        except (ValueError, TypeError):
            pass
    runs = dict(db.execute('SELECT discovery_key,count(DISTINCT run_id) FROM crawl_observations GROUP BY discovery_key'))
    result = []
    for keyword in list_keywords(db):
        values = posts[keyword['keyword_norm']]
        total = len(values['ids'])
        result.append({'id': keyword['id'], 'keyword': keyword['keyword'], 'category': keyword['category'], 'collected': total, 'flagged': values['flagged'], 'runs': runs.get('kw:' + keyword['keyword_norm'], 0), 'yield': round(values['flagged'] / total, 3) if total else None})
    return result
