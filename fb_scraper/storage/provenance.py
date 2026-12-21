"""Raw JSON append-only và dấu vết thu thập, không tự tạo raw cho dữ liệu cũ."""
import hashlib
import json
import gzip
import uuid
import os
from fb_scraper.storage.schema import now


def canonical(value):
    if hasattr(value, 'model_dump'):
        value = value.model_dump()
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def write_blob(encoded, collected_at):
    from fb_scraper.storage import database as storage
    from fb_scraper.storage.media_store import stored_path
    day = collected_at[:10].split('-')
    if len(day) != 3 or not all(part.isdigit() for part in day):
        raise ValueError('Thời điểm raw không hợp lệ.')
    path = storage.DATA / 'raw' / day[0] / day[1] / day[2] / (uuid.uuid4().hex + '.json.gz')
    path.parent.mkdir(parents=True, exist_ok=True)
    raw=encoded.encode('utf-8')
    if len(raw)>32*1024*1024:
        raise ValueError('Raw JSON vượt giới hạn 32 MB; chưa ghi quan sát.')
    with path.open('xb') as output:
        with gzip.GzipFile(filename='', mode='wb', fileobj=output, mtime=0) as compressed:
            compressed.write(raw)
        output.flush()
        os.fsync(output.fileno())
    return stored_path(path)


def read_blob(path, expected):
    from fb_scraper.storage import database as storage
    from fb_scraper.storage.media_store import absolute_path
    resolved = absolute_path(path).resolve()
    if not resolved.is_relative_to((storage.DATA / 'raw').resolve()):
        raise ValueError('Raw phải nằm trong vùng lưu raw của ứng dụng.')
    with gzip.open(resolved, 'rb') as source:
        raw = source.read(32 * 1024 * 1024 + 1)
    if len(raw) > 32 * 1024 * 1024 or hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError('Raw bị hỏng hoặc vượt giới hạn đọc.')
    return json.loads(raw)


def append_raw(db, post_id, incoming):
    payload = dict(incoming)
    observed = payload.pop('_raw_observation', None)
    kind = 'dom_record' if observed is not None else 'storage_input'
    encoded = canonical(observed if observed is not None else payload)
    from fb_scraper.storage.crawl_store import ACTIVE_RUN
    run = ACTIVE_RUN.get()
    key = db.execute('SELECT post_key FROM posts WHERE id=?', (post_id,)).fetchone()[0]
    collected_at = now()
    path = write_blob(encoded, collected_at)
    db.execute('INSERT INTO raw_observations(post_id,post_key,crawl_run_id,kind,collected_at,payload_path,payload_sha256,collector_version) VALUES(?,?,?,?,?,?,?,?)',
               (post_id, key, run.id if run else None, kind, collected_at, path,
                hashlib.sha256(encoded.encode('utf-8')).hexdigest(), 'raw-dom-v1' if observed is not None else 'storage-input-v1'))


def observations(db, post_id):
    cursor = db.execute('SELECT * FROM raw_observations WHERE post_id=? ORDER BY id', (post_id,))
    result = []
    for row in cursor:
        record = dict(zip([field[0] for field in cursor.description], row))
        record['payload'] = read_blob(record['payload_path'], record['payload_sha256'])
        record['integrity_ok'] = True
        result.append(record)
    return result


def preserve_image(db, media_id, path, digest):
    """Ảnh cũ vẫn truy cập được bằng SHA-256 sau khi URL/file hiện hành đổi."""
    import shutil
    from fb_scraper.storage import database as storage
    from fb_scraper.storage.media_store import stored_path
    path = path.resolve()
    if not path.is_relative_to(storage.IMG_DIR.resolve()) or not path.is_file():
        return
    suffix = path.suffix.lower()
    if suffix not in {'.png', '.jpg', '.jpeg', '.webp', '.gif', '.bmp', '.tif', '.tiff'}:
        return
    target = storage.IMG_DIR / 'blobs' / (digest + suffix)
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        try:
            with path.open('rb') as source, target.open('xb') as destination:
                shutil.copyfileobj(source, destination)
        except FileExistsError:
            pass
    from fb_scraper.storage.media_store import file_hash
    if file_hash(target) != digest:
        raise ValueError('Bản lưu ảnh theo hash bị hỏng hoặc tệp nguồn thay đổi trong lúc sao chép.')
    db.execute('INSERT OR IGNORE INTO media_blobs(media_id,file_hash,file_path,created_at) VALUES(?,?,?,?)',
               (media_id, digest, stored_path(target), now()))
