"""Menu lọc, modal cuộn và DOM bình luận hiện tại trên Chrome headless."""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from playwright.async_api import async_playwright

from fb_scraper.browser.launcher import find_chrome
from fb_scraper.posts import comments
from fb_scraper.posts.comment_controls import SCROLL_COMMENTS_JS, select_all_comments
from fb_scraper.posts.comment_reader import EXTRACT_COMMENTS_JS
from tests.test_comment_dom import article


class CommentControlsTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        try:
            executable = find_chrome()
        except RuntimeError as error:
            self.skipTest(str(error))
        self.playwright = await async_playwright().start()
        self.addAsyncCleanup(self.playwright.stop)
        self.browser = await self.playwright.chromium.launch(executable_path=str(executable), headless=True)
        self.addAsyncCleanup(self.browser.close)
        self.page = await self.browser.new_page()
        self.addAsyncCleanup(self.page.close)

    async def test_selects_all_comments_with_description_and_does_not_send(self):
        await self.page.set_content('''<button onclick="document.querySelector('[role=menu]').hidden=false">Phù hợp nhất</button>
          <div role="menu" hidden><div role="menuitem" onclick="window.selected=true;this.parentElement.hidden=true">
          <span>Tất cả bình luận</span><p>Hiển thị cả nội dung có thể là spam.</p></div></div>
          <button onclick="window.sent=true">Đăng bình luận</button>''')
        self.assertTrue(await select_all_comments(self.page))
        self.assertTrue(await self.page.evaluate("window.selected"))
        self.assertIsNone(await self.page.evaluate("window.sent"))

    async def test_already_all_comments_does_not_toggle_menu(self):
        await self.page.set_content('<button onclick="window.clicked=true">All comments</button>')
        self.assertTrue(await select_all_comments(self.page))
        self.assertIsNone(await self.page.evaluate("window.clicked"))

    async def test_modal_reaches_bottom_of_long_post_and_triggers_loading(self):
        await self.page.set_content('<main aria-hidden="true">' + article('hidden', 'Background') + '</main>'
            '<div role="dialog"><div id="pane" style="height:220px;overflow-y:auto">'
            '<div style="height:3200px">Long post</div>' + article('1', 'First') + '</div></div>')
        await self.page.locator('#pane').evaluate('''el => el.addEventListener('scroll', () => {
          if (el.scrollTop + el.clientHeight >= el.scrollHeight - 2 && !window.loaded) {
            window.loaded=true;
            el.insertAdjacentHTML('beforeend', '<div role="article" aria-label="Comment by B"><div dir="auto">Loaded after scrolling</div></div>');
          }
        })''')
        await self.page.evaluate(SCROLL_COMMENTS_JS)
        self.assertTrue(await self.page.evaluate('window.loaded'))
        self.assertEqual(await self.page.evaluate('window.scrollY'), 0)
        records = await self.page.evaluate(EXTRACT_COMMENTS_JS)
        self.assertEqual([row['text'] for row in records], ['First', 'Loaded after scrolling'])

    async def test_hidden_duplicate_thread_is_not_read(self):
        await self.page.set_content('<div aria-hidden="true">' + article('1', 'Stale text') + '</div>'
            '<div style="display:none">' + article('2', 'Hidden') + '</div>' + article('1', 'Visible text'))
        records = await self.page.evaluate(EXTRACT_COMMENTS_JS)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]['text'], 'Visible text')

    async def test_collector_switches_ranking_before_extracting(self):
        await self.page.set_content('<main role="main"><button id="sort" onclick="document.querySelector(\'[role=menu]\').hidden=false">Most relevant</button>'
            '<div role="menu" hidden><div role="menuitem" id="all">All comments<p>Includes all visible comments</p></div></div>'
            '<section id="thread">' + article('1', 'First') + '</section></main>')
        await self.page.locator('#all').evaluate('''el => el.addEventListener('click', () => {
          document.querySelector('#sort').textContent='All comments'; el.parentElement.hidden=true;
          document.querySelector('#thread').insertAdjacentHTML('beforeend',
            '<div role="article" aria-label="Comment by B"><div dir="auto">Second</div><a href="https://www.facebook.com/page/posts/123?comment_id=2">1 giờ</a></div>');
        })''')
        with patch.object(self.page, 'goto', new=AsyncMock()), patch.object(comments, 'human_pause', new=AsyncMock()):
            result = await comments.scrape_top_comments(SimpleNamespace(new_page=AsyncMock(return_value=self.page)),
                                                        'https://www.facebook.com/page/posts/123', 2)
        self.assertEqual([row['text'] for row in result], ['First', 'Second'])

    async def test_missing_permalink_has_explicit_reason(self):
        context = SimpleNamespace(new_page=AsyncMock())
        result = await comments.scrape_top_comments(context, '', 10)
        self.assertEqual((result.status, result.reason), ('unavailable', 'missing_permalink'))
        context.new_page.assert_not_awaited()
