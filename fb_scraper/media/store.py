"""Lưu media gốc, hàng đợi và các đoạn bằng chứng theo phiên bản."""
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import sqlite3
import uuid

from fb_scraper.storage import database as storage
from fb_scraper.storage.media_store import absolute_path, stored_path, file_hash
from fb_scraper.storage.schema import as_dict, json_text, now

MAX_UPLOAD = 512 * 1024 * 1024
MAX_DURATION = 30 * 60
EXTENSIONS = {'.wav', '.mp3', '.m4a', '.aac', '.ogg', '.flac', '.mp4', '.webm', '.mov', '.mkv', '.avi'}
IMAGE_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.webp', '.gif', '.bmp', '.tiff'}
MIMES = {'.wav': 'audio/wav', '.mp3': 'audio/mpeg', '.m4a': 'audio/mp4', '.aac': 'audio/aac',
         '.ogg': 'audio/ogg', '.flac': 'audio/flac', '.mp4': 'video/mp4', '.webm': 'video/webm',
         '.mov': 'video/quicktime', '.mkv': 'video/x-matroska', '.avi': 'video/x-msvideo'}
PIPELINE_VERSION = 'media-v2'


@contextmanager
def connect():
    # init_db chỉ dùng ở điểm nhập; các worker không chạy lại migration/defaults.
    db = sqlite3.connect(storage.DB_PATH, timeout=30)
    storage.configure(db)
    try:
        yield db
    finally:
        db.close()


def initialize():
    db = storage.init_db()
    db.close()


def config_options(payload):
    if not isinstance(payload, dict) or set(payload) - {'model', 'language', 'frame_ocr', 'force'}:
        raise ValueError('Tùy chọn xử lý media không hợp lệ.')
    model = payload.get('model', 'base')
    language = payload.get('language', 'vi')
    if model not in {'tiny', 'base', 'small'} or language not in {'auto', 'vi', 'en'}:
        raise ValueError('Model phải là tiny/base/small; ngôn ngữ là auto/vi/en.')
    for name in ('frame_ocr', 'force'):
        if name in payload and type(payload[name]) is not bool:
            raise ValueError(name + ' phải là true hoặc false.')
    return {'pipeline': PIPELINE_VERSION, 'model': model, 'language': language,
            'frame_ocr': payload.get('frame_ocr', False), 'frame_interval_s': 10, 'max_frames': 120}


