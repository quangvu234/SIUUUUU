"""Chọn nguồn và đưa bài Browser Use vào cùng pipeline lưu/bình luận/ảnh/OCR."""
from fb_scraper.browser_use import runtime
from fb_scraper.entities.reader import scrape_entity
from fb_scraper.posts.collector import build_sources
from fb_scraper.posts.pipeline import collect_source_posts
from fb_scraper.storage import database as storage


async def collect(context, db, plan, options, known, ocr, model, max_steps, emit,*,profile_id=None):
    page = await context.new_page()
    fields = {}
    group = False
    try:
        if plan["kind"] == "keyword":
            source = build_sources([plan["value"]], options.recent_first)[0]
        else:
            entity = await scrape_entity(page, plan["value"], plan["kind"])
            if entity.get("collection_status") in {"login_required", "unavailable"}:
                raise RuntimeError("Chưa truy cập được nguồn Facebook. Hãy kiểm tra đăng nhập hoặc quyền truy cập.")
            group = plan["kind"] == "group"
            if group and entity.get("privacy") != "public":
                raise ValueError("Browser Use chỉ thu thập nhóm đã xác định là Công khai.")
            if plan.get("mode") == "page":
                entity["account_type"] = "page"
            source_id = storage.save_entity(db, plan["kind"], entity)
            source = {"url": entity["url"], "name": plan["kind"] + ":" + entity["entity_id"], "public_only": not group}
            fields = {"source_id": source_id, "source_ref": entity["url"], "source_label": entity.get("name"),
                      "source_type": "page" if plan.get("mode") == "page" else plan["kind"],
                      "entity_type": plan["kind"], "entity_id": entity["entity_id"]}
        stats = dict.fromkeys(("seen", "saved", "existing", "filtered"), 0)
        stats["filter_enabled"] = False

        async def accept(post):
            post["source"] = source["name"]
            async def one_post():
                yield post
            result = await collect_source_posts(page, context, db, source, options, known, ocr,
                                                post_fields=fields, post_iterator=one_post())
            for key in ("seen", "saved", "existing", "filtered"):
                stats[key] += result[key]

        selected={'profile_id':profile_id} if profile_id is not None else {}
        await runtime.run(source, options, model, max_steps, accept, emit, public_group=group, context=context, page=page,**selected)
        return stats
    finally:
        await page.close()
