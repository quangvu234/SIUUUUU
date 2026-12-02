"""Nhật ký cào bền vững và mỗi lần phát hiện bài theo truy vấn/lượt cào."""
from contextlib import contextmanager
from contextvars import ContextVar
import hashlib
import json
import os
from functools import lru_cache

from fb_scraper.analysis.text import keyword_norm
from fb_scraper.common.paths import PROJECT_ROOT
from fb_scraper.storage.schema import SCHEMA_VERSION, as_dict, json_text, now

ACTIVE_RUN = ContextVar("crawl_run", default=None)


@lru_cache(maxsize=1)
def scraper_version():
    digest = hashlib.sha256()
    for path in sorted((PROJECT_ROOT / "fb_scraper").rglob("*.py")):
        digest.update(path.relative_to(PROJECT_ROOT).as_posix().encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()[:16]


class CrawlRun:
    def __init__(self, db, config):
        self.db = db
        self.config = {**config, "schema_version": SCHEMA_VERSION, "scraper_version": scraper_version()}
        self.comments_before = db.execute("SELECT count(*) FROM comments").fetchone()[0]
        self.status = "running"
        self.errors = []
        self.source_results = {}
        with db:
            self.id = db.execute("INSERT INTO crawl_runs(job_id,owner_pid,started_at,config,status) VALUES(?,?,?,?,'running')",
                                 (config.get("job_id"), os.getpid(), now(), json_text(self.config))).lastrowid

    def error(self, source, error):
        self.errors.append({"source": str(source), "error": str(error)[:1000], "at": now()})
        with self.db:
            self.db.execute("UPDATE crawl_runs SET errors=?,error_details=? WHERE id=?",
                            (len(self.errors), json_text(self.errors), self.id))

    def snapshot_filter(self, rules, settings, digest):
        self.config["filter_snapshot"] = {"rules": rules, "settings": settings, "ruleset_hash": digest}
        with self.db:
            self.db.execute("UPDATE crawl_runs SET config=? WHERE id=?", (json_text(self.config), self.id))

    def source_finished(self, source, ok):
        self.source_results[str(source)] = bool(ok)
        with self.db:
            self.db.execute("UPDATE crawl_runs SET sources_completed=?,sources_failed=? WHERE id=?",
                (sum(self.source_results.values()), sum(not value for value in self.source_results.values()), self.id))

    def finish(self, status=None, reason=None):
        db = self.db
        found, filtered = db.execute("SELECT count(DISTINCT post_key),count(DISTINCT CASE WHEN outcome='filtered' "
                                    "THEN post_key END) FROM crawl_observations WHERE run_id=?", (self.id,)).fetchone()
        saved = db.execute("SELECT count(DISTINCT post_key) FROM crawl_observations WHERE run_id=? AND outcome='saved'",
                           (self.id,)).fetchone()[0]
        comments = max(0, db.execute("SELECT count(*) FROM comments").fetchone()[0] - self.comments_before)
        if status is None:
            status = "partial" if self.errors and (found or any(self.source_results.values())) else "failed" if self.errors else "completed"
        self.status = status
        with db:
            db.execute("UPDATE crawl_runs SET finished_at=?,posts_found=?,posts_saved=?,posts_filtered=?,"
                       "comments_found=?,errors=?,error_details=?,status=?,stop_reason=? WHERE id=?",
                       (now(), found, saved, filtered, comments, len(self.errors), json_text(self.errors), status,
                        reason or ("source_errors" if self.errors else "completed"), self.id))


@contextmanager
def crawl_run(db, config):
    active = ACTIVE_RUN.get()
    if active is not None:
        if active.db is not db:
            raise RuntimeError("Lượt cào lồng nhau phải dùng chung database.")
        yield active
        return
    run = CrawlRun(db, config)
    token = ACTIVE_RUN.set(run)
    try:
        yield run
    except BaseException as error:
        cancelled = isinstance(error, KeyboardInterrupt) or type(error).__name__ == "CancelledError"
        if not cancelled:
            run.error("runtime", error)
        run.finish("cancelled" if cancelled else "failed", "user_cancelled" if cancelled else str(error)[:1000])
        raise
    else:
        run.finish()
    finally:
        ACTIVE_RUN.reset(token)


def record_error(source, error):
    run = ACTIVE_RUN.get()
    if run:
        run.error(source, error)


def finish_source(source, ok):
    run = ACTIVE_RUN.get()
    if run:
        run.source_finished(source, ok)


def discovery(source):
    name = source.get("name", "")
    keyword = name[3:] if name.startswith("kw:") else None
    key = "kw:" + keyword_norm(keyword) if keyword else "source:" + source.get("url", "unknown").rstrip("/")
    return key, keyword


def record_discovery(db, source, post, outcome, position=None, reason=None):
    run = ACTIVE_RUN.get()
    if run is None:
        raise RuntimeError("Phát hiện bài phải thuộc một lượt cào.")
    key, keyword = discovery(source)
    with db:
        db.execute("INSERT INTO crawl_observations(run_id,post_key,discovery_key,outcome,reason,found_at) "
                   "VALUES(?,?,?,?,?,?) ON CONFLICT(run_id,post_key,discovery_key) DO NOTHING",
                   (run.id, post["post_id"], key, outcome, reason, now()))
        if outcome == "filtered":
            return
        row = db.execute("SELECT id,source_id FROM posts WHERE post_key=?", (post["post_id"],)).fetchone()
        if not row:
            raise ValueError("Chỉ ghi post_hits sau khi bài đã được lưu.")
        keyword_id = None
        if keyword:
            norm = keyword_norm(keyword)
            db.execute("INSERT OR IGNORE INTO keywords(keyword,keyword_norm,category,origin,enabled,created_at) "
                       "VALUES(?,?,'OTHER','user',1,?)", (keyword, norm, now()))
            keyword_id = db.execute("SELECT id FROM keywords WHERE keyword_norm=?", (norm,)).fetchone()[0]
        source_id = None if keyword else row[1]
        version = db.execute("SELECT max(id) FROM post_versions WHERE post_id=?", (row[0],)).fetchone()[0]
        db.execute("INSERT OR IGNORE INTO post_hits(post_id,post_version_id,keyword_id,source_id,run_id,"
                   "discovery_key,keyword_snapshot,query_url,position,found_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                   (row[0], version, keyword_id, source_id, run.id, key, keyword, source.get("url"), position, now()))


def list_runs(db, limit=50):
    cursor = db.execute("SELECT * FROM crawl_runs ORDER BY id DESC LIMIT ?", (max(1, min(int(limit), 1000)),))
    result = []
    for row in cursor:
        item = as_dict(cursor, row)
        for field in ("config", "error_details"):
            item[field] = json.loads(item[field])
        result.append(item)
    return result


def assessment_history(db, post_id):
    cursor = db.execute("SELECT * FROM risk_assessments WHERE post_id=? ORDER BY id DESC", (post_id,))
    rows = []
    for row in cursor:
        item = as_dict(cursor, row)
        for field in ("matched_rules", "evidence", "context", "config_snapshot", "input_snapshot"):
            item[field] = json.loads(item[field])
        rows.append(item)
    return rows


def recover_interrupted(db):
    """Chỉ khép lượt còn running khi tiến trình sở hữu đã chết; không ngắt lượt CLI còn sống."""
    def alive(pid):
        if not pid:
            return True
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes
            kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel.OpenProcess.restype = wintypes.HANDLE
            kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
            kernel.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
            kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
            handle = kernel.OpenProcess(0x1000, False, int(pid))
            if not handle:
                return ctypes.get_last_error() != 87  # quyền bị từ chối không phải bằng chứng process đã chết
            try:
                code = wintypes.DWORD()
                return not kernel.GetExitCodeProcess(handle, ctypes.byref(code)) or code.value == 259
            finally:
                kernel.CloseHandle(handle)
        try:
            os.kill(pid, 0)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
    with db:
        for identity, pid in db.execute("SELECT id,owner_pid FROM crawl_runs WHERE status='running'").fetchall():
            if not alive(pid):
                db.execute("UPDATE crawl_runs SET status='interrupted',finished_at=?,stop_reason='process_exited' WHERE id=?",
                           (now(), identity))