def ingest(stream, length, filename, *, post_id=None):
    """Đọc từng khối vào tệp tạm; không giữ toàn bộ video trong RAM."""
    if type(length) is not int or not 0 < length <= MAX_UPLOAD:
        raise ValueError('Tệp phải có dung lượng từ 1 byte đến 512 MB.')
    name = str(filename).replace('\\', '/').rsplit('/', 1)[-1][:200]
    extension = Path(name).suffix.lower()
    if extension not in EXTENSIONS | IMAGE_EXTENSIONS:
        raise ValueError('Định dạng ảnh/âm thanh/video chưa được hỗ trợ.')
    image = extension in IMAGE_EXTENSIONS
    if image and length > 25 * 1024 * 1024:
        raise ValueError('Ảnh tối đa 25 MB mỗi tệp.')
    initialize()
    folder = storage.IMG_DIR if image else storage.DATA / 'media' / 'originals'
    folder.mkdir(parents=True, exist_ok=True)
    identity = uuid.uuid4().hex
    path = folder / (identity + extension)
    partial = path.with_suffix('.upload')
    digest = hashlib.sha256()
    try:
        with partial.open('xb') as output:
            remaining = length
            while remaining:
                chunk = stream.read(min(1024 * 1024, remaining))
                if not chunk:
                    raise ValueError('Tệp tải lên chưa đầy đủ.')
                output.write(chunk)
                digest.update(chunk)
                remaining -= len(chunk)
        partial.replace(path)
        if image:
            from PIL import Image
            try:
                with Image.open(path) as picture:
                    if picture.width * picture.height > 40000000:
                        raise ValueError('Ảnh vượt giới hạn 40 megapixel.')
                    picture.verify()
            except (OSError, Image.DecompressionBombError):
                raise ValueError('Không đọc được ảnh. Hãy chọn tệp ảnh hợp lệ.') from None
        with connect() as db, db:
            if post_id is None:
                from fb_scraper.storage.source_store import write_source
                from fb_scraper.storage.post_store import write_post
                source = write_source(db, 'dataset', 'Media nhập', 'dataset:media', {})
                post_id = write_post(db, {'post_id': 'media:' + identity, 'source_id': source,
                                         'text': '', 'source': 'media-import', 'source_type': 'dataset'})
            elif type(post_id) is not int or not db.execute('SELECT 1 FROM posts WHERE id=?', (post_id,)).fetchone():
                raise ValueError('Bài viết đích không tồn tại.')
            kind = 'image' if image else 'video' if extension in {'.mp4', '.webm', '.mov', '.mkv', '.avi'} else 'audio'
            cursor = db.execute('INSERT INTO media(post_id,media_type,file_path,file_hash,metadata) VALUES(?,?,?,?,?)',
                                (post_id, kind, stored_path(path), digest.hexdigest(),
                                 json_text({'original_name': name, 'size_bytes': length, 'imported_at': now()})))
            from fb_scraper.analysis.fingerprints import put
            from fb_scraper.storage.provenance import append_raw
            put(db, 'file-sha256-v1', digest.hexdigest(), media_id=cursor.lastrowid)
            append_raw(db, post_id, {'media_import': {'media_id': cursor.lastrowid, 'original_name': name,
                                                    'file_hash': digest.hexdigest(), 'size_bytes': length}})
            return {'media_id': cursor.lastrowid, 'post_id': post_id}
    except BaseException:
        partial.unlink(missing_ok=True)
        path.unlink(missing_ok=True)
        raise


def media_path(record):
    path = absolute_path(record.get('file_path'))
    root = (storage.DATA / 'media').resolve()
    if path is None or not path.resolve().is_relative_to(root) or not path.is_file():
        raise ValueError('Không tìm thấy tệp media đã nhập.')
    return path.resolve()


def get_media(db, identity):
    cursor = db.execute('SELECT * FROM media WHERE id=? AND media_type IN (\'audio\',\'video\')', (identity,))
    row = cursor.fetchone()
    if row is None:
        raise ValueError('Không tìm thấy âm thanh/video.')
    record = as_dict(cursor, row)
    record['metadata'] = json.loads(record['metadata'])
    return record


def run_record(cursor, row):
    record = as_dict(cursor, row)
    for field in ('config', 'result_metadata'):
        record[field] = json.loads(record[field])
    return record


def enqueue(identity, payload):
    settings = config_options(payload)
    with connect() as db:
        record = get_media(db, identity)
        path = media_path(record)
        digest = file_hash(path)
        if not digest:
            raise ValueError('Không đọc được tệp media để kiểm tra phiên bản.')
        with db:
            # Serialise cache check/queue insertion across tabs and server instances.
            db.execute('BEGIN IMMEDIATE')
            active = db.execute("SELECT id FROM media_processing_runs WHERE media_id=? AND status IN ('queued','running')", (identity,)).fetchone()
            if active:
                return {'run_id': active[0], 'cached': False, 'active': True}
            if not payload.get('force', False):
                row = db.execute("SELECT id FROM media_processing_runs WHERE media_id=? AND file_hash=? "
                                 "AND config=? AND status='completed' ORDER BY id DESC LIMIT 1",
                                 (identity, digest, json_text(settings))).fetchone()
                if row:
                    return {'run_id': row[0], 'cached': True, 'active': False}
            cursor = db.execute("INSERT INTO media_processing_runs(media_id,status,config,file_hash,created_at) VALUES(?,'queued',?,?,?)",
                                (identity, json_text(settings), digest, now()))
            return {'run_id': cursor.lastrowid, 'cached': False, 'active': True, 'created': True}


