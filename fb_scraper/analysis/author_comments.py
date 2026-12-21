"""Chỉ chấm bình luận có URL tài khoản khớp với tác giả bài viết."""
import re
from urllib.parse import urlparse

from fb_scraper.common.identity import normalized_author
from fb_scraper.common.urls import FACEBOOK_HOSTS
from fb_scraper.analysis.text import normalize


def account_identity(url, name=""):
    try:
        parsed = urlparse(url or "")
    except ValueError:
        return None
    if parsed.hostname not in FACEBOOK_HOSTS:
        return None
    identity = normalized_author(url, name)
    if not identity or not identity.startswith(("fb:", "fb-user:")):
        return None
    kind, value = identity.split(":", 1)
    if kind == "fb":
        return identity if value.isdigit() else None
    reserved = {"me", "photo", "photos", "watch", "videos", "reels", "reel", "posts", "events",
                "marketplace", "login", "search", "groups", "share", "help", "settings", "home"}
    if value in reserved or value.endswith(".php") or not re.fullmatch(r"[a-z0-9.]+", value):
        return None
    return "fb:" + value if value.isdigit() else identity


def verified_comments(author_url, comments, *, author_name=""):
    identity = account_identity(author_url, author_name)
    if identity is None:
        return []
    result = []
    for comment in comments:
        if not isinstance(comment, dict):
            continue
        if account_identity(comment.get("author_url"), comment.get("author", "")) != identity:
            continue
        ocr = [item["ocr_text"] for item in comment.get("media", []) if item.get("ocr_text")]
        text = normalize(comment.get("content", comment.get("text", "")))
        if text or ocr:
            result.append({"id": comment.get("id", comment.get("comment_id")), "text": text,
                           "ocr_texts": ocr, 'ocr_media': [item for item in comment.get('media', []) if item.get('ocr_text')],
                           "identity_basis": "facebook_account_url"})
    return [item for item in result if item["id"] is not None]


def from_database(db, post_id):
    row = db.execute("SELECT author_url,author FROM posts WHERE id=?", (post_id,)).fetchone()
    if not row or account_identity(*row) is None:
        return []
    media = {}
    import json
    for identity, text, media_id, digest, raw in db.execute("SELECT m.comment_id,m.ocr_text,m.id,m.file_hash,m.metadata FROM media m JOIN comments c ON c.id=m.comment_id "
                                     "WHERE c.post_id=? AND m.ocr_text IS NOT NULL ORDER BY m.id", (post_id,)):
        media.setdefault(identity, []).append({'id': media_id, 'file_hash': digest, "ocr_text": text, 'metadata': json.loads(raw)})
    comments = [{"id": identity, "content": content, "author_url": url, "author": name, "media": media.get(identity, [])}
                for identity, content, url, name in db.execute(
                    "SELECT id,content,author_url,author FROM comments WHERE post_id=? ORDER BY id", (post_id,))]
    return verified_comments(row[0], comments, author_name=row[1])
