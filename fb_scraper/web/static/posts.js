import {$, api, el, fmt, toast} from './shell.js';
import {initLayout, pollState, date, riskPill} from './workspace.js';
import {renderArticle} from './post-detail.js';

export function initPosts({limit = 5, detail = 'dialog'} = {}) {
  let offset = 0, request = 0, selectionRequest = 0, selected = '', timer, initialized = false;
  const safeLoad = () => load().catch(error => toast(error.message));
  async function open(identity) {
    const sequence = ++selectionRequest;
    try {
      const post = await api(`/api/posts/${encodeURIComponent(identity)}`);
      if (sequence !== selectionRequest) return;
      selected = post.post_id; $('detail-title').textContent = 'Chi tiết bài viết'; renderArticle(post, $('post-detail'));
      document.querySelectorAll('.post-row').forEach(row => row.classList.toggle('selected', row.dataset.postId === selected));
      if (detail === 'dialog') { if (!$('post-dialog').open) $('post-dialog').showModal(); }
      else { $('article-pane').classList.add('mobile-open'); history.replaceState(null, '', `/posts?post=${encodeURIComponent(post.post_id)}`); if (innerWidth <= 800) $('close-pane').focus(); }
    } catch (error) { toast(error.message); }
  }
  async function load() {
    const sequence = ++request;
    const params = new URLSearchParams({q:$('search-posts').value.trim(), source:$('source-filter').value, level:$('level-filter').value, offset, limit});
    const data = await api(`/api/posts?${params}`); if (sequence !== request) return;
    if (offset && offset >= data.total) { offset = 0; return load(); }
    const source = $('source-filter'), value = source.value;
    source.replaceChildren(new Option('Mọi nguồn', ''), ...(data.sources || []).map(item => new Option(item.label || `Nguồn #${item.id}`, item.id))); source.value = value;
    $('result-count').textContent = fmt(data.total); const list = $('post-list'); list.replaceChildren();
    for (const post of data.items) {
      const row = el('button', `post-row ${selected === post.post_id ? 'selected' : ''}`); row.type = 'button'; row.dataset.postId = post.post_id;
      row.setAttribute('aria-label', `Xem bài viết của ${post.author || 'tác giả chưa rõ'}`);
      const cell = el('span', 'post-identity'); const text = el('span', 'post-copy');
      text.append(el('strong', '', post.author || 'Chưa rõ tác giả'), el('span', 'post-excerpt', post.text || '(Bài viết không có nội dung chữ)'), el('small', '', post.posted_raw || date(post.collected_at)));
      cell.append(el('span', 'avatar', (post.author || '?').slice(0,1)), text);
      const sourceName = post.source_label || post.source || 'Facebook'; const chip = el('span', 'source-chip', sourceName); chip.title = sourceName;
      row.append(cell, chip, riskPill(post.risk), el('span', 'post-comments', fmt(post.comments_collected ?? post.top_comments?.length ?? 0)));
      row.addEventListener('click', () => open(post.post_id)); list.append(row);
    }
    $('empty-results').hidden = data.total > 0; $('pagination').hidden = !data.total;
    $('empty-results').querySelector('h3').textContent = 'Không có bài viết phù hợp';
    $('page-label').textContent = `${data.total ? offset + 1 : 0}–${Math.min(offset + limit, data.total)} / ${fmt(data.total)} bài viết`;
    $('page-number').textContent = String(Math.floor(offset / limit) + 1);
    $('previous-page').disabled = offset === 0; $('next-page').disabled = offset + limit >= data.total;
    if (!initialized && detail === 'pane') {
      initialized = true; const id = new URLSearchParams(location.search).get('post');
      if (id) await open(id);
      else if (data.items[0] && innerWidth > 800) await open(data.items[0].post_id);
    }
  }
  $('search-posts').addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(() => { offset = 0; safeLoad(); }, 250); });
  for (const id of ['source-filter','level-filter']) $(id).addEventListener('change', () => { offset = 0; safeLoad(); });
  $('previous-page').addEventListener('click', () => { offset = Math.max(0, offset - limit); safeLoad(); });
  $('next-page').addEventListener('click', () => { offset += limit; safeLoad(); });
  if (detail === 'dialog') {
    $('close-dialog').addEventListener('click', () => $('post-dialog').close());
    $('post-dialog').addEventListener('click', event => { if (event.target !== $('post-dialog')) return; const box = event.target.getBoundingClientRect(); if (event.clientX < box.left || event.clientX > box.right || event.clientY < box.top || event.clientY > box.bottom) $('post-dialog').close(); });
  } else {
    const close = () => { ++selectionRequest; $('article-pane').classList.remove('mobile-open'); history.replaceState(null,'','/posts'); [...document.querySelectorAll('.post-row')].find(row=>row.dataset.postId===selected)?.focus(); };
    $('close-pane').addEventListener('click', close); addEventListener('keydown', event => { if (event.key === 'Escape') close(); });
  }
  return {load, open};
}
if (location.pathname === '/posts') {
  initLayout('posts'); const controller = initPosts({limit:6, detail:'pane'}); let fingerprint = '';
  pollState(async state => { const next = JSON.stringify([state.stats,state.current?.status]); if (next !== fingerprint) { await controller.load(); fingerprint = next; } });
}
