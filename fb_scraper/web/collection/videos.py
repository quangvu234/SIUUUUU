"""Extract video text for the collected scope, then allow the AI step to start."""
import asyncio
import json
import time

from fb_scraper.media import store
from fb_scraper.posts.video_download import acquire


async def prepare(db,context,run,emit,*,frame_ocr=False):
    cursor=db.execute("""SELECT m.*,p.url AS post_url FROM media m JOIN posts p ON p.id=m.post_id
        WHERE m.media_type='video' AND m.post_id IN (SELECT post_id FROM post_hits WHERE run_id=?)
        ORDER BY m.post_id,m.position,m.id""",(run.id,))
    names=[r[0] for r in cursor.description];records=[dict(zip(names,row)) for row in cursor]
    report={'total':len(records),'completed':0,'failed':0,'limited':max(0,len(records)-20),'items':[]}
    def save():
        run.config['video_extraction']=report
        with db:db.execute('UPDATE crawl_runs SET config=? WHERE id=?',(json.dumps(run.config,ensure_ascii=False),run.id))
        emit(type='video_text',phase='media',video_text=report,label=f"Trích nội dung video: {report['completed']}/{report['total']} · {report['failed']} chưa xử lý được")
    save()
    if report['limited']:run.error('video:limit','Chỉ trích tối đa 20 video/lượt; còn video chưa xử lý.')
    for record in records[:20]:
        record['metadata']=json.loads(record['metadata']);task=None
        try:
            await acquire(context,db,record)
            task=store.enqueue(record['id'],{'model':'base','language':'vi','frame_ocr':frame_ocr})
            started=time.monotonic()
            while True:
                row=db.execute('SELECT status,error FROM media_processing_runs WHERE id=?',(task['run_id'],)).fetchone()
                if row[0]=='completed':break
                if row[0] not in ('queued','running'):raise ValueError(row[1] or 'Phiên âm video chưa hoàn tất.')
                if time.monotonic()-started>1800:raise ValueError('Đã hết thời gian chờ trích nội dung video (30 phút).')
                await asyncio.sleep(.5)
            report['completed']+=1
            with db:
                metadata=json.loads(db.execute('SELECT metadata FROM media WHERE id=?',(record['id'],)).fetchone()[0])
                if 'video_text_error' in metadata:
                    metadata.pop('video_text_error')
                    db.execute('UPDATE media SET metadata=? WHERE id=?',(json.dumps(metadata),record['id']))
            report['items'].append({'media_id':record['id'],'run_id':task['run_id'],'status':'completed','cached':task['cached']})
        except asyncio.CancelledError:
            if task and task.get('created'):
                with db:db.execute("UPDATE media_processing_runs SET cancel_requested=1 WHERE id=? AND status IN ('queued','running')",(task['run_id'],))
            raise
        except Exception as error:
            if task and task.get('created'):
                with db:db.execute("UPDATE media_processing_runs SET cancel_requested=1 WHERE id=? AND status IN ('queued','running')",(task['run_id'],))
            report['failed']+=1
            message=str(error)[:500]
            run.error('video:'+str(record['id']),message)
            with db:
                row=db.execute('SELECT metadata FROM media WHERE id=?',(record['id'],)).fetchone()
                db.execute('UPDATE media SET metadata=? WHERE id=?',(json.dumps({**json.loads(row[0]),'video_text_error':message}),record['id']))
            report['items'].append({'media_id':record['id'],'status':'unavailable','message':message})
            emit(type='video_warning',phase='media',label=f"Video #{record['id']}: {message} Tiếp tục với nội dung đã đọc được.")
        save()
    return report
