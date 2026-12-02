"""Thống kê chỉ đọc trong cùng một ảnh chụp SQLite."""
from datetime import datetime
import json

from fb_scraper.analysis.text import keyword_norm
from fb_scraper.web import data
from fb_scraper.web.dashboard_scope import POST_DAY, VN, Scope, timeline


METRICS = ("posts", "comments", "images", "ocr", "high", "medium", "low", "pending",
           "high_pending", "unassessed", "incomplete", "runs", "error_runs", "undated")


def origins(db):
    rows = db.execute("""
        SELECT 's:'||id, source_label, source_type FROM sources
        UNION ALL
        SELECT 'kw:'||keyword_norm, keyword, 'keyword' FROM keywords
        UNION ALL
        SELECT discovery_key, coalesce(max(keyword_snapshot),substr(discovery_key,4)), 'keyword'
        FROM post_hits h WHERE discovery_key LIKE 'kw:%' AND NOT EXISTS (
            SELECT 1 FROM keywords k WHERE k.keyword_norm=substr(h.discovery_key,4))
        GROUP BY discovery_key ORDER BY 2 COLLATE NOCASE,1
    """)
    return [{"key": key, "name": label, "kind": kind} for key, label, kind in rows]


def planned(config, key):
    def keyword(value):
        return "kw:" + keyword_norm(value)
    for item in config.get("plan", []):
        value = item.get("value", "")
        if key == (keyword(value) if item.get("kind") == "keyword" else "source:" + value.rstrip("/")):
            return True
    for item in config.get("sources", []):
        if isinstance(item, str):
            if key == "source:" + item.rstrip("/"):
                return True
        elif key == "source:" + item.get("url", "").rstrip("/") or (
                item.get("name", "").startswith("kw:") and key == keyword(item["name"][3:])):
            return True
    return any(key == keyword(value) for value in (config.get("options") or {}).get("keywords", []) or [])


def run_counts(db, scope):
    clause, values = scope.dates("date(started_at,'+7 hours')")
    failed = "(errors>0 OR status='failed')"
    if not scope.origin:
        return db.execute(f"SELECT count(*),count(*) FILTER (WHERE {failed}) FROM crawl_runs WHERE {clause}", values).fetchone()
    key = scope.origin
    if key.startswith("s:"):
        source_id = int(key[2:])
        ref = db.execute("SELECT source_ref FROM sources WHERE id=?", (source_id,)).fetchone()
        key = "source:" + ref[0].rstrip("/") if ref and ref[0] else None
        hits = "EXISTS (SELECT 1 FROM post_hits h WHERE h.run_id=r.id AND h.source_id=?)"
        hit_args = [source_id]
    else:
        hits, hit_args = "0", []
    sql = f"""SELECT {failed}, config, {hits} OR EXISTS (SELECT 1 FROM crawl_observations o
              WHERE o.run_id=r.id AND o.discovery_key=?) OR EXISTS (SELECT 1 FROM post_hits h
              WHERE h.run_id=r.id AND h.discovery_key=?) FROM crawl_runs r WHERE {clause}"""
    total = errors = 0
    for error, config, found in db.execute(sql, [*hit_args, key, key, *values]):
        if found or key and planned(json.loads(config), key):
            total += 1
            errors += error
    return total, errors


def collect(db, scope, report):
    where, args = scope.posts()
    cte = f"""WITH selected AS (SELECT p.id,p.source_id,{POST_DAY} AS day,p.comments_status,
              r.risk_level AS level,r.review_status AS review FROM posts p
              LEFT JOIN current_risk_assessments r ON r.post_id=p.id WHERE {where}) """

    def query(sql):
        return db.execute(cte + sql, args)

    metrics = report["metrics"]
    row = query("""SELECT count(*),count(*) FILTER (WHERE level='HIGH'),count(*) FILTER (WHERE level='MEDIUM'),
        count(*) FILTER (WHERE level='LOW'),count(*) FILTER (WHERE level IS NULL),
        count(*) FILTER (WHERE review='PENDING' AND level IN ('HIGH','MEDIUM')),
        count(*) FILTER (WHERE review='PENDING' AND level='HIGH'),
        count(*) FILTER (WHERE comments_status IN ('partial','error','unavailable')) FROM selected""").fetchone()
    metrics.update(zip(("posts", "high", "medium", "low", "unassessed", "pending", "high_pending", "incomplete"), row))
    metrics["comments"], = query("SELECT count(*) FROM comments c JOIN selected p ON p.id=c.post_id").fetchone()
    metrics["images"], metrics["ocr"] = query("""
        , pictures AS (SELECT m.metadata,m.ocr_text FROM selected p JOIN media m ON p.id=m.post_id
                WHERE m.media_type IN ('image','gif') UNION ALL
            SELECT m.metadata,m.ocr_text FROM selected p JOIN comments c ON p.id=c.post_id
                JOIN media m ON m.comment_id=c.id WHERE m.media_type IN ('image','gif'))
        SELECT count(*), count(*) FILTER (WHERE json_extract(metadata,'$.ocr.status') IN ('ok','empty')
            OR (json_extract(metadata,'$.ocr.status') IS NULL AND length(trim(ocr_text))>0))
        FROM pictures""").fetchone()
    metrics["runs"], metrics["error_runs"] = run_counts(db, scope)
    options = report["origins"] = origins(db)
    by_key = {option["key"]: option for option in options}
    rows = query("""
        , membership(id,key) AS (
            SELECT id,'s:'||source_id FROM selected
            UNION SELECT p.id,'s:'||h.source_id FROM selected p JOIN post_hits h ON h.post_id=p.id WHERE h.source_id IS NOT NULL
            UNION SELECT p.id,h.discovery_key FROM selected p JOIN post_hits h ON h.post_id=p.id WHERE h.discovery_key LIKE 'kw:%')
        SELECT key,count(*),count(*) FILTER (WHERE level IN ('MEDIUM','HIGH'))
        FROM membership JOIN selected USING(id) GROUP BY key ORDER BY 2 DESC,3 DESC,key""")
    report["ranking"] = [{**by_key[key], "posts": total, "flagged": flagged} for key, total, flagged in rows]
    return dict(query("SELECT day,count(*) FROM selected GROUP BY day"))


def dashboard(params):
    scope = Scope.parse(params)
    report = {"from": scope.start, "to": scope.end, "origin": scope.origin, "origins": [], "ranking": [],
              "updated": datetime.now(VN).isoformat(timespec="seconds"), "metrics": dict.fromkeys(METRICS, 0)}
    with data.database() as db:
        if db is not None:
            db.execute("BEGIN")
        days = collect(db, scope, report) if data.has_posts(db) else {}
    report["metrics"]["undated"] = days.get(None, 0)
    report["unit"], report["timeline"] = timeline(days, scope)
    return report
