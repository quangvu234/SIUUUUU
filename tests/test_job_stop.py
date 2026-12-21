"""Dừng worker thật có hạn chót, giải phóng AI và không chờ EOF từ tiến trình con."""
import asyncio
from pathlib import Path
import subprocess
import sys
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch, Mock

import psutil

from fb_scraper.analysis.ai import config, service
from fb_scraper.storage import database as storage
from fb_scraper.web.collection import stop as job_stop
from fb_scraper.web.collection.jobs import JobManager
from tests.persistence_fixtures import PersistenceFixture
from tests import test_collector_relay as relay_helpers

SIMPLE = '''import json, sys, time, subprocess
cfg=json.loads(sys.stdin.readline())
if cfg.get('inherit'):
    child=subprocess.Popen([sys.executable,'-u','-c','import time;time.sleep(60)'],stdin=subprocess.DEVNULL)
    print('CHILD:'+str(child.pid),flush=True)
print('READY',flush=True)
if cfg.get('wait_stop'):sys.stdin.readline()
if cfg.get('hang'):
    sys.stdin.readline()
    while True:time.sleep(.1)
'''


class JobStopTests(PersistenceFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        db = storage.init_db()
        db.close()
        self.manager = JobManager(stop_timeout=.2)
        self.addCleanup(self.manager.close)
        self.enterContext(patch.object(config, 'load', return_value={**config.DEFAULTS, 'api_key': 'fake-key-only'}))
        original = subprocess.Popen
        self.enterContext(patch('fb_scraper.web.collection.jobs.subprocess.Popen',
            side_effect=lambda _args, **kwargs: original([sys.executable, '-u', '-c', SIMPLE], **kwargs)))

    def wait(self, predicate, timeout=5):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            value = self.manager.snapshot()['current']
            if predicate(value):
                return value
            time.sleep(.02)
        self.fail('Job did not reach expected state: ' + str(self.manager.snapshot()))

    def test_hung_worker_stop_returns_quickly_releases_ai_and_allows_new_job(self):
        self.manager.start({'plan': [{}], 'analysis_mode': 'ai', 'hang': True})
        self.wait(lambda job: 'READY' in job['logs'])
        started = time.monotonic()
        self.assertTrue(self.manager.stop())
        self.assertLess(time.monotonic() - started, .5)
        self.manager.snapshot()  # Không bị giữ khóa bởi việc ghi pipe hoặc wait process.
        ended = self.wait(lambda job: job['status'] == 'cancelled')
        self.assertTrue(ended['forced_stop'])
        self.assertFalse(service.LOCK.locked())
        self.manager.start({'plan': [], 'analysis_mode': 'ai'})
        self.wait(lambda job: job['status'] == 'completed')
        self.assertFalse(service.LOCK.locked())

    def test_worker_exit_does_not_wait_for_child_holding_stdout_open(self):
        self.manager.start({'plan': [], 'analysis_mode': 'ai', 'inherit': True})
        ended = self.wait(lambda job: job['status'] == 'completed')
        child = int(next(line[6:] for line in ended['logs'] if line.startswith('CHILD:')))
        self.addCleanup(job_stop.terminate_worker, SimpleNamespace(pid=child))
        self.assertTrue(psutil.pid_exists(child))
        self.assertFalse(service.LOCK.locked())
        self.manager.start({'plan': []})
        self.wait(lambda job: job['status'] == 'completed')

    def test_previous_stop_timer_cannot_kill_a_new_worker(self):
        self.manager.start({'plan': [], 'analysis_mode': 'ai', 'wait_stop': True})
        self.manager.stop()
        self.wait(lambda job: job['status'] == 'cancelled')
        self.manager.start({'plan': [], 'analysis_mode': 'ai', 'hang': True})
        self.wait(lambda job: 'READY' in job['logs'])
        time.sleep(.35)
        self.assertIsNone(self.manager.process.poll())
        self.assertTrue(service.LOCK.locked())
        self.manager.stop()
        self.wait(lambda job: job['status'] == 'cancelled')

    def test_process_termination_skips_entire_browser_subtree(self):
        root, python, chrome, renderer = [Mock() for _ in range(4)]
        root.name.return_value, python.name.return_value = 'python.exe', 'python.exe'
        chrome.name.return_value, renderer.name.return_value = 'chrome.exe', 'chrome.exe'
        root.children.return_value, python.children.return_value = [python, chrome], []
        chrome.children.return_value = [renderer]
        with patch.object(job_stop.psutil, 'Process', return_value=root), \
             patch.object(job_stop.psutil, 'wait_procs', return_value=([], [])):
            job_stop.terminate_worker(SimpleNamespace(pid=123))
        root.terminate.assert_called_once()
        python.terminate.assert_called_once()
        chrome.terminate.assert_not_called()
        chrome.children.assert_not_called()
        renderer.terminate.assert_not_called()


class RealChromeStopTests(PersistenceFixture, unittest.IsolatedAsyncioTestCase):
    async def test_force_stop_preserves_committed_data_user_tab_and_restarts(self):
        db = storage.init_db()
        db.close()
        manager = JobManager(stop_timeout=.2)
        self.addCleanup(manager.close)
        fixture = Path(__file__).parent / 'fixtures' / 'stuck_collection_worker.py'
        original = subprocess.Popen
        def launch(args, **kwargs):
            if '-m' in args and 'fb_scraper.web.collection.worker' in args:
                return original([sys.executable, '-X', 'utf8', '-u', '-B', str(fixture)], **kwargs)
            return original(args, **kwargs)
        async with relay_helpers.CollectorRelayTests.chrome(self) as (_playwright, context, endpoint):
            user = context.pages[0]
            await user.goto('data:text/html,<input value="keep-user-input">')
            with patch('fb_scraper.web.collection.jobs.subprocess.Popen', side_effect=launch), \
                 patch.object(config, 'load', return_value={**config.DEFAULTS, 'api_key': 'fake-key-only'}):
                for cleanup_hang in (False, True):
                    manager.start({'plan': [], 'analysis_mode': 'ai', '_test_db': str(storage.DB_PATH),
                                   '_test_cdp': endpoint, '_test_cleanup_hang': cleanup_hang})
                    await self.wait_for(manager, lambda j: 'READY_TO_STOP' in j['logs'])
                    self.assertEqual(len(context.pages), 2)
                    self.assertTrue(service.LOCK.locked())
                    manager.stop()
                    ended = await self.wait_for(manager, lambda j: j['status'] == 'cancelled')
                    self.assertTrue(ended['forced_stop'])
                    self.assertFalse(service.LOCK.locked())
                    self.assertFalse(user.is_closed())
                    self.assertEqual(await user.locator('input').input_value(), 'keep-user-input')
                    await asyncio.sleep(.1)
                    self.assertEqual(len(context.pages), 1, 'Only tabs owned by stopped worker must close')
                    with storage.init_db() as check:
                        self.assertEqual(check.execute('SELECT count(*) FROM posts').fetchone()[0], 1)
                        status = check.execute('SELECT status FROM crawl_runs WHERE job_id=?', (ended['id'],)).fetchone()[0]
                        self.assertEqual(status, 'cancelled')
                    check.close()

    async def wait_for(self, manager, predicate):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            job = manager.snapshot()['current']
            if predicate(job):
                return job
            await asyncio.sleep(.05)
        self.fail('Worker stuck: ' + str(manager.snapshot()))
