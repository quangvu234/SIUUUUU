// Khởi tạo biểu mẫu cho từng trang cấu hình và chuẩn bị dữ liệu.
import {$, api, el, fmt, toast} from './shell.js';
import {day, empty, guard} from './analysis-review.js';
import {renderKeywords,initKeywordList,showKeyword} from './analysis-keywords.js';

const RULE_CATEGORIES = {JOB: 'Tuyển dụng', INVESTMENT: 'Đầu tư', COMMON: 'Chung', COMBO: 'Kết hợp'};
const KW_GROUPS = {JOB: 'Tuyển dụng', INVESTMENT: 'Đầu tư', OTHER: 'Khác'};
const SOURCE_TYPES = {profile: 'Cá nhân', page: 'Trang', group: 'Nhóm', dataset: 'Dataset', keyword: 'Từ khóa'};
const STATUS = {ok: 'Ổn định', error: 'Lỗi', pending: 'Đang chờ'};
const SETTING_KEYS = ['warning_context_factor', 'author_comment_factor', 'income_per_day_threshold', 'return_per_month_threshold'];
let refreshAll = () => {}, rules = [];

// ---------- Rule & ngưỡng ----------
export function fillSettings(s) {
  const form = $('settings-form');
  if (form) {
    form.medium.value = s.risk_thresholds.medium; form.high.value = s.risk_thresholds.high;
    for (const key of SETTING_KEYS) form[key].value = s[key];
    form.dispatchEvent(new Event('input'));
  }
}
function renderRules() {
  const query = $('rule-filter').value.trim().toLowerCase();
  const shown = rules.filter(r => !query || `${r.rule_id} ${r.name} ${r.description} ${r.group}`.toLowerCase().includes(query));
  $('rules-table').tBodies[0].replaceChildren(...shown.map(r => {
    const tr = el('tr'); const weight = el('input'); weight.type = 'number'; weight.min = 0; weight.max = 100; weight.value = r.weight; weight.setAttribute('aria-label', `Trọng số ${r.rule_id}`);
    weight.addEventListener('change', guard(async () => { await api('/api/analysis/rules', {rule_id: r.rule_id, weight: Number(weight.value)}); toast(`Đã đổi trọng số ${r.rule_id} và chấm lại.`); refreshAll(); }));
    const toggle = el('input'); toggle.type = 'checkbox'; toggle.checked = r.enabled; toggle.setAttribute('aria-label', `Bật ${r.rule_id}`);
    toggle.addEventListener('change', guard(async () => { await api('/api/analysis/rules', {rule_id: r.rule_id, enabled: toggle.checked}); toast(`${toggle.checked ? 'Đã bật' : 'Đã tắt'} ${r.rule_id} và chấm lại.`); refreshAll(); }));
    const name = el('td'); name.append(el('strong', '', r.name), el('div', 'muted', r.description));
    const cells = [el('td', 'mono', r.rule_id), name, el('td', '', RULE_CATEGORIES[r.category] || r.category), el('td', 'mono', r.group), el('td', 'num', r.priority), el('td', 'num'), el('td')];
    const check=el('label','md-check');check.append(toggle);
    cells[5].append(weight); cells[6].append(check); tr.append(...cells); return tr;
  }));
  if (!shown.length) { const tr = el('tr'); const td = el('td', 'empty', 'Không có rule phù hợp.'); td.colSpan = 7; tr.append(td); $('rules-table').tBodies[0].append(tr); }
}
export async function loadRules() {
  const data = await api('/api/analysis/rules'); fillSettings(data.settings); rules = data.rules; if ($('rules-table')) renderRules();
}

