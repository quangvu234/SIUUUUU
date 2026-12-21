"""Pipeline audio/video, lịch sử bằng chứng, migration và API streaming."""
from contextlib import closing
from io import BytesIO
import http.client
import importlib.util
import json
import os
import threading
import unittest
from unittest.mock import patch
import wave

from fb_scraper.analysis.ai import inputs
from fb_scraper.media import engine, store
from fb_scraper.media.worker import process
from fb_scraper.storage import database as storage
from fb_scraper.storage.schema import SCHEMA_VERSION
from fb_scraper.web.server import AppServer
from tests.persistence_fixtures import PersistenceFixture
from tests.test_web import FakeJobs


def wav_bytes(seconds=1):
    output = BytesIO()
    with wave.open(output, 'wb') as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(16000)
        audio.writeframes(b'\0\0' * int(16000 * seconds))
    return output.getvalue()


def ready_run(identity, segments=None):
    queued = store.enqueue(identity, {'model': 'tiny', 'force': True})
    with store.connect() as db, db:
        db.execute("UPDATE media_processing_runs SET status='running',owner_pid=? WHERE id=?", (os.getpid(), queued['run_id']))
    with store.connect() as db:
        store.publish(db, queued['run_id'], segments or [
            {'kind': 'transcript', 'start_ms': 100, 'end_ms': 800, 'text': 'Nghiên cứu có 200 người tham gia.'}],
            {'duration_ms': 1000, 'has_audio': True})
    return queued['run_id']


