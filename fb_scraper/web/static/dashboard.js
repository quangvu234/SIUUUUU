import {$, api, el, fmt, iconEl, toast} from './shell.js';
import {initLayout} from './workspace.js';
import {kinds, localDay, ranking, risk, trend} from './dashboard-charts.js';

initLayout('dashboard');
const initial = new URLSearchParams(location.search);
let period = initial.get('period') || '7', origin = initial.get('origin') || '';
let from = initial.get('from') || '', to = initial.get('to') || '';
let report = null, request = 0, expanded = false;
const metricNames = {posts:'Bài viết',comments:'Bình luận',images:'Ảnh',ocr:'Ảnh đã xử lý OCR',high:'Rủi ro cao',
  medium:'Rủi ro trung bình',low:'Rủi ro thấp',pending:'Bài gắn cờ chờ duyệt',high_pending:'Rủi ro cao chờ duyệt',
  unassessed:'Bài chưa phân tích',incomplete:'Bài thiếu bình luận hoặc lỗi',runs:'Lượt thu thập',error_runs:'Lượt có lỗi',undated:'Bài thiếu ngày thu thập'};

function sourceName(r) {
  return r.origins.find(option => option.key === r.origin)?.name || r.origin || 'Mọi nguồn';
}
function query() {
  const params = new URLSearchParams({period});
  if (origin) params.set('origin',origin);
  if (period === 'custom') { params.set('from',from); params.set('to',to); }
  return params;
}
function chooseOrigin(key) { origin=key; load(); }
function toggleDates(open) {
  $('date-form').hidden = !open;
  $('custom-period').setAttribute('aria-expanded',String(open));
}
function renderMetrics(r) {
  const m = r.metrics, flagged = m.high+m.medium;
  const cards = [
    ['document','Bài viết',m.posts,fmt(m.unassessed)+' chưa phân tích','blue'],
    ['comment','Bình luận',m.comments,fmt(m.images)+' ảnh đã lưu','blue'],
    ['alert','Bài gắn cờ',flagged,fmt(m.high)+' cao · '+fmt(m.medium)+' trung bình','amber'],
    ['shield','Chờ duyệt',m.pending,fmt(m.high_pending)+' rủi ro cao','red']
  ];
  $('metrics').replaceChildren(...cards.map(([icon,title,value,note,tone],i)=>{
    const card=el('article','dash-metric'), header=el('header');
    header.append(el('h2','',title),iconEl(icon,'metric-icon '+tone));
    card.append(header,el('strong','metric-value',fmt(value)));
    const foot=el('div','metric-foot'); foot.append(el('span','',note));
    if (i===3) {
      const params = new URLSearchParams({period:r.from ? 'custom' : 'all'});
      if (r.from) { params.set('from',r.from); params.set('to',r.to); }
      if (r.origin) { params.set('origin',r.origin); params.set('sourceName',sourceName(r)); }
      const link=el('a','dash-link','Duyệt bài →'); link.href='/analysis/review?'+params; foot.append(link);
    }
    card.append(foot); return card;
  }));
}
function quality(m) {
  const metrics=[
    ['scan','Ảnh đã xử lý OCR',fmt(m.ocr)+' / '+fmt(m.images),'Đã đọc được chữ hoặc đã xử lý và không tìm thấy chữ'],
    ['document','Bài chưa phân tích',fmt(m.unassessed),'Chưa có đánh giá rủi ro'],
    ['comment','Bài thiếu bình luận hoặc lỗi',fmt(m.incomplete),'Chỉ tính các trạng thái thu được một phần, lỗi hoặc không truy cập được'],
    ['alert','Lượt thu thập có lỗi',fmt(m.error_runs)+' / '+fmt(m.runs),'Theo ngày bắt đầu lượt chạy và nguồn đang chọn']
  ];
  $('quality').replaceChildren();
  for (const [icon,name,value,hint] of metrics) {
    const term=el('dt'); term.title=hint; term.append(iconEl(icon),name);
    $('quality').append(term,el('dd','',value));
  }
}
function render(r) {
  const options=[new Option('Mọi nguồn','')];
  for (const item of r.origins) options.push(new Option((kinds[item.kind] || item.kind)+' · '+item.name,item.key));
  if (r.origin && !r.origins.some(item=>item.key===r.origin)) options.push(new Option('Nguồn đã chọn · '+r.origin,r.origin));
  $('origin').replaceChildren(...options); $('origin').value=r.origin;
  renderMetrics(r); trend(r); risk(r.metrics); quality(r.metrics);
  ranking(r.ranking,expanded,chooseOrigin);
  $('dash-state').textContent=(r.from ? localDay(r.from)+' – '+localDay(r.to) : 'Mọi thời điểm')+' · '+sourceName(r);
  $('report-updated').textContent='Cập nhật lúc '+new Date(r.updated).toLocaleString('vi-VN',{timeZone:'Asia/Ho_Chi_Minh'});
}
async function load() {
  const sequence=++request, params=query();
  report=null; expanded=false; $('report').hidden=true; $('export-report').disabled=true;
  $('dash-error').hidden=true; $('dash-state').textContent='Đang tải thống kê…';
  for (const button of document.querySelectorAll('[data-period]')) button.setAttribute('aria-pressed',String(button.dataset.period===period));
  try {
    const r=await api('/api/dashboard?'+params);
    if (sequence!==request) return;
    render(r); report=r; $('report').hidden=false; $('export-report').disabled=false;
    history.replaceState(null,'','/dashboard?'+params);
    if ($('date-form').hidden) { $('from-date').value=r.from; $('to-date').value=r.to; }
  } catch(error) {
    if (sequence!==request) return;
    $('dash-state').textContent=''; $('dash-error').textContent='Chưa tải được thống kê. '+error.message;
    $('dash-error').hidden=false;
  }
}
function csvField(value) {
  let text=String(value ?? '');
  if (/^\s*[=+@-]|^[\t\r\n]/.test(text)) text="'"+text;
  return '"'+text.replaceAll('"','""')+'"';
}
function exportReport() {
  if (!report) return;
  const r=report, m=r.metrics, rows=[['Nhóm','Chỉ tiêu','Giá trị','Gắn cờ'],
    ['Bộ lọc','Từ ngày',r.from || 'Mọi thời điểm'],['Bộ lọc','Đến ngày',r.to || 'Mọi thời điểm'],
    ['Bộ lọc','Nguồn',sourceName(r)],['Bộ lọc','Mã nguồn',r.origin],['Báo cáo','Thời điểm lấy số liệu',r.updated],
    ['Thống kê','Bài gắn cờ',m.high+m.medium],['Thống kê','Bài đã phân tích',m.high+m.medium+m.low]];
  for (const [key,name] of Object.entries(metricNames)) rows.push(['Thống kê',name,m[key]]);
  for (const b of r.timeline) rows.push(['Thời gian', b.from===b.to ? b.from : b.from+' – '+b.to,b.posts]);
  for (const item of r.ranking) rows.push([kinds[item.kind] || item.kind,item.name,item.posts,item.flagged]);
  const csv=rows.map(([a,b,c,d])=>[a,b,c,d].map(csvField).join(',')).join('\r\n');
  const url=URL.createObjectURL(new Blob(['\ufeff',csv],{type:'text/csv;charset=utf-8'}));
  const a=el('a'); a.href=url; a.download='dashboard-'+(r.from || 'tat-ca')+(r.to ? '_'+r.to : '')+'.csv';
  document.body.append(a); a.click(); a.remove(); setTimeout(()=>URL.revokeObjectURL(url),30000);
}
for (const button of document.querySelectorAll('[data-period]')) button.addEventListener('click',()=>{
  if (button.dataset.period==='custom') {
    toggleDates($('date-form').hidden); if (!$('date-form').hidden) $('from-date').focus(); return;
  }
  period=button.dataset.period; toggleDates(false); load();
});
$('date-form').addEventListener('submit',event=>{
  event.preventDefault();
  if ($('from-date').value>$('to-date').value) { toast('Ngày kết thúc phải từ ngày bắt đầu trở đi.'); return; }
  from=$('from-date').value; to=$('to-date').value; period='custom'; toggleDates(false); load();
});
$('origin').addEventListener('change',()=>chooseOrigin($('origin').value));
$('refresh').addEventListener('click',load); $('export-report').addEventListener('click',exportReport);
$('more-sources').addEventListener('click',()=>{ if (report) { expanded=!expanded; ranking(report.ranking,expanded,chooseOrigin); } });
load();
