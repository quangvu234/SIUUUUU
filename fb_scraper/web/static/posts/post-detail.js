import {el} from './shell.js';
import {renderPost, facebookLink} from './comments.js';
import {date, aiPill, analysisMethods} from './workspace.js';
import {aiPostPanel} from './ai-result.js';
import {postMediaPanel} from './media.js';

export function renderArticle(post, container, {includeAI=true, initialTab=null}={}) {
  container.articleTabsObserver?.disconnect();
  container.replaceChildren();
  const author = el('div', 'article-author');
  author.append(el('span', 'avatar', (post.author || '?').slice(0, 1)), el('strong', '', post.author || 'Chưa rõ tác giả'));
  const badges = el('div', 'article-badges');

  if(post.ai_assessment){
    const link=el('a','','Xem kết quả AI');link.href='/analysis/ai?selected='+post.id;
    badges.append(aiPill(post.ai_assessment),link);
  }
  badges.append(el('span', 'muted', post.posted_raw || date(post.collected_at)));
  const tabs = el('div', 'article-tabs'); tabs.setAttribute('role', 'tablist'); tabs.setAttribute('aria-label', 'Chi tiết bài viết');
  const methods=analysisMethods(post.analysis_methods);
  const content = el('div', 'article-content'); content.setAttribute('role', 'tabpanel');
  const full = el('div');
  const images=(post.media||[]).filter(item=>['image','gif'].includes(item.media_type));
  renderPost({...post,media:images}, full);
  const body = el('div');
  for (const child of [...full.children]) if (!child.matches('.thread-heading,.comment,.unknown-comments')) body.append(child);
  if((post.media||[]).some(item=>['audio','video'].includes(item.media_type)))body.append(postMediaPanel(post));
  const comments = el('div');
  for (const child of [...full.children]) if (child.matches('.thread-heading,.comment,.unknown-comments')) comments.append(child);
  const records = post.comment_records || post.top_comments || [];
  const views = [['Nội dung', body], [`Bình luận (${records.length})`, comments]];
  if(post.ai_assessment&&includeAI)views.push(['Phân tích AI',aiPostPanel(post.id)]);
  const prefix = `article-${post.id}`;
  function keepActiveTabVisible(){
    const button=tabs.querySelector('[aria-selected="true"]');if(!button)return;
    const box=button.getBoundingClientRect(),viewport=tabs.getBoundingClientRect();
    if(box.left<viewport.left)tabs.scrollLeft+=box.left-viewport.left-8;
    else if(box.right>viewport.right)tabs.scrollLeft+=box.right-viewport.right+8;
  }
  function activate(index) {
    [...tabs.children].forEach((button, i) => { button.setAttribute('aria-selected', String(i === index)); button.tabIndex = i === index ? 0 : -1; });
    content.id = `${prefix}-panel`; content.setAttribute('aria-labelledby', `${prefix}-tab-${index}`); content.replaceChildren(views[index][1]);
    methods.hidden=views[index][0]==='Phân tích AI';
    requestAnimationFrame(keepActiveTabVisible);
  }
  views.forEach(([label], i) => {
    const button = el('button', '', label); button.type = 'button'; button.id = `${prefix}-tab-${i}`; button.setAttribute('role', 'tab'); button.setAttribute('aria-controls', `${prefix}-panel`);
    button.addEventListener('click', () => activate(i));
    button.addEventListener('keydown', event => { if (!['ArrowLeft','ArrowRight','Home','End'].includes(event.key)) return; event.preventDefault(); const next = event.key === 'Home' ? 0 : event.key === 'End' ? views.length - 1 : (i + (event.key === 'ArrowRight' ? 1 : -1) + views.length) % views.length; activate(next); tabs.children[next].focus(); }); tabs.append(button);
  });
  const footer = el('div', 'article-footer'); const original = facebookLink(post.url, 'Mở bài gốc', 'secondary-button'); if (original) footer.append(original);
  const analysis = el('a', 'primary-button','Mở phân tích AI');
  analysis.href = `/analysis/ai?selected=${post.id}`; footer.append(analysis);
  container.append(author, methods, badges, tabs, content, footer);
  container.articleTabsObserver=new ResizeObserver(keepActiveTabVisible);container.articleTabsObserver.observe(tabs);
  activate(initialTab==='content'||!includeAI?0:post.ai_assessment?views.length-1:0);
}
