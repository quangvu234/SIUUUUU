import {$,api,el,session,toast} from './shell.js';
import {date} from './workspace.js';

const query=new URLSearchParams(location.search),selected=new Map();let offset=Math.max(0,Math.floor(Number(query.get('offset'))||0)),total=0,fingerprint='',sequence=0,searchTimer,busy=false,profiles=[];
const kinds={image:'Ảnh',gif:'Ảnh động',video:'Video',audio:'Âm thanh'};
function openPanel(){ $('media-ai-panel').hidden=false; }
function paintSelected(){
 $('media-ai-selected').textContent=selected.size?'Đã chọn '+selected.size+' media: '+[...selected.values()].map(row=>row.name).join(', '):'Chưa chọn media';
 $('media-selection-bar').hidden=!selected.size;$('media-selection-count').textContent='Đã chọn '+selected.size+' media';$('media-selection-open').disabled=busy;$('media-selection-clear').disabled=busy;
 for(const input of document.querySelectorAll('.media-grid-select')){input.checked=selected.has(Number(input.value));input.disabled=busy||input.dataset.unavailable==='true';input.closest('.media-grid-card').classList.toggle('selected',input.checked);}
}
function select(row,value){if(value){if(selected.size>=8){toast('Chọn tối đa 8 ảnh/video mỗi lượt.');paintSelected();return;}selected.set(row.id,row);openPanel();}else selected.delete(row.id);paintSelected();}
export async function loadMediaLibrary(){
 const ticket=++sequence,params=new URLSearchParams({offset:String(offset),limit:'24',kind:$('media-kind').value,q:$('media-search').value.trim()});
 try{
  const data=await api('/api/av/library?'+params);if(ticket!==sequence)return;
  $('media-library-error').hidden=true;total=data.total;offset=data.offset;$('media-total').textContent=total+' media';
  const url=new URL(location.href);for(const [key,value] of [['offset',offset?String(offset):''],['kind',$('media-kind').value],['q',$('media-search').value.trim()]]){if(value)url.searchParams.set(key,value);else url.searchParams.delete(key);}history.replaceState(null,'',url);
  const signature=JSON.stringify(data);if(signature===fingerprint)return;fingerprint=signature;
  const root=$('media-list');root.replaceChildren();
  for(const row of data.items){
   const card=el('article','media-grid-card');card.dataset.mediaId=row.id;
   const link=el('a','media-grid-link');link.href=row.post_url;link.setAttribute('aria-label','Mở bài viết chứa '+row.name);
   const preview=el('div','media-grid-preview');
   if(row.available&&['image','gif','video'].includes(row.media_type)){
    const image=el(row.media_type==='video'?'video':'img');image.src=row.preview_url;
    if(image.tagName==='VIDEO'){image.muted=true;image.playsInline=true;image.preload='metadata';image.setAttribute('aria-label',row.name);}else{image.alt=row.name;image.loading='lazy';}
    const fallback=el('span','media-preview-fallback',row.available?'Không xem trước được':'Chưa có tệp');fallback.hidden=true;
    image.addEventListener('error',()=>{image.hidden=true;fallback.hidden=false;});preview.append(image,fallback);
   }else preview.append(el('span','media-preview-fallback',row.media_type==='audio'?'♫':'Chưa tải được tệp'));
   if(row.media_type==='video'){const play=el('span','media-grid-play','▶');play.setAttribute('aria-hidden','true');preview.append(play);}
   preview.append(el('span','media-grid-kind',kinds[row.media_type]||'Media'));
   link.append(preview,el('strong','media-grid-title',row.caption||row.name),el('span','media-grid-author',(row.author||row.name)+' · '+date(row.collected_at)));
   card.append(link);
   const actions=el('div','media-grid-actions');
   if(['image','gif','video'].includes(row.media_type)){
    const label=el('label','media-grid-choice'),check=el('input','media-grid-select');check.type='checkbox';check.value=row.id;check.dataset.unavailable=String(!row.available);check.disabled=!row.available||busy;check.setAttribute('aria-label','Chọn '+row.name+' để phân tích');
    check.addEventListener('change',()=>select(row,check.checked));label.append(check,el('span','',row.available?'Chọn phân tích':'Chưa có tệp'));actions.append(label);
    if(row.analysis_count){const history=el('button','text-button','Kết quả ('+row.analysis_count+')');history.type='button';history.addEventListener('click',async()=>{openPanel();try{const data=await api('/api/av/analyses?media_id='+row.id);$('media-ai-results').replaceChildren();for(const result of data.items)renderResult(result,row.name);$('media-ai-panel').scrollIntoView({behavior:'smooth'});}catch(error){toast(error.message);}});actions.append(history);}
   }
   if(['audio','video'].includes(row.media_type)&&row.available){const extract=el('button','text-button','Phiên âm / OCR');extract.type='button';extract.addEventListener('click',()=>{document.querySelector('.media-extraction').open=true;dispatchEvent(new CustomEvent('media-select',{detail:row.id}));});actions.append(extract);}
   card.append(actions);root.append(card);
  }
  if(!data.items.length)root.append(el('p','empty','Chưa có media phù hợp.'));
  paintSelected();renderPagination(data.items.length);
 }catch(error){$('media-library-error').textContent=error.message;$('media-library-error').hidden=false;throw error;}
}
function renderPagination(count){
 const root=$('media-pagination');root.replaceChildren(el('span','muted',(total?offset+1:0)+'–'+(offset+count)+' / '+total));
 const pages=Math.max(1,Math.ceil(total/24)),current=Math.floor(offset/24)+1;
 const choices=[...new Set([1,current-1,current,current+1,pages])].filter(value=>value>=1&&value<=pages).sort((a,b)=>a-b);
 const button=(label,next,disabled=false)=>{const node=el('button','secondary-button',label);node.type='button';node.disabled=disabled;node.addEventListener('click',()=>{offset=next;loadMediaLibrary().catch(()=>{});});root.append(node);return node;};
 button('Trước',Math.max(0,offset-24),offset===0);let previous=0;
 for(const page of choices){if(previous&&page>previous+1)root.append(el('span','','…'));const item=button(String(page),(page-1)*24);item.setAttribute('aria-label','Trang media '+page);if(page===current)item.setAttribute('aria-current','page');previous=page;}
 button('Sau',offset+24,offset+count>=total);
}
function renderResult(record,name){
 const item=el('article','media-ai-result');item.append(el('h3','',name||'Media #'+record.media_id),el('p','muted',(record.model||'')+(record.created_at?' · '+date(record.created_at):'')),el('p','',record.result.summary));
 const snapshot=record.input_snapshot;
 item.append(el('p','media-coverage',snapshot.coverage==='sampled_frames'?'Đã xem '+snapshot.frames.length+' khung lấy mẫu · '+(snapshot.audio_included?'Có lời phiên âm':'Chưa có lời phiên âm'):'Phân tích hình ảnh'));
 if(record.result.visible_text){const text=el('details');text.append(el('summary','','Chữ nhìn thấy'),el('p','media-visible-text',record.result.visible_text));item.append(text);}
 for(const observation of record.result.observations){const row=el('p','media-observation',observation.description+' '),locations=observation.frame_indices.map(index=>snapshot.frames[index]).filter(Boolean);row.append(el('small','muted','('+locations.map(frame=>frame.t_sec===null?'Ảnh gốc':'Khung '+(frame.frame_index+1)+' · '+frame.t_sec+' giây').join(', ')+')'));item.append(row);}
 const notes=[snapshot.coverage==='sampled_frames'?'Video chỉ được phân tích trên các khung lấy mẫu.':'',...record.result.limitations].filter(Boolean);
 if(notes.length)item.append(el('p','media-coverage',notes.join(' ')));
 const postLink=el('a','text-button','Mở bài viết');postLink.href='/posts/detail?post_id='+selected.get(record.media_id)?.post_id;
 if(selected.get(record.media_id)?.post_id)item.append(postLink);
 $('media-ai-results').append(item);
}
async function upload(file){
 if(file.size>(file.type.startsWith('image/')?25:512)*1024*1024)throw new Error('Tệp vượt giới hạn dung lượng: '+file.name);
 const response=await fetch('/api/av/upload?'+new URLSearchParams({filename:file.name}),{method:'POST',headers:{'X-Scraper-Token':session.token},body:file});
 const value=await response.json();if(!response.ok)throw new Error(value.error||'Không tải được tệp.');
 const row={id:value.media_id,post_id:value.post_id,name:file.name};selected.set(row.id,row);return row;
}
export function initMediaLibrary(){
 $('media-search').value=query.get('q')||'';if(['image','video','audio'].includes(query.get('kind')))$('media-kind').value=query.get('kind');
 $('open-media-ai').addEventListener('click',()=>{openPanel();$('media-ai-panel').scrollIntoView({behavior:'smooth'});});
 $('media-selection-open').addEventListener('click',()=>{openPanel();$('media-ai-panel').scrollIntoView({behavior:'smooth'});});
 $('media-selection-clear').addEventListener('click',()=>{if(!busy){selected.clear();paintSelected();}});
 $('close-media-ai').addEventListener('click',()=>{$('media-ai-panel').hidden=true;});
 $('media-kind').addEventListener('change',()=>{offset=0;loadMediaLibrary().catch(()=>{});});
 $('media-search').addEventListener('input',()=>{clearTimeout(searchTimer);searchTimer=setTimeout(()=>{offset=0;loadMediaLibrary().catch(()=>{});},250);});
 $('media-refresh').addEventListener('click',()=>{fingerprint='';loadMediaLibrary().catch(()=>{});});
 $('media-ai-clear').addEventListener('click',()=>{if(!busy){selected.clear();$('media-ai-files').value='';paintSelected();}});
 const setModel=()=>{const profile=profiles.find(row=>row.id===$('media-ai-profile').value);$('media-ai-model').value=profile?.model||'';};
 $('media-ai-profile').addEventListener('change',setModel);
 $('media-ai-load-models').addEventListener('click',async event=>{const button=event.currentTarget;button.disabled=true;try{session.token=(await api('/api/state')).token;const data=await api('/api/analysis/ai/test',{profile_id:$('media-ai-profile').value});$('media-model-options').replaceChildren(...data.models.map(model=>new Option(model,model)));$('media-ai-message').textContent='Đã tải '+data.models.length+' model. Chọn model hỗ trợ hình ảnh trong danh sách hoặc nhập ID riêng.';}catch(error){$('media-ai-message').textContent=error.message;}finally{button.disabled=false;}});
 api('/api/analysis/ai/profiles').then(data=>{profiles=data.items.filter(row=>row.configured);$('media-ai-profile').replaceChildren(...profiles.map(row=>new Option(row.name+' · '+row.model,row.id)));$('media-model-options').replaceChildren(...[...new Set(profiles.map(row=>row.model))].map(model=>new Option(model,model)));if(profiles.some(row=>row.id===data.active_id))$('media-ai-profile').value=data.active_id;setModel();if(!profiles.length)$('media-ai-message').textContent='Thêm API key và model trong Cấu hình AI để phân tích.';}).catch(error=>toast(error.message));
 $('media-ai-form').addEventListener('submit',async event=>{
  event.preventDefault();if(busy)return;const files=[...$('media-ai-files').files],message=$('media-ai-message');
  if(!selected.size&&!files.length){message.textContent='Chọn ít nhất một ảnh/video trong lưới hoặc tải tệp lên.';return;}
  if(selected.size+files.length>8){message.textContent='Chọn tối đa 8 ảnh/video mỗi lượt.';return;}
  const connection={profile_id:$('media-ai-profile').value,model:$('media-ai-model').value.trim(),instruction:$('media-ai-instruction').value.trim()};
  busy=true;for(const control of $('media-ai-form').elements)control.disabled=true;paintSelected();$('media-ai-results').replaceChildren();let completed=0,failed=0;
  try{
   session.token=(await api('/api/state')).token;
   for(const [index,file] of files.entries()){message.textContent='Đang lưu '+file.name+'…';await upload(file);const pending=new DataTransfer();for(const next of files.slice(index+1))pending.items.add(next);$('media-ai-files').files=pending.files;}
   $('media-ai-files').value='';paintSelected();
   const items=[...selected.values()];
   for(const [index,row] of items.entries()){
    message.textContent='Đang phân tích '+(index+1)+' / '+items.length+': '+row.name;
    try{const result=await api('/api/av/analyze',{media_id:row.id,...connection});renderResult(result,row.name);completed++;}
    catch(error){failed++;const result=el('p','alert');result.textContent=row.name+': '+error.message;$('media-ai-results').append(result);}
   }
   message.textContent='Hoàn tất '+completed+' media'+(failed?' · '+failed+' media có lỗi.':'.');fingerprint='';await loadMediaLibrary();
  }catch(error){message.textContent=error.message;}
  finally{busy=false;for(const control of $('media-ai-form').elements)control.disabled=false;paintSelected();}
 });
}
