"""Nhận diện giao diện cục bộ để chạy lại launcher không tạo server trùng cổng."""
import hashlib
from http.client import HTTPConnection, HTTPException
import json

from fb_scraper.common.paths import PROJECT_ROOT


def source_revision():
    """Dấu phiên bản mã nguồn, bỏ qua dữ liệu và cấu hình người dùng."""
    digest = hashlib.sha256()
    root = PROJECT_ROOT / 'fb_scraper'
    for path in sorted(root.rglob('*')):
        if path.is_file() and path.suffix in {'.py', '.js', '.html', '.css', '.sql'}:
            info = path.stat()
            digest.update(f'{path.relative_to(root).as_posix()}:{info.st_mtime_ns}:{info.st_size}\n'.encode())
    return digest.hexdigest()[:16]


RUNTIME_REVISION = source_revision()


def identity():
    workspace = hashlib.sha256(str(PROJECT_ROOT.resolve()).encode("utf-8")).hexdigest()[:16]
    return {"app": "fb-collector", "workspace": workspace, "revision": RUNTIME_REVISION}


def _json(port, path):
    connection = HTTPConnection("127.0.0.1", port, timeout=1)
    try:
        connection.request("GET", path, headers={"Accept": "application/json"})
        response = connection.getresponse()
        raw = response.read(192 * 1024 + 1)
        if len(raw) > 192 * 1024 or "application/json" not in (response.getheader("Content-Type") or ""):
            return response.status, None
        try:
            return response.status, json.loads(raw)
        except (ValueError, UnicodeError):
            return response.status, None
    except (OSError, HTTPException):
        return None, None
    finally:
        connection.close()


def _existing_identity(port):
    status, value = _json(port, "/api/health")
    if status == 200:
        expected = identity()
        if isinstance(value, dict) and all(value.get(key) == expected[key] for key in ('app', 'workspace')):
            return value
        return None
    if status != 404:
        return None
    # Tương thích server của project đã mở trước khi có endpoint health.
    status, value = _json(port, "/api/state")
    if status != 200 or not isinstance(value, dict):
        return None
    stats = value.get("stats")
    valid = (isinstance(stats, dict) and all(type(stats.get(key)) is int for key in ("posts", "comments", "images"))
            and isinstance(value.get("history"), list) and "current" in value
            and type(value.get("browser_ready")) is bool and isinstance(value.get("token"), str)
            and bool(value["token"]))
    return {'app': 'fb-collector'} if valid else None


def reuse_ui(port, open_tabs, opener):
    running = _existing_identity(port)
    if running is None:
        return False
    url = f"http://127.0.0.1:{port}"
    print(f"Giao diện đã chạy: {url}", flush=True)
    if running.get('revision') != source_revision():
        print('Server đang dùng mã cũ hoặc chưa xác định phiên bản. Dừng server cũ bằng Ctrl+C, '
              'chạy lại main.py web rồi tải lại trang để dùng các chức năng mới.', flush=True)
    if open_tabs:
        opener(url)
    return True
