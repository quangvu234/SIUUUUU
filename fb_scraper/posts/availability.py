"""Kiểm tra permalink tường minh; không suy ra bài bị gỡ chỉ vì vắng trong feed."""
from fb_scraper.common.page_actions import open_page
from fb_scraper.common.urls import canonical_post_url, is_login_url
from fb_scraper.storage.schema import now

UNAVAILABLE_JS = r"""() => /Bạn hiện không xem được nội dung này|This content isn't available|This content is not available|Nội dung này hiện không có sẵn/i.test(document.body.innerText)"""


async def check_posts(db, post_key=None):
    from fb_scraper.browser.connection import browser_context
    rows = db.execute("SELECT id,url FROM posts" + (" WHERE post_key=?" if post_key else "") + " ORDER BY id",
                      (post_key,) if post_key else ()).fetchall()
    results = []
    async with browser_context() as context:
        page = await context.new_page()
        try:
            for identity, url in rows:
                available, reason = None, "missing_permalink"
                target = canonical_post_url(url)
                if target:
                    try:
                        response = await open_page(page, target)
                        if is_login_url(page.url):
                            reason = "login_required"
                        elif response and response.status in {404, 410}:
                            available, reason = False, f"http_{response.status}"
                        elif await page.evaluate(UNAVAILABLE_JS):
                            available, reason = False, "unavailable_or_access_restricted"
                        elif response and response.status >= 400:
                            reason = f"http_{response.status}"
                        else:
                            from fb_scraper.posts.reader import EXTRACT_JS
                            from fb_scraper.posts.parser import parse_article
                            key = db.execute("SELECT post_key FROM posts WHERE id=?", (identity,)).fetchone()[0]
                            found = [parse_article(raw, "availability") for raw in await page.evaluate(EXTRACT_JS)]
                            if any(item and item["post_id"] == key for item in found):
                                available, reason = True, "observed"
                            else:
                                reason = "not_observed"  # thiếu DOM không chứng minh bài bị xóa
                    except Exception as error:
                        reason = "error:" + type(error).__name__
                with db:
                    db.execute("UPDATE posts SET is_available=?,availability_checked_at=?,availability_reason=? WHERE id=?",
                               (available, now(), reason, identity))
                results.append({"post_id": identity, "is_available": available, "reason": reason})
        finally:
            await page.close()
    return results
