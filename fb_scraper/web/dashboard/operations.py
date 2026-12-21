"""Operational summaries for the Material workspace, based on real stored records."""
from urllib.parse import quote


def collect(db, query, report):
    row=query(""", pictures AS (
      SELECT m.id,m.metadata,m.ocr_text FROM selected p JOIN media m ON m.post_id=p.id WHERE m.media_type IN ('image','gif')
      UNION SELECT m.id,m.metadata,m.ocr_text FROM selected p JOIN comments c ON c.post_id=p.id
        JOIN media m ON m.comment_id=c.id WHERE m.media_type IN ('image','gif'))
      SELECT count(*) FILTER(WHERE coalesce(json_extract(metadata,'$.ocr.status'),'') NOT IN ('ok','empty')
        AND length(trim(coalesce(ocr_text,'')))=0) FROM pictures""").fetchone()
    report['operations']['ocr_pending']=row[0]
    report['operations']['priority_pending']=query("""SELECT count(*) FROM selected WHERE ai_current
      AND editorial_decision='ALERT' AND editorial_priority IN ('P1','P2')
      AND coalesce(review_verdict,'pending') NOT IN ('correct','incorrect')""").fetchone()[0]
    report['analysis_days']=dict(query('SELECT day,count(*) FROM selected WHERE ai_current GROUP BY day'))
    recent=[]
    for identity,key,at in query('SELECT id,post_key,ai_at FROM selected WHERE ai_id IS NOT NULL ORDER BY ai_at DESC,id DESC LIMIT 4'):
        recent.append({'kind':'analysis','at':at,'label':f'Đã phân tích bài #{identity}',
                       'url':'/posts?post='+quote(key,safe='')+'&tab=ai'})
    for identity,key,at,verdict in query('SELECT id,post_key,review_at,review_verdict FROM selected WHERE review_id IS NOT NULL ORDER BY review_at DESC LIMIT 4'):
        label={'correct':'Chính xác','incorrect':'Không chính xác','needs_evidence':'Cần thêm bằng chứng','pending':'Chưa duyệt'}.get(verdict,verdict)
        recent.append({'kind':'review','at':at,'label':f'Đã đánh giá bài #{identity}: {label}','url':'/review?status=reviewed'})
    for identity,at,status,count in db.execute('SELECT id,started_at,status,posts_saved FROM crawl_runs ORDER BY id DESC LIMIT 3'):
        label={'completed':'Hoàn tất','partial':'Thu thập một phần','cancelled':'Đã dừng','failed':'Có lỗi','running':'Đang chạy','interrupted':'Gián đoạn'}.get(status,status)
        recent.append({'kind':'collect','at':at,'label':f'Lượt #{identity} · {label} · {count} bài mới','url':'/history'})
    report['recent_activity']=sorted(recent,key=lambda row:row['at'] or '',reverse=True)[:6]
