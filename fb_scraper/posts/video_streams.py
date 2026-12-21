"""Read unprotected static DASH resources and remux downloaded tracks without transcoding."""
import hashlib
import heapq
import re
import uuid
from contextlib import ExitStack
from xml.etree import ElementTree

from fb_scraper.media import engine
from fb_scraper.media.store import MAX_UPLOAD,MAX_DURATION
from fb_scraper.posts.video_download import allowed,download
from fb_scraper.storage import database as storage
from fb_scraper.storage.media_store import stored_path,file_hash


def select_tracks(xml):
    if not isinstance(xml,str) or len(xml)>500000 or '<!DOCTYPE' in xml.upper() or '<!ENTITY' in xml.upper():
        raise ValueError('Manifest video không hợp lệ.')
    root=ElementTree.fromstring(xml)
    local=lambda node:node.tag.rsplit('}',1)[-1]
    if any(local(node)=='ContentProtection' for node in root.iter()):
        raise ValueError('Không xử lý nguồn media có bảo vệ nội dung.')
    if root.get('type')=='dynamic' or len([n for n in root if local(n)=='Period'])!=1:
        raise ValueError('Chỉ hỗ trợ video tĩnh, một phần thời gian.')
    duration=root.get('mediaPresentationDuration','')
    match=re.fullmatch(r'PT(?:(\d+(?:\.\d+)?)H)?(?:(\d+(?:\.\d+)?)M)?(?:(\d+(?:\.\d+)?)S)?',duration)
    if match and sum(float(v or 0)*s for v,s in zip(match.groups(),(3600,60,1)))>MAX_DURATION:
        raise ValueError('Video vượt giới hạn 30 phút.')
    choices={'video':[],'audio':[]};video_advertised=False
    for adaptation in root.iter():
        if local(adaptation)!='AdaptationSet':continue
        for rep in adaptation:
            if local(rep)!='Representation':continue
            mime=rep.get('mimeType',adaptation.get('mimeType',''))
            kind=rep.get('contentType',adaptation.get('contentType','')) or mime.split('/')[0]
            if kind not in choices:continue
            if kind=='video':video_advertised=True
            if any(local(n) in ('SegmentTemplate','SegmentList') for n in [*adaptation,*rep]):continue
            base=next((n.text.strip() for n in rep if local(n)=='BaseURL' and n.text),None)
            if not base or not allowed(base):continue
            height=int(rep.get('height',adaptation.get('height','0')))
            if height>2160:continue
            choices[kind].append({'kind':kind,'url':base,'height':height,'bandwidth':int(rep.get('bandwidth','0')),
                                  'codec':rep.get('codecs',adaptation.get('codecs',''))})
    if not any(choices.values()):raise ValueError('Chưa có luồng media đầy đủ được hỗ trợ.')
    if video_advertised and not choices['video']:raise ValueError('Luồng hình ảnh chưa được hỗ trợ đầy đủ.')
    selected=[]
    if choices['video']:
        candidates=[r for r in choices['video'] if r['codec'].startswith(('avc','h264'))] or choices['video']
        small=[r for r in candidates if r['height']<=720]
        video=sorted(small,key=lambda r:(-r['height'],r['bandwidth']))[0] if small else min(candidates,key=lambda r:(r['height'],r['bandwidth']))
        selected.append(video)
    if choices['audio']:
        audio=[r for r in choices['audio'] if r['codec'].startswith('mp4a')] or choices['audio']
        selected.append(min(audio,key=lambda r:(r['bandwidth']<64000,r['bandwidth'])))
    return selected


def remux(tracks,output):
    # All inputs are local, already downloaded with a strict CDN allowlist and size cap.
    with ExitStack() as stack:
        inputs=[(row['kind'],stack.enter_context(engine.open_media(row['path']))) for row in tracks]
        target=stack.enter_context(engine.av_module().open(str(output),'w',format='mp4'))
        streams=[]
        for kind,container in inputs:
            source=next((s for s in container.streams if s.type==kind),None)
            if source is None:raise ValueError('Luồng tải về không khớp loại âm thanh/video.')
            streams.append((container,source,target.add_stream_from_template(source)))
        def packets(container,source,index):
            for packet in container.demux(source):
                if not packet.size:continue
                stamp=packet.dts if packet.dts is not None else packet.pts
                if stamp is None:raise ValueError('Media thiếu mốc thời gian để đồng bộ.')
                yield stamp*packet.time_base,index,packet
        for _,index,packet in heapq.merge(*(packets(c,s,i) for i,(c,s,o) in enumerate(streams)),key=lambda row:row[0]):
            packet.stream=streams[index][2];target.mux(packet)


def download_clear(xml):
    selected=select_tracks(xml);tracks=[];remaining=MAX_UPLOAD
    folder=storage.DATA/'media'/'originals';folder.mkdir(parents=True,exist_ok=True)
    output=folder/(uuid.uuid4().hex+'.mp4');partial=output.with_suffix('.part')
    try:
        for item in selected:
            path,digest,size=download(item['url'],max_bytes=remaining);remaining-=size
            tracks.append({'kind':item['kind'],'path':path,'file_hash':digest})
        remux(tracks,partial)
        size=partial.stat().st_size
        if size>MAX_UPLOAD:raise ValueError('Video ghép vượt giới hạn 512 MB.')
        partial.replace(output)
        return output,file_hash(output),size,{'download_format':'clear_dash_remux',
            'manifest_sha256':hashlib.sha256(xml.encode()).hexdigest(),
            'source_tracks':[{'kind':r['kind'],'file_hash':r['file_hash'],'file_path':stored_path(r['path'])} for r in tracks]}
    except BaseException:
        partial.unlink(missing_ok=True);output.unlink(missing_ok=True)
        for row in tracks:row['path'].unlink(missing_ok=True)
        raise
