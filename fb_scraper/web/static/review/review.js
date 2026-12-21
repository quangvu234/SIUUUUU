import {$,api,el,toast,session} from './shell.js';
import {initLayout,date,EDITORIAL_LABELS,editorialTone} from './workspace.js';
import {alertReviewLabels} from './alert-review.js';
import {listParams,listURL,detailURL} from './review-links.js';

initLayout('posts');
const initial=listParams(new URLSearchParams(location.search));
let total=0,offset=Math.max(0,Math.floor(Number(initial.get('offset'))||0)),sequence=0,timer;
let pageSize=[10,20,30,50].includes(Number(initial.get('limit')))?Number(initial.get('limit')):10;
$('queue-page-size').value=String(pageSize);
for(const [key,id] of [['review','queue-status'],['level','queue-level'],['analysis','queue-analysis']])if(initial.has(key))$(id).value=initial.get(key);
const chosen=new Map();let visible=[];
if(initial.get('source'))$('queue-source').append(new Option('Nguồn đã chọn',initial.get('source'),true,true));
$('queue-search').value=initial.get('q')||'';
function filters(){
 const params=listParams(initial);params.set('offset',String(offset));params.set('limit',String(pageSize));
 for(const [key,value] of [['review',$('queue-status').value],['level',$('queue-level').value],['analysis',$('queue-analysis').value],['source',$('queue-source').value],['q',$('queue-search').value.trim()]]){
  if(value)params.set(key,value);else params.delete(key);
 }
 return params;
}
function paintPagination(count){
 const pages=Math.max(1,Math.ceil(total/pageSize)),current=Math.min(pages,Math.floor(offset/pageSize)+1);
 $('queue-page-info').textContent=(total?offset+1:0)+'–'+(offset+count)+' / '+total+' bài viết';
 $('queue-page-count').textContent='Trang '+current+' / '+pages;
 $('queue-prev').disabled=offset===0;$('queue-next').disabled=offset+count>=total;
 const root=$('queue-pages');root.replaceChildren();
 const visible=[...new Set([1,current-1,current,current+1,pages])].filter(page=>page>=1&&page<=pages).sort((a,b)=>a-b);
 let previous=0;
 for(const page of visible){
  if(previous&&page>previous+1){const gap=el('span','queue-page-gap','…');gap.setAttribute('aria-hidden','true');root.append(gap);}
  const button=el('button','page-button',String(page));button.type='button';button.setAttribute('aria-label','Trang '+page);
  if(page===current)button.setAttribute('aria-current','page');
  button.addEventListener('click',()=>{const next=(page-1)*pageSize;if(offset!==next){offset=next;load();}});
  root.append(button);previous=page;
 }
}
async function load(){
 const ticket=++sequence;$('queue-error').hidden=true;
 try{
  const params=filters();
  const data=await api('/api/analysis/contents?'+params);if(ticket!==sequence)return;
  total=data.total;offset=data.offset;
  const scope=filters();history.replaceState(null,'',listURL(scope));
  $('queue-total').textContent=total+' bài viết';paintPagination(data.items.length);
  const source=$('queue-source'),sourceValue=source.value;
  source.replaceChildren(new Option('Tất cả nguồn',''),...(data.sources||[]).map(row=>new Option(row.label,row.id)));source.value=sourceValue;
  const list=$('queue-list');list.replaceChildren();visible=data.items;
  for(const row of visible){
   const item=el('div','queue-list-item content-row');item.setAttribute('role','row');item.dataset.postId=row.post_key;
   const check=el('input','content-select');check.type='checkbox';check.dataset.key=row.post_key;check.setAttribute('aria-label','Chọn bài '+row.post_key);
   check.addEventListener('change',()=>{if(check.checked){if(chosen.size>=200){check.checked=false;toast('Chọn tối đa 200 bài mỗi lượt.');return;}chosen.set(row.post_key,row.post_id);}else chosen.delete(row.post_key);paintSelection();});
   const link=el('a','queue-item');link.dataset.key=String(row.assessment_id||'post-'+row.post_id);link.href=detailURL(row,scope);
   link.append(el('strong','',row.preview||'Bài không có nội dung chữ'),el('small','',(row.author||'Nguồn chưa rõ')+' · '+date(row.posted_at||row.collected_at)));
   const sourceCell=el('span','content-source',row.source_label||'Facebook');sourceCell.title=row.source_label||'';
   const level=el('span','risk-pill '+(row.level?'signal-'+editorialTone(row.level):'unassessed'),row.level?EDITORIAL_LABELS[row.level]:'—');
   const analysis=el('span','risk-pill '+(row.assessment_id?'signal-clear':'unassessed'),row.assessment_id?'Đã phân tích':'Chưa phân tích');
   if(row.assessment_id&&!row.ai_current){analysis.className='risk-pill signal-context';analysis.title='Nguồn đã thay đổi, cần phân tích lại.';}
   const analysisCell=el('div');analysisCell.append(analysis);if(row.assessment_id&&!row.ai_current)analysisCell.append(el('small','content-review-note','Cần cập nhật'));
   const review=el('span','risk-pill '+(row.reviewed?'signal-clear':'unassessed'),row.reviewed?'Đã kiểm duyệt':'Chưa kiểm duyệt');
   if(row.ai_current&&row.ai_latest&&row.review_status==='needs_evidence')review.title='Đã xem, cần thêm bằng chứng để hoàn tất kiểm duyệt.';
   const reviewCell=el('div');reviewCell.append(review);if(row.ai_current&&row.ai_latest&&row.review_status==='needs_evidence')reviewCell.append(el('small','content-review-note','Cần thêm bằng chứng'));
   const media=[];for(const [key,name] of [['image_count','ảnh'],['video_count','video'],['audio_count','audio']])if(row[key])media.push(row[key]+' '+name);
   for(const node of [check,link,sourceCell,level,analysisCell,reviewCell,el('span','content-media',media.join(' · ')||'—'),el('span','num content-comments',String(row.comments_count||0))]){const cell=el('div','content-cell');cell.setAttribute('role','cell');cell.append(node);item.append(cell);}
   list.append(item);
  }
  if(!visible.length)list.append(el('div','queue-empty','Không có bài viết phù hợp với bộ lọc.'));
  paintSelection();
 }catch(error){if(ticket!==sequence)return;$('queue-error').textContent=error.message;$('queue-error').hidden=false;}
}
for(const id of ['queue-status','queue-level','queue-analysis','queue-source'])$(id).addEventListener('change',()=>{offset=0;load();});
$('queue-search').addEventListener('input',()=>{clearTimeout(timer);timer=setTimeout(()=>{offset=0;load();},250);});
$('queue-refresh').addEventListener('click',load);
$('queue-prev').addEventListener('click',()=>{offset=Math.max(0,offset-pageSize);load();});
$('queue-next').addEventListener('click',()=>{offset+=pageSize;load();});
$('queue-page-size').addEventListener('change',()=>{pageSize=Number($('queue-page-size').value);offset=0;load();});
addEventListener('pageshow',event=>{if(event.persisted)load();});
$('queue-list').addEventListener('keydown',event=>{
 if(!['ArrowDown','ArrowUp','Home','End'].includes(event.key))return;
 const items=[...$('queue-list').querySelectorAll('a.queue-item')],current=items.indexOf(document.activeElement);if(current<0)return;
 event.preventDefault();const index=event.key==='Home'?0:event.key==='End'?items.length-1:Math.max(0,Math.min(items.length-1,current+(event.key==='ArrowDown'?1:-1)));items[index]?.focus();
});
load().catch(error=>toast(error.message));

