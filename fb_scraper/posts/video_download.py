"""Download observed public Facebook media; progressive and unprotected static DASH."""
import asyncio
import hashlib
import json
import time
import uuid
from urllib.parse import urlsplit
from urllib.request import Request, HTTPRedirectHandler, build_opener

from fb_scraper.storage import database as storage
from fb_scraper.media.store import MAX_UPLOAD
from fb_scraper.common.urls import canonical_post_url, make_post_id, is_login_url
from fb_scraper.common.page_actions import open_page, human_pause


def allowed(url):
    try:
        p=urlsplit(url);host=(p.hostname or '').lower()
        return p.scheme=='https' and p.port in (None,443) and not p.username and not p.password and (
            host.endswith('.fbcdn.net') or host.endswith('.fbsbx.com'))
    except ValueError:return False


class VideoRedirects(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        if not allowed(newurl):raise ValueError('Video chuyển hướng ngoài CDN được hỗ trợ.')
        return super().redirect_request(request,fp,code,msg,headers,newurl)


def download(url, *, max_bytes=None):
    if not allowed(url):raise ValueError('Nguồn video phải là URL HTTPS CDN Facebook đã quan sát được.')
    cap=min(MAX_UPLOAD,max_bytes if max_bytes is not None else MAX_UPLOAD)
    folder=storage.DATA/'media'/'originals';folder.mkdir(parents=True,exist_ok=True)
    path=folder/(uuid.uuid4().hex+'.mp4');partial=path.with_suffix('.part')
    request=Request(url,headers={'User-Agent':'Mozilla/5.0','Referer':'https://www.facebook.com/'})
    started=time.monotonic();digest=hashlib.sha256();size=0
    try:
        with build_opener(VideoRedirects()).open(request,timeout=30) as response:
            if not allowed(response.geturl()):raise ValueError('Nguồn trả về ngoài CDN được hỗ trợ.')
            mime=response.headers.get('Content-Type','').split(';')[0].lower()
            if mime not in {'video/mp4','video/webm','application/octet-stream','audio/mp4'}:
                raise ValueError('Nguồn không trả về tệp video được hỗ trợ.')
            if mime=='video/webm':path=path.with_suffix('.webm')
            length=int(response.headers.get('Content-Length','0'))
            if length>cap:raise ValueError('Video vượt giới hạn dung lượng tải.')
            if response.status==206:
                span=response.headers.get('Content-Range','')
                if not span.startswith('bytes 0-') or not span.endswith('/'+str(length)):
                    raise ValueError('Nguồn chỉ trả về một phần video; chưa tải đủ để phiên âm.')
            with partial.open('xb') as output:
                while chunk:=response.read(1024*1024):
                    size+=len(chunk)
                    if size>cap or time.monotonic()-started>120:raise ValueError('Video vượt giới hạn tải hoặc 120 giây.')
                    digest.update(chunk);output.write(chunk)
            if not size or (length and length!=size):raise ValueError('Tệp video tải về chưa đầy đủ.')
        partial.replace(path)
        return path,digest.hexdigest(),size
    except BaseException:
        partial.unlink(missing_ok=True)
        raise


NATIVE_URLS_JS=r"""wanted => {
 const ids=new Set((Array.isArray(wanted)?wanted:[wanted]).map(String));
 const keys=new Set(['browser_native_sd_url','browser_native_hd_url','playable_url','playable_url_quality_hd','progressive_url']);
 const found=new Set(),manifests=new Set();let visited=0;
 function ownLink(value){
  if(typeof value!=='string')return false;
  const match=value.match(/(?:\/(?:posts|videos|reel|permalink)\/|[?&](?:story_fbid|v|fbid)=)(pfbid\w+|\d+)/);
  return Boolean(match&&ids.has(match[1]));
 }
 function urls(node,depth=0){
  if(!node||typeof node!=='object'||depth>16)return;
  for(const [key,value] of Object.entries(node)){
   if(keys.has(key)&&typeof value==='string')found.add(value);
   else if(['manifest_xml','dash_manifest'].includes(key)&&typeof value==='string'&&value.length<500000)manifests.add(value);
   else if(typeof value==='object')urls(value,depth+1);
  }
 }
 function walk(node,depth=0){
  if(!node||typeof node!=='object'||depth>45||visited++>200000)return;
  if(['id','post_id','legacy_fbid'].some(key=>ids.has(String(node[key]||'')))||
     ['url','permalink_url','shareable_url'].some(key=>ownLink(node[key]))||ownLink(node.shareable_url?.url)){urls(node);return;}
  for(const value of Object.values(node))if(typeof value==='object')walk(value,depth+1);
 }
 for(const script of document.querySelectorAll('script[type="application/json"]')){
  if(script.textContent.length>4000000)continue;
  try{walk(JSON.parse(script.textContent));}catch{}
 }
 return [...found,...[...manifests].slice(0,2).map(xml=>({dash_manifest:xml}))].slice(0,6);
}"""


async def resolve(context, page_url, *, observed_public=False):
    page_url=canonical_post_url(page_url)
    if not page_url:raise ValueError('Chưa có permalink để đọc nguồn video.')
    page=await context.new_page()
    try:
        await open_page(page,page_url);await human_pause(2,3)
        if is_login_url(page.url):raise ValueError('Facebook yêu cầu đăng nhập/xác minh video.')
        actual=canonical_post_url(page.url)
        if not actual or make_post_id(actual,'')!=make_post_id(page_url,''):
            raise ValueError('Không mở được đúng bài gốc để lấy video.')
        from fb_scraper.posts.reader import EXTRACT_JS
        from fb_scraper.posts.parser import parse_article
        expected=make_post_id(actual,'');urls=[];public=observed_public;ids=[expected]
        for raw in await page.evaluate(EXTRACT_JS):
            item=parse_article(raw,'video:'+actual)
            if item and item['post_id']==expected and raw.get('public_post'):
                public=True;urls.extend(m['media_url'] for m in item.get('media',[]) if allowed(m.get('media_url','')))
                ids.extend(value for value in raw.get('video_ids',[]) if isinstance(value,str) and value.isdigit())
        if not public:raise ValueError('Chưa xác định được đúng bài video công khai.')
        urls.extend(await page.evaluate(NATIVE_URLS_JS,ids))
        if not urls:
            await asyncio.sleep(2)
            urls.extend(await page.evaluate(NATIVE_URLS_JS,ids))
        output=[];seen=set()
        for entry in urls:
            if isinstance(entry,str) and allowed(entry):key=entry
            elif isinstance(entry,dict) and isinstance(entry.get('dash_manifest'),str):key=entry['dash_manifest']
            else:continue
            if key not in seen:output.append(entry);seen.add(key)
        return output[:6]
    finally:await page.close()


async def acquire(context, db, record):
    from fb_scraper.storage.media_store import absolute_path,stored_path,file_hash
    metadata=record['metadata'];path=absolute_path(record.get('file_path'))
    if path and file_hash(path)==record.get('file_hash'):return
    candidates=[record.get('media_url','')] if metadata.get('public_post') and allowed(record.get('media_url','')) else []
    errors=[]
    for attempt in range(2):
        if not candidates:
            candidates=await resolve(context,metadata.get('video_page_url') or record.get('post_url'),observed_public=metadata.get('public_post') is True)
        for url in candidates:
            extra={}
            try:
                if isinstance(url,dict):
                    from fb_scraper.posts.video_streams import download_clear
                    path,digest,size,extra=await asyncio.to_thread(download_clear,url['dash_manifest'])
                else:path,digest,size=await asyncio.to_thread(download,url)
            except Exception as error:errors.append(type(error).__name__);continue
            from fb_scraper.analysis.fingerprints import put
            from fb_scraper.storage.provenance import append_raw
            from fb_scraper.storage.schema import now
            with db:
                db.execute('UPDATE media SET file_path=?,file_hash=?,metadata=? WHERE id=?',
                           (stored_path(path),digest,json.dumps({**metadata,**extra,'download_status':'completed','size_bytes':size,'downloaded_at':now()}),record['id']))
                for track in extra.get('source_tracks',[]):
                    db.execute('INSERT OR IGNORE INTO media_blobs(media_id,file_hash,file_path,created_at) VALUES(?,?,?,?)',
                               (record['id'],track['file_hash'],track['file_path'],now()))
                put(db,'file-sha256-v1',digest,media_id=record['id'])
                append_raw(db,record['post_id'],{'video_download':{'media_id':record['id'],'file_hash':digest,'size_bytes':size,**extra}})
            return
        candidates=[]
    raise ValueError('Chưa tải được tệp video công khai đầy đủ'+(' ('+', '.join(sorted(set(errors)))+')' if errors else '')+'.')
