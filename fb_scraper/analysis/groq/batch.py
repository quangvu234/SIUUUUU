"""Hàng đợi toàn bộ bài, tuần tự, có cache, tạm dừng/tiếp tục và khôi phục sau restart."""
import threading
import time

from fb_scraper.storage import database as storage
from fb_scraper.storage.schema import now
from . import batch_file, client, config, inputs, service

ACTIVE = {"running", "waiting", "pausing"}


class BatchQueue:
    def __init__(self, path=None):
        self.path = path
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.thread = None

    def _path(self):
        return self.path or storage.DATA / ".groq-batch.json"

    def active(self):
        return bool(self.thread and self.thread.is_alive())

    def _load(self):
        state = batch_file.read(self._path())
        if state["status"] in ACTIVE and not self.active():
            state.update(status="paused", current_post_id=None, next_retry_at=None,
                         message="Server đã khởi động lại. Bấm Tiếp tục để xử lý các bài còn lại.")
            batch_file.write(self._path(), state)
        return state

    def state(self):
        with self.lock:
            return batch_file.summary(self._load())

    def _launch(self, state):
        self.stop.clear()
        state.update(status="running", message="Đang xử lý toàn bộ bài theo thứ tự ID.",
                     current_post_id=None, next_retry_at=None)
        batch_file.write(self._path(), state)
        self.thread = threading.Thread(target=self._run, daemon=True, name="groq-all-posts")
        self.thread.start()
        return batch_file.summary(state)

    def start(self, interval=15):
        if type(interval) not in (int, float) or not 0 <= interval <= 120:
            raise ValueError("Thời gian nghỉ giữa các yêu cầu phải từ 0 đến 120 giây.")
        with self.lock:
            if self.active():
                raise ValueError("Hàng đợi Groq đang chạy. Hãy chờ hoặc tạm dừng.")
            if not config.load()["api_key"]:
                raise ValueError("Hãy lưu API key trước khi phân tích tất cả.")
            with inputs.connect() as db:
                identities = [row[0] for row in db.execute("SELECT id FROM posts ORDER BY id")]
            if not identities:
                raise ValueError("Chưa có bài viết để phân tích.")
            state = {"started_at": now(), "interval": interval, "tokens": 0,
                     "items": [{"post_id": key, "status": "pending"} for key in identities]}
            return self._launch(state)

    def pause(self):
        with self.lock:
            state = self._load()
            if self.active():
                self.stop.set()
                state.update(status="pausing", message="Đang tạm dừng; chờ yêu cầu hiện tại kết thúc.")
                batch_file.write(self._path(), state)
            return batch_file.summary(state)

    def resume(self):
        with self.lock:
            if self.active():
                raise ValueError("Hàng đợi Groq vẫn đang chạy hoặc đang tạm dừng.")
            state = self._load()
            if not any(item["status"] == "pending" for item in state["items"]):
                raise ValueError("Không có bài còn chờ. Bấm Phân tích tất cả để tạo lượt mới.")
            if not config.load()["api_key"]:
                raise ValueError("Hãy lưu API key trước khi tiếp tục.")
            return self._launch(state)

    def _update(self, **changes):
        with self.lock:
            state = batch_file.read(self._path())
            state.update(changes)
            batch_file.write(self._path(), state)

    def _finish_item(self, index, **changes):
        with self.lock:
            state = batch_file.read(self._path())
            tokens = changes.pop("tokens", 0)
            state["tokens"] += tokens
            state["items"][index].update(changes)
            state["current_post_id"] = None
            batch_file.write(self._path(), state)

    def _wait(self, seconds):
        deadline = time.time() + seconds
        self._update(next_retry_at=deadline)
        while not self.stop.is_set() and time.time() < deadline:
            self.stop.wait(min(1, max(0, deadline - time.time())))
        self._update(next_retry_at=None)

    def _process(self, index, post_id):
        attempts = 0
        while not self.stop.is_set():
            self._update(current_post_id=post_id, status="running", message=f"Đang phân tích bài #{post_id}.")
            try:
                result = service.analyze({"post_id": post_id})
                self._finish_item(index, status="cached" if result["cached"] else "done",
                                  assessment_id=result.get("id"),
                                  tokens=0 if result["cached"] else result["usage"].get("total_tokens", 0))
                return not result["cached"]
            except client.GroqError as error:
                if error.code == "busy":
                    self.stop.wait(1)
                    continue
                if error.code == "rate_limit":
                    attempts += 1
                    if error.retry_after is not None and error.retry_after <= 300 and attempts <= 3:
                        self._update(status="waiting", message="Chạm hạn mức Groq, đang chờ theo Retry-After.")
                        self._wait(error.retry_after)
                        continue
                if error.code in {"rate_limit", "authentication", "connection", "timeout"}:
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
                initial = batch_file.read(self._path())
            for index, item in enumerate(initial["items"]):
                if self.stop.is_set():
                    break
                if item["status"] != "pending":
                    continue
                needs_delay = self._process(index, item["post_id"])
                if needs_delay is None:
                    break
                if needs_delay and any(other["status"] == "pending" for other in initial["items"][index + 1:]):
                    self._wait(initial["interval"])
            with self.lock:
                state = batch_file.read(self._path())
                pending = any(item["status"] == "pending" for item in state["items"])
                state.update(current_post_id=None, next_retry_at=None)
                if not pending:
                    state.update(status="completed", finished_at=now(), message="Đã xử lý hết hàng đợi. Xem số bài lỗi nếu có.")
                elif self.stop.is_set() or state["status"] != "paused":
                    state.update(status="paused", message="Đã tạm dừng. Có thể tiếp tục các bài còn lại.")
                batch_file.write(self._path(), state)
        except Exception:
            # Không lưu exception thô: có thể chứa dữ liệu bài hoặc thông tin transport.
            self._update(status="paused", current_post_id=None, message="Hàng đợi gặp lỗi cục bộ; hãy kiểm tra và tiếp tục.")


QUEUE = BatchQueue()
