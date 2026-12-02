import {openReview} from './analysis-navigation.js';
// Tổng quan phân tích và các biểu đồ thống kê của module.
import {$, api, el, fmt} from './shell.js';
import {LEVELS, badge, empty, guard, openPost, scoreBox} from './analysis-review.js';
import {highlight, reviewPill} from './analysis-review.js';

const RULE_CATEGORIES = {JOB: 'Tuyển dụng', INVESTMENT: 'Đầu tư', COMMON: 'Chung', COMBO: 'Kết hợp'};
const SERIES = [['JOB', 'job', 'Tuyển dụng'], ['INVESTMENT', 'inv', 'Đầu tư'], ['OTHER', 'other', 'Khác']];
const SVG = 'http://www.w3.org/2000/svg';
let timelineDays = [];

function pct(part, whole) { return whole ? `${Math.round(part / whole * 100)}%` : '0%'; }
function goto(tab, filters) { openReview(filters); }

// ---------- Tổng quan ----------
export async function loadOverview() {
  const data = await api('/api/analysis/overview');
  const o = data.overview; const reviewed = o.analyzed - (o.reviews.PENDING || 0);
  $('nav-flagged').textContent = fmt(o.flagged);
  $('nav-flagged').hidden = !o.flagged;
  $('analysis-meta').textContent = o.analyzed ? 'Xem bằng chứng và duyệt các bài có dấu hiệu rủi ro.' : 'Thu thập hoặc nhập dữ liệu để bắt đầu phân tích.';
  renderKpis(o, reviewed);
  renderDistribution(o);
  renderBars($('rule-bars'), data.signals.rules.slice(0, 10), r => [`${r.rule_id}`, r.name], r => r.posts, r => r.flagged_posts,
    r => ({q: r.rule_id}), r => `${r.rule_id} · ${r.name} (${RULE_CATEGORIES[r.category] || r.category}): ${r.posts} bài, ${r.flagged_posts} gắn cờ`, 'Chưa có rule nào kích hoạt.');
  renderBars($('category-bars'), data.signals.categories, c => ['', c.label], c => c.posts, null,
    c => ({category: c.category}), c => `${c.label}: ${c.posts} bài`, 'Chưa có dữ liệu.');
  timelineDays = data.timeline.days.slice(-31); renderTimeline();
  $('phrases').replaceChildren(...(data.phrases.length ? data.phrases.map(p => {
    const chip = el('button', 'chip', p.phrase); chip.type = 'button'; chip.append(el('b', '', p.posts)); chip.title = `Xem ${p.posts} bài chứa “${p.phrase}”`;
    chip.addEventListener('click', () => goto('review', {q: p.phrase})); return chip;
  }) : [empty('Cần ít nhất 2 bài gắn cờ có chung cụm từ.')]));
  renderReused(data.reused);
  await loadPriority();
}
function kpi(label, value, sub, tone, filters, extra) {
  const card = el(filters ? 'button' : 'div', `kpi ${tone || ''}`); if (filters) { card.type = 'button'; card.addEventListener('click', () => goto('review', filters)); }
  const head = el('span', 'kpi-label'); if (tone) head.append(el('i')); head.append(label);
  card.append(head, el('strong', 'kpi-value', fmt(value)), el('span', 'kpi-sub', sub)); if (extra) card.append(extra); return card;
}
function renderKpis(o, reviewed) {
  $('kpis').replaceChildren(
    kpi('Đã phân tích', o.analyzed, 'Bài có kết quả đánh giá', '', {}),
    kpi('Bài gắn cờ', o.flagged, fmt(o.levels.HIGH)+' cao · '+fmt(o.levels.MEDIUM)+' trung bình', 'high', {level:'FLAGGED'}),
    kpi('Chờ duyệt', o.flagged_pending, 'Bài gắn cờ cần kiểm tra', 'pending', {level:'FLAGGED',review:'PENDING'}),
    kpi('Đã duyệt', reviewed, 'Đã lưu kết quả kiểm tra', 'low', {review:'REVIEWED'}));
}
function renderDistribution(o) {
  const legend = el('div', 'distribution-rows');
  for (const key of ['HIGH', 'MEDIUM', 'LOW']) {
    const value = o.levels[key]; const cls = `bg-${key.toLowerCase()}`;
    const item = el('button', 'distribution-row'); item.type = 'button'; const label = el('span'); label.append(el('i', `dot ${cls}`), LEVELS[key]);
    const track = el('span', 'distribution-track'); const fill = el('i', key.toLowerCase()); fill.style.width = pct(value,o.analyzed); track.append(fill);
    item.append(label,track,el('strong', '', `${fmt(value)} · ${pct(value,o.analyzed)}`)); item.addEventListener('click', () => goto('review', {level: key})); legend.append(item);
  }
  const reviews = o.reviews || {};
  const facts = [['Xác nhận lừa đảo', reviews.CONFIRMED_SCAM || 0], ['Báo nhầm', reviews.FALSE_POSITIVE || 0], ['Cần thêm thông tin', reviews.NEEDS_INFO || 0],
    ['Bài cảnh báo / tin tức', o.warning_posts], ['Trùng nội dung', o.exact_duplicates], ['Ảnh đã lưu', o.images]];
  const grid = el('div', 'facts-grid');
  for (const [label, value] of facts) { const row = el('div', 'fact'); row.append(el('span', '', label), el('strong', '', fmt(value))); grid.append(row); }
  const more = el('details','distribution-details'); more.append(el('summary','','Kết quả duyệt & dữ liệu'),grid);
  $('distribution').replaceChildren(legend, more);
}
let selectedPriority, previewRequest = 0;
async function previewPost(id) {
  const sequence = ++previewRequest; const p = await api(`/api/analysis/posts/${id}`); if (sequence !== previewRequest) return;
  selectedPriority = id; document.querySelectorAll('.priority-item').forEach(row => row.classList.toggle('selected', Number(row.dataset.id) === Number(id)));
  const box = $('overview-evidence'), head = el('header','card-head');
  const title = el('div'); title.append(el('p','preview-eyebrow','BÀI ĐANG XEM'),el('h2','',p.author || p.source_label || `Bài #${id}`),el('p','card-sub',p.category_label));
  const risk = el('div','risk-head'); risk.append(scoreBox(p),badge(p.risk_level),reviewPill(p.review_status)); head.append(title,risk);
  const excerpt = el('div','preview-excerpt');
  excerpt.append(el('p','preview',p.content || p.preview || '(Bài viết không có nội dung chữ)'));
  const evidence = el('div','table-wrap'); const table = el('table','evidence-preview-table');
  const tableHead = el('thead'), labels = el('tr'); for (const label of ['Dấu hiệu','Bằng chứng','Điểm']) labels.append(el('th','',label)); tableHead.append(labels); const body = el('tbody');
  for (const match of p.evidence.slice(0,3)) {
    const row = el('tr'), quote = el('td'); const first = match.evidence[0];
    const text = el('blockquote'); if (first) text.append(highlight(first.text,first.terms || [])); else text.textContent = match.reason;
    quote.append(text); row.append(el('td','',`${match.rule_id} · ${match.name}`),quote,el('td','',match.counted ? `+${match.points}` : 'Không cộng')); body.append(row);
  }
  table.append(tableHead,body); evidence.append(p.evidence.length ? table : empty('Không có rule nào kích hoạt.'));
  const actions = el('div','evidence-actions'); actions.append(el('span','muted',fmt(p.evidence.length)+' dấu hiệu được ghi nhận'));
  const detail = el('button','primary-button','Duyệt bài & xem đầy đủ'); detail.type='button'; detail.addEventListener('click',guard(()=>openPost(id))); actions.append(detail);
  box.replaceChildren(head,excerpt,evidence,actions);
}
async function loadPriority() {
  const data = await api('/api/analysis/posts?level=FLAGGED&review=PENDING&limit=5');
  $('priority').replaceChildren(...(data.items.length ? data.items.map(item => {
    const row = el('button', 'priority-item'); row.type = 'button'; row.dataset.id = item.post_id; const body = el('span', 'priority-body');
    const head = el('span', 'risk-head'); head.append(el('strong','',item.author || item.source_label || 'Chưa rõ tác giả'));
    body.append(head, el('span', 'preview', item.preview || '(Không có nội dung chữ)'),el('span','priority-caption',LEVELS[item.risk_level]+' · '+item.category_label));
    row.append(scoreBox(item), body); row.addEventListener('click', guard(() => previewPost(item.post_id))); return row;
  }) : [empty('Không còn bài gắn cờ nào chờ duyệt.')]));
  const fallback = data.items.length ? data : await api('/api/analysis/posts?limit=1');
  const selected = fallback.items.find(item=>item.post_id===selectedPriority) || fallback.items[0];
  if (selected) await previewPost(selected.post_id); else $('overview-evidence').replaceChildren(empty('Chưa có bài viết được phân tích.'));
}
function renderBars(box, items, label, value, strong, filters, title, emptyText) {
  const max = Math.max(1, ...items.map(value));
  box.replaceChildren(...(items.length ? items.map(item => {
    const row = el('button', 'bar-row'); row.type = 'button'; row.title = title(item);
    const [code, text] = label(item); const name = el('span', 'bar-label'); if (code) name.append(el('b', '', code)); name.append(text);
    const total = value(item); const flagged = strong ? strong(item) : total; const track = el('span', 'bar-track');
    if (flagged) { const part = el('span', 'bar-strong'); part.style.width = `${flagged / max * 100}%`; track.append(part); }
    if (total - flagged) { const rest = el('span', 'bar-soft'); rest.style.width = `${(total - flagged) / max * 100}%`; track.append(rest); }
    const number = el('span', 'bar-value', `${fmt(total)} bài`); if (strong) number.append(el('small', '', ` · ${fmt(flagged)} cờ`));
    row.append(name, track, number); row.addEventListener('click', () => goto('review', filters(item))); return row;
  }) : [empty(emptyText)]));
}
function renderReused(reused) {
  const table = el('table'); const body = el('tbody');
  for (const [field, label] of [['domains', 'Tên miền'], ['phones', 'SĐT'], ['urls', 'Liên kết']]) {
    for (const item of (reused[field] || []).slice(0, 6)) {
      const tr = el('tr'); const value = el('td'); value.append(el('span', 'tag', label), ' ', el('code', '', item.value));
      const posts = el('td', 'post-links'); for (const id of item.post_ids.slice(0, 6)) { const b = el('button', 'link-button', `#${id}`); b.type = 'button'; b.addEventListener('click', guard(() => openPost(id))); posts.append(b); }
      tr.append(value, el('td', 'num', `${item.posts} bài`), posts); body.append(tr);
    }
  }
  table.append(body); const wrap = el('div', 'table-wrap'); wrap.append(table);
  $('reused').replaceChildren(body.childElementCount ? wrap : empty('Không có liên kết hoặc SĐT nào xuất hiện ở nhiều bài.'));
}

