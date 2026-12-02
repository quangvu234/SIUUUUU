"""Điều khiển chế độ hiển thị và vùng cuộn bình luận, chỉ dùng thao tác đọc."""
import re

from fb_scraper.posts.comment_reader import EXTRACT_COMMENTS_JS
from fb_scraper.posts.labels import COMMENT_LABEL_JS

SORT_RE = re.compile(r"^(?:Phù hợp nhất|Liên quan nhất|Most relevant|Top comments|Mới nhất|Newest|Tất cả bình luận|All comments)$", re.I)
ALL_RE = re.compile(r"^\s*(?:Tất cả bình luận|All comments)\s*$", re.I)
UNAVAILABLE_RE = re.compile(r"Bạn hiện không xem được nội dung này|This content isn't available|This content is not available|Nội dung này hiện không có sẵn", re.I)
EMPTY_RE = re.compile(r"Chưa có bình luận|Chưa có ai bình luận|Hãy là người đầu tiên bình luận|No comments yet|Be the first to comment", re.I)

VISIBLE_JS = r"""node => Boolean(node.getClientRects().length) &&
  !node.closest('[aria-hidden="true"], [inert]') &&
  getComputedStyle(node).visibility !== 'hidden' && getComputedStyle(node).display !== 'none'"""

SCROLL_COMMENTS_JS = r"""() => {
  const visible = __VISIBLE__;
  const isComment = el => __COMMENT_LABEL__.test(el.getAttribute('aria-label') || '') && visible(el);
  const dialogs = [...document.querySelectorAll('[role="dialog"]')].filter(visible);
  const scope = dialogs.reverse().find(el => [...el.querySelectorAll('[role="article"][aria-label]')].some(isComment)) || document;
  const comments = [...scope.querySelectorAll('[role="article"][aria-label]')].filter(isComment);
  let node = comments.at(-1)?.parentElement;
  while (node && node !== document.body) {
    if (/(auto|scroll)/.test(getComputedStyle(node).overflowY) && node.scrollHeight > node.clientHeight + 1) {
      const before = node.scrollTop;
      // Bài dài có thể chiếm vài nghìn pixel: tới cuối vùng bình luận để kích hoạt tải tiếp.
      node.scrollTop = node.scrollHeight;
      node.dispatchEvent(new Event('scroll', {bubbles:true}));
      return node.scrollTop !== before;
    }
    node = node.parentElement;
  }
  window.scrollTo(0, document.documentElement.scrollHeight);
  return false;
}""".replace("__VISIBLE__", VISIBLE_JS).replace("__COMMENT_LABEL__", COMMENT_LABEL_JS)

READY_JS = r"""() => {
  const visible = __VISIBLE__;
  return [...document.querySelectorAll('[role="article"][aria-label]')]
    .some(el => __COMMENT_LABEL__.test(el.getAttribute('aria-label') || '') && visible(el));
}""".replace("__VISIBLE__", VISIBLE_JS).replace("__COMMENT_LABEL__", COMMENT_LABEL_JS)

MORE_JS = r"""previous => {
  const seen = new Set(previous);
  const rows = (__EXTRACT__)();
  return rows.some(row => {
    let id = row.id;
    try { id = atob(id).match(/^comment:\d+_(\d+)$/)?.[1] || id; } catch {}
    return id && !seen.has(id);
  });
}""".replace("__EXTRACT__", EXTRACT_COMMENTS_JS)


async def select_all_comments(page):
    """Chọn đúng mục lọc, không bấm các nút Bình luận/Trả lời/Gửi."""
    opened = False
    try:
        controls = page.get_by_role("button", name=SORT_RE)
        for index in range(await controls.count()):
            button = controls.nth(index)
            if not await button.is_visible():
                continue
            if ALL_RE.fullmatch((await button.inner_text()).strip()):
                return True
            await button.click(timeout=3000)
            opened = True
            options = page.get_by_role("menuitem").filter(has_text=re.compile(r"^\s*(?:Tất cả bình luận|All comments)", re.I))
            if await options.count():
                await options.first.click(timeout=3000)
                return True
            targets = page.get_by_text(ALL_RE)
            for target_index in range(await targets.count()):
                target = targets.nth(target_index)
                if await target.is_visible():
                    await target.click(timeout=3000)
                    return True
            break
    except Exception:
        pass  # Một số bài không có menu lọc; vẫn đọc được bình luận hiện có.
    if opened:
        try:
            await page.keyboard.press("Escape")
        except Exception:
            pass
    return False


async def wait_for_comments(page):
    try:
        await page.wait_for_function(READY_JS, timeout=4000, polling=250)
    except Exception:
        pass


async def wait_for_more(page, comments):
    try:
        await page.wait_for_function(MORE_JS, arg=[item["comment_id"] for item in comments if item["comment_id"]],
                                     timeout=1800, polling=250)
    except Exception:
        pass


async def page_status(page):
    try:
        text = await page.locator("body").inner_text(timeout=2000)
        if UNAVAILABLE_RE.search(text):
            return "post_unavailable"
        if EMPTY_RE.search(text):
            return "no_comments"
    except Exception:
        pass
    return None
