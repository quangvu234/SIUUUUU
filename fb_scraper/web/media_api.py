"""API media: upload streaming, phát tệp có Range và đọc các phiên bản bằng chứng."""
import importlib.util
import json
import re
from urllib.parse import parse_qs, urlparse

from fb_scraper.media import store
from fb_scraper.storage import database as storage
from fb_scraper.storage.media_store import absolute_path


def _identity(value):
    if not value.isascii() or not value.isdigit() or not 0 < int(value) < 2**63:
        raise ValueError('ID media/tác vụ không hợp lệ.')
    return int(value)


def get(path, params, manager):
    if path == '/api/av/library':
        from fb_scraper.media.library import listing
        return listing(params)
    if path == '/api/av/analyses':
        from fb_scraper.media.visual_analysis import history
        return history(_identity(params.get('media_id',[''])[0]))
    if path == '/api/av':
        if storage.DB_PATH.exists():
            manager.start()
        return {**store.list_media(post_id=_identity(params['post_id'][0]) if params.get('post_id') else None,
                                   offset=max(0, min(1000000, int(params.get('offset', ['0'])[0])))),
                'available': bool(importlib.util.find_spec('av') and importlib.util.find_spec('faster_whisper')),
                'max_upload_bytes': store.MAX_UPLOAD, 'max_duration_minutes': store.MAX_DURATION // 60}
    match = re.fullmatch(r'/api/av/(\d+)', path)
    if match:
        if not storage.DB_PATH.exists():
            raise ValueError('Chưa có âm thanh/video trong dữ liệu.')
        return store.detail(_identity(match[1]), run_id=_identity(params['run_id'][0]) if params.get('run_id') else None)
    raise ValueError('Không tìm thấy thao tác media.')


def post(path, payload, manager):
    if not isinstance(payload, dict):
        raise ValueError('Đầu vào phải là object JSON.')
    if path == '/api/av/analyze':
        from fb_scraper.media.visual_analysis import analyze
        return analyze(payload)
    match = re.fullmatch(r'/api/av/(\d+)/process', path)
    if match:
        result = store.enqueue(_identity(match[1]), payload)
        manager.start()
        return result
    match = re.fullmatch(r'/api/av/runs/(\d+)/cancel', path)
    if match:
        return store.cancel(_identity(match[1]))
    raise ValueError('Không tìm thấy thao tác media.')


def upload(handler):
    """Endpoint nhị phân riêng; giữ kiểm tra Host, Origin và token trước khi ghi tệp."""
    if not handler.valid_host() or not handler.valid_mutation():
        handler.close_connection = True
        return handler.respond({'error': 'Phiên giao diện không hợp lệ. Hãy tải lại trang.'}, 403)
    if handler.headers.get('Transfer-Encoding'):
        handler.close_connection = True
        return handler.respond({'error': 'Tải tệp cần Content-Length.'}, 400)
    params = parse_qs(urlparse(handler.path).query)
    try:
        length = int(handler.headers.get('Content-Length', '0'))
        if not 0 < length <= store.MAX_UPLOAD:
            handler.close_connection = True
            return handler.respond({'error': 'Tệp phải có dung lượng từ 1 byte đến 512 MB.'}, 413)
        filename = params.get('filename', [''])[0]
        post_id = _identity(params['post_id'][0]) if params.get('post_id') else None
        handler.connection.settimeout(90)
        result = store.ingest(handler.rfile, length, filename, post_id=post_id)
        return handler.respond(result, 201)
    except (ValueError, OSError) as error:
        handler.close_connection = True
        return handler.respond({'error': str(error)}, 400)


def _file(params):
    """Chỉ trả tệp do pipeline quản lý; không nhận đường dẫn từ request."""
    if not storage.DB_PATH.exists():
        raise ValueError('Chưa có âm thanh/video trong dữ liệu.')
    if not params.get('media_id'):
        raise ValueError('Thiếu ID media.')
    kind = params.get('kind', ['original'])[0]
    if kind not in {'original', 'audio', 'frame'}:
        raise ValueError('Loại tệp không hợp lệ.')
    with store.connect() as db:
        record = store.get_media(db, _identity(params['media_id'][0]))
    if kind == 'original':
        path = store.media_path(record)
        return path, store.MIMES.get(path.suffix.lower(), 'application/octet-stream')
    if not params.get('run_id'):
        raise ValueError('Thiếu ID phiên bản xử lý.')
    run_id = _identity(params['run_id'][0])
    # Các run cũ hơn 20 lần vẫn có thể được dùng làm bằng chứng.
    with store.connect() as db:
        row = db.execute("SELECT result_metadata FROM media_processing_runs WHERE id=? AND media_id=? AND status='completed'", (run_id, record['id'])).fetchone()
        if row is None:
            raise ValueError('Không tìm thấy phiên bản xử lý hoàn tất.')
        metadata = json.loads(row[0])
    if kind == 'audio':
        path, mime = absolute_path(metadata.get('audio_path')), 'audio/wav'
    elif kind == 'frame':
        index = int(params.get('index', ['0'])[0])
        frames = metadata.get('frames', [])
        if not 0 <= index < len(frames):
            raise ValueError('Khung hình không tồn tại.')
        path, mime = absolute_path(frames[index]['file_path']), 'image/jpeg'
    else:
        raise ValueError('Loại tệp không hợp lệ.')
    root = (storage.DATA / 'media' / 'derived' / str(run_id)).resolve()
    if path is None or not path.resolve().is_relative_to(root) or not path.is_file():
        raise ValueError('Không tìm thấy tệp dẫn xuất.')
    return path, mime


def stream_file(handler, params):
    path, mime = _file(params)
    size = path.stat().st_size
    start, end, status = 0, size - 1, 200
    requested = handler.headers.get('Range')
    if requested:
        match = re.fullmatch(r'bytes=(\d*)-(\d*)', requested.strip())
        if not match or not any(match.groups()):
            match = None
        if match:
            left, right = match.groups()
            if left:
                start = int(left)
                end = min(int(right), size - 1) if right else size - 1
            elif int(right) > 0:
                start = max(0, size - int(right))
            else:
                start = size
        if match is None or start > end or start >= size:
            handler.send_response(416)
            handler.send_header('Content-Range', f'bytes */{size}')
            handler.send_header('Content-Length', '0')
            handler.end_headers()
            return
        status = 206
    handler.send_response(status)
    handler.send_header('Content-Type', mime)
    handler.send_header('Accept-Ranges', 'bytes')
    handler.send_header('Cache-Control', 'no-store')
    handler.send_header('X-Content-Type-Options', 'nosniff')
    handler.send_header('Content-Length', str(end - start + 1))
    if status == 206:
        handler.send_header('Content-Range', f'bytes {start}-{end}/{size}')
    handler.end_headers()
    try:
        with path.open('rb') as source:
            source.seek(start)
            remaining = end - start + 1
            while remaining > 0:
                chunk = source.read(min(256 * 1024, remaining))
                if not chunk:
                    break
                handler.wfile.write(chunk)
                remaining -= len(chunk)
    except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
        pass  # Người dùng tua/đóng trình phát trong khi tệp đang được truyền.
