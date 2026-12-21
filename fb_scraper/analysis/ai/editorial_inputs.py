"""Tách tiêu đề có căn cứ; không tự coi mọi dòng đầu Facebook là tiêu đề."""
import json
import re


def prepare(prepared, payload, settings):
    from .inputs import connect, redact
    value = {**prepared, 'segments': [dict(row) for row in prepared['segments']]}
    title = payload.get('title') if prepared['post_id'] is None else None
    if prepared['post_id'] is not None:
        with connect() as db:
            metadata = json.loads(db.execute('SELECT metadata FROM posts WHERE id=?', (prepared['post_id'],)).fetchone()[0])
        title = metadata.get('title')
    if title is not None and (not isinstance(title, str) or not 1 <= len(title.strip()) <= 1000):
        raise ValueError('Tiêu đề phải là văn bản từ 1 đến 1000 ký tự.')
    origin = 'provided' if title else 'absent'
    post = next((row for row in value['segments'] if row['source_id'] == 'post'), None)
    if not title and post:
        match = re.match(r'([^\n]{3,160})\n(\s*\n)?([\s\S]+)', post['text'])
        if match:
            first = match[1].strip()
            formal = bool(match[2]) or first.isupper() or bool(re.match(r'^(?:#{1,3}\s|Tiêu đề\s*:)', first, re.I))
            if formal and match[3].strip():
                title, origin = first, 'inferred'
                start = post.get('source_span', [0])[0] + match.start(3)
                post.update(text=match[3], source_span=[start, start+len(match[3])])
    if title:
        if settings['redact_contacts']:
            title = redact(title.strip())
        else:
            title = title.strip()
        value['segments'].insert(0, {'source_id': 'title', 'text': title, 'source_role': 'title',
                                    'title_origin': origin})
    budget = settings['max_input_chars']
    selected = []
    for row in value['segments']:
        if budget <= 0:
            value['truncated'] = True
            continue
        text = row['text'][:budget]
        if len(text) != len(row['text']):
            value['truncated'] = True
        selected.append({**row, 'text': text})
        budget -= len(text)
    value['segments'], value['characters'] = selected, settings['max_input_chars']-budget
    if value.get('kb_snapshot'):
        sent = {row['source_id']: row['text'] for row in selected}
        value['kb_snapshot'] = {**value['kb_snapshot'], 'items': [
            {**item, 'sent_text': sent[item['source_id']]} for item in value['kb_snapshot']['items'] if item['source_id'] in sent]}
    value['title_context'] = {'title_text': title or None, 'title_origin': origin}
    value['preflight_reason']=None if any(row['text'].strip() for row in selected if not row['source_id'].startswith('kb:')) else prepared.get('preflight_reason') or 'missing_context'
    return value


def source_field(source):
    if source == 'title':
        return 'title'
    if source.startswith(('ocr:', 'frame_ocr:')):
        return 'image_ocr'
    if source.startswith('transcript:'):
        return 'transcript'
    if source.startswith('comment:'):
        return 'author_comment_on_share'
    return 'text'
