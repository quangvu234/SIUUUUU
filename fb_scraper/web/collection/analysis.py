"""Phân tích đúng các bài thuộc lượt thu thập, không chạy lại toàn database."""
import asyncio
import json

from fb_scraper.analysis.ai import batch, client, config, endpoints, service, stages

INTERVAL = 15
PAUSE_CODES = {"authentication", "model_access", "rate_limit", "connection", "timeout", "upstream_unavailable", 'daily_cap','circuit_open','capability','configuration_changed'}


def validate_start(mode, model=None, profile_id=None):
    if mode in {None, "none"}:
        return None
    if mode != "ai":
        raise ValueError("Chỉ hỗ trợ phân tích bằng AI.")
    settings = config.load(profile_id) if profile_id is not None else config.load()
    stage_plan=stages.capture(profile_id)
    if stage_plan:settings,_,_=stages.resolve(stage_plan,'post')
    selected = endpoints.model_id(settings['provider'], model if model is not None else settings["model"])
    if not settings["api_key"]:
        raise ValueError("Chưa có API key. Mở Phân tích → Phân tích AI để cấu hình gateway trước.")
    if batch.QUEUE.active():
        raise RuntimeError("Hàng đợi AI đang chạy. Hãy tạm dừng trước khi thu thập kèm phân tích AI.")
    return None if stage_plan and profile_id is None and model is None else selected


def acquire(mode, model=None, profile_id=None):
    if mode in {None, "none"}:
        return False
    validate_start(mode, model,profile_id)
    if not service.LOCK.acquire(blocking=False):
        raise RuntimeError("AI đang xử lý yêu cầu khác. Hãy chờ trước khi bắt đầu lượt thu thập kèm AI.")
    return True


def release(leased):
    if leased:
        service.LOCK.release()


def crawl_ai_running(manager):
    current = manager.snapshot().get("current") if manager else None
    return bool(current and (current.get("analysis_mode") == "ai" or current.get("crawler") == "browser_use")
                and current["status"] in {"running", "stopping"})


def _save(db, run, report, emit, overall_mode):
    saved = {key: value for key, value in report.items()
             if key != "pending_post_ids" or report["status"] != "running"}
    run.config["analysis"] = saved
    with db:
        db.execute("UPDATE crawl_runs SET config=? WHERE id=?", (json.dumps(run.config, ensure_ascii=False), run.id))
    emit(type="analysis", phase="analysis", analysis_mode=overall_mode,
         analysis={key: value for key, value in saved.items() if key != "pending_post_ids"},
         label=f"Phân tích AI: "
               f"{report['processed']}/{report['total']} bài · {report['failed']} lỗi")


async def _infer(post_id, model=None, profile_id=None, profile_revision=None,stage_plan=None):
    """Chờ yêu cầu đang gửi; JobManager kết thúc worker nếu quá hạn dừng."""
    overrides = {"model": model} if model is not None else {}
    selected={'profile_id':profile_id,'profile_revision':profile_revision} if profile_id is not None else {}
    if stage_plan is not None:selected['stage_plan']=stage_plan
    pending = asyncio.create_task(asyncio.to_thread(service.analyze, {"post_id": post_id, "automatic": True,**selected}, **overrides))
    stopped = False
    try:
        try:
            result = await asyncio.shield(pending)
        except asyncio.CancelledError:
            stopped = True
            result = await pending
        return result, None, stopped
    except (client.AIError, ValueError) as error:
        return None, error, stopped


async def analyze(db, run, mode, emit, *, model=None, profile_id=None,stage_plan=None):
    if mode in {None, "none"}:
        return
    if mode != "ai":
        raise ValueError("Chỉ hỗ trợ phân tích bằng AI.")
    await _analyze_method(db, run, "ai", emit, overall_mode="ai", model=model,profile_id=profile_id,stage_plan=stage_plan)


async def _analyze_method(db, run, mode, emit, *, overall_mode, model,profile_id=None,stage_plan=None):
    identities = [row[0] for row in db.execute(
        "SELECT DISTINCT post_id FROM post_hits WHERE run_id=? ORDER BY post_id", (run.id,))]
    if not identities:
        return
    report = {"mode": mode, "status": "running", "total": len(identities), "processed": 0,
              "succeeded": 0, "cached": 0, "skipped": 0, "failed": 0, "tokens": 0, "pending_post_ids": identities[:]}
    _save(db, run, report, emit, overall_mode)
    try:
        settings = config.load(profile_id) if profile_id is not None else config.load()
        if stage_plan:stages.checked(stage_plan)
        report["model"] = 'Theo cấu hình từng bước' if stage_plan else model or settings["model"]
        if profile_id is not None:report.update(profile_id=profile_id,profile_name=settings.get('profile_name'))
        for index, identity in enumerate(identities):
            if stage_plan is not None:result,error,stopped=await _infer(identity,model,profile_id,settings.get('profile_revision'),stage_plan)
            elif profile_id is not None:result,error,stopped=await _infer(identity, model,profile_id,settings.get('profile_revision'))
            else:result,error,stopped=await _infer(identity, model)
            if error:
                run.error(f"analysis:post:{identity}", error)
                if getattr(error, "code", "") in PAUSE_CODES:
                    report.update(status="paused", message=str(error))
                    if stopped:
                        raise asyncio.CancelledError()
                    break
                report["failed"] += 1
            else:
                report['skipped' if result.get('skipped') else "cached" if result["cached"] else "succeeded"] += 1
                report["tokens"] += 0 if result["cached"] else result["usage"].get("total_tokens", 0)
            report["processed"] += 1
            report["pending_post_ids"] = identities[index + 1:]
            _save(db, run, report, emit, overall_mode)
            if stopped:
                raise asyncio.CancelledError()
            if index + 1 < len(identities) and (error or not result["cached"]):
                await asyncio.sleep(INTERVAL)
        if report["status"] == "running":
            report["status"] = "partial" if report["failed"] else "completed"
    except asyncio.CancelledError:
        report["status"] = "cancelled"
        raise
    except client.AIError as error:
        report.update(status='paused' if error.code in PAUSE_CODES else 'partial',message=str(error))
        run.error('analysis',error)
    except Exception as error:
        message = f"Phân tích lỗi cục bộ ({type(error).__name__}); dữ liệu thu thập đã được lưu."
        report.update(status="partial", message=message)
        run.error("analysis", message)
    finally:
        _save(db, run, report, emit, overall_mode)
