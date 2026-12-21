"""Xác minh nguồn công khai và đọc bài trên trang permalink trước khi lưu."""
import asyncio
import json
import re
from urllib.parse import urlparse

from fb_scraper.browser_use.extraction import public_marker, verify, ObservedPost, SNAPSHOT_JS
from fb_scraper.entities.reader import scrape_entity
from fb_scraper.common.urls import canonical_post_url, make_post_id
from fb_scraper.posts.parser import parse_article
from fb_scraper.posts.reader import EXTRACT_JS


class PublicUnavailable(ValueError):
    pass


class PublicContext:
    def __init__(self, context, source, public_group, emit):
        self.context, self.source, self.emit = context, source, emit
        self.groups = {source["url"].rstrip("/"): True} if public_group else {}

    async def validate(self, post, snapshot, *, observed_public=False, require_group_check=False):
        source_url = self.source["url"]
        group = re.match(r"^/groups/([\w.-]+)/(?:posts|permalink)/", urlparse(snapshot.get("url", "")).path)
        group_url = "https://www.facebook.com/groups/" + group[1] if group else None
        verified_group = bool(group_url and self.groups.get(group_url))
        if group_url and (require_group_check or not public_marker(snapshot)) and group_url not in self.groups:
            self.emit(type="browser_use", label="Browser Use: xác minh nhóm công khai (dùng lại cho các bài cùng nhóm)…")
            page = await self.context.new_page()
            try:
                entity = await asyncio.wait_for(scrape_entity(page, group_url, "group", minimal=True), timeout=25)
                self.groups[group_url] = entity.get("privacy") == "public" and entity.get("collection_status") not in {"login_required", "unavailable"}
            except TimeoutError:
                self.groups[group_url] = False
            finally:
                await page.close()
            verified_group = self.groups[group_url]
        if group_url and group_url in self.groups and not self.groups[group_url] and (require_group_check or not public_marker(snapshot)):
            raise PublicUnavailable("Chưa xác minh được nhóm công khai. Bỏ qua bài; tác giả ẩn danh không phải lý do loại.")
        return verify(post, snapshot, public_group=verified_group,
                      source_url=group_url if verified_group else source_url,
                      source_profile=self.source.get("public_only", False), observed_public=observed_public and not group_url)


async def from_page(page, public):
    snapshot = json.loads(await page.evaluate(SNAPSHOT_JS))
    actual = canonical_post_url(snapshot.get("url", ""))
    if not actual:
        return None
    candidates = []
    for raw in json.loads(await page.evaluate(EXTRACT_JS)):
        try:
            post = parse_article(raw, "browser_use")
        except (KeyError, TypeError, ValueError):
            continue
        if post and canonical_post_url(post.get("url", "")) == actual:
            candidates.append(post)
    if not candidates:
        return None
    post = max(candidates, key=lambda item: len(item.get("text", "")))
    fields = {key: value for key, value in post.items() if key in ObservedPost.model_fields}
    verified = await public.validate(fields, snapshot)
    # Các số liệu này được parser đọc từ DOM, không phải model dự đoán.
    for key in ("likes", "comments", "shares", "posted_at", "is_sponsored", "is_shared", "links", "_image_meta"):
        if key in post:
            verified[key] = post[key]
    verified["post_id"] = make_post_id(actual, verified["text"], verified.get("author", ""))
    if '_raw_observation' in post:
        verified['_raw_observation'] = post['_raw_observation']
    return verified
