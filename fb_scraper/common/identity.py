"""Định danh giả ổn định bằng HMAC; khóa bí mật riêng của project không được đưa vào bản xuất."""
import hashlib
import hmac
import os
from urllib.parse import parse_qs, urlparse

from fb_scraper.common.urls import FACEBOOK_HOSTS


def normalized_author(url, name=""):
    name = " ".join((name or "").casefold().split())
    if name in {"người tham gia ẩn danh", "anonymous participant", "anonymous member"}:
        return None
    parsed = urlparse(url or "")
    if parsed.hostname in FACEBOOK_HOSTS:
        parts = [part for part in parsed.path.split("/") if part]
        query = parse_qs(parsed.query)
        if parts == ["profile.php"] and query.get("id"):
            return "fb:" + query["id"][0]
        if len(parts) >= 4 and parts[0] == "groups" and parts[2] == "user":
            return "fb:" + parts[3]
        if len(parts) >= 3 and parts[0] in {"people", "pages"} and parts[2].isdigit():
            return "fb:" + parts[2]
        if len(parts) == 1 and parts[0] not in {"search", "groups", "login", "share"}:
            return "fb-user:" + parts[0].casefold()
    return "name:" + name if name else None


def author_key(url, name=""):
    identity = normalized_author(url, name)
    if identity is None:
        return None
    from fb_scraper.storage.database import DATA
    DATA.mkdir(parents=True, exist_ok=True)
    path = DATA / ".author-key"
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        pass
    else:
        with os.fdopen(descriptor, "wb") as output:
            output.write(os.urandom(32))
    secret = path.read_bytes()
    if len(secret) != 32:
        raise RuntimeError("Khóa định danh tác giả không hợp lệ; không tự thay khóa đã dùng.")
    return "hmac:" + hmac.new(secret, identity.encode("utf-8"), hashlib.sha256).hexdigest()