function paintSelection(){
 $('bulk-toolbar').hidden=!chosen.size;$('bulk-count').textContent=String(chosen.size);
 for(const input of document.querySelectorAll('.content-select')){input.checked=chosen.has(input.dataset.key);input.closest('.content-row').classList.toggle('checked',input.checked);}
 const count=visible.filter(row=>chosen.has(row.post_key)).length;$('select-all-posts').checked=Boolean(visible.length&&count===visible.length);$('select-all-posts').indeterminate=count>0&&count<visible.length;
}
$('select-all-posts').addEventListener('change',event=>{for(const row of visible){if(event.target.checked&&chosen.size<200)chosen.set(row.post_key,row.post_id);else if(!event.target.checked)chosen.delete(row.post_key);}paintSelection();});
$('bulk-clear').addEventListener('click',()=>{chosen.clear();paintSelection();});
api('/api/analysis/ai/profiles').then(data=>{$('bulk-profile').replaceChildren(new Option('Theo cấu hình từng bước',''),...data.items.map(row=>new Option(row.name+' · '+row.model,row.id)));}).catch(error=>toast(error.message));
$('bulk-export').addEventListener('click',async event=>{const button=event.currentTarget;button.disabled=true;try{const rows=await Promise.all([...chosen.keys()].map(key=>api('/api/posts/'+encodeURIComponent(key))));const url=URL.createObjectURL(new Blob([JSON.stringify(rows,null,2)],{type:'application/json;charset=utf-8'})),link=el('a');link.href=url;link.download='contentlens-selected.json';document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),30000);}catch(error){toast(error.message);}finally{button.disabled=false;}});
$('bulk-analyze').addEventListener('click',async event=>{const button=event.currentTarget;button.disabled=true;try{session.token=(await api('/api/state')).token;await api('/api/analysis/ai/batch/start',{post_ids:[...chosen.values()],interval:15,...($('bulk-profile').value?{profile_id:$('bulk-profile').value}:{})});location.assign('/analysis/ai#batch');}catch(error){toast(error.message);}finally{button.disabled=false;}});

$('queue-reset').addEventListener('click',()=>{for(const key of [...initial.keys()])initial.delete(key);for(const id of ['queue-status','queue-level','queue-analysis','queue-source','queue-search'])$(id).value='';offset=0;load();});
