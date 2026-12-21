"""Đọc và xác minh dữ liệu Facebook từ feed, permalink và DOM đang hiển thị."""
import asyncio
import json
import re
import unicodedata
from urllib.parse import parse_qs, urlparse

from pydantic import BaseModel, ConfigDict, Field

from fb_scraper.common.urls import (
    FACEBOOK_HOSTS, canonical_entity_url, canonical_post_url, is_login_url, make_post_id,
)
from fb_scraper.posts.parser import INVISIBLE_RE, parse_article, find_post_link
from fb_scraper.posts.reader import EXTRACT_JS


ROOT_JS = """const visible=n=>Boolean(n&&n.getClientRects().length&&
  !n.closest('[hidden],[aria-hidden="true"],[inert]')&&
  !['hidden','collapse'].includes(getComputedStyle(n).visibility));
 const first=selector=>[...document.querySelectorAll(selector)].find(visible);
 const root=first('[role="dialog"]')||first('[role="main"],main')||document.body||document.documentElement;
"""


REVEAL_LINKS_JS = """() => {__ROOT__
  for(const a of root.querySelectorAll('a[href^="?"],a[href="#"]')){
    if(!visible(a))continue;
    a.dispatchEvent(new FocusEvent('focusin',{bubbles:true}));
    a.dispatchEvent(new MouseEvent('mouseover',{bubbles:true}));
  }return true;}""".replace("__ROOT__", ROOT_JS)

LINKS_JS = """() => {__ROOT__ return {url:location.href,links:[...root.querySelectorAll('a[href]')]
  .filter(visible).map(a=>({url:a.href,text:(a.innerText||a.getAttribute('aria-label')||'').slice(0,100)}))};}""".replace("__ROOT__", ROOT_JS)


class StallGuard:
    def __init__(self):
        self.signature, self.count = None, 0

    def repeated(self, data, captured):
        signature = (data.get("page_url"), tuple(item["url"] for item in data.get("posts", [])), captured)
        self.count = self.count + 1 if signature == self.signature else 1
        self.signature = signature
        return self.count >= 3


async def discover(page, captured):
    await page.evaluate(REVEAL_LINKS_JS)
    await asyncio.sleep(0.3)
    data = json.loads(await page.evaluate(LINKS_JS))
    if is_login_url(data.get("url", "")):
        raise ValueError("Facebook yêu cầu đăng nhập/xác minh. Hãy xử lý trong Chrome rồi thử lại.")
    found, seen = [], set(captured)
    for item in data.get("links", []):
        url = canonical_post_url(item.get("url", ""))
        if not url:
            continue
        key = make_post_id(url, "")
        if key not in seen:
            found.append({"url": url, "text": item.get("text", "")})
            seen.add(key)
        if len(found) >= 30:
            break
    return {"page_url": data.get("url"), "posts": found,
            "next": "Open an unseen URL from posts using navigate, then capture_post." if found else
                    "No unseen permalink visible. Scroll once, wait, then call list_post_links again. Do not repeat find_elements."}


SNAPSHOT_JS = """() => {__ROOT__
  const nodes=selector=>[...root.querySelectorAll(selector)].filter(visible);
  return {url:location.href,text:root.innerText,
  labels:nodes('[aria-label],[title]').flatMap(n=>[n.getAttribute('aria-label'),n.getAttribute('title')]).filter(Boolean),
  links:nodes('a[href]').map(a=>a.href),
  images:nodes('img').flatMap(i=>[i.currentSrc,i.src]).filter(Boolean)};}""".replace("__ROOT__", ROOT_JS)
EXPAND_JS = """() => {__ROOT__ let n=0;for(const b of root.querySelectorAll('[role="button"],button')){
  if(visible(b)&&/^(Xem thêm|See more)$/i.test(b.innerText.trim())){b.click();n++;}}return n;}""".replace("__ROOT__", ROOT_JS)


