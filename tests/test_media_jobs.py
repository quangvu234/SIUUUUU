"""Hàng đợi bền vững, claim nguyên tử và dừng một worker không phản hồi."""
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import subprocess
import sys
import unittest
from unittest.mock import patch

from fb_scraper.media import store
from fb_scraper.media.jobs import MediaJobs
from tests.persistence_fixtures import PersistenceFixture
from tests.test_media_pipeline import wav_bytes


class MediaJobsTests(PersistenceFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        audio = wav_bytes()
        self.media = store.ingest(BytesIO(audio), len(audio), 'sample.wav')
        self.jobs = MediaJobs()
        self.addCleanup(self.jobs.close)

    def test_two_coordinators_cannot_claim_same_run(self):
        queued = store.enqueue(self.media['media_id'], {})
        other = MediaJobs()
        self.addCleanup(other.close)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda jobs: jobs._claim(), (self.jobs, other)))
        self.assertCountEqual(results, [queued['run_id'], None])

    def test_recovers_dead_owner_and_preserves_queued_run(self):
        first = store.enqueue(self.media['media_id'], {})
        self.assertEqual(self.jobs._claim(), first['run_id'])
        with store.connect() as db, db:
            db.execute('UPDATE media_processing_runs SET owner_pid=99999999 WHERE id=?', (first['run_id'],))
        self.assertIsNone(self.jobs._claim())
        with store.connect() as db:
            self.assertEqual(db.execute('SELECT status FROM media_processing_runs WHERE id=?', (first['run_id'],)).fetchone()[0], 'interrupted')
        second = store.enqueue(self.media['media_id'], {})
        self.assertEqual(self.jobs._claim(), second['run_id'])

    def test_stop_terminates_stuck_subprocess(self):
        queued = store.enqueue(self.media['media_id'], {})
        self.jobs._claim()
        store.cancel(queued['run_id'])
        original = subprocess.Popen
        processes = []

        def stuck_worker(command, **kwargs):
            process = original([sys.executable, '-c', 'import time; time.sleep(60)'], **kwargs)
            processes.append(process)
            return process

        with patch('fb_scraper.media.jobs.subprocess.Popen', side_effect=stuck_worker):
            self.jobs._execute(queued['run_id'])
        self.assertIsNotNone(processes[0].poll())
        with store.connect() as db:
            self.assertEqual(db.execute('SELECT status FROM media_processing_runs WHERE id=?', (queued['run_id'],)).fetchone()[0], 'cancelled')


if __name__ == '__main__':
    unittest.main()