// ---------- Từ khóa, đề xuất, nguồn ----------
export async function loadKeywords() {
  const data = await api('/api/analysis/keywords');
  renderKeywords(data);
  $('suggestions')?.replaceChildren(...data.suggestions.map(s => {
    const row = el('div', 'suggestion'); row.append(el('strong', '', s.phrase), el('span', 'muted', `${s.support} bài · ${KW_GROUPS[s.category] || s.category}`));
    for (const [label, accept] of [['Chấp nhận', true], ['Bỏ qua', false]]) { const b = el('button', accept ? 'secondary-button' : 'text-button', label); b.type = 'button'; b.addEventListener('click', guard(async () => { await api('/api/analysis/suggestions', {id: s.id, accept}); toast(accept ? `Đã thêm “${s.phrase}”.` : 'Đã bỏ qua đề xuất.'); loadKeywords(); })); row.append(b); }
    return row;
  }));
  if ($('suggestions') && !data.suggestions.length) $('suggestions').append(empty('Chưa có đề xuất. Bấm “Đề xuất từ khóa” để bắt đầu.'));
}
export async function loadSources() {
  const data = await api('/api/analysis/sources'); const body = $('sources-table').tBodies[0];
  body.replaceChildren(...data.sources.map(s => {
    const tr = el('tr'); const toggle = el('input'); toggle.type = 'checkbox'; toggle.checked = !!s.monitor_enabled; toggle.disabled = s.source_type === 'dataset'; toggle.setAttribute('aria-label', `Theo dõi ${s.source_label}`);
    toggle.addEventListener('change', guard(async () => { await api('/api/analysis/sources', {id: s.id, enabled: toggle.checked}); loadSources(); }));
    const name = el('td'); name.append(el('div', '', s.source_label), el('div', 'muted mono', s.source_ref || ''));
    const status = el('td', `status-${s.collection_status || 'none'}`, STATUS[s.collection_status] || s.collection_status || '—'); if (s.last_error) status.title = s.last_error;
    const cells = [name, el('td', '', SOURCE_TYPES[s.source_type] || s.source_type), el('td', '', day(s.last_checked_at, true)), status, el('td', 'num', fmt(s.post_count)), el('td', 'num', fmt(s.flagged_count)), el('td')];
    const check=el('label','md-check');check.append(toggle);
    cells[6].append(check); tr.append(...cells); return tr;
  }));
  if (!data.sources.length) { const tr = el('tr'); const td = el('td', 'empty', 'Chưa có nguồn nào.'); td.colSpan = 7; tr.append(td); body.append(tr); }
}

// ---------- Nhập dữ liệu ----------
export async function loadImports() {
  const data = await api('/api/analysis/imports'); const body = $('imports-table').tBodies[0];
  body.replaceChildren(...data.batches.map(b => { const tr = el('tr'); [day(b.imported_at, true), b.file_name, (b.file_format || '').toUpperCase()].forEach(v => tr.append(el('td', '', v))); [b.total_rows, b.inserted, b.updated, b.duplicates, JSON.parse(b.errors || '[]').length].forEach(v => tr.append(el('td', 'num', fmt(v)))); return tr; }));
  if (!data.batches.length) { const tr = el('tr'); const td = el('td', 'empty', 'Chưa nhập dataset nào.'); td.colSpan = 8; tr.append(td); body.append(tr); }
}
function showFile() { const file = $('import-form').file.files[0]; $('file-name').textContent = file ? `${file.name} · ${(file.size / 1024 / 1024).toFixed(2)} MB` : 'Chọn tệp hoặc kéo thả vào đây'; }

function collectOptions(f) { return {max_posts: Number(f.max_posts.value), max_comments: Number(f.max_comments.value), ocr: f.ocr.checked, scam_filter: f.scam_filter.checked}; }

