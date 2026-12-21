"""Hàng đợi AI tuần tự: lưu trạng thái nguyên tử, chạy, tạm dừng và tiếp tục."""
import json
import os
import tempfile
import threading
import time

from fb_scraper.storage import database as storage
from fb_scraper.storage.schema import now
from fb_scraper.analysis.ai import batch_scope, client, config, inputs, service, stages


def read(path):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(value, dict) or not isinstance(value.get("items"), list):
            raise ValueError()
        return value
    except FileNotFoundError:
        return {"status": "idle", "items": [], "message": "Chưa có hàng đợi phân tích."}
    except (OSError, ValueError):
        raise ValueError("Không đọc được hàng đợi AI cục bộ. Chưa bắt đầu yêu cầu AI.") from None


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=".ai-batch-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(value, stream, ensure_ascii=False)
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def summary(value):
    items = value["items"]
    counts = {key: sum(item["status"] == key for item in items) for key in ("pending", "done", "cached", "failed", "skipped", "existing")}
    return {**{key: entry for key, entry in value.items() if key != "items"}, **counts,
            "total": len(items), "processed": len(items) - counts['pending'],
            "errors": [{"post_id": item["post_id"], "error": item.get("error", "")}
                       for item in items if item["status"] == "failed"][-10:]}


ACTIVE = {"running", "waiting", "pausing"}


