// Khởi tạo biểu mẫu cho từng trang cấu hình và chuẩn bị dữ liệu.
import {$, api, el, fmt, toast} from './shell.js';
import {day, guard} from './analysis-ui.js';
import {renderKeywords,initKeywordList,showKeyword} from './analysis-keywords.js';

const SOURCE_TYPES = {profile: 'Cá nhân', page: 'Trang', group: 'Nhóm', dataset: 'Dataset', keyword: 'Từ khóa'};
const STATUS = {ok: 'Ổn định', error: 'Lỗi', pending: 'Đang chờ'};
let refreshAll = () => {};

export async function loadKeywords() {
  renderKeywords(await api('/api/analysis/keywords'));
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

function collectOptions(f) { return {max_posts: Number(f.max_posts.value), max_comments: f.all_comments.checked ? 0 : Number(f.max_comments.value), all_comments: f.all_comments.checked, ocr: f.ocr.checked, analysis_mode: 'none'}; }

export function initConfig(onRefresh) {
  refreshAll = onRefresh;
  initKeywordList();
  for(const id of ['collect-form','monitor-options']) {
    const form=$(id);if(!form?.all_comments)continue;
    const update=()=>{form.max_comments.disabled=form.all_comments.checked;form.max_comments.required=!form.all_comments.checked;};
    form.all_comments.addEventListener('change',update);update();
  }
  $('keyword-form')?.addEventListener('submit', guard(async event => { event.preventDefault(); const f = event.target; const r = await api('/api/analysis/keywords', {action: 'add', keyword: f.keyword.value, category: f.category.value}); toast(r.created ? 'Đã thêm từ khóa.' : 'Từ khóa đã có, đã bật lại.'); showKeyword(f.keyword.value); f.keyword.value = ''; await loadKeywords(); }));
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
        el('div', '', 'Đã lưu dữ liệu. Mở Phân tích AI để phân tích các bài vừa nhập.'));
      const issues = [...r.errors.map(e => `Dòng ${e.row}: ${e.error}`), ...r.warnings.map(e => `Dòng ${e.row}: ${e.warning}`)];
      if (issues.length) box.append(el('pre', '', issues.join('\n')));
      toast('Đã nhập dữ liệu.'); f.reset(); showFile(); refreshAll();
    } finally { button.disabled = false; }
  }));
}
