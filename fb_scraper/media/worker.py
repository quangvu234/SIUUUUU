"""Worker tiến trình riêng; được phép dừng cứng khi model/codec không phản hồi."""
import argparse
from pathlib import Path

from fb_scraper.media import engine, store
from fb_scraper.storage import database as storage
from fb_scraper.storage.media_store import file_hash, stored_path
from fb_scraper.storage.schema import now


def process(run_id):
    with store.connect() as db:
        cursor = db.execute('SELECT * FROM media_processing_runs WHERE id=?', (run_id,))
        run = store.run_record(cursor, cursor.fetchone())
        if run['status'] != 'running':
            return
        record = store.get_media(db, run['media_id'])
        path = store.media_path(record)
        folder = storage.DATA / 'media' / 'derived' / str(run_id)
        folder.mkdir(parents=True, exist_ok=True)

        def progress(stage, value):
            with db:
                row = db.execute('SELECT status,cancel_requested FROM media_processing_runs WHERE id=?', (run_id,)).fetchone()
                if row != ('running', 0):
                    raise InterruptedError('Đã yêu cầu dừng xử lý.')
                db.execute('UPDATE media_processing_runs SET stage=?,progress=? WHERE id=?', (stage, value, run_id))

        try:
            progress('probing', .01)
            if file_hash(path) != run['file_hash']:
                raise ValueError('Tệp gốc đã thay đổi; hãy tạo tác vụ mới.')
            metadata = engine.probe(path)
            config = run['config']
            segments = []
            if metadata['has_audio']:
                audio = folder / 'audio.wav'
                duration = engine.extract_audio(path, audio, metadata, progress)
                if duration > 0:
                    speech, speech_info = engine.transcribe(audio, config, duration, progress)
                    segments.extend(speech)
                    metadata.update(speech_info, audio_path=stored_path(audio))
            if metadata['has_video'] and config['frame_ocr']:
                progress('frame_ocr', .75)
                text, frame_info = engine.scan_frames(path, folder, config, metadata, progress)
                segments.extend(text)
                metadata.update(frame_info)
            if not metadata['has_audio'] and not config['frame_ocr']:
                raise ValueError('Video không có âm thanh. Bật OCR khung hình để đọc nội dung chữ.')
            metadata['transcript_segments'] = sum(item['kind'] == 'transcript' for item in segments)
            from fb_scraper.analysis.fingerprints import index_audio
            if metadata.get('audio_path'):
                with db:
                    index_audio(db, record['id'], folder / 'audio.wav')
            if metadata['has_video']:
                engine.fingerprint_video(db, record['id'], path, metadata, progress)
            if file_hash(path) != run['file_hash']:
                raise ValueError('Tệp gốc thay đổi trong lúc xử lý; không công bố kết quả.')
            progress('publishing', .98)
            segments.sort(key=lambda item: (item['start_ms'], item['kind']))
            store.publish(db, run_id, segments, metadata)
        except Exception as error:
            status = 'cancelled' if isinstance(error, InterruptedError) else 'failed'
            with db:
                db.execute("UPDATE media_processing_runs SET status=?,stage=?,error=?,finished_at=? WHERE id=? AND status='running'",
                           (status, status, str(error)[:1500], now(), run_id))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--db', type=Path, required=True)
    parser.add_argument('--data', type=Path, required=True)
    parser.add_argument('--run', type=int, required=True)
    args = parser.parse_args()
    storage.DB_PATH, storage.DATA = args.db, args.data
    process(args.run)


if __name__ == '__main__':
    main()
