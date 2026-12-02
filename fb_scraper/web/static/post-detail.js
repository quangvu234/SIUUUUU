import {el} from './shell.js';
import {renderPost, facebookLink} from './comments.js';
import {date, riskPill} from './workspace.js';

export function renderArticle(post, container) {
  container.replaceChildren();
  const author = el('div', 'article-author');
  author.append(el('span', 'avatar', (post.author || '?').slice(0, 1)), el('strong', '', post.author || 'Chưa rõ tác giả'));
  const badges = el('div', 'article-badges'); badges.append(riskPill(post.risk), el('span', 'muted', post.posted_raw || date(post.collected_at)));
  const tabs = el('div', 'article-tabs'); tabs.setAttribute('role', 'tablist'); tabs.setAttribute('aria-label', 'Chi tiết bài viết');
  const content = el('div', 'article-content'); content.setAttribute('role', 'tabpanel');
  const full = el('div'); renderPost(post, full);
  const body = el('div');
  for (const child of [...full.children]) if (!child.matches('.media-summary,.thread-heading,.comment,.unknown-comments')) body.append(child);
  const comments = el('div');
  for (const child of [...full.children]) if (child.matches('.thread-heading,.comment,.unknown-comments')) comments.append(child);
  const media = el('div'); for (const child of [...full.children]) media.append(child);
  if (!media.childElementCount) media.append(el('p', 'empty', 'Chưa có ảnh hoặc kết quả OCR cho bài này.'));
  const records = post.comment_records || post.top_comments || [];
  const views = [['Nội dung', body], [`Bình luận (${records.length})`, comments], ['Ảnh & OCR', media]];
  const prefix = `article-${post.id}`;
  function activate(index) {
    [...tabs.children].forEach((button, i) => { button.setAttribute('aria-selected', String(i === index)); button.tabIndex = i === index ? 0 : -1; });
    content.id = `${prefix}-panel`; content.setAttribute('aria-labelledby', `${prefix}-tab-${index}`); content.replaceChildren(views[index][1]);
  }
  views.forEach(([label], i) => {
    const button = el('button', '', label); button.type = 'button'; button.id = `${prefix}-tab-${i}`; button.setAttribute('role', 'tab'); button.setAttribute('aria-controls', `${prefix}-panel`);
    button.addEventListener('click', () => activate(i));
    button.addEventListener('keydown', event => { if (!['ArrowLeft','ArrowRight','Home','End'].includes(event.key)) return; event.preventDefault(); const next = event.key === 'Home' ? 0 : event.key === 'End' ? views.length - 1 : (i + (event.key === 'ArrowRight' ? 1 : -1) + views.length) % views.length; activate(next); tabs.children[next].focus(); }); tabs.append(button);
  });
  const footer = el('div', 'article-footer'); const original = facebookLink(post.url, 'Mở bài gốc', 'secondary-button'); if (original) footer.append(original);
  const analysis = el('a', 'primary-button', 'Xem phân tích'); analysis.href = `/analysis?post=${post.id}`; footer.append(analysis);
  container.append(author, badges, tabs, content, footer); activate(0);
}