def detail(identity, *, run_id=None):
    with connect() as db:
        record = get_media(db, identity)
        record['post_key'] = db.execute('SELECT post_key FROM posts WHERE id=?', (record['post_id'],)).fetchone()[0]
        cursor = db.execute('SELECT * FROM media_processing_runs WHERE media_id=? ORDER BY id DESC LIMIT 20', (identity,))
        record['runs'] = [run_record(cursor, row) for row in cursor]
        if run_id is None:
            selected = db.execute("SELECT id FROM media_processing_runs WHERE media_id=? AND status='completed' ORDER BY id DESC LIMIT 1", (identity,)).fetchone()
            run_id = selected[0] if selected else None
        else:
            cursor = db.execute("SELECT * FROM media_processing_runs WHERE id=? AND media_id=? AND status='completed'", (run_id, identity))
            row = cursor.fetchone()
            if row is None:
                raise ValueError('Không tìm thấy phiên bản xử lý hoàn tất.')
            if not any(run['id'] == run_id for run in record['runs']):
                record['runs'].append(run_record(cursor, row))
        record['selected_run_id'] = run_id
        cursor = db.execute('SELECT * FROM media_segments WHERE run_id=? ORDER BY position', (run_id,))
        record['segments'] = []
        for row in cursor:
            item = as_dict(cursor, row)
            item['metadata'] = json.loads(item['metadata'])
            record['segments'].append(item)
        return record


def list_media(*, post_id=None, offset=0, limit=30):
    if not storage.DB_PATH.exists():
        return {'items': [], 'total': 0}
    with connect() as db:
        where = "WHERE m.media_type IN ('audio','video')"
        args = []
        if post_id is not None:
            where += ' AND m.post_id=?'
            args.append(post_id)
        total = db.execute('SELECT count(*) FROM media m ' + where, args).fetchone()[0]
        cursor = db.execute('SELECT m.*,p.post_key FROM media m JOIN posts p ON p.id=m.post_id ' + where +
                            ' ORDER BY m.id DESC LIMIT ? OFFSET ?', (*args, limit, offset))
        records = [as_dict(cursor, row) for row in cursor]
        for record in records:
            record['metadata'] = json.loads(record['metadata'])
            cursor = db.execute('SELECT * FROM media_processing_runs WHERE media_id=? ORDER BY id DESC LIMIT 1', (record['id'],))
            row = cursor.fetchone()
            record['latest_run'] = run_record(cursor, row) if row else None
        return {'items': records, 'total': total}


def publish(db, run_id, segments, metadata):
    """Publish nguyên tử; run lỗi/dừng không thay thế bằng chứng đã hoàn tất."""
    with db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT status,cancel_requested FROM media_processing_runs WHERE id=?', (run_id,)).fetchone()
        if row != ('running', 0):
            raise RuntimeError('Tác vụ đã dừng; không công bố kết quả.')
        from fb_scraper.media.registry import register_frames
        media_id = db.execute('SELECT media_id FROM media_processing_runs WHERE id=?', (run_id,)).fetchone()[0]
        register_frames(db, run_id, media_id, metadata, segments)
        for index, item in enumerate(segments):
            db.execute('INSERT INTO media_segments(run_id,position,kind,start_ms,end_ms,text,metadata) VALUES(?,?,?,?,?,?,?)',
                       (run_id, index, item['kind'], item['start_ms'], item['end_ms'], item['text'], json_text(item.get('metadata', {}))))
        db.execute("UPDATE media_processing_runs SET status='completed',stage='completed',progress=1,result_metadata=?,finished_at=? WHERE id=?",
                   (json_text(metadata), now(), run_id))


def cancel(run_id):
    with connect() as db, db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT status FROM media_processing_runs WHERE id=?', (run_id,)).fetchone()
        if row is None:
            raise ValueError('Không tìm thấy tác vụ.')
        if row[0] == 'queued':
            db.execute("UPDATE media_processing_runs SET status='cancelled',stage='cancelled',cancel_requested=1,finished_at=? WHERE id=?", (now(), run_id))
        elif row[0] == 'running':
            db.execute('UPDATE media_processing_runs SET cancel_requested=1 WHERE id=?', (run_id,))
        return {'status': 'stopping' if row[0] == 'running' else 'cancelled' if row[0] == 'queued' else row[0]}
