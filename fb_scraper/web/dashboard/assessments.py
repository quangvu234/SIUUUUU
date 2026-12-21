"""Kết quả AI mới nhất và cảnh báo; không sử dụng điểm luật hay nhãn thủ công."""
from fb_scraper.web.dashboard.scope import POST_DAY

AI_METRICS = ("analyzed", "ai_analyzed", "ai_scam", "ai_legit", "ai_uncertain", "ai_stale", "ai_missing_evidence", "flagged",
              'editorial_analyzed','editorial_alert','editorial_context','editorial_clear','editorial_pending')

PENDING_ALERT = ("ai_current AND ai_version='editorial-alert-v1' AND editorial_decision='ALERT' "
                 "AND coalesce(review_verdict,'pending') NOT IN ('correct','incorrect')")


def selected(scope):
    from fb_scraper.analysis.ai.batch_scope import active_profile
    profile_filter="AND x.prompt_version='editorial-alert-v1'" if active_profile() else ''
    where, args = scope.posts()
    sql = f"""WITH latest_ai AS (
        SELECT a.*,CASE WHEN json_valid(a.result) THEN a.result ELSE '{{}}' END AS payload
        FROM groq_assessments a WHERE a.id=(SELECT max(x.id) FROM groq_assessments x WHERE x.post_id=a.post_id {profile_filter})
    ), base AS (
        SELECT p.id,p.post_key,p.author,p.content,p.source_id,{POST_DAY} AS day,p.comments_status,
          a.id AS ai_id,a.model AS ai_model,a.created_at AS ai_at,
          a.id=(SELECT max(newer.id) FROM groq_assessments newer WHERE newer.post_id=p.id) AS ai_latest,
          v.id AS review_id,v.verdict AS review_verdict,v.reviewer AS review_reviewer,v.note AS review_note,v.reviewed_at AS review_at,
          json_extract(a.payload,'$.intent') AS ai_intent,
          json_extract(a.payload,'$.analysis_version') AS ai_version,
          json_extract(a.payload,'$.alert.decision') AS editorial_decision,
          json_extract(a.payload,'$.alert.priority') AS editorial_priority,
          json_extract(a.payload,'$.suggested_label') AS ai_label,
          json_extract(a.payload,'$.reason') AS ai_reason,
          coalesce(json_array_length(a.payload,'$.evidence'),0) AS ai_evidence_count,
          json_extract(a.payload,'$.evidence[0].quote') AS ai_quote,
          coalesce(a.data_version=p.data_version AND json_extract(a.payload,'$.suggested_label') IN ('needs_verification','no_claims','insufficient_data'),0) AS ai_current
        FROM posts p LEFT JOIN latest_ai a ON a.post_id=p.id
        LEFT JOIN ai_reviews v ON v.id=(SELECT max(r.id) FROM ai_reviews r WHERE r.assessment_id=a.id) WHERE {where}
    ), selected AS (
        SELECT *,ai_current AND ai_label='needs_verification' AS flagged FROM base
    ) """
    return sql, args


def metrics(query):
    row = query(f"""SELECT count(*) FILTER (WHERE ai_current),count(*) FILTER (WHERE ai_current),
      count(*) FILTER (WHERE ai_current AND ai_label='needs_verification'),
      count(*) FILTER (WHERE ai_current AND ai_label='no_claims'),
      count(*) FILTER (WHERE ai_current AND ai_label='insufficient_data'),
      count(*) FILTER (WHERE ai_id IS NOT NULL AND NOT ai_current),
      count(*) FILTER (WHERE ai_current AND ai_evidence_count=0),
      count(*) FILTER (WHERE flagged),
      count(*) FILTER (WHERE ai_current AND ai_version='editorial-alert-v1'),
      count(*) FILTER (WHERE ai_current AND ai_version='editorial-alert-v1' AND editorial_decision='ALERT'),
      count(*) FILTER (WHERE ai_current AND ai_version='editorial-alert-v1' AND editorial_decision='CONTEXT_REVIEW'),
      count(*) FILTER (WHERE ai_current AND ai_version='editorial-alert-v1' AND editorial_decision='NO_ALERT'),
      count(*) FILTER (WHERE {PENDING_ALERT})
      FROM selected""").fetchone()
    return dict(zip(AI_METRICS, row))


def _items(query, condition, limit, *, offset=0, priority_order=False):
    order = "CASE editorial_priority WHEN 'P1' THEN 1 WHEN 'P2' THEN 2 ELSE 3 END," if priority_order else ''
    rows = query(f"""SELECT id,post_key,author,substr(content,1,180),ai_label,ai_model,ai_evidence_count,
         substr(ai_reason,1,300),substr(ai_quote,1,400),ai_version,editorial_decision,editorial_priority,
         ai_id,ai_latest,review_id,review_verdict,review_reviewer,review_note,review_at
         FROM selected WHERE {condition} ORDER BY {order}ai_at DESC,id DESC LIMIT {limit} OFFSET {offset}""")
    return [{"post_id": identity, "post_key": key, "author": author, "preview": preview,
             "ai_label": label, "ai_model": model, "ai_evidence_count": evidence,
             "ai_reason": reason, "ai_quote": quote, "warning_methods": ["ai"],
             'analysis_version':version,'editorial_decision':decision,'editorial_priority':priority,
             'assessment_id':assessment_id,'can_review':bool(latest),
             'human_review':{'id':review_id,'assessment_id':assessment_id,'verdict':verdict,'reviewer':reviewer,
                             'note':note,'reviewed_at':review_at} if review_id else None}
            for identity, key, author, preview, label, model, evidence, reason, quote, version, decision, priority,
                assessment_id,latest,review_id,verdict,reviewer,note,review_at in rows]


def alerts(query):
    return _items(query, "flagged", 10)


def alert_table(query, total, requested_page):
    """Unresolved editorial ALERT only; stable priority order and bounded pages."""
    size = 10
    page = min(requested_page, max(1, (total + size - 1) // size))
    return {'total':total, 'page':page, 'page_size':size,
            'items':_items(query, PENDING_ALERT, size, offset=(page-1)*size, priority_order=True) if query else []}


def groups(query, counts):
    """Ba mức hiển thị suy ra từ nhận định AI, giữ cả nhóm chưa chắc chắn."""
    from fb_scraper.analysis.ai.batch_scope import active_profile
    editorial=bool(active_profile()) or counts.get('editorial_analyzed',0)>0
    output=[]
    if editorial:
        for decision,metric in (('ALERT','editorial_alert'),('CONTEXT_REVIEW','editorial_context'),('NO_ALERT','editorial_clear')):
            output.append({'level':'EDITORIAL_'+decision,'label':decision,'total':counts[metric],
                'items':_items(query,f"ai_current AND ai_version='editorial-alert-v1' AND editorial_decision='{decision}'",5) if query else []})
    old_counts={'ai_scam':counts.get('editorial_alert',0),'ai_uncertain':counts.get('editorial_context',0),'ai_legit':counts.get('editorial_clear',0)}
    if not editorial or counts['ai_analyzed']>counts['editorial_analyzed']:
        output.extend([{"level": level, "label": label, "total": counts[metric]-old_counts[metric],
             "items": _items(query, f"ai_current AND coalesce(ai_version,'')!='editorial-alert-v1' AND ai_label='{label}'", 5) if query else []}
            for level, label, metric in (("REVIEW", "needs_verification", "ai_scam"),
                                         ("UNKNOWN", "insufficient_data", "ai_uncertain"),
                                         ("NO_CLAIMS", "no_claims", "ai_legit"))])
    return output
