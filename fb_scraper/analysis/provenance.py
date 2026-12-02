"""Hiệu quả từ khóa theo mọi lần phát hiện, không gán một bài cho duy nhất một từ khóa."""
from collections import defaultdict
import json

from fb_scraper.analysis.text import keyword_norm, tokens


def keyword_performance(db):
    posts = defaultdict(lambda: {"ids": set(), "flagged": 0, "warning": 0, "sponsored": 0, "relevance": []})
    query = """WITH discoveries(post_id,keyword) AS (
        SELECT DISTINCT post_id,keyword_snapshot FROM post_hits WHERE keyword_snapshot IS NOT NULL
        UNION
        SELECT p.id,substr(json_extract(p.metadata,'$.source'),4) FROM posts p
        WHERE json_extract(p.metadata,'$.source') LIKE 'kw:%'
        AND NOT EXISTS(SELECT 1 FROM post_hits h WHERE h.post_id=p.id)
    ) SELECT d.post_id,d.keyword,r.risk_level,r.category,a.features,a.folded_text FROM discoveries d
      LEFT JOIN current_risk_assessments r ON r.post_id=d.post_id LEFT JOIN post_analysis a ON a.post_id=d.post_id"""
    for post_id, keyword, level, category, raw, folded in db.execute(query):
        item = posts[keyword_norm(keyword)]
        if post_id in item["ids"]:
            continue
        item["ids"].add(post_id)
        features = json.loads(raw or "{}")
        item["flagged"] += level in {"MEDIUM", "HIGH"}
        item["warning"] += category == "WARNING_OR_AWARENESS"
        item["sponsored"] += bool(features.get("is_sponsored"))
        words = set(tokens(keyword))
        if words and folded:
            item["relevance"].append(len(words & set(tokens(folded, folded=True))) / len(words))
    observations = {row[0]: row[1:] for row in db.execute(
        "SELECT discovery_key,count(DISTINCT run_id),count(*),sum(outcome='filtered') "
        "FROM crawl_observations WHERE discovery_key LIKE 'kw:%' GROUP BY discovery_key")}
    result = []
    for identity, keyword, category, raw in db.execute("SELECT id,keyword,category,stats FROM keywords"):
        item = posts[keyword_norm(keyword)]
        count = len(item.pop("ids"))
        relevance = item.pop("relevance")
        old = json.loads(raw or "{}")
        runs, seen, filtered = observations.get("kw:" + keyword_norm(keyword),
            (old.get("runs", 0), old.get("seen", 0), old.get("filtered", 0)))
        result.append({"id": identity, "keyword": keyword, "category": category, "collected": count, **item,
                       "runs": runs, "seen": seen, "filtered": filtered,
                       "yield": round(item["flagged"] / count, 3) if count else None,
                       "mean_relevance": round(sum(relevance) / len(relevance), 2) if relevance else None})
    return sorted(result, key=lambda row: (-(row["yield"] if row["yield"] is not None else -1), -row["collected"]))
