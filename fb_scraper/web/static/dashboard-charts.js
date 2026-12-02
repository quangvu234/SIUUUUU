import {$, el, fmt} from './shell.js';

export const kinds = {keyword:'Từ khóa', profile:'Cá nhân', group:'Nhóm', page:'Trang', dataset:'Bộ dữ liệu'};
export const localDay = iso => iso.split('-').reverse().join('/');
const shortDay = iso => localDay(iso).slice(0, 5);
const rangeText = b => b.from === b.to ? localDay(b.from) : localDay(b.from) + ' – ' + localDay(b.to);

export function trend(report) {
  const data = report.timeline;
  const unit = {day:'ngày', week:'7 ngày', month:'tháng', year:'năm'}[report.unit];
  $('trend-caption').textContent = 'Số bài thu thập lần đầu theo ' + unit;
  const box = $('trend'); box.replaceChildren();
  const total = report.metrics.posts - report.metrics.undated;
  document.querySelector('.trend-details').hidden = !data.length;
  if (!total) {
    box.append(el('p','dash-empty', report.metrics.undated ? 'Các bài trong kỳ thiếu ngày thu thập.' : 'Chưa có bài viết trong khoảng đã chọn.'));
  } else {
    const peak = Math.max(...data.map(b => b.posts));
    const minimum = Math.ceil(peak / 4);
    const order = 10 ** Math.floor(Math.log10(minimum));
    const step = order * [1,2,5,10].find(n => n * order >= minimum);
    const count = Math.ceil(peak / step);
    const max = step * count;
    const plot = el('div','trend-plot'), axis = el('div','trend-axis'), bars = el('div','trend-bars');
    const labels = el('div','trend-labels');
    labels.classList.toggle('dense', data.length > 8);
    axis.setAttribute('aria-hidden','true');
    labels.setAttribute('aria-hidden','true');
    const detail = el('p','trend-selection','Chọn một cột để xem số bài thu thập.');
    detail.setAttribute('role','status');
    for (let n=count; n>=0; n--) axis.append(el('span','',fmt(n*step)));
    bars.style.setProperty('--grid-step', (100 / count) + '%');
    data.forEach((bucket, i) => {
      const slot = el('button','trend-slot'), bar = el('i',bucket.posts === peak ? 'peak' : '');
      slot.type = 'button';
      slot.title = rangeText(bucket) + ' · ' + fmt(bucket.posts) + ' bài';
      slot.setAttribute('aria-label',slot.title);
      slot.setAttribute('aria-pressed','false');
      slot.addEventListener('click',()=>{
        for (const button of bars.children) button.setAttribute('aria-pressed',String(button===slot));
        detail.textContent=slot.title;
      });
      bar.style.height = (bucket.posts / max * 100) + '%';
      slot.append(bar); bars.append(slot);
      const mark = data.length <= 8 || i === 0 || i === data.length-1 || (i % Math.ceil(data.length/5) === 0 && data.length-1-i >= Math.ceil(data.length/8));
      const label = report.unit === 'year' ? bucket.from.slice(0,4) : report.unit === 'month' ? bucket.from.slice(5,7) + '/' + bucket.from.slice(2,4) : shortDay(bucket.from);
      labels.append(el('span','',mark ? label : ''));
    });
    plot.append(axis,bars,labels); box.append(plot,detail);
  }
  const list = el('dl','trend-values');
  for (const b of data) list.append(el('dt','',rangeText(b)), el('dd','',fmt(b.posts)));
  $('trend-values').replaceChildren(list);
  if (report.metrics.undated) box.append(el('p','dash-note',fmt(report.metrics.undated) + ' bài thiếu ngày thu thập.'));
}

export function risk(m) {
  const total = m.high+m.medium+m.low;
  const wrap = el('div','risk-layout'), ring = el('div','dash-donut'), center = el('div','donut-center');
  center.append(el('strong','',fmt(total)),el('span','','Đã phân tích')); ring.append(center);
  const legend = el('dl','risk-legend');
  let end = 0;
  const arcs = [];
  for (const [key,label] of [['high','Cao'],['medium','Trung bình'],['low','Thấp']]) {
    const part = total ? 100*m[key]/total : 0;
    if (part) arcs.push('var(--slice-' + key + ') ' + end + '% ' + (end+part) + '%');
    end += part;
    const term = el('dt'); term.append(el('i','dot dot-'+key),label);
    const value = el('dd'); value.append(el('b','',fmt(m[key])),el('small','',total ? Math.round(part)+'%' : '—'));
    legend.append(term,value);
  }
  if (arcs.length) ring.style.background = 'conic-gradient('+arcs.join(',')+')';
  wrap.append(ring,legend); $('risk-chart').replaceChildren(wrap);
  $('risk-note').textContent = fmt(m.unassessed) + ' bài chưa phân tích.';
}

export function ranking(rows, expanded, select) {
  const box = $('ranking'), more = $('more-sources'); box.replaceChildren(); more.hidden = rows.length<=5;
  more.textContent = expanded ? 'Thu gọn' : 'Xem tất cả ' + fmt(rows.length) + ' nguồn và từ khóa';
  more.setAttribute('aria-expanded',String(expanded));
  if (!rows.length) { box.append(el('p','dash-empty','Chưa có nguồn có bài viết trong kỳ.')); return; }
  const table = el('table','rank-table'), head = table.createTHead().insertRow();
  for (const name of ['Nguồn / từ khóa','Bài viết','Gắn cờ']) head.append(el('th','',name));
  const body = table.createTBody();
  for (const item of expanded ? rows : rows.slice(0,5)) {
    const row = body.insertRow(), title = row.insertCell();
    const button = el('button','rank-name',item.name); button.type='button'; button.title='Lọc theo '+item.name;
    button.addEventListener('click',()=>select(item.key));
    title.append(button, el('small','',kinds[item.kind] || item.kind));
    const count = row.insertCell(); count.append(el('b','',fmt(item.posts)));
    const track = el('span','rank-track'), bar = el('i'); bar.style.width = (100*item.posts/rows[0].posts)+'%';
    track.append(bar); count.append(track); row.insertCell().textContent = fmt(item.flagged);
  }
  box.append(table);
}
