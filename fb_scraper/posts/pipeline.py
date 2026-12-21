"""Lưu bài trước, rồi bổ sung bình luận, ảnh và OCR."""
import asyncio
from pathlib import Path

from fb_scraper.common.comments import merge_comment_records, needs_comment_refresh
from fb_scraper.common.content import fuller_text
from fb_scraper.common.logs import get_logger
from fb_scraper.posts.comments import COMMENT_SCAN_VERSION, scrape_top_comments
from fb_scraper.posts.reader import iter_source_posts
from fb_scraper.posts.images import download_images
from fb_scraper.storage.database import known_ids, load_post, mark_comments_scanned, save_post
from fb_scraper.storage.crawl_store import ACTIVE_RUN, crawl_run, record_discovery, record_error
from fb_scraper.posts.quality import mark_comment_quality
from fb_scraper.storage.media_store import absolute_path, post_media_input, write_media
from fb_scraper.storage.entity_store import refresh_entities

log = get_logger(__name__)


async def read_images(context, post, ocr):
    """Tải ảnh (bản lớn khi bật OCR) và đọc chữ; kết quả ghi vào post["image_files"], post["ocr"]."""
    image_files = await download_images(context, post, full_size=bool(ocr))
    post["image_files"] = image_files
    if ocr and image_files:
        post["ocr"] = []
        for image_file in image_files:
            result = await asyncio.to_thread(ocr.read, image_file)
            post["ocr"].append(result)
            if result.get("status") == "error":
                record_error(post.get("post_id", "ocr"), result.get("error", "OCR failed"))
                print(f"  Không đọc được chữ trong ảnh {Path(image_file).name}: {result.get('error')}", flush=True)
            else:
                print(f"  OCR {Path(image_file).name}: {len(result.get('text', ''))} ký tự", flush=True)




async def read_comment_images(context, db, post_key, ocr):
    """Tải ảnh trong bình luận đã lưu và gắn OCR vào đúng media của bình luận."""
    saved = load_post(db, post_key)
    for comment in saved.get("comment_records", []):
        pictures = [item for item in comment.get("media", []) if item["media_type"] in {"image", "gif"} and item.get("media_url")]
        if not pictures:
            continue
        missing = any(not item.get("file_path") or not absolute_path(item["file_path"]).is_file() for item in pictures)
        pending = any(item.get("ocr_text") is None or item.get("metadata", {}).get("ocr_last_error") for item in pictures)
        if not missing and not (ocr and pending):
            continue
        attachment = {"post_id": f"comment-{comment['id']}", "images": [item["media_url"] for item in pictures],
                      "media": pictures}
        try:
            await read_images(context, attachment, ocr)
        except Exception as error:
            record_error(post_key, error)
            log.warning("Không bổ sung được ảnh bình luận %s", comment["id"], exc_info=True)
        finally:
            with db:
                write_media(db, post_media_input(attachment), comment_id=comment["id"])
                refresh_entities(db, saved["id"])


async def collect_source_posts(page, context, db, source, options, known_post_ids=None, ocr=None, post_fields=None, *, post_iterator=None):
    config = options.model_dump() if hasattr(options, "model_dump") else vars(options)
    own_run = ACTIVE_RUN.get() is None
    with crawl_run(db, {"entrypoint": "collector", "sources": [source], "options": config}) as run:
        result = await _collect_source_posts(page, context, db, source, options, known_post_ids, ocr, post_fields, post_iterator=post_iterator)
        if own_run:
            run.source_finished(source.get("name", source.get("url", "unknown")), not run.errors)
        return result


