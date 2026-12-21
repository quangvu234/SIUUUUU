"""API truy vết lượt cào và lịch sử phân tích tự động."""
from fb_scraper.storage import crawl_store

def get(db, path, params):
    first = lambda key, default='': params.get(key, [default])[0]
    if path == '/api/analysis/runs':
        return {'runs': crawl_store.list_runs(db, int(first('limit', '50')))}
    if path.startswith('/api/analysis/history/'):
        post_id = int(path.rsplit('/', 1)[-1])
        return {'assessments': _ai_history(db, post_id)}
    return None

def _ai_history(db, post_id):
    import json
    cursor = db.execute('SELECT id,model,created_at,prompt_version,data_version,result FROM groq_assessments WHERE post_id=? ORDER BY id DESC', (post_id,))
    fields = [item[0] for item in cursor.description]
    values = [dict(zip(fields, row)) for row in cursor]
    for item in values:
        item['result'] = json.loads(item['result'])
    return values
