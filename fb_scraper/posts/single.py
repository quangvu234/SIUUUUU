"""Collect exactly the public post named by a permalink, excluding recommendations."""
from fb_scraper.common.page_actions import open_page, expand_see_more, human_pause
from fb_scraper.common.urls import canonical_post_url, make_post_id, is_login_url
from fb_scraper.posts.reader import EXTRACT_JS, REVEAL_LINKS_JS
from fb_scraper.posts.parser import parse_article
from fb_scraper.posts.pipeline import collect_source_posts


PUBLIC_VIDEO_JS = r"""wanted => {
  let found=null,visited=0;
  function walk(node,depth=0){
    if(found||!node||typeof node!=='object'||depth>45||visited++>200000)return;
    const story=String(node.id||'')===wanted&&node.creation_story;
    if(story){
      const scope=story.privacy_scope||{};
      const publicPost=/^(Public|Công khai)$/i.test(scope.label||scope.description||'');
      const attached=(story.attachments||[]).some(a=>String(a.media?.id||'')===wanted);
      if(publicPost&&attached){
        const author=story.actors?.[0]||{};
        found={public_post:true,text:story.message?.text||'',author:author.name||'',
          author_url:author.url||'',links:[{href:location.href,text:''}],imgs:[],
          videos:[],video_count:1,video_ids:[wanted],is_shared:Boolean(story.is_reshare)};
        return;
      }
    }
    for(const value of Object.values(node))if(typeof value==='object')walk(value,depth+1);
  }
  for(const script of document.querySelectorAll('script[type="application/json"]')){
    if(script.textContent.length>4000000)continue;
    try{walk(JSON.parse(script.textContent));}catch{}
    if(found)break;
  }
  return found;
}"""


async def collect(context, db, url, options, known, ocr):
    page=await context.new_page()
    source={'name':'post:'+url,'url':url,'public_only':True}
    async def observed():
        await open_page(page,url)
        await human_pause(2,3)
        if is_login_url(page.url):raise ValueError('Facebook yêu cầu đăng nhập/xác minh. Hãy xử lý trực tiếp trên Chrome.')
        actual=canonical_post_url(page.url)
        if not actual:raise ValueError('Facebook không mở được permalink của bài đã chọn.')
        expected=make_post_id(actual,'')
        requested=make_post_id(url,'')
        if not requested.startswith('share_') and expected!=requested:
            raise ValueError('Facebook chuyển sang bài khác; chưa thu thập URL đã chọn.')
        await expand_see_more(page)
        await page.evaluate(REVEAL_LINKS_JS)
        for raw in await page.evaluate(EXTRACT_JS):
            if not raw.get('public_post'):continue
            item=parse_article(raw,source['name'])
            if item and item['post_id']==expected:
                yield item
                return
        # Reels không luôn có khung article; chỉ đọc creation_story của đúng video,
        # có privacy_scope công khai và media đính kèm cùng ID.
        if '/reel/' in actual or '/videos/' in actual or '/watch' in actual:
            raw=await page.evaluate(PUBLIC_VIDEO_JS,expected)
            item=parse_article(raw,source['name']) if isinstance(raw,dict) else None
            if item and item['post_id']==expected:
                yield item
                return
        raise ValueError('Chưa đọc được đúng bài công khai tại URL này; không lấy bài được gợi ý thay thế.')
    try:
        return await collect_source_posts(page,context,db,source,options,known,ocr,post_iterator=observed())
    finally:
        await page.close()
