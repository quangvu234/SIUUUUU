"""Quản lý worker với dừng có hạn chót, không giữ HTTP hoặc khóa AI vô thời hạn."""
from collections import deque
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
from uuid import uuid4

from fb_scraper.common.paths import PROJECT_ROOT
from fb_scraper.web.collection.worker import EVENT_PREFIX
from fb_scraper.web.collection import analysis as collection_analysis, stop as job_stop
from fb_scraper.web.collection.control import lines


def now():
    return datetime.now(timezone.utc).isoformat()


class JobManager:
    def __init__(self, *, stop_timeout=5):
        self.lock = threading.RLock()
        self.jobs = deque(maxlen=20)
        self.process = None
        self.stop_timeout = stop_timeout
        self.idle = threading.Event()
        self.idle.set()

    def snapshot(self):
        with self.lock:
            jobs = [{key: value for key, value in job.items() if key != 'logs' and not key.startswith('_')} for job in self.jobs]
            current = {**jobs[0], 'logs': list(self.jobs[0]['logs'])} if jobs else None
            return {'current': current, 'history': jobs}

    def start(self, config):
        with self.lock:
            if self.process is not None:
                raise RuntimeError('Đang có một lượt chạy hoặc đang dọn lượt cũ. Hãy chờ trạng thái Đã dừng.')
            mode = config.get('analysis_mode', 'none')
            if mode=='ai':
                from fb_scraper.analysis.ai import stages
                config={**config,'ai_stage_plan':stages.capture(config.get('ai_profile_id')) or False}
            from fb_scraper.browser_use.config import validate_start
            crawler = config.get('crawler', 'dom')
            crawler_profile={'profile_id':config['browser_use_profile_id']} if config.get('browser_use_profile_id') is not None else {}
            crawler_model = validate_start(crawler, config.get('browser_use_model'),**crawler_profile)
            if crawler_model:
                config = {**config, 'browser_use_model': crawler_model}
            selected_profile=config.get('ai_profile_id') if mode=='ai' else config.get('browser_use_profile_id')
            profile={'profile_id':selected_profile} if selected_profile is not None else {}
            leased = collection_analysis.acquire('ai' if crawler_model else mode, config.get('ai_model') if mode=='ai' else crawler_model,**profile)
            resources = tempfile.TemporaryDirectory(prefix='fb-worker-resources-')
            job = {'id': uuid4().hex, 'status': 'running', 'action': config.get('action', 'collect'),
                   'analysis_mode': mode, 'ai_model': config.get('ai_model'), 'ai_profile_id':config.get('ai_profile_id'), 'phase': 'collect',
                   'crawler': crawler, 'browser_use_model': crawler_model, 'browser_use_profile_id':config.get('browser_use_profile_id'), 'started_at': now(), 'finished_at': None,
                   'completed': 0, 'total': len(config.get('plan', [])), 'label': 'Đang khởi động…',
                   'sources': config.get('plan', []), 'logs': deque(maxlen=600), 'stop_requested': False,
                   '_resources': resources, '_resource_path': str(Path(resources.name) / 'targets.json'),
                   '_finished': False, '_timer': None, '_force_done': threading.Event(), '_forcing': False}
            arguments = [sys.executable, '-X', 'utf8', '-u', '-B', '-m', 'fb_scraper.web.collection.worker']
            try:
                process = subprocess.Popen(arguments, cwd=PROJECT_ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace',
                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            except BaseException:
                resources.cleanup()
                collection_analysis.release(leased)
                raise
            self.process = process
            self.idle.clear()
            self.jobs.appendleft(job)
            config = {**config, 'job_id': job['id'], '_resource_state': job['_resource_path']}
            try:
                process.stdin.write(json.dumps(config, ensure_ascii=False) + '\n')
                process.stdin.flush()
                threading.Thread(target=self._watch, args=(process, job, leased), daemon=True).start()
            except BaseException:
                job_stop.terminate_worker(process)
                process.wait(timeout=3)
                self._finish(process, job, leased, process.returncode)
                raise
            return job['id']

    def _watch(self, process, job, leased):
        try:
            # Kết thúc khi worker thoát, kể cả Chrome/tiến trình con cũ còn giữ pipe.
            for line in lines(process.stdout, finished=lambda: process.poll() is not None):
                line = line.rstrip()
                if not line:
                    continue
                with self.lock:
                    if line.startswith(EVENT_PREFIX):
                        try:
                            event = json.loads(line[len(EVENT_PREFIX):])
                            for key in ('completed', 'total', 'label', 'phase', 'analysis_mode', 'analysis','video_text'):
                                if key in event and not (job['stop_requested'] and key == 'label'):
                                    job[key] = event[key]
                        except ValueError:
                            job['logs'].append(line)
                    else:
                        job['logs'].append(line)
        except (OSError, ValueError) as error:
            with self.lock:
                job['logs'].append('Luồng nhật ký đã ngắt: ' + type(error).__name__)
        code = process.wait()
        if job['_forcing']:
            job['_force_done'].wait(5)
        self._finish(process, job, leased, code)
        # Không để việc đóng pipe giữ trạng thái/khóa AI của một worker đã chết.
        for stream in (process.stdin, process.stdout):
            try:
                stream.close()
            except (OSError, ValueError):
                pass

    def _finish(self, process, job, leased, code):
        with self.lock:
            if job['_finished']:
                return
            job['_finished'] = True
            if job['_timer']:
                job['_timer'].cancel()
        try:
            job_stop.cleanup_tabs(job['_resource_path'])
            if job.get('forced_stop'):
                job_stop.mark_cancelled(job['id'])
        finally:
            try:
                job['_resources'].cleanup()
            except OSError:
                pass
            with self.lock:
                collection_analysis.release(leased)
                job['status'] = 'cancelled' if job['stop_requested'] else (
                    'completed' if code == 0 else 'partial' if code == 2 else 'failed')
                job['label'] = 'Đã dừng. Có thể bắt đầu lượt thu thập mới.' if job['stop_requested'] else job['label']
                job['finished_at'], job['exit_code'] = now(), code
                if self.process is process:
                    self.process = None
                    self.idle.set()

    @staticmethod
    def _signal_stop(process):
        try:
            process.stdin.write('stop\n')
            process.stdin.flush()
        except (BrokenPipeError, OSError, ValueError):
            pass

    def _force_stop(self, process, job):
        with self.lock:
            if self.process is not process or job['_finished'] or process.poll() is not None or job['_forcing']:
                return
            job['_forcing'] = True
            job['forced_stop'] = True
            job['label'] = 'Tác vụ chưa phản hồi; đang kết thúc riêng worker…'
            job['logs'].append('Worker không dừng trong thời gian cho phép. Đang kết thúc worker; giữ các bài đã lưu.')
        try:
            job_stop.terminate_worker(process)
        except Exception as error:
            with self.lock:
                job['logs'].append('Chưa kết thúc được worker: ' + type(error).__name__)
        finally:
            job['_force_done'].set()

    def stop(self):
        with self.lock:
            process = self.process
            if process is None:
                return False
            job = self.jobs[0]
            if job['stop_requested']:
                return True
            job['stop_requested'], job['status'] = True, 'stopping'
            job['label'] = 'Đang dừng và giữ dữ liệu đã lưu…'
            # Không ghi pipe ngay trên luồng HTTP hoặc trong lúc giữ khóa manager.
            threading.Thread(target=self._signal_stop, args=(process,), daemon=True).start()
            timer = threading.Timer(self.stop_timeout, self._force_stop, args=(process, job))
            timer.daemon = True
            job['_timer'] = timer
            timer.start()
            return True

    def close(self):
        self.stop()
        self.idle.wait(self.stop_timeout + 8)
