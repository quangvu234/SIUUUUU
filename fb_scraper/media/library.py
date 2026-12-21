"""Read the complete media catalog, including media attached to comments."""
import json
import sqlite3

from fb_scraper.media import store
from fb_scraper.storage import database as storage
from fb_scraper.storage.media_store import absolute_path


def listing(params):
    first = lambda key, default='': params.get(key, [default])[0]
    kind, query = first('kind'), first('q')[:300].casefold()
    if kind not in {'', 'image', 'video', 'audio'}:
        raise ValueError('Loại media không hợp lệ.')
    try:
        offset, limit = int(first('offset', '0')), int(first('limit', '24'))
        if not 0 <= offset <= 1000000 or not 1 <= limit <= 60:
            raise ValueError()
    except ValueError:
        raise ValueError('Phân trang media không hợp lệ.') from None
    if not storage.DB_PATH.exists():
        return {'items': [], 'total': 0, 'offset': 0, 'limit': limit}
    with store.connect() as db:
        db.row_factory = sqlite3.Row
        db.create_function('casefold', 1, lambda value: (value or '').casefold())
        base = ''' FROM media m LEFT JOIN comments c ON c.id=m.comment_id
            JOIN posts p ON p.id=coalesce(m.post_id,c.post_id) WHERE 1=1'''
        values = []
        if kind:
            base += " AND m.media_type IN ('image','gif')" if kind == 'image' else ' AND m.media_type=?'
            if kind != 'image': values.append(kind)
        if query:
            base += " AND instr(casefold(coalesce(p.content,'')||' '||coalesce(p.author,'')||' '||coalesce(json_extract(m.metadata,'$.original_name'),'')),?)>0"
            values.append(query)
        db.execute('BEGIN')
        total = db.execute('SELECT count(*)'+base, values).fetchone()[0]
        offset = min(offset, max(0, (total-1)//limit*limit))
        rows = db.execute('''SELECT m.id,m.media_type,m.file_path,m.file_hash,m.comment_id,m.metadata,
            p.id AS post_id,p.author,p.collected_at,substr(p.content,1,150) AS caption,
            (SELECT count(*) FROM media_ai_analyses a WHERE a.media_id=m.id) AS analysis_count'''
            + base + ' ORDER BY m.id DESC LIMIT ? OFFSET ?', (*values, limit, offset))
        items = []
        for row in rows:
            item = dict(row)
            path = absolute_path(item.pop('file_path'))
            root = storage.IMG_DIR if item['media_type'] in {'image','gif'} else storage.DATA/'media'
            item['available'] = bool(path and path.resolve().is_relative_to(root.resolve()) and path.is_file())
            item['metadata'] = json.loads(item['metadata'] or '{}')
            item['name'] = item['metadata'].get('original_name') or ('Ảnh' if item['media_type'] in {'image','gif'} else 'Video' if item['media_type']=='video' else 'Âm thanh')+' #'+str(item['id'])
            item['post_url'] = '/posts/detail?post_id='+str(item['post_id'])
            item['preview_url'] = ('/api/media/'+str(item['id']) if item['media_type'] in {'image','gif'} else '/api/av/file?media_id='+str(item['id'])) if item['available'] else None
            items.append(item)
        return {'items': items, 'total': total, 'offset': offset, 'limit': limit}