class BatchQueue:
    def __init__(self, path=None):
        self.path = path
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.thread = None

    def _path(self):
        if self.path:
            return self.path
        target = storage.DATA / ".ai-batch.json"
        legacy = storage.DATA / ".groq-batch.json"
        if legacy.exists():
            if not target.exists():
                write(target, read(legacy))
            else:
                read(target)
            legacy.unlink()
        return target

    def active(self):
        return bool(self.thread and self.thread.is_alive())

    def _load(self):
        state = read(self._path())
        if state["status"] in ACTIVE and not self.active():
            state.update(status="paused", current_post_id=None, next_retry_at=None,
                         message="Server đã khởi động lại. Bấm Tiếp tục để xử lý các bài còn lại.")
            write(self._path(), state)
        return state

    def state(self):
        with self.lock:
            state=self._load()
            return {**summary(state), 'requires_new_run': bool(state['items'] and batch_scope.active_profile()
                    and state.get('analysis_profile') != batch_scope.active_profile())}

    def _launch(self, state):
        self.stop.clear()
        scope = (f"{len(state['post_ids'])} bài đã chọn" if state.get('post_ids') else
                 f"lượt thu thập #{state['run_id']}" if state.get('run_id') else 'toàn bộ dữ liệu')
        state.update(status="running", message=f"Đang xử lý các bài còn thiếu kết quả trong {scope}.",
                     current_post_id=None, next_retry_at=None)
        write(self._path(), state)
        self.thread = threading.Thread(target=self._run, daemon=True, name="ai-all-posts")
        self.thread.start()
        return summary(state)

    def start(self, interval=15, *, run_id=None, include_stale=False, post_ids=None, profile_id=None):
        batch_scope.validate(run_id, include_stale)
        if post_ids is not None and (not isinstance(post_ids,list) or not 1<=len(post_ids)<=200
                or any(type(value) is not int or not 0<value<2**63 for value in post_ids)):
            raise ValueError('Chọn từ 1 đến 200 ID bài hợp lệ.')
        if type(interval) not in (int, float) or not 0 <= interval <= 120:
            raise ValueError("Thời gian nghỉ giữa các yêu cầu phải từ 0 đến 120 giây.")
        with self.lock:
            if self.active():
                raise ValueError("Hàng đợi AI đang chạy. Hãy chờ hoặc tạm dừng.")
            settings=config.load(profile_id) if profile_id is not None else config.load()
            stage_plan=stages.capture(profile_id) or False
            if not stage_plan and not settings["api_key"]:
                raise ValueError("Hãy lưu API key trước khi phân tích hàng loạt.")
            with inputs.connect() as db:
                identities = batch_scope.candidates(db, run_id, include_stale)
                if post_ids is not None:
                    chosen=set(post_ids)
                    identities=[identity for identity in identities if identity in chosen]
            if not identities:
                raise ValueError("Không còn bài chưa phân tích trong phạm vi đã chọn. Kết quả cũ được giữ nguyên.")
            if stage_plan:
                settings,_,_=stages.resolve(stage_plan,stages.detect(identities[0]))
                if not settings['api_key']:raise ValueError('Cấu hình bước phân tích chưa có API key.')
            state = {"started_at": now(), "interval": interval, "tokens": 0, 'run_id':run_id, 'include_stale':include_stale,
                     'post_ids':list(dict.fromkeys(post_ids)) if post_ids is not None else None,
                     'profile_id':settings.get('profile_id'),'profile_revision':settings.get('profile_revision'),
                     'profile_name':settings.get('profile_name'),
                     'stage_plan':stage_plan,
                     'analysis_profile':batch_scope.active_profile(),
                     "items": [{"post_id": key, "status": "pending"} for key in identities]}
            return self._launch(state)

    def pause(self):
        with self.lock:
            state = self._load()
            if self.active():
                self.stop.set()
                state.update(status="pausing", message="Đang tạm dừng; chờ yêu cầu hiện tại kết thúc.")
                write(self._path(), state)
            return summary(state)

    def resume(self):
        with self.lock:
            if self.active():
                raise ValueError("Hàng đợi AI vẫn đang chạy hoặc đang tạm dừng.")
            state = self._load()
            if state.get('stage_plan'):stages.checked(state['stage_plan'])
            if not state.get('profile_id') and config._read().get('active_profile_id'):
                raise ValueError('Hàng đợi cũ chưa ghi cấu hình kết nối. Hãy tạo lượt mới cho các bài còn thiếu kết quả.')
            if batch_scope.active_profile() and state.get('analysis_profile') != batch_scope.active_profile():
                raise ValueError('Hàng đợi thuộc tiêu chí cũ. Chọn lượt thu thập và bắt đầu hàng đợi mới theo tiêu chí hiện hành.')
            if not any(item["status"] == "pending" for item in state["items"]):
                raise ValueError("Không có bài còn chờ. Chọn phạm vi để tạo hàng đợi mới.")
            settings=config.load(state['profile_id']) if state.get('profile_id') else config.load()
            if state.get('profile_revision') is not None and state['profile_revision']!=settings.get('profile_revision'):
                raise ValueError('Cấu hình AI đã thay đổi. Hãy tạo lượt phân tích mới.')
            if not settings["api_key"]:
                raise ValueError("Hãy lưu API key trước khi tiếp tục.")
            return self._launch(state)

    def retry_failed(self):
        """Chỉ xếp lại bài lỗi; giữ bài thành công và xử lý tiếp bài còn chờ."""
        with self.lock:
            if self.active():
                raise ValueError("Hãy tạm dừng và chờ yêu cầu hiện tại kết thúc trước khi thử lại bài lỗi.")
            state = self._load()
            if state.get('stage_plan'):stages.checked(state['stage_plan'])
            if not state.get('profile_id') and config._read().get('active_profile_id'):
                raise ValueError('Hàng đợi cũ chưa ghi cấu hình kết nối. Hãy tạo lượt mới cho các bài còn thiếu kết quả.')
            if batch_scope.active_profile() and state.get('analysis_profile') != batch_scope.active_profile():
                raise ValueError('Hàng đợi thuộc tiêu chí cũ. Hãy tạo hàng đợi mới theo tiêu chí hiện hành.')
            if not any(item["status"] == "failed" for item in state["items"]):
                raise ValueError("Không có bài lỗi để thử lại trong hàng đợi này.")
            settings=config.load(state['profile_id']) if state.get('profile_id') else config.load()
            if state.get('profile_revision') is not None and state['profile_revision']!=settings.get('profile_revision'):
                raise ValueError('Cấu hình AI đã thay đổi. Hãy tạo lượt phân tích mới.')
            if not settings["api_key"]:
                raise ValueError("Hãy lưu API key trước khi thử lại.")
            state["items"] = [{"post_id": item["post_id"], "status": "pending"}
                              if item["status"] == "failed" else item for item in state["items"]]
            state.pop("finished_at", None)
            return self._launch(state)

    def _update(self, **changes):
        with self.lock:
            state = read(self._path())
            state.update(changes)
            write(self._path(), state)

    def _finish_item(self, index, **changes):
        with self.lock:
            state = read(self._path())
            tokens = changes.pop("tokens", 0)
            state["tokens"] += tokens
            state["items"][index].update(changes)
            state["current_post_id"] = None
            write(self._path(), state)

    def _wait(self, seconds):
        deadline = time.time() + seconds
        self._update(next_retry_at=deadline)
        while not self.stop.is_set() and time.time() < deadline:
            self.stop.wait(min(1, max(0, deadline - time.time())))
        self._update(next_retry_at=None)

    def _process(self, index, post_id, include_stale=False, profile_id=None, profile_revision=None,stage_plan=None):
        attempts = 0
        while not self.stop.is_set():
            self._update(current_post_id=post_id, status="running", message=f"Đang phân tích bài #{post_id}.")
            try:
                selected={'profile_id':profile_id,'profile_revision':profile_revision} if profile_id is not None else {}
                if stage_plan is not None:selected['stage_plan']=stage_plan
                result = service.analyze({"post_id": post_id, "automatic": True, 'skip_existing':True, 'include_stale':include_stale,**selected})
                self._finish_item(index, status='existing' if result.get('already_analyzed') else 'skipped' if result.get('skipped') else "cached" if result["cached"] else "done",
                                  assessment_id=result.get("id"),
                                  gate=result.get('gate'),
                                  tokens=0 if result["cached"] else result["usage"].get("total_tokens", 0))
                return not result["cached"] and result.get('processing',{}).get('request_count',1)>0
            except client.AIError as error:
                if error.code == "busy":
                    self.stop.wait(1)
                    continue
                if error.code == "rate_limit":
                    attempts += 1
                    if error.retry_after is not None and error.retry_after <= 300 and attempts <= 3:
                        self._update(status="waiting", message="Chạm hạn mức AI, đang chờ theo Retry-After.")
                        self._wait(error.retry_after)
                        continue
                if error.code in {"rate_limit", "authentication", "model_access", "connection", "timeout", "upstream_unavailable", 'daily_cap','circuit_open','capability','configuration_changed'}:
                    self._update(status="paused", current_post_id=None, message=str(error))
                    return None
                self._finish_item(index, status="failed", error=str(error), code=error.code)
                return True
            except ValueError as error:
                self._finish_item(index, status="failed", error=str(error))
                return False
        return None

    def _run(self):
        try:
            with self.lock:
                initial = read(self._path())
            for index, item in enumerate(initial["items"]):
                if self.stop.is_set():
                    break
                if item["status"] != "pending":
                    continue
                needs_delay = self._process(index, item["post_id"], initial.get('include_stale',False),initial.get('profile_id'),initial.get('profile_revision'),initial.get('stage_plan',False))
                if needs_delay is None:
                    break
                if needs_delay and any(other["status"] == "pending" for other in initial["items"][index + 1:]):
                    self._wait(initial["interval"])
            with self.lock:
                state = read(self._path())
                pending = any(item["status"] == "pending" for item in state["items"])
                state.update(current_post_id=None, next_retry_at=None)
                if not pending:
                    state.update(status="completed", finished_at=now(), message="Đã xử lý hết hàng đợi. Xem số bài lỗi nếu có.")
                elif self.stop.is_set() or state["status"] != "paused":
                    state.update(status="paused", message="Đã tạm dừng. Có thể tiếp tục các bài còn lại.")
                write(self._path(), state)
        except Exception:
            # Không lưu exception thô: có thể chứa dữ liệu bài hoặc thông tin transport.
            self._update(status="paused", current_post_id=None, message="Hàng đợi gặp lỗi cục bộ; hãy kiểm tra và tiếp tục.")


QUEUE = BatchQueue()
