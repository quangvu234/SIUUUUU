"""Gate chất lượng đầu vào; không dùng chủ đề/quan điểm để loại nội dung."""
import re
from fb_scraper.storage.schema import now, json_text

VERSION = 'input-quality-v1'


def decide(prepared, settings):
    values = [segment['text'] for segment in prepared['segments'] if not segment['source_id'].startswith('kb:')]
    text = '\n'.join(values)
    words = re.findall(r'[^\W\d_]+', text, flags=re.UNICODE)
    if not settings.get('gate_enabled', True):
        reason = 'disabled'
    elif settings.get('editorial_enabled') and text.strip():
        reason = 'editorial_nonempty'
    elif len(words) < 3:
        reason = 'insufficient_text'
    else:
        reason = 'pass'
    return {'version': VERSION, 'decision': 'skip' if reason == 'insufficient_text' else 'pass',
            'reason': reason, 'word_count': len(words), 'not_a_verdict': True}


def record(db, prepared, input_hash, decision):
    with db:
        db.execute('INSERT INTO analysis_gate_events(post_id,data_version,input_hash,decision,config_snapshot,created_at) VALUES(?,?,?,?,?,?)',
                   (prepared['post_id'], prepared['data_version'], input_hash, decision['decision'], json_text(decision), now()))