async def _collect_source_posts(page, context, db, source, options, known_post_ids=None, ocr=None, post_fields=None, *, post_iterator=None):
    """Thu thập và lưu bài của một nguồn; lưu nội dung trước, sau đó mới bổ sung bình luận, ảnh và OCR.

    options: CollectionOptions (max_posts, max_comments).
    known_post_ids: tập post_id đã có trong SQLite, được cập nhật khi lưu bài mới.
    post_fields: trường liên kết nguồn (entity_type, entity_id) gắn thêm vào bài.
    """
    if known_post_ids is None:
        known_post_ids = known_ids(db)

    saved_count = 0
    skipped_count = 0
    updated_count = 0
    seen_count = 0
    filtered_count = 0
    comment_limit = None if getattr(options, "all_comments", False) else options.max_comments
    async for post in post_iterator if post_iterator is not None else iter_source_posts(page, source, options.max_posts):
        seen_count += 1
        if post_fields:
            post.update(post_fields)

        post_id = post["post_id"]
        if post_id in known_post_ids:
            previous_post = load_post(db, post_id)
            from fb_scraper.storage.provenance import append_raw
            with db:
                append_raw(db, previous_post['id'], post)
            previous_post["is_available"] = True
            previous_post["availability_reason"] = "observed"
            source_changed = False
            # Đọc lại phải cập nhật tên và nội dung, kể cả bài đã có đủ bình luận.
            full_text = fuller_text(previous_post.get("text"), post.get("text"))
            if full_text != previous_post.get("text", ""):
                previous_post["text"] = full_text
                source_changed = True
            if post.get("author") and post["author"] != previous_post.get("author"):
                previous_post["author"] = post["author"]
                source_changed = True
            if post.get("url") and not previous_post.get("url"):
                previous_post["url"] = post["url"]
                source_changed = True

            if post_fields:
                for field, value in post_fields.items():
                    if previous_post.get(field) != value:
                        source_changed = True
                        break

            if source_changed:
                previous_post.update(post_fields or {})
            for field in ("likes", "comments", "shares", "posted_at", "posted_raw"):
                if post.get(field) not in (None, ""):
                    previous_post[field] = post[field]
            # last_seen_at/last_checked_at phải đổi cả khi bài và bình luận đã đầy đủ.
            excluded = {"top_comments", "media", "images", "image_files", "ocr", "source_record", "comment_records"}
            save_post(db, {field: value for field, value in previous_post.items() if field not in excluded})
            incoming_video=[item for item in post.get('media',[]) if item.get('media_type')=='video']
            if incoming_video:
                with db:write_media(db,incoming_video,post_id=previous_post['id'])
            record_discovery(db, source, post, "existing", seen_count)

            old_comments = previous_post["top_comments"]
            # Bài quét bằng cách đọc cũ (chưa lấy được reply) được quét lại dù đã đủ bình luận gốc.
            outdated_scan = previous_post.get("comment_scan_version", 0) < COMMENT_SCAN_VERSION
            if needs_comment_refresh(old_comments, comment_limit) or (comment_limit and outdated_scan):
                print(f"  Bổ sung bình luận cho bài đã có: {post_id}", flush=True)
                comment_url = post["url"]
                if not comment_url:
                    comment_url = previous_post["url"]

                try:
                    new_comments = await scrape_top_comments(context, comment_url, comment_limit)
                except Exception as error:
                    record_error(source.get("name", "unknown"), error)
                    log.warning("Không bổ sung được bình luận cho %s", post_id, exc_info=True)
                    new_comments = None
                if new_comments:
                    # Giữ các bản ghi cũ và quan hệ đã biết khi DOM chỉ tải một phần.
                    previous_post["top_comments"] = merge_comment_records(old_comments, new_comments)
                    if post["url"]:
                        previous_post["url"] = post["url"]

                    save_post(db, previous_post)
                    mark_comments_scanned(db, post_id, COMMENT_SCAN_VERSION)
                    updated_count += 1
                    comment_count = len(previous_post["top_comments"])
                    print(f"  Đã lưu {comment_count} bình luận vào SQLite", flush=True)
                if new_comments is not None:
                    mark_comment_quality(db, post_id, new_comments, comment_limit)
                if getattr(new_comments, "status", None) in {"error", "unavailable"}:
                    record_error(source.get("name", "unknown"), new_comments.reason)

            # Thu bù ảnh/OCR cho bài đã có khi lần trước thiếu hoặc chưa bật OCR.
            ocr_missing = not previous_post.get("ocr") or any(
                item.get("metadata", {}).get("ocr_last_error") or item.get("ocr_text") is None
                for item in previous_post.get("media", []) if item.get("media_type") in {"image", "gif"})
            pictures = [item for item in previous_post.get("media", []) if item.get("media_type") in {"image", "gif"}]
            missing_images = any(item.get("media_url") and (
                not item.get("file_path") or not absolute_path(item["file_path"]).is_file()) for item in pictures)
            new_images = set(post.get("images", [])) - set(previous_post.get("images", []))
            if missing_images or new_images or (ocr and ocr_missing):
                try:
                    if not post.get("images"):
                        post["images"] = previous_post.get("images", [])
                    await read_images(context, post, ocr)
                    save_post(db, post)
                except Exception as error:
                    record_error(source.get("name", "unknown"), error)
                    log.warning("Không bổ sung được ảnh/OCR cho %s", post_id, exc_info=True)

            await read_comment_images(context, db, post_id, ocr)
            skipped_count += 1
            continue

        # SQLite commit ngay: lỗi tải ảnh/OCR hoặc Ctrl+C về sau vẫn giữ nội dung này.
        save_post(db, post)
        record_discovery(db, source, post, "saved", seen_count)
        known_post_ids.add(post_id)
        saved_count += 1
        print(f"  Đã lưu {post_id} vào SQLite", flush=True)

        try:
            comments = await scrape_top_comments(context, post["url"], comment_limit)
            post["top_comments"] = comments

            if comments:
                save_post(db, post)
                mark_comments_scanned(db, post_id, COMMENT_SCAN_VERSION)
            mark_comment_quality(db, post_id, comments, comment_limit)
            if getattr(comments, "status", None) in {"error", "unavailable"}:
                record_error(source.get("name", "unknown"), comments.reason)
            if comment_limit is None or comment_limit > 0:
                print(f"  Đã lưu {len(comments)} bình luận cho {post_id}", flush=True)

        except Exception as error:
            record_error(source.get("name", "unknown"), error)
            log.warning("Bước bổ sung bình luận/ảnh/OCR lỗi cho bài %s", post_id, exc_info=True)
            print(f"  Bỏ qua bước bổ sung bị lỗi ({type(error).__name__}); nội dung bài đã lưu.")

        try:
            await read_images(context, post, ocr)
        except Exception as error:
            record_error(source.get("name", "unknown"), error)
            log.warning("Bước ảnh/OCR lỗi cho bài %s", post_id, exc_info=True)
        if post.get("media") or post.get("image_files") or post.get("ocr"):
            save_post(db, post)
        await read_comment_images(context, db, post_id, ocr)

    print(
        f"  Đã lưu mới: {saved_count}; bài đã có: {skipped_count}; "
        f"bài bổ sung bình luận: {updated_count}",
        flush=True,
    )
    # Thống kê để đo hiệu quả từ khóa/nguồn (worker ghi vào keywords.stats / sources).
    return {"seen": seen_count, "saved": saved_count, "existing": skipped_count,
            "filtered": filtered_count, "filter_enabled": False}
