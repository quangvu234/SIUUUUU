"""Đọc nội dung hợp nhất và danh sách cảnh báo tương thích; không gọi model."""
from fb_scraper.web import data
from fb_scraper.web.dashboard import assessments
from fb_scraper.web.dashboard.scope import Scope


def listing(params):
    first = lambda key, default='': params.get(key,[default])[0]
    status = first('status','open')
    allowed = {'open','needs_evidence','reviewed','all'}
    if status not in allowed:
        raise ValueError('Trạng thái hàng chờ không hợp lệ.')
    try:
        offset,limit = int(first('offset','0')),int(first('limit','30'))
        if not 0<=offset<=1000000 or not 1<=limit<=100:
            raise ValueError()
    except ValueError:
        raise ValueError('Phân trang hàng chờ không hợp lệ.') from None
    priority=first('priority')
    if priority and priority not in {'P1','P2','P3'}:
        raise ValueError('Ưu tiên không hợp lệ.')
    scope=Scope.parse({'period':[first('period','all')],**{key:params[key] for key in ('origin','from','to') if key in params}})
    cte,values=assessments.selected(scope)
    where="ai_current AND ai_latest"
    values=list(values)
    if first('post_id'):
        try:
            identity=int(first('post_id'))
            if not 0<identity<2**63:raise ValueError()
        except ValueError:
            raise ValueError('Mã bài viết không hợp lệ.') from None
        where+=' AND id=?';values.append(identity)
    where+=" AND ai_version='editorial-alert-v1' AND editorial_decision='ALERT'"
    if status=='open':where+=" AND coalesce(review_verdict,'pending') NOT IN ('correct','incorrect')"
    elif status=='needs_evidence':where+=" AND review_verdict='needs_evidence'"
    elif status=='reviewed':where+=" AND review_verdict IN ('correct','incorrect')"
    projection='ai_id AS assessment_id,id AS post_id,post_key,author,substr(content,1,200) AS preview,editorial_priority AS priority,review_verdict AS review_status,ai_at AS analyzed_at'
    order="CASE editorial_priority WHEN 'P1' THEN 1 WHEN 'P2' THEN 2 ELSE 3 END,ai_at DESC,id DESC"
    if priority:
        where+=' AND editorial_priority=?';values.append(priority)
    q=first('q')[:1000].casefold()
    if q:
        where+=" AND instr(casefold(coalesce(content,'')||' '||coalesce(author,'')),?)>0";values.append(q)
    with data.database() as db:
        if not data.has_posts(db):return {'items':[],'total':0,'offset':0,'limit':limit}
        db.execute('BEGIN')
        query=cte
        total=db.execute(query+'SELECT count(*) FROM selected WHERE '+where,values).fetchone()[0]
        if offset>=total:offset=max(0,((total-1)//limit)*limit) if total else 0
        cursor=db.execute(query+'SELECT '+projection+' FROM selected WHERE '+where+' ORDER BY '+order+' LIMIT ? OFFSET ?',(*values,limit,offset))
        names=[item[0] for item in cursor.description]
        return {'items':[dict(zip(names,row)) for row in cursor],'total':total,'offset':offset,'limit':limit}



def contents(params):
    """Danh sách thống nhất; ba bộ lọc độc lập được áp dụng trước phân trang."""
    first=lambda key,default='':params.get(key,[default])[0]
    review,level,analysis=first('review'),first('level'),first('analysis')
    if review not in {'','reviewed','unreviewed'} or level not in {'','ALERT','CONTEXT_REVIEW','NO_ALERT'} or analysis not in {'','analysed','unanalysed'}:
        raise ValueError('Bộ lọc nội dung không hợp lệ.')
    try:
        offset,limit=int(first('offset','0')),int(first('limit','10'))
        if not 0<=offset<=1000000 or not 1<=limit<=100:raise ValueError()
    except ValueError:raise ValueError('Phân trang nội dung không hợp lệ.') from None
    scope=Scope.parse({'period':[first('period','all')],**{key:params[key] for key in ('origin','from','to') if key in params}})
    query,values=assessments.selected(scope)
    query+=""", catalog AS (
      SELECT s.*,src.source_label,p.posted_at,p.collected_at,p.last_seen_at,
        coalesce(p.comments_collected,(SELECT count(*) FROM comments c WHERE c.post_id=s.id)) AS comments_count,
        (SELECT count(*) FROM media m WHERE m.post_id=s.id AND m.media_type IN ('image','gif')) AS image_count,
        (SELECT count(*) FROM media m WHERE m.post_id=s.id AND m.media_type='video') AS video_count,
        (SELECT count(*) FROM media m WHERE m.post_id=s.id AND m.media_type='audio') AS audio_count,
        coalesce(s.ai_current AND s.ai_latest AND s.review_verdict IN ('correct','incorrect'),0) AS reviewed,
        CASE WHEN s.ai_current AND s.ai_latest AND s.ai_version='editorial-alert-v1' THEN s.editorial_decision END AS level
      FROM selected s JOIN posts p ON p.id=s.id JOIN sources src ON src.id=s.source_id
    ) """
    conditions,values=['1=1'],list(values)
    if review:conditions.append('reviewed=?');values.append(int(review=='reviewed'))
    if level:conditions.append('level=?');values.append(level)
    if analysis:conditions.append('ai_id IS '+('NOT NULL' if analysis=='analysed' else 'NULL'))
    if first('q'):
        conditions.append("instr(casefold(coalesce(content,'')||' '||coalesce(author,'')||' '||coalesce(source_label,'')),?)>0")
        values.append(first('q')[:1000].casefold())
    for key,column in [('source','source_id'),('post_id','id')]:
        if first(key):
            try:
                identity=int(first(key))
                if not 0<identity<2**63:raise ValueError()
            except ValueError:raise ValueError('Nguồn hoặc mã bài viết không hợp lệ.') from None
            conditions.append(column+'=?');values.append(identity)
    if first('ids'):
        ids=first('ids').split(',')
        if len(ids)>1000 or any(not item.isdigit() or not 0<int(item)<2**63 for item in ids):raise ValueError('Danh sách bài không hợp lệ.')
        conditions.append('id IN ('+','.join('?' for _ in ids)+')');values.extend(map(int,ids))
    if first('priority'):
        if first('priority') not in {'P1','P2','P3'}:raise ValueError('Ưu tiên không hợp lệ.')
        conditions.append('editorial_priority=?');values.append(first('priority'))
    if first('verdict'):
        if first('verdict')!='needs_evidence':raise ValueError('Kết quả kiểm duyệt không hợp lệ.')
        conditions.append("ai_current AND ai_latest AND review_verdict='needs_evidence'")
    if first('stale'):
        if first('stale')!='true':raise ValueError('Bộ lọc phiên bản không hợp lệ.')
        conditions.append('ai_id IS NOT NULL AND NOT ai_current')
    where=' WHERE '+' AND '.join(conditions)
    with data.database() as db:
        if not data.has_posts(db):return {'items':[],'total':0,'offset':0,'limit':limit,'sources':[]}
        db.execute('BEGIN')
        total=db.execute(query+'SELECT count(*) FROM catalog'+where,values).fetchone()[0]
        if offset>=total:offset=max(0,((total-1)//limit)*limit) if total else 0
        cursor=db.execute(query+"""SELECT id AS post_id,post_key,author,substr(content,1,200) AS preview,
            source_id,source_label,posted_at,collected_at,ai_id AS assessment_id,ai_at AS analyzed_at,
            ai_model,ai_current,ai_latest,reviewed,review_verdict AS review_status,level,
            editorial_priority AS priority,image_count,video_count,audio_count,comments_count
            FROM catalog"""+where+' ORDER BY last_seen_at DESC,id DESC LIMIT ? OFFSET ?',(*values,limit,offset))
        names=[column[0] for column in cursor.description]
        sources=[{'id':row[0],'label':row[1]} for row in db.execute('SELECT DISTINCT s.id,s.source_label FROM sources s JOIN posts p ON p.source_id=s.id ORDER BY s.source_label')]
        return {'items':[dict(zip(names,row)) for row in cursor],'total':total,'offset':offset,'limit':limit,'sources':sources}