class MediaStorageTests(PersistenceFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.audio = wav_bytes()
        self.imported = store.ingest(BytesIO(self.audio), len(self.audio), 'Bản ghi thử.wav')

    def test_streaming_import_attach_and_incomplete_upload_cleanup(self):
        with store.connect() as db:
            record = store.get_media(db, self.imported['media_id'])
            self.assertEqual(record['media_type'], 'audio')
            self.assertEqual(store.media_path(record).read_bytes(), self.audio)
            self.assertEqual(record['metadata']['original_name'], 'Bản ghi thử.wav')
        attached = store.ingest(BytesIO(self.audio), len(self.audio), '../audio.wav', post_id=self.imported['post_id'])
        self.assertEqual(attached['post_id'], self.imported['post_id'])
        with self.assertRaises(ValueError):
            store.ingest(BytesIO(b'partial'), 100, 'x.wav')
        self.assertFalse(list((self.data / 'media').rglob('*.upload')))
        self.assertEqual(store.list_media()['total'], 2)
        for size, filename in [(0, 'x.wav'), (store.MAX_UPLOAD + 1, 'x.wav'), (1, 'x.html')]:
            with self.assertRaises(ValueError):
                store.ingest(BytesIO(b'x'), size, filename)

    def test_publish_snapshot_cache_history_and_failed_runs_preserve_evidence(self):
        identity = self.imported['media_id']
        first = ready_run(identity)
        settings = {'include_author_comments': False, 'redact_contacts': False, 'max_input_chars': 10000}
        initial = inputs.prepare({'post_id': self.imported['post_id']}, settings)
        source = initial['segments'][0]['source_id']
        self.assertTrue(source.startswith('transcript:'))
        self.assertEqual(initial['media_sources'][source]['run_id'], first)
        self.assertEqual(initial['media_sources'][source]['start_ms'], 100)
        self.assertTrue(store.enqueue(identity, {'model': 'tiny'})['cached'])
        queued = store.enqueue(identity, {'model': 'base'})
        self.assertEqual(store.enqueue(identity, {'model': 'small'})['run_id'], queued['run_id'])
        with store.connect() as db, db:
            db.execute("UPDATE media_processing_runs SET status='failed' WHERE id=?", (queued['run_id'],))
        self.assertEqual(inputs.prepare({'post_id': self.imported['post_id']}, settings), initial)
        second = ready_run(identity, [{'kind': 'transcript', 'start_ms': 200, 'end_ms': 900, 'text': 'Nội dung mới.'}])
        latest = inputs.prepare({'post_id': self.imported['post_id']}, settings)
        self.assertGreater(latest['data_version'], initial['data_version'])
        self.assertEqual(latest['segments'][0]['text'], 'Nội dung mới.')
        self.assertEqual(store.detail(identity, run_id=first)['segments'][0]['text'], initial['segments'][0]['text'])
        self.assertEqual(store.detail(identity)['selected_run_id'], second)
        with store.connect() as db:
            storage.export_jsonl(db)
        self.assertIn('Nội dung mới.', (self.data / 'media_segments.jsonl').read_text(encoding='utf-8'))
        post = json.loads(storage.JSONL_PATH.read_text(encoding='utf-8').splitlines()[0])
        self.assertEqual(len(post['media'][0]['segments']), 2)

    def test_cancellation_prevents_publishing_and_invalid_config(self):
        identity = self.imported['media_id']
        queued = store.enqueue(identity, {})
        store.cancel(queued['run_id'])
        with store.connect() as db:
            with self.assertRaises(RuntimeError):
                store.publish(db, queued['run_id'], [], {})
            self.assertEqual(db.execute('SELECT count(*) FROM media_segments').fetchone()[0], 0)
        for payload in ({'model': '../x'}, {'language': 'xx'}, {'frame_ocr': 'false'}, {'command': 'x'}):
            with self.assertRaises(ValueError):
                store.enqueue(identity, payload)

    def test_migration_from_v10_preserves_media_ids_triggers_and_backup(self):
        with store.connect() as db, db:
            db.execute('DROP VIEW IF EXISTS media_transcripts')
            db.execute('DROP TABLE media_segments')
            db.execute('DROP TABLE media_processing_runs')
            db.execute("UPDATE media SET media_type='video'")
            # Dựng lại CHECK lịch sử mà không sửa dữ liệu hay ID.
            db.execute('PRAGMA writable_schema=ON')
            db.execute("UPDATE sqlite_master SET sql=replace(sql,\", 'audio'\",'') WHERE type='table' AND name='media'")
            db.execute('PRAGMA writable_schema=OFF')
            db.execute('PRAGMA user_version=10')
        migrated = storage.init_db()
        self.addCleanup(migrated.close)
        self.assertEqual(migrated.execute('PRAGMA user_version').fetchone()[0], SCHEMA_VERSION)
        self.assertEqual(migrated.execute('SELECT id FROM media').fetchone()[0], self.imported['media_id'])
        self.assertEqual(migrated.execute('PRAGMA foreign_key_check').fetchall(), [])
        self.assertTrue(migrated.execute("SELECT 1 FROM sqlite_master WHERE name='media_revision_update'").fetchone())
        self.assertTrue(list(self.data.glob(f'posts.before-v{SCHEMA_VERSION}-*.db')))
        store.ingest(BytesIO(self.audio), len(self.audio), 'new.wav')

    @unittest.skipUnless(importlib.util.find_spec('av'), 'Cài requirements-media.txt để kiểm thử decoder.')
    def test_real_decoder_and_worker_publish_without_paid_api(self):
        metadata = engine.probe(store.media_path(store.detail(self.imported['media_id'])))
        self.assertTrue(metadata['has_audio'])
        self.assertEqual(metadata['duration_ms'], 1000)
        queued = store.enqueue(self.imported['media_id'], {'model': 'tiny'})
        with store.connect() as db, db:
            db.execute("UPDATE media_processing_runs SET status='running' WHERE id=?", (queued['run_id'],))
        speech = [{'kind': 'transcript', 'start_ms': 0, 'end_ms': 900, 'text': 'Lời phiên âm kiểm thử.'}]
        with patch.object(engine, 'transcribe', return_value=(speech, {'language': 'vi'})):
            process(queued['run_id'])
        detail = store.detail(self.imported['media_id'])
        self.assertEqual(detail['runs'][0]['status'], 'completed', detail['runs'][0].get('error'))
        audio = self.data / detail['runs'][0]['result_metadata']['audio_path']
        with wave.open(str(audio)) as normalized:
            self.assertEqual(normalized.getframerate(), 16000)
            self.assertEqual(normalized.getnframes(), 16000)
        self.assertEqual(detail['segments'][0]['text'], speech[0]['text'])

    @unittest.skipUnless(importlib.util.find_spec('av'), 'Cài requirements-media.txt để kiểm thử video.')
    def test_silent_video_probe_and_frame_sampling(self):
        import av
        from PIL import Image
        from fb_scraper.common.ocr import OCREngine
        path = self.data / 'media' / 'originals' / 'sample.mp4'
        with av.open(str(path), 'w') as container:
            stream = container.add_stream('libx264', rate=2)
            stream.codec_context.width, stream.codec_context.height, stream.codec_context.pix_fmt = 160, 90, 'yuv420p'
            for index in range(6):
                frame = av.VideoFrame.from_image(Image.new('RGB', (160, 90), (index * 30, 20, 20)))
                for packet in stream.encode(frame):
                    container.mux(packet)
            for packet in stream.encode():
                container.mux(packet)
        metadata = engine.probe(path)
        self.assertTrue(metadata['has_video'])
        self.assertFalse(metadata['has_audio'])
        self.assertEqual(metadata['duration_ms'], 3000)
        folder = self.data / 'media' / 'derived' / 'frames-test'
        folder.mkdir(parents=True)
        with patch.object(OCREngine, '__init__', return_value=None), patch.object(OCREngine, 'read', return_value={'text': 'Chữ trên video', 'status': 'ok'}):
            segments, info = engine.scan_frames(path, folder, {'frame_interval_s': 1, 'max_frames': 10}, metadata, lambda *args: None)
        self.assertEqual(len(info['frames']), 3)
        self.assertTrue(all(index*1000<=item['start_ms']<(index+1)*1000 for index,item in enumerate(segments)))
        self.assertTrue(all((self.data / item['file_path']).is_file() for item in info['frames']))

    @unittest.skipUnless(importlib.util.find_spec('av'), 'Cài requirements-media.txt để kiểm thử timestamp.')
    def test_audio_pts_gaps_are_preserved(self):
        import av
        from fractions import Fraction
        import numpy as np
        path = self.data / 'media' / 'originals' / 'gaps.mkv'
        with av.open(str(path), 'w') as container:
            stream = container.add_stream('pcm_s16le', rate=16000)
            stream.codec_context.layout = 'mono'
            for start in (0, 32000):
                frame = av.AudioFrame.from_ndarray(np.full((1, 16000), 1000, dtype=np.int16), format='s16', layout='mono')
                frame.sample_rate, frame.time_base, frame.pts = 16000, Fraction(1, 16000), start
                for packet in stream.encode(frame):
                    container.mux(packet)
            for packet in stream.encode():
                container.mux(packet)
        metadata = engine.probe(path)
        output = self.data / 'media' / 'gap-output.wav'
        duration = engine.extract_audio(path, output, metadata, lambda *args: None)
        self.assertEqual(duration, 3000)
        with wave.open(str(output)) as audio:
            values = np.frombuffer(audio.readframes(audio.getnframes()), dtype='<i2')
        self.assertTrue(np.all(values[16000:32000] == 0))
        self.assertTrue(np.all(values[32000:] == 1000))


class MediaHTTPTests(PersistenceFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.server = AppServer(('127.0.0.1', 0), FakeJobs())
        self.enterContext(patch.object(self.server.media_manager, 'start'))
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def request(self, path, body=None, headers=None):
        with closing(http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)) as client:
            client.request('POST' if body is not None else 'GET', path, body, headers or {})
            response = client.getresponse()
            return response.status, dict(response.getheaders()), response.read()

    def test_binary_upload_ranges_security_and_queue(self):
        audio = wav_bytes()
        self.assertEqual(self.request('/posts/media')[0], 200)
        self.assertEqual(self.request('/api/av/upload?filename=x.wav', audio)[0], 403)
        self.assertFalse(storage.DB_PATH.exists())
        token = {'X-Scraper-Token': self.server.token}
        status, _, body = self.request('/api/av/upload?filename=x.wav', audio, token)
        self.assertEqual(status, 201)
        identity = json.loads(body)['media_id']
        path = f'/api/av/file?media_id={identity}'
        status, headers, body = self.request(path, headers={'Range': 'bytes=10-99'})
        self.assertEqual((status, body), (206, audio[10:100]))
        self.assertEqual(headers['Content-Range'], f'bytes 10-99/{len(audio)}')
        self.assertEqual(self.request(path, headers={'Range': 'bytes=-12'})[2], audio[-12:])
        self.assertEqual(self.request(path, headers={'Range': 'bytes=999999-'})[0], 416)
        self.assertEqual(self.request(path, headers={'Range': 'bytes=0-2,4-6'})[0], 416)
        self.assertEqual(self.request(path, headers={'Host': 'evil.example'})[0], 403)
        token['Content-Type'] = 'application/json'
        status, _, body = self.request(f'/api/av/{identity}/process', b'{}', token)
        self.assertEqual(status, 202)
        self.assertIn('run_id', json.loads(body))
        run_id = ready_run(identity)
        folder = self.data / 'media' / 'derived' / str(run_id)
        folder.mkdir(parents=True)
        (folder / 'audio.wav').write_bytes(audio)
        with store.connect() as db, db:
            db.execute('UPDATE media_processing_runs SET result_metadata=? WHERE id=?',
                       (json.dumps({'audio_path': f'media/derived/{run_id}/audio.wav'}), run_id))
        derived = path + f'&run_id={run_id}&kind=audio'
        self.assertEqual(self.request(derived, headers={'Range': 'bytes=0-43'})[2], audio[:44])
        self.assertEqual(self.request(path + '&run_id=99999&kind=audio')[0], 400)
        self.assertEqual(self.request('/api/av/file')[0], 400)
        outside = self.data / 'private.wav'
        outside.write_bytes(audio)
        with store.connect() as db, db:
            db.execute('UPDATE media SET file_path=? WHERE id=?', (str(outside), identity))
        self.assertEqual(self.request(path)[0], 400)


if __name__ == '__main__':
    unittest.main()