export function initConfig(onRefresh) {
  refreshAll = onRefresh;
  initKeywordList();
  $('rule-filter')?.addEventListener('input', renderRules);
  $('settings-form')?.addEventListener('submit', guard(async event => {
    event.preventDefault(); const form = event.target;
    await api('/api/analysis/settings', {key: 'risk_thresholds', value: {medium: Number(form.medium.value), high: Number(form.high.value)}});
    for (const key of SETTING_KEYS) await api('/api/analysis/settings', {key, value: Number(form[key].value)});
    toast('Đã lưu cấu hình và chấm lại.'); refreshAll();
  }));
  $('keyword-form')?.addEventListener('submit', guard(async event => { event.preventDefault(); const f = event.target; const r = await api('/api/analysis/keywords', {action: 'add', keyword: f.keyword.value, category: f.category.value}); toast(r.created ? 'Đã thêm từ khóa.' : 'Từ khóa đã có, đã bật lại.'); showKeyword(f.keyword.value); f.keyword.value = ''; await loadKeywords(); }));
  $('expand-form')?.addEventListener('submit', guard(async event => { event.preventDefault(); const f = event.target; const r = await api('/api/analysis/expand', {text: f.text.value, level: f.level.value}); await loadKeywords(); toast(r.suggestions.length ? `Có ${r.suggestions.length} đề xuất; duyệt bên dưới.` : 'Không tìm thấy cụm từ mới.'); }));
  $('collect-form')?.addEventListener('submit', guard(async event => { event.preventDefault(); const f = event.target; const r = await api('/api/analysis/collect', {target: 'keywords', category: f.category.value, recent_first: f.recent_first.checked, ...collectOptions(f)}); toast(`Đã bắt đầu thu thập ${r.sources} từ khóa.`); }));
  $('collect-monitored')?.addEventListener('click', guard(async () => { const options=$('monitor-options'); if (!options.reportValidity()) return; const r = await api('/api/analysis/collect', {target: 'monitored', ...collectOptions(options)}); toast(`Đã bắt đầu thu thập ${r.sources} nguồn theo dõi.`); }));
  $('source-form')?.addEventListener('submit', guard(async event => { event.preventDefault(); const f = event.target; await api('/api/analysis/sources', {action: 'add', url: f.url.value, kind: f.kind.value}); toast('Đã thêm nguồn và bật theo dõi.'); f.reset(); loadSources(); }));
  if (!$('import-form')) return;
  const zone = $('dropzone'); const input = $('import-form').file;
  input.addEventListener('change', showFile);
  ['dragenter', 'dragover'].forEach(name => zone.addEventListener(name, () => zone.classList.add('drag')));
  ['dragleave', 'drop'].forEach(name => zone.addEventListener(name, () => zone.classList.remove('drag')));
  $('import-form')?.addEventListener('submit', guard(async event => {
    event.preventDefault(); const f = event.target; const file = f.file.files[0]; if (!file) return;
    if (file.size > 20 * 1024 * 1024) throw new Error('Tệp lớn hơn 20 MB.');
    const buffer = new Uint8Array(await file.arrayBuffer()); let binary = '';
    for (let i = 0; i < buffer.length; i += 0x8000) binary += String.fromCharCode(...buffer.subarray(i, i + 0x8000));
    const button = f.querySelector('button[type=submit]'); button.disabled = true;
    try {
      const r = await api('/api/analysis/import', {file_name: file.name, data_base64: btoa(binary), dataset: f.dataset.value, format: f.format.value, table: f.table.value});
      const box = $('import-result'); box.hidden = false; box.replaceChildren(
        el('strong', '', `Dataset “${r.dataset}” (${r.format.toUpperCase()})`),
        el('div', '', `${fmt(r.total_rows)} dòng · thêm ${fmt(r.inserted)} · cập nhật ${fmt(r.updated)} · trùng ${fmt(r.duplicates)} · lỗi ${fmt(r.errors.length)} · cảnh báo ${fmt(r.warnings.length)}`),
        el('div', '', `Đã phân tích ${fmt(r.analysis.analyzed)} bài — Cao ${fmt(r.analysis.levels.HIGH)}, Trung bình ${fmt(r.analysis.levels.MEDIUM)}, Thấp ${fmt(r.analysis.levels.LOW)}`));
      const issues = [...r.errors.map(e => `Dòng ${e.row}: ${e.error}`), ...r.warnings.map(e => `Dòng ${e.row}: ${e.warning}`)];
      if (issues.length) box.append(el('pre', '', issues.join('\n')));
      toast('Đã nhập và phân tích dataset.'); f.reset(); showFile(); refreshAll();
    } finally { button.disabled = false; }
  }));
}
