// Local filtering and pagination keep long keyword lists manageable.
import {$,api,el,fmt,toast} from './shell.js';
import {empty,guard} from './analysis-review.js';

const GROUPS={JOB:'Tuyển dụng',INVESTMENT:'Đầu tư',OTHER:'Khác'};
const PAGE_SIZE=10;
let data={keywords:[],performance:[]},page=0;
const searchText=value=>value.toLocaleLowerCase('vi').normalize('NFD').replace(/[\u0300-\u036f]/g,'').replaceAll('đ','d');

function keywordStat(p) {
  if (!p || (!p.runs && !p.collected)) return 'Chưa thu thập';
  const rate=p.yield===null ? '' : ` · ${Math.round(p.yield*100)}% gắn cờ`;
  return `${fmt(p.runs)} lượt · ${fmt(p.collected)} bài đã lưu${rate}`;
}
function keywordRow(k,performance) {
  const row=el('div',`kw ${k.enabled ? '' : 'off'}`);
  const label=el('label','kw-toggle'),toggle=el('input');
  toggle.type='checkbox';toggle.checked=Boolean(k.enabled);
  toggle.setAttribute('aria-label',`Bật từ khóa ${k.keyword}`);
  toggle.addEventListener('change',guard(async()=>{
    toggle.disabled=true;
    try {
      await api('/api/analysis/keywords',{action:'toggle',id:k.id,enabled:toggle.checked});
      k.enabled=toggle.checked;paint();
    } catch(error) {toggle.checked=!toggle.checked;throw error;}
    finally {toggle.disabled=false;}
  }));
  label.append(toggle);
  const name=el('div','kw-name');name.append(el('span','',k.keyword));
  if (k.origin!=='default') name.append(el('small','',k.origin==='expansion' ? 'Từ đề xuất' : 'Tự thêm'));
  row.append(label,name,el('span','kw-stat',keywordStat(performance)));
  if (k.origin!=='default') {
    const remove=el('button','text-button','Xóa');remove.type='button';
    remove.setAttribute('aria-label',`Xóa từ khóa ${k.keyword}`);
    remove.addEventListener('click',guard(async()=>{
      remove.disabled=true;
      try {
        await api('/api/analysis/keywords',{action:'remove',id:k.id});
        data.keywords=data.keywords.filter(item=>item.id!==k.id);paint();toast('Đã xóa từ khóa.');
      } finally {remove.disabled=false;}
    }));
    row.append(remove);
  }
  return row;
}
function paint() {
  if (!$('keywords')) return;
  const query=searchText($('keyword-search')?.value.trim() || '');
  const category=$('keyword-category')?.value || '',state=$('keyword-state')?.value || '';
  const items=data.keywords.filter(k=>(!query || searchText(k.keyword).includes(query)) && (!category || k.category===category) && (!state || Boolean(k.enabled)===(state==='on')));
  page=Math.min(page,Math.max(0,Math.ceil(items.length/PAGE_SIZE)-1));
  const start=page*PAGE_SIZE,visible=items.slice(start,start+PAGE_SIZE);
  const performance=Object.fromEntries(data.performance.map(item=>[item.id,item]));
  $('kw-count').textContent=`${fmt(data.keywords.filter(k=>k.enabled).length)} / ${fmt(data.keywords.length)} đang bật`;
  $('keyword-results').textContent=`${fmt(items.length)} từ khóa phù hợp`;
  const blocks=Object.entries(GROUPS).flatMap(([key,label])=>{
    const rows=visible.filter(k=>k.category===key);if(!rows.length)return [];
    const block=el('div','kw-group'),title=el('h3','',label);block.append(title,...rows.map(k=>keywordRow(k,performance[k.id])));return [block];
  });
  $('keywords').replaceChildren(...(blocks.length ? blocks : [empty('Không tìm thấy từ khóa. Thử đổi nội dung tìm hoặc bộ lọc.')]));
  $('keyword-page').textContent=items.length ? `${fmt(start+1)}–${fmt(Math.min(start+PAGE_SIZE,items.length))} / ${fmt(items.length)}` : '0 từ khóa';
  $('keyword-prev').disabled=page===0;
  $('keyword-next').disabled=start+PAGE_SIZE>=items.length;
}
export function renderKeywords(next) {data=next;paint();}
export function showKeyword(value) {
  page=0;
  if($('keyword-search'))$('keyword-search').value=value;
  if($('keyword-category'))$('keyword-category').value='';
  if($('keyword-state'))$('keyword-state').value='';
}
export function initKeywordList() {
  for(const id of ['keyword-search','keyword-category','keyword-state']) {
    $(id)?.addEventListener(id==='keyword-search' ? 'input' : 'change',()=>{page=0;paint();});
  }
  $('keyword-prev')?.addEventListener('click',()=>{page=Math.max(0,page-1);paint();});
  $('keyword-next')?.addEventListener('click',()=>{page++;paint();});
}