// Biểu đồ cột theo ngày: cột xám = tổng số bài, cột chồng bên cạnh = bài gắn cờ theo nhóm. Một trục y.
function svg(tag, attrs) { const node = document.createElementNS(SVG, tag); for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v); return node; }
// Trục y chia 4 nấc nguyên, mỗi nấc là 1/2/5 × 10^k để nhãn dễ đọc.
function niceMax(value) {
  const raw = Math.max(1, value / 4); const power = Math.pow(10, Math.floor(Math.log10(raw)));
  const step = [1, 2, 5, 10].map(m => m * power).find(s => s >= raw); return Math.max(4, step * 4);
}
export function renderTimeline() {
  $('timeline-legend').replaceChildren(...[['total', 'Tổng số bài'], ...SERIES.map(([, cls, label]) => [cls, `Gắn cờ: ${label.toLowerCase()}`])].map(([cls, label]) => { const s = el('span'); s.append(el('i', `sw sw-${cls}`), label); return s; }));
  const box = $('timeline'); const days = timelineDays;
  if (!days.length) { box.replaceChildren(empty('Chưa có dữ liệu theo ngày.')); return; }
  const width = box.clientWidth || 600, height = box.clientHeight || 240, left = 34, bottom = 24, top = 6;
  const max = niceMax(Math.max(1, ...days.map(d => Math.max(d.collected, d.posted, d.flagged))));
  const plotH = height - bottom - top, slot = (width - left) / days.length;
  const barW = Math.max(3, Math.min(18, (slot - 8) / 2));
  const y = v => top + plotH - v / max * plotH;
  const root = svg('svg', {viewBox: `0 0 ${width} ${height}`, 'aria-hidden': 'true'});
  for (let i = 0; i <= 4; i++) { const v = max / 4 * i; root.append(svg('line', {class: 'grid', x1: left, x2: width, y1: y(v), y2: y(v)})); const t = svg('text', {class: 'axis', x: left - 8, y: y(v) + 4, 'text-anchor': 'end'}); t.textContent = Number.isInteger(v) ? v : v.toFixed(1); root.append(t); }
  const every = Math.ceil(days.length / Math.max(1, Math.floor((width - left) / 54)));
  const tip = $('chart-tip');
  days.forEach((d, i) => {
    const cx = left + slot * i + slot / 2; const total = Math.max(d.collected, d.posted);
    // Vẽ cột theo pixel: đáy cố định ở trục, đầu cột bo 3px; các đoạn chồng cách nhau 2px.
    const bar = (x, basePx, h, cls, roundTop) => {
      if (h <= 0.5) return; const y0 = top + plotH - basePx, y1 = y0 - h, r = roundTop ? Math.min(3, barW / 2, h) : 0;
      root.append(svg('path', {class: cls, d: `M${x},${y0} V${y1 + r} Q${x},${y1} ${x + r},${y1} H${x + barW - r} Q${x + barW},${y1} ${x + barW},${y1 + r} V${y0} Z`}));
    };
    bar(cx - barW - 1, 0, total / max * plotH, 'total', true);
    const parts = SERIES.filter(([key]) => d[key]); let basePx = 0;
    parts.forEach(([key, cls], index) => { const h = d[key] / max * plotH, gap = index ? 2 : 0; bar(cx + 1, basePx + gap, h - gap, cls, index === parts.length - 1); basePx += h; });
    if (i % every === 0) { const t = svg('text', {class: 'axis', x: cx, y: height - 6, 'text-anchor': 'middle'}); const [yy, mm, dd] = d.day.split('-'); t.textContent = `${dd}/${mm}`; t.dataset.year = yy; root.append(t); }
    const hit = svg('rect', {class: 'hit', x: left + slot * i, y: top, width: slot, height: plotH, rx: 4});
    hit.addEventListener('mousemove', event => {
      const [yy, mm, dd] = d.day.split('-'); tip.replaceChildren(el('strong', '', `${dd}/${mm}/${yy}`));
      for (const [cls, label, value] of [['total', 'Tổng số bài', total], ...SERIES.map(([key, c, l]) => [c, `Gắn cờ: ${l.toLowerCase()}`, d[key]])]) { const row = el('div', 'tip-row'); const name = el('span'); name.append(el('i', `sw sw-${cls}`), label); row.append(name, el('b', '', fmt(value))); tip.append(row); }
      tip.hidden = false; const x = Math.min(event.clientX + 14, innerWidth - tip.offsetWidth - 8); tip.style.left = `${x}px`; tip.style.top = `${event.clientY + 14}px`;
    });
    hit.addEventListener('mouseleave', () => { tip.hidden = true; });
    root.append(hit);
  });
  box.replaceChildren(root);
}

