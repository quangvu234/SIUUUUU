"""Endpoints AI cho các gateway; POST được bảo vệ bằng token/same-origin."""
import re
import sqlite3
from contextlib import nullcontext

from fb_scraper.analysis.ai import batch, batch_scope, client, config, inputs, service, profiles, stages
from fb_scraper.storage import ai_reviews

PREFIX = "/api/analysis/ai/"


def handle_get(path, params=None):
    try:
        if path == PREFIX + "config":
            identity=(params or {}).get('profile_id',[None])[0]
            return config.public(identity) if identity is not None else config.public(), 200
        if path == PREFIX + 'profiles':
            return profiles.public(),200
        if path == PREFIX + 'stages':
            return stages.public(),200
        if path == PREFIX + "batch":
            params = params or {}
            raw_id = params.get('run_id', [''])[0]
            raw_stale = params.get('include_stale', ['false'])[0]
            if raw_stale not in ('true','false'):
                raise ValueError('include_stale phải là true hoặc false.')
            with inputs.connect() as db:
                selection = batch_scope.selection(db, int(raw_id) if raw_id else None, raw_stale=='true')
                runs = batch_scope.runs(db)
            return {**batch.QUEUE.state(), 'selection':selection, 'runs':runs,
                    "available_posts":selection['eligible_posts']}, 200
        if path == PREFIX + "posts":
            return service.list_posts(params or {}), 200
        match = re.fullmatch(PREFIX + r"assessments/(\d+)", path)
        if match:
            record = service.assessment(int(match[1]))
            return (record, 200) if record else ({'error': 'Không tìm thấy kết quả phân tích.'}, 404)
        match = re.fullmatch(PREFIX + r"posts/(\d+)", path)
        if match:
            return service.history(int(match[1])), 200
        return {"error": "Không có API AI này."}, 404
    except (ValueError, OSError, sqlite3.Error):
        return {"error": "Không đọc được cấu hình hoặc lịch sử AI. Kiểm tra dữ liệu cục bộ."}, 400


def handle_post(path, payload, manager=None):
    from fb_scraper.web.collection.analysis import crawl_ai_running
    # Cùng khóa với JobManager.start để thao tác xếp hàng/cấu hình không đua với lượt crawl AI.
    with getattr(manager, "lock", nullcontext()):
        blocked = {PREFIX + name for name in ("config", "profiles", "stages", "clear-key", "analyze", "batch/start", "batch/resume", "batch/retry-failed")}
        if crawl_ai_running(manager) and path in blocked:
            return {"error": "Lượt thu thập kèm AI đang chạy. Hãy dừng hoặc chờ hoàn tất trước khi đổi cấu hình/phân tích riêng.",
                    "code": "crawl_ai_busy"}, 409
        if path in {PREFIX + name for name in ("config", "profiles", "stages", "clear-key", "batch/start", "batch/resume", "batch/retry-failed")}:
            return _handle_post(path, payload)
    return _handle_post(path, payload)


def _handle_post(path, payload):
    try:
        if path == PREFIX+'stages':
            if batch.QUEUE.active() or service.LOCK.locked():raise ValueError('AI đang chạy. Hãy chờ hoặc tạm dừng trước khi đổi phân công.')
            return stages.save(payload),200
        if path == PREFIX+'profiles':
            if batch.QUEUE.active() or service.LOCK.locked():raise ValueError('AI đang chạy. Hãy chờ hoàn tất hoặc tạm dừng trước khi sửa cấu hình.')
            action=payload.get('action','save')
            if action=='save':return profiles.upsert(payload),200
            if action=='activate':return profiles.activate(payload.get('id')),200
            if action=='delete':return profiles.delete(payload.get('id')),200
            raise ValueError('Thao tác cấu hình AI không hợp lệ.')
        if path == PREFIX + "review":
            return ai_reviews.save(payload), 200
        if path == PREFIX + "batch/start":
            options = {key:payload[key] for key in ('run_id','include_stale','post_ids','profile_id') if key in payload}
            return batch.QUEUE.start(payload.get("interval", 15), **options), 202
        if path == PREFIX + "batch/pause":
            return batch.QUEUE.pause(), 200
        if path == PREFIX + "batch/resume":
            return batch.QUEUE.resume(), 202
        if path == PREFIX + "batch/retry-failed":
            return batch.QUEUE.retry_failed(), 202
        if batch.QUEUE.active() and path in {PREFIX + name for name in ("config", "clear-key", "test", "analyze")}:
            raise client.AIError("Hàng đợi đang chạy. Hãy tạm dừng trước khi đổi cấu hình hoặc phân tích riêng.", "batch_busy")
        if path == PREFIX + "config":
            return config.save(payload), 200
        if path == PREFIX + "clear-key":
            return config.clear_key(payload['profile_id']) if payload.get('profile_id') is not None else config.clear_key(), 200
        if path == PREFIX + "test":
            return client.test_connection(config.load(payload['profile_id']) if payload.get('profile_id') is not None else config.load()), 200
        if path == PREFIX + "preview":
            selected=stages.capture(payload.get('profile_id'))
            if selected:settings,_,_=stages.resolve(selected,stages.detect(payload.get('post_id')))
            else:settings=config.load(payload['profile_id']) if payload.get('profile_id') is not None else config.load()
            prepared=inputs.prepare(payload,settings)
            if settings.get('editorial_enabled'):
                from fb_scraper.analysis.ai.editorial_inputs import prepare
                prepared=prepare(prepared,payload,settings)
            return prepared, 200
        if path == PREFIX + "analyze":
            return service.analyze(payload), 200
        return {"error": "Không có API AI này."}, 404
    except ai_reviews.ReviewConflict as error:
        return {"error": str(error), "code": "review_conflict"}, 409
    except client.AIError as error:
        return {"error": str(error), "code": error.code}, 400
    except ValueError as error:
        # Chỉ các lỗi thông báo đã kiểm soát, không echo payload/key/provider body.
        return {"error": str(error)}, 400
    except (OSError, sqlite3.Error):
        return {"error": "Không lưu/đọc được dữ liệu AI cục bộ. Hãy kiểm tra quyền truy cập."}, 400