class ObservedPost(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    url: str = Field(min_length=10, max_length=3000)
    text: str = Field(default="", max_length=50000)
    author: str = Field(default="", max_length=300)
    author_url: str = Field(default="", max_length=2000)
    posted_raw: str | None = Field(default=None, max_length=200)
    images: list[str] = Field(default_factory=list, max_length=50)


def normalized(text):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", INVISIBLE_RE.sub('', text or ""))).strip()


def public_marker(snapshot):
    return any(re.fullmatch(r"(?:(?:Đã chia sẻ với|Shared with) )?(?:(?:Nhóm )?Công khai|Public(?: group)?)",
                           label.strip(), re.I) for label in snapshot.get("labels", []))


def verify(post, snapshot, *, public_group=False, source_url="", source_profile=False, observed_public=False):
    """Không chấp nhận caption viết lại, link suy đoán, ảnh ngoài trang, bài chưa rõ công khai."""
    post = ObservedPost.model_validate(post)
    url = canonical_post_url(post.url)
    actual = snapshot.get("url", "")
    if is_login_url(actual) or not url or url != canonical_post_url(actual):
        raise ValueError("Hãy mở đúng permalink của bài trước khi lưu; không lưu từ feed hoặc trang đăng nhập.")
    if public_group and (not source_url or not urlparse(url).path.startswith(urlparse(source_url).path.rstrip("/") + "/")):
        raise ValueError("Bài không thuộc nhóm công khai đang thu thập.")
    if source_profile:
        owner, target = urlparse(source_url), urlparse(url)
        same_owner = target.path.casefold().startswith(owner.path.rstrip("/").casefold() + "/")
        if owner.path == "/profile.php":
            identity = parse_qs(owner.query).get("id")
            same_owner = bool(identity and identity == parse_qs(target.query).get("id"))
        if not same_owner:
            raise ValueError("Permalink chưa xác minh được thuộc tài khoản/Trang đang thu thập.")
    if not public_group and not observed_public and not public_marker(snapshot):
        raise ValueError("Chưa xác minh được bài công khai. Bỏ qua bài này.")
    body = normalized(snapshot.get("text", ""))
    if normalized(post.text) not in body:
        raise ValueError("Nội dung không khớp nguyên văn trang đang mở. Không tóm tắt hoặc tự thêm chữ.")
    if post.author and normalized(post.author) not in body:
        raise ValueError("Tên tác giả không có trong trang đang mở.")
    if post.posted_raw and normalized(post.posted_raw) not in body:
        raise ValueError("Thời gian đăng không có trong trang đang mở; để trống nếu chưa đọc được.")
    # Chỉ dùng ảnh Facebook thực sự đã tải trong trang; không tải URL tùy ý do model đưa ra.
    visible = set(snapshot.get("images", []))
    images = list(dict.fromkeys(url for url in post.images if url in visible and _facebook_image(url)))
    if not normalized(post.text) and not images:
        raise ValueError("Bài chưa có nội dung hoặc ảnh đính kèm được xác minh.")
    value = post.model_dump()
    author = canonical_entity_url(post.author_url, "profile") if post.author_url else ""
    observed_authors = {canonical_entity_url(link, "profile") for link in snapshot.get("links", [])}
    value.update(url=url, post_id=make_post_id(url, post.text, post.author), images=images,
                 author_url=author if author in observed_authors else "")
    return value


def _facebook_image(url):
    parsed = urlparse(url)
    host = parsed.hostname or ""
    return parsed.scheme == "https" and any(host == suffix or host.endswith("." + suffix) for suffix in ("fbcdn.net", "fbsbx.com"))


CARDS_JS = EXTRACT_JS.replace('document.querySelectorAll(', 'root.querySelectorAll(').replace(
    'return findRoots().map(el =>', 'return findRoots().filter(visible).map(el =>').replace('() => {', '() => {' + ROOT_JS, 1)


class PageView:
    """Cùng định dạng evaluate JSON của SDK, dùng trên tab Playwright đang điều khiển."""
    def __init__(self, page):
        self.page = page

    async def evaluate(self, script):
        return json.dumps(await self.page.evaluate(script), ensure_ascii=False)


def same_source(actual, expected):
    left, right = urlparse(actual), urlparse(expected)
    return (left.hostname in FACEBOOK_HOSTS and right.hostname in FACEBOOK_HOSTS
            and left.path.rstrip('/').casefold() == right.path.rstrip('/').casefold()
            and all(parse_qs(left.query).get(key) == value for key, value in parse_qs(right.query).items() if key != 'filters'))


def observed_card(raw, source, page_url):
    if not same_source(page_url, source['url']):
        raise ValueError('Tab không còn ở nguồn đã chọn. Quay lại nguồn trước khi đọc card.')
    post = parse_article(raw, source.get('name', 'browser_use'))
    if not post:
        link = find_post_link(raw.get('links', []))
        images = [item.get('src', '') for item in raw.get('imgs', []) if item.get('w', 0) >= 200 and item.get('h', 0) >= 200]
        if link and images:
            url = canonical_post_url(link['href'])
            post = {'url': url, 'post_id': make_post_id(url, ''), 'text': raw.get('text', ''),
                    'author': raw.get('author', ''), 'author_url': raw.get('author_url', ''), 'images': images}
    if not post or not canonical_post_url(post.get('url', '')):
        return None
    links = [link.get('href', '') for link in raw.get('links', [])]
    if post['url'] not in {canonical_post_url(link) for link in links}:
        raise ValueError('Permalink không thuộc card đang quan sát.')
    labels = raw.get('labels', [])
    snapshot = {'url': post['url'], 'page_url': page_url, 'observed_in': 'feed_card',
                'text': '\n'.join([raw.get('stats_text', ''), raw.get('text', ''), raw.get('author', ''), *labels,
                                    *[link.get('text', '') for link in raw.get('links', [])]]),
                'labels': labels, 'links': links,
                'images': [image.get('src', '') for image in raw.get('imgs', [])]}
    fields = {key: value for key, value in post.items() if key in ObservedPost.model_fields}
    from copy import deepcopy
    post['_raw_observation'] = deepcopy(raw)
    return post, fields, snapshot


async def visible_cards(page, source):
    if not same_source(page.url, source['url']):
        raise ValueError('Hãy mở lại nguồn trước khi collect_visible_posts.')
    await page.evaluate(EXPAND_JS)
    await page.evaluate(REVEAL_LINKS_JS)
    await asyncio.sleep(.5)
    return await page.evaluate(CARDS_JS)
