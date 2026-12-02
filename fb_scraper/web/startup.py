"""Nhận diện giao diện cục bộ để chạy lại launcher không tạo server trùng cổng."""
import hashlib
from http.client import HTTPConnection, HTTPException
import json

from fb_scraper.common.paths import PROJECT_ROOT


def identity():
    workspace = hashlib.sha256(str(PROJECT_ROOT.resolve()).encode("utf-8")).hexdigest()[:16]
    return {"app": "fb-collector", "workspace": workspace}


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


def existing_ui(port):
    status, value = _json(port, "/api/health")
    if status == 200:
        return isinstance(value, dict) and value == identity()
    if status != 404:
        return False
    # Tương thích server của project đã mở trước khi có endpoint health.
    status, value = _json(port, "/api/state")
    if status != 200 or not isinstance(value, dict):
        return False
    stats = value.get("stats")
    return (isinstance(stats, dict) and all(type(stats.get(key)) is int for key in ("posts", "comments", "images"))
            and isinstance(value.get("history"), list) and "current" in value
            and type(value.get("browser_ready")) is bool and isinstance(value.get("token"), str)
            and bool(value["token"]))


def reuse_ui(port, open_tabs, opener):
    if not existing_ui(port):
        return False
    url = f"http://127.0.0.1:{port}"
    print(f"Giao diện đã chạy: {url}", flush=True)
    if open_tabs:
        opener(url)
    return True
