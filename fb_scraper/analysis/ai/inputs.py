"""Đọc nội dung, che thông tin liên hệ và giới hạn đầu vào trước khi gửi FreeLLMAPI."""
import re
import json
from contextlib import contextmanager, closing
import sqlite3
import unicodedata
from urllib.parse import urlsplit

from fb_scraper.analysis.author_comments import from_database
from fb_scraper.storage import database as storage


@contextmanager
def connect():
    with closing(sqlite3.connect(storage.DB_PATH.resolve().as_uri() + "?mode=ro", uri=True, timeout=15)) as db:
        yield db


def redact(text):
    text = re.sub(r"[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}", "[EMAIL]", text)
    text = re.sub(r"(?i)\b(?:https?://|www\.)[^\s<>]+", _domain, text)
    text = re.sub(r"(?<!\w)(?:\+?84|0)(?:[ .()-]*\d){8,10}(?!\d)", "[SĐT]", text)
    text = re.sub(r"(?i)((?:stk|số tài khoản|tài khoản ngân hàng)\s*[:=-]?\s*)(?:\d[ .-]*){6,20}",
                  r"\1[STK]", text)
    return text


def _domain(match):
    try:
        value = match.group(0)
        host = urlsplit(value if "://" in value else "https://" + value).hostname
        return "[LINK:" + (host or "không rõ") + "]"
    except ValueError:
        return "[LINK]"


