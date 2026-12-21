"""Điều phối một worker media mỗi server, claim hàng đợi bằng SQLite."""
import logging
import os
import subprocess
import sys
import threading
import time

import psutil

from fb_scraper.common.paths import PROJECT_ROOT
from fb_scraper.media import store
from fb_scraper.storage import database as storage
from fb_scraper.storage.schema import now

log = logging.getLogger(__name__)


class MediaJobs:
    def __init__(self):
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None
        self._process = None

    def start(self):
        with self._lock:
            if self._thread is None and not self._stop.is_set():
                self._thread = threading.Thread(target=self._loop, daemon=True, name='media-queue')
                self._thread.start()

    def _claim(self):
        with store.connect() as db, db:
            db.execute('BEGIN IMMEDIATE')
            # Tác vụ đang chạy của server đã thoát được giữ thành lịch sử gián đoạn.
            for identity, owner in db.execute("SELECT id,owner_pid FROM media_processing_runs WHERE status='running'").fetchall():
                if not owner or not psutil.pid_exists(owner):
                    db.execute("UPDATE media_processing_runs SET status='interrupted',stage='interrupted',finished_at=?,error=? WHERE id=?",
                               (now(), 'Phiên ứng dụng trước đã kết thúc. Có thể xử lý lại.', identity))
            row = db.execute("SELECT id FROM media_processing_runs WHERE status='queued' ORDER BY id LIMIT 1").fetchone()
            if row:
                db.execute("UPDATE media_processing_runs SET status='running',stage='starting',owner_pid=?,started_at=? WHERE id=?",
                           (os.getpid(), now(), row[0]))
            return row[0] if row else None

    @staticmethod
    def _finish(run_id, status, message):
        with store.connect() as db, db:
            db.execute("UPDATE media_processing_runs SET status=?,stage=?,error=?,finished_at=? WHERE id=? AND status='running'",
                       (status, status, message, now(), run_id))

    def _execute(self, run_id):
        folder = storage.DATA / 'media' / 'logs'
        folder.mkdir(parents=True, exist_ok=True)
        command = [sys.executable, '-X', 'utf8', '-m', 'fb_scraper.media.worker',
                   '--db', str(storage.DB_PATH.resolve()), '--data', str(storage.DATA.resolve()), '--run', str(run_id)]
        flags = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
        with (folder / f'{run_id}.log').open('wb') as output:
            process = subprocess.Popen(command, cwd=PROJECT_ROOT, stdin=subprocess.DEVNULL,
                                       stdout=output, stderr=subprocess.STDOUT, creationflags=flags)
            self._process = process
            try:
                started = time.monotonic()
                while process.poll() is None:
                    with store.connect() as db:
                        cancelled = db.execute('SELECT cancel_requested FROM media_processing_runs WHERE id=?', (run_id,)).fetchone()[0]
                    if self._stop.is_set() or cancelled or time.monotonic() - started > 7200:
                        process.kill()
                        process.wait(timeout=10)
                        status = 'cancelled' if cancelled else 'interrupted' if self._stop.is_set() else 'failed'
                        self._finish(run_id, status, 'Đã dừng xử lý.' if cancelled else 'Xử lý gián đoạn hoặc quá thời gian 2 giờ.')
                        return
                    self._stop.wait(.4)
                self._finish(run_id, 'failed', 'Worker đã thoát trước khi công bố kết quả. Xem nhật ký media để biết chi tiết.')
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait(timeout=10)
                self._process = None

    def _loop(self):
        while not self._stop.is_set():
            run_id = None
            try:
                if storage.DB_PATH.exists():
                    run_id = self._claim()
                    if run_id is not None:
                        self._execute(run_id)
                        continue
            except Exception:
                log.exception('Lỗi hàng đợi media')
                if run_id is not None:
                    try:
                        self._finish(run_id, 'failed', 'Không khởi động được worker xử lý media.')
                    except Exception:
                        log.exception('Không cập nhật được tác vụ media')
            self._stop.wait(1)

    def close(self):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=12)
