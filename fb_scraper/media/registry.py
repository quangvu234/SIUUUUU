"""Khung hình chuẩn hóa và kiểm tra locator với database trước khi lưu kết quả."""
import json
from fb_scraper.storage.schema import json_text


def register_frames(db, run_id, media_id, metadata, segments):
    ocr = {item['start_ms']: item for item in segments if item['kind'] == 'frame_ocr'}
    for index, frame in enumerate(metadata.get('frames', [])):
        timestamp = frame['timestamp_ms']
        item = ocr.get(timestamp, {})
        db.execute('INSERT OR IGNORE INTO media_frames(media_id,run_id,frame_index,t_ms,file_path,phash,ocr_text,regions) VALUES(?,?,?,?,?,?,?,?)',
                   (media_id, run_id, frame.get('frame_index', index), timestamp, frame['file_path'],
                    frame.get('phash'), item.get('text', ''), json_text(item.get('metadata', {}).get('regions', []))))


def validate_locations(db, post_id, result):
    for item in [*result.get('claims', []), *result.get('evidence', [])]:
        location = item.get('media')
        if not location:
            continue
        row = db.execute('SELECT m.media_type,coalesce(m.post_id,c.post_id) FROM media m LEFT JOIN comments c ON c.id=m.comment_id WHERE m.id=?', (location['media_id'],)).fetchone()
        if row is None or row[1] != post_id:
            raise ValueError('Bằng chứng media không thuộc bài được phân tích.')
        kind = location['kind']
        if kind == 'image':
            if row[0] not in {'image','gif'}:
                raise ValueError('Loại media không khớp bằng chứng ảnh.')
        else:
            run = db.execute("SELECT result_metadata FROM media_processing_runs WHERE id=? AND media_id=? AND status='completed'", (location.get('run_id'), location['media_id'])).fetchone()
            if run is None:
                raise ValueError('Không tìm thấy phiên bản media hoàn tất.')
            duration = json.loads(run[0]).get('duration_ms')
            start, end = location.get('t_sec'), location.get('end_sec')
            if start is None or end is None or start < 0 or end < start or (kind == 'audio' and end <= start):
                raise ValueError('Khoảng thời gian bằng chứng không hợp lệ.')
            if duration is not None and end * 1000 > duration + 1:
                raise ValueError('Bằng chứng vượt thời lượng media.')
            if kind == 'video_frame':
                if row[0] != 'video':
                    raise ValueError('Khung hình phải thuộc video.')
                frame = db.execute('SELECT id,t_ms,phash FROM media_frames WHERE run_id=? AND media_id=? AND frame_index=?',
                                   (location.get('run_id'), location['media_id'], location.get('frame_index'))).fetchone()
                if frame is None or abs(frame[1] / 1000 - start) > .001:
                    raise ValueError('Khung hình hoặc timestamp không thuộc đúng phiên bản nguồn.')
                location['frame_id'], location['frame_phash'] = frame[0], frame[2]
            if location.get('segment_id') is not None:
                segment = db.execute('SELECT kind,start_ms,end_ms FROM media_segments WHERE id=? AND run_id=?',
                                     (location['segment_id'], location['run_id'])).fetchone()
                expected = 'transcript' if kind == 'audio' else 'frame_ocr'
                if segment is None or segment[0] != expected or abs(segment[1]/1000-start) > .001 or abs(segment[2]/1000-end) > .001:
                    raise ValueError('Đoạn OCR/ASR không khớp vị trí nguồn.')


def save_evidence(db, assessment_id, result):
    seen = set()
    for item in [*result.get('claims', []), *result.get('evidence', [])]:
        location = item.get('media')
        if location:
            key = (item['source_id'], item['quote'], json_text(location))
            if key in seen:
                continue
            seen.add(key)
            db.execute('INSERT INTO analysis_media_evidence(assessment_id,source_id,media_id,frame_id,quote,location) VALUES(?,?,?,?,?,?)',
                       (assessment_id, item['source_id'], location['media_id'], location.get('frame_id'), item['quote'], json_text(location)))
