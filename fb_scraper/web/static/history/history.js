import {$, api, el, fmt, toast} from './shell.js';
import {initLayout, pollState, statusPill, date} from './workspace.js';
import {analysisName} from './collection-options.js';

initLayout('history');
let runs = [], filtered = [], offset = 0, selected, state, fingerprint = '', request = 0;
const limit = 6;
selected=Number(new URLSearchParams(location.search).get('run'))||undefined;
function sources(run) {
  const config = run.config || {};
  if (Array.isArray(config.plan)) return config.plan.map(item => item.label || item.target || item.url || item.value || item.source || '').filter(Boolean).join(', ');
  return Array.isArray(config.sources) ? config.sources.join(', ') : config.sources || config.target || config.keyword || 'Thu thập trực tiếp';
}
function disclosure(label, value) { const node = el('details'); node.append(el('summary', '', label), el('pre', '', typeof value === 'string' ? value : JSON.stringify(value, null, 2))); return node; }
function show(run) {
  selected = run.id; document.querySelectorAll('#run-list tr').forEach(row => row.classList.toggle('selected', Number(row.dataset.id) === selected));
  const box = $('history-detail'); box.replaceChildren();
  const head = el('header', 'section-head'); head.append(el('h2', '', `Chi tiết lượt #${run.id}`), statusPill(run.status)); box.append(head);
  const grid = el('div', 'run-detail-grid'), facts = el('dl', 'run-facts');
  const options = run.config?.options || run.config || {};
  const crawler=run.config?.crawler==='browser_use'?'Browser Use · AI':'Playwright · DOM';
  const engine=el('p','muted','Công cụ thu thập: '+crawler+(run.config?.browser_use_model?' · Model: '+run.config.browser_use_model:''));box.append(engine);
  const reason = {completed:'Đã xử lý xong các nguồn',source_errors:'Có nguồn hoặc bước xử lý gặp lỗi',user_stop:'Người dùng yêu cầu dừng',cancelled:'Người dùng yêu cầu dừng',worker_failed:'Tiến trình thu thập gặp lỗi',interrupted:'Ứng dụng bị gián đoạn'}[run.stop_reason] || run.stop_reason || (run.finished_at ? 'Đã kết thúc' : 'Đang xử lý');
  for (const [key,value] of [['Nguồn',sources(run)],['Bắt đầu',date(run.started_at)],['Kết thúc',date(run.finished_at)],['Giới hạn',`${options.max_posts ?? '—'} bài / nguồn · ${options.all_comments ? 'Tất cả bình luận và phản hồi' : (options.max_comments ?? '—')+' bình luận / bài'}`],['Phân tích',analysisName(run.config?.analysis_mode||'none')],['Model AI',run.config?.ai_model||run.config?.analysis?.model||'—'],['Đọc chữ trong ảnh',options.ocr === undefined ? 'Không ghi nhận' : options.ocr ? 'Bật' : 'Tắt'],['Lý do kết thúc',reason]]) facts.append(el('dt','',key),el('dd','',value));
  const result = el('div', 'run-result'); result.append(el('h3','','Kết quả thu thập'));
  for (const [label,value] of [['Bài tìm thấy',run.posts_found],['Bài lưu mới',run.posts_saved],['Bài bị lọc',run.posts_filtered],['Bình luận lưu mới',run.comments_found],['Lỗi ghi nhận',run.errors]]) { const row = el('div','fact'); row.append(el('span','',label),el('strong','',fmt(value || 0))); result.append(row); }
  if (run.errors) result.append(el('p','run-error','Lượt chạy có lỗi. Mở chi tiết lỗi bên dưới để kiểm tra.'));
  grid.append(facts,result); box.append(grid,disclosure('Cấu hình của lượt chạy',run.config || {}));
  const analyze=el('a','secondary-button','Phân tích bài chưa có kết quả của lượt này');
  analyze.href='/analysis/ai?crawl_run_id='+run.id;box.append(analyze);
  if (run.error_details?.length) box.append(disclosure('Chi tiết lỗi',run.error_details));
  const logs = state?.current?.run_id === run.id ? state.current.logs : null;
  if (logs?.length) box.append(disclosure('Nhật ký phiên hiện tại',logs.join('\n')));
}
function render() {
  const q = $('search-runs').value.trim().toLocaleLowerCase('vi'), status = $('run-status').value, days = Number($('run-period').value);
  filtered = runs.filter(run => (!q || `${run.id} ${sources(run)}`.toLocaleLowerCase('vi').includes(q)) && (!status || run.status === status) && (!days || Date.now() - new Date(run.started_at).getTime() <= days * 86400000));
  if (offset >= filtered.length) offset = 0;
  const body = $('run-list'); body.replaceChildren();
  for (const run of filtered.slice(offset,offset+limit)) {
    const row = el('tr'); row.dataset.id = run.id; row.classList.toggle('selected',selected === run.id);
    const first = el('td'); const button = el('button','text-button',`#${run.id}`); button.type='button'; button.setAttribute('aria-label',`Xem chi tiết lượt ${run.id}`); button.addEventListener('click',()=>show(run)); first.append(button);
    const source = el('td','run-source',sources(run)); source.title = sources(run); const statusCell = el('td'); statusCell.append(statusPill(run.status));
    row.append(first,el('td','',date(run.started_at)),source,statusCell,el('td','num',fmt(run.posts_saved || 0)),el('td','num',fmt(run.comments_found || 0)),el('td','num',fmt(run.errors || 0)));
    row.addEventListener('click',()=>show(run)); body.append(row);
  }
  $('history-empty').hidden = Boolean(filtered.length);
  $('history-page').textContent = `${filtered.length ? offset+1 : 0}–${Math.min(offset+limit,filtered.length)} / ${filtered.length} lượt`;
  $('history-page-number').textContent = String(Math.floor(offset/limit)+1); $('history-prev').disabled = !offset; $('history-next').disabled = offset+limit >= filtered.length;
  if (!filtered.some(run=>run.id===selected)) selected = filtered[0]?.id;
  const run = filtered.find(item=>item.id===selected); if (run) show(run); else $('history-detail').replaceChildren(el('p','empty','Chọn một lượt chạy để xem chi tiết.'));
}
async function load() {
  const sequence = ++request; const data = await api('/api/analysis/runs?limit=1000'); if (sequence !== request) return; runs = data.runs;
  const summary = $('history-summary'); summary.replaceChildren();
  for (const [label,value] of [['lượt gần nhất',runs.length],['hoàn tất',runs.filter(run=>run.status==='completed').length],['có lỗi',runs.filter(run=>run.errors>0 || run.status==='failed').length],['bài lưu mới',runs.reduce((sum,run)=>sum+(run.posts_saved||0),0)]]) { const part = el('div'); part.append(el('strong','',fmt(value)),el('span','',label)); summary.append(part); }
  render();
}
const safeLoad = () => load().catch(error=>toast(error.message));
for (const id of ['search-runs','run-status','run-period']) $(id).addEventListener(id==='search-runs'?'input':'change',()=>{offset=0;render();});
$('history-prev').addEventListener('click',()=>{offset=Math.max(0,offset-limit);render();}); $('history-next').addEventListener('click',()=>{offset+=limit;render();});
$('refresh-history').addEventListener('click',safeLoad);
pollState(async value=>{state=value;const next=JSON.stringify([value.stats,value.current?.id,value.current?.status,value.current?.completed]);if(next!==fingerprint){await load();fingerprint=next;}});
