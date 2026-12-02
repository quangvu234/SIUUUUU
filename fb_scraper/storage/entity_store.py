"""Thực thể trích xuất có chỉ mục; JSON features vẫn được giữ để đọc lại các đánh giá cũ."""
import re
from urllib.parse import urlparse, urlunparse

from fb_scraper.analysis.features import extract
from fb_scraper.analysis.text import fold
from fb_scraper.storage.schema import as_dict

EXTRACTOR_VERSION = "1"
BANK = re.compile(r"\b(?:stk|so tai khoan|tai khoan ngan hang|bank account)\s*[:#-]?\s*((?:\d[ .-]?){8,20})\b")
HANDLE = re.compile(r"\b(zalo|telegram)\s*[:@-]\s*(@?[a-z0-9_+.-]{3,60})", re.I)


def normalized_url(value):
    parsed = urlparse(value if "://" in value else "https://" + value)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return None
    return urlunparse((parsed.scheme.lower(), parsed.netloc.lower(), parsed.path or "/", "", parsed.query, ""))


def extract_entities(text, *, urls=(), evidence_source="post"):
    features = extract(text or "")
    found = {}

    def add(kind, normalized, raw):
        if normalized:
            found.setdefault((kind, normalized), {"entity_type": kind, "value_norm": normalized,
                             "value_raw": raw, "evidence_source": evidence_source})

    for value in features["phones"]:
        add("phone", value, value)
    for value in [*features["urls"], *urls]:
        normalized = normalized_url(value)
        if not normalized:
            continue
        add("url", normalized, value)
        parsed = urlparse(normalized)
        host = parsed.hostname.removeprefix("www.")
        add("domain", host, host)
        if host in {"t.me", "telegram.me"} and parsed.path.strip("/"):
            add("telegram", parsed.path.strip("/").casefold(), value)
        if host == "zalo.me" and parsed.path.strip("/"):
            add("zalo", parsed.path.strip("/").casefold(), value)
    for match in BANK.finditer(fold(text or "")):
        add("bank_account", re.sub(r"\D", "", match.group(1)), match.group(0).strip())
    for match in HANDLE.finditer(text or ""):
        add(match.group(1).lower(), match.group(2).lstrip("@").casefold(), match.group(0))
    return list(found.values())


def _write(db, items, *, post_id=None, comment_id=None):
    for item in items:
        db.execute("INSERT OR IGNORE INTO entities(post_id,comment_id,entity_type,value_norm,value_raw,"
                   "evidence_source,extractor_version) VALUES(?,?,?,?,?,?,?)",
                   (post_id, comment_id, item["entity_type"], item["value_norm"], item["value_raw"],
                    item["evidence_source"], EXTRACTOR_VERSION))


def refresh_entities(db, post_id):
    row = db.execute("SELECT content,metadata FROM posts WHERE id=?", (post_id,)).fetchone()
    if not row:
        return
    import json
    db.execute("DELETE FROM entities WHERE post_id=? OR comment_id IN (SELECT id FROM comments WHERE post_id=?)",
               (post_id, post_id))
    _write(db, extract_entities(row[0], urls=json.loads(row[1]).get("links", [])), post_id=post_id)
    for (ocr,) in db.execute("SELECT ocr_text FROM media WHERE post_id=? AND ocr_text IS NOT NULL", (post_id,)):
        _write(db, extract_entities(ocr, evidence_source="ocr"), post_id=post_id)
    for comment_id, content in db.execute("SELECT id,content FROM comments WHERE post_id=?", (post_id,)):
        _write(db, extract_entities(content, evidence_source="comment"), comment_id=comment_id)
        for (ocr,) in db.execute("SELECT ocr_text FROM media WHERE comment_id=? AND ocr_text IS NOT NULL", (comment_id,)):
            _write(db, extract_entities(ocr, evidence_source="ocr"), comment_id=comment_id)


def list_entities(db, kind=None, value=None, limit=200):
    clauses, params = [], []
    if kind:
        clauses.append("e.entity_type=?")
        params.append(kind)
    if value:
        clauses.append("e.value_norm=?")
        params.append(value)
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    cursor = db.execute("SELECT e.*,coalesce(e.post_id,c.post_id) AS owner_post_id FROM entities e "
                        "LEFT JOIN comments c ON c.id=e.comment_id" + where + " ORDER BY e.id LIMIT ?",
                        (*params, max(1, min(int(limit), 10000))))
    return [as_dict(cursor, row) for row in cursor]


def reused(db, min_posts=2):
    result = {}
    for kind, field in (("url", "urls"), ("domain", "domains"), ("phone", "phones")):
        rows = db.execute("SELECT e.value_norm,count(DISTINCT coalesce(e.post_id,c.post_id)),"
                          "group_concat(DISTINCT coalesce(e.post_id,c.post_id)) FROM entities e "
                          "LEFT JOIN comments c ON c.id=e.comment_id WHERE e.entity_type=? "
                          "GROUP BY e.value_norm HAVING count(DISTINCT coalesce(e.post_id,c.post_id))>=? "
                          "ORDER BY 2 DESC,e.value_norm LIMIT 30", (kind, min_posts))
        result[field] = [{"value": value, "posts": count, "post_ids": sorted(map(int, ids.split(",")))[:20]}
                         for value, count, ids in rows]
    return result