def prepare(payload, settings):
    identity = payload.get("post_id")
    text = payload.get("text", "")
    if identity is not None and text:
        raise ValueError("Chọn một bài đã lưu hoặc dán nội dung, không chọn đồng thời.")
    segments, version, locations = [], None, {}
    post_context=None
    if identity is not None:
        if type(identity) is not int or identity < 1:
            raise ValueError("ID bài viết không hợp lệ.")
        with connect() as db:
            row = db.execute("SELECT content,data_version FROM posts WHERE id=?", (identity,)).fetchone()
            if row is None:
                raise ValueError("Bài viết không tồn tại.")
            version = row[1]
            if settings.get('two_axis_enabled') or settings.get('editorial_enabled'):
                shared=db.execute('SELECT is_shared,original_post_key FROM posts WHERE id=?',(identity,)).fetchone()
                post_context={'is_shared':bool(shared[0]),'original_post_key':shared[1]}
            segments.append(("post", row[0] or ""))
            for key, value, kind, digest, raw in db.execute(
                    "SELECT id,ocr_text,media_type,file_hash,metadata FROM media WHERE post_id=? AND ocr_text IS NOT NULL ORDER BY position,id", (identity,)):
                source = f'ocr:{key}'
                segments.append((source, value))
                if kind in {'image', 'gif'}:
                    locations[source] = {'location': {'media_id': key, 'kind': 'image', 'file_hash': digest, 'scope': 'image'},
                                         'regions': json.loads(raw).get('ocr', {}).get('regions', [])}
            # Chỉ đọc run hoàn tất mới nhất; run lỗi/đang chạy không thay thế bằng chứng cũ.
            media_sources = {}
            rows = db.execute("SELECT s.id,s.kind,s.text,s.start_ms,s.end_ms,r.id,m.id,m.file_hash,r.file_hash,s.metadata "
                              "FROM media_segments s JOIN media_processing_runs r ON r.id=s.run_id "
                              "JOIN media m ON m.id=r.media_id WHERE m.post_id=? AND r.status='completed' "
                              "AND r.id=(SELECT max(x.id) FROM media_processing_runs x WHERE x.media_id=m.id AND x.status='completed') "
                              "ORDER BY m.position,m.id,s.position", (identity,))
            for key, kind, value, start, end, run_id, media_id, current_hash, run_hash, raw in rows:
                if current_hash != run_hash:
                    continue
                source = f'{kind}:{key}'
                segments.append((source, value))
                media_sources[source] = {'kind': kind, 'media_id': media_id, 'run_id': run_id,
                                         'segment_id': key, 'start_ms': start, 'end_ms': end,
                                         'file_hash': run_hash}
                metadata = json.loads(raw)
                location = {'media_id': media_id, 'kind': 'audio' if kind == 'transcript' else 'video_frame',
                            'run_id': run_id, 'segment_id': key, 'file_hash': run_hash, 't_sec': start / 1000.,
                            'end_sec': end / 1000., 'scope': 'segment' if kind == 'transcript' else 'sampled_frame'}
                if kind == 'frame_ocr' and metadata.get('frame_index') is not None:
                    location['frame_index'] = metadata['frame_index']
                if kind == 'frame_ocr':
                    frame = db.execute('SELECT id,frame_index,phash FROM media_frames WHERE run_id=? AND media_id=? AND t_ms=? ORDER BY id LIMIT 1', (run_id,media_id,start)).fetchone()
                    if frame:
                        location.update(frame_id=frame[0],frame_index=frame[1],frame_phash=frame[2])
                locations[source] = {'location': location, 'regions': metadata.get('regions', [])}
            if settings["include_author_comments"]:
                for comment in from_database(db, identity):
                    prefix = f"comment:{comment['id']}"
                    segments.append((prefix, comment["text"]))
                    segments.extend((f"{prefix}:ocr:{index}", value)
                                    for index, value in enumerate(comment["ocr_texts"]))
                    for index, item in enumerate(comment.get('ocr_media', [])):
                        if item.get('id'):
                            locations[f'{prefix}:ocr:{index}'] = {
                                'location': {'media_id': item['id'], 'kind': 'image', 'file_hash': item.get('file_hash'), 'scope': 'image'},
                                'regions': item.get('metadata', {}).get('ocr', {}).get('regions', [])}
    else:
        if not isinstance(text, str) or not text.strip() or len(text) > 20000:
            raise ValueError("Nhập nội dung cần phân tích (tối đa 20.000 ký tự).")
        segments.append(("post", text))
    output, remaining, truncated = [], settings["max_input_chars"], False
    full_segments=[]
    for source, value in segments:
        value = unicodedata.normalize("NFC", value).strip()
        if settings["redact_contacts"]:
            value = redact(value)
        if not value:
            continue
        full_segments.append({'source_id':source,'text':value,**locations.get(source,{})})
        if len(value) > remaining:
            truncated = True
        if remaining:
            output.append({"source_id": source, "text": value[:remaining], **locations.get(source, {})})
            remaining -= min(remaining, len(value))
    two_axis=settings.get('two_axis_enabled',False) or settings.get('editorial_enabled',False)
    if two_axis:
        from .input_quality import select
        output,truncated=select(full_segments,settings['max_input_chars'])
        remaining=settings['max_input_chars']-sum(len(row['text']) for row in output)
    if not output and not two_axis:
        raise ValueError("Bài chưa có văn bản hoặc chữ OCR để phân tích.")
    prepared = {"post_id": identity, "data_version": version, "segments": output,
                "truncated": truncated, "characters": settings["max_input_chars"] - remaining}
    if identity is not None:
        with connect() as db:
            from .media_evidence import coverage
            video_coverage=coverage(db,identity)
        if video_coverage:prepared['media_coverage']=video_coverage
    if two_axis:
        from .input_quality import preflight
        empty_reason='missing_context'
        if identity is not None:
            with connect() as db:
                if db.execute("SELECT 1 FROM media WHERE post_id=? AND media_type IN ('image','gif') LIMIT 1",(identity,)).fetchone():empty_reason='ocr_unreadable'
        prepared['preflight_reason']=(None if any(row['text'].strip() for row in output) else empty_reason) if settings.get('editorial_enabled') else preflight(output,empty_reason)
        prepared['post_context']=post_context
    if identity is not None and media_sources:
        included = {item['source_id'] for item in output}
        prepared['media_sources'] = {key: value for key, value in media_sources.items() if key in included}
    if settings.get('search_shadow',False):
        from fb_scraper.analysis.search_strategy import load,shadow
        lexicon = load()
        prepared['lexicon_version'] = str(lexicon['version'])
        prepared['search_shadow'] = shadow('\n'.join(item['text'] for item in output if not item['source_id'].startswith('kb:')),lexicon)
    if two_axis:
        from .two_axis_inference import source_role
        for segment in output:segment['source_role']=source_role(segment['source_id'])
        if identity is not None and media_sources:
            prepared['media_sources']={segment['source_id']:media_sources[segment.get('original_source_id',segment['source_id'])]
                                       for segment in output if segment.get('original_source_id',segment['source_id']) in media_sources}
    if settings.get('editorial_enabled') and settings.get('comment_sentiment_enabled',True):
        from .comment_sentiment import prepare as prepare_comments
        prepared['comment_sentiment_input']=prepare_comments(identity,version,settings)
    return prepared
