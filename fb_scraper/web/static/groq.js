import {$,api,el,toast} from './shell.js';
import {loadGroqHistory,renderGroqResult} from './groq-result.js';
import {batchActive,configureBatch,initBatch,loadBatch} from './groq-batch.js';

const base='/api/analysis/groq/';
let configured=false,dirty=false,busy=false,keySource='none',historyRequest=0;
let postOffset=0,postTotal=0,selectedPost=null;
function status(text){$('groq-status').textContent=text;}
async function analyzeGroq(request){
  $('groq-error').hidden=true;
  try{return await api(base+'analyze',request);}
  catch(error){
    $('groq-error').textContent='Lần phân tích này chưa có kết quả mới. '+error.message;
    $('groq-error').hidden=false;throw error;
  }
}
function updateRun(){
  const running=batchActive();
  $('groq-run').disabled=!configured||dirty||busy||running;
  $('groq-dirty').hidden=!dirty;
  $('groq-test').disabled=!configured||dirty||busy||running;
  $('groq-clear-key').disabled=keySource!=='local'||busy||running;
  $('groq-config').querySelectorAll('input,select,button').forEach(control=>{control.disabled=busy||running;});
  $('groq-clear-key').disabled=keySource!=='local'||busy||running;
  $('groq-test').disabled=!configured||dirty||busy||running;
  $('groq-prev').disabled=busy||postOffset===0;
  $('groq-next').disabled=busy||postOffset+50>=postTotal;
  configureBatch(configured,dirty||busy);
}
function paintConfig(data){
  configured=data.configured;keySource=data.key_source;dirty=false;
  $('groq-model').replaceChildren(...data.models.map(model=>new Option(model,model)));
  $('groq-model').value=data.model;$('groq-limit').value=data.max_input_chars;$('groq-timeout').value=data.timeout;
  $('groq-redact').checked=data.redact_contacts;$('groq-comments').checked=data.include_author_comments;
  $('groq-key').value='';$('groq-key').placeholder=configured?'Đã có key · để trống để giữ':'Nhập API key Groq';
  status(configured?'Đã cấu hình key ('+(data.key_source==='environment'?'biến môi trường':'lưu trên máy')+').':'Chưa có API key.');
  $('groq-key-help').textContent='Lưu cục bộ: '+data.key_storage+'. Key không được trả lại trình duyệt.';
  $('groq-clear-key').disabled=data.key_source!=='local';updateRun();
}
function payload(){
  if ($('groq-mode').value==='paste') return {text:$('groq-text').value};
  const id=Number($('groq-post').value);if(!id)throw new Error('Hãy chọn một bài đã thu thập.');return {post_id:id};
}
async function act(button,callback){
  if(busy)return;
  const controls=[...document.querySelectorAll('.groq-layout input,.groq-layout select,.groq-layout textarea,.groq-layout button')];
  const previous=controls.map(control=>control.disabled);
  busy=true;controls.forEach(control=>{control.disabled=true;});button.disabled=true;updateRun();
  try{await callback();}catch(error){toast(error.message);status(error.message);}
  finally{busy=false;controls.forEach((control,index)=>{control.disabled=previous[index];});button.disabled=false;updateRun();}
}
async function showHistory(){
  const sequence=++historyRequest;
  $('groq-error').hidden=true;
  const root=$('groq-result');$('groq-preview-result').hidden=true;
  if($('groq-mode').value==='paste'){root.replaceChildren(el('p','empty','Dán văn bản rồi bấm Phân tích bằng Groq.'));return;}
  const id=Number($('groq-post').value);
  $('groq-review-link').href='/analysis/review'+(id?'?post='+id:'');
  if(!id){root.replaceChildren(el('p','empty','Chưa có bài để phân tích. Hãy thu thập hoặc dán văn bản.'));return;}
  const content=el('div');await loadGroqHistory(content,id);
  if(sequence===historyRequest)root.replaceChildren(...content.childNodes);
}
async function searchPosts(selected){
  const params=new URLSearchParams({limit:'50',offset:String(postOffset),q:$('groq-search').value});
  if(selected)params.set('ids',String(selected));
  const data=await api(base+'posts?'+params);
  postTotal=data.total;
  $('groq-post').replaceChildren(...data.items.map(p=>new Option('#'+p.post_id+' · '+(p.preview||'(Không có văn bản)').slice(0,100),p.post_id)));
  if(!data.items.length)$('groq-post').append(new Option('Không tìm thấy bài',''));
  $('groq-page-info').textContent=postTotal ? (postOffset+1)+'–'+Math.min(postOffset+50,postTotal)+' / '+postTotal+' bài' : '0 bài';
  updateRun();
  await showHistory();
}
export async function loadGroqPage(){
  paintConfig(await api(base+'config'));
  await loadBatch();
  selectedPost=Number(new URLSearchParams(location.search).get('selected'))||null;
  await searchPosts(selectedPost);
}
export function initGroqPage(){
  initBatch((_active,finished)=>{updateRun();if(finished)showHistory().catch(error=>toast(error.message));});
  $('groq-config').addEventListener('input',()=>{dirty=true;updateRun();});
  $('groq-config').addEventListener('submit',event=>{
    event.preventDefault();act(event.submitter,async()=>{
      const settings={api_key:$('groq-key').value,model:$('groq-model').value,
        max_input_chars:Number($('groq-limit').value),timeout:Number($('groq-timeout').value),
        redact_contacts:$('groq-redact').checked,include_author_comments:$('groq-comments').checked};
      const saved=await api(base+'config',settings);paintConfig(saved);toast('Đã lưu cấu hình Groq.');
    });
  });
  $('groq-test').addEventListener('click',event=>act(event.currentTarget,async()=>{status((await api(base+'test',{})).message);}));
  $('groq-clear-key').addEventListener('click',event=>act(event.currentTarget,async()=>{paintConfig(await api(base+'clear-key',{}));toast('Đã xóa key lưu cục bộ.');}));
  $('groq-mode').addEventListener('change',()=>{
    const paste=$('groq-mode').value==='paste';$('groq-saved').hidden=paste;$('groq-paste').hidden=!paste;
    showHistory().catch(error=>toast(error.message));
  });
  $('groq-post').addEventListener('change',()=>showHistory().catch(error=>toast(error.message)));
  $('groq-search-button').addEventListener('click',event=>act(event.currentTarget,()=>{postOffset=0;selectedPost=null;return searchPosts();}));
  for(const [id,direction] of [['groq-prev',-1],['groq-next',1]])$(id).addEventListener('click',event=>act(event.currentTarget,()=>{
    postOffset=Math.max(0,postOffset+direction*50);return searchPosts(selectedPost);
  }));
  $('groq-search').addEventListener('keydown',event=>{if(event.key==='Enter'){event.preventDefault();$('groq-search-button').click();}});
  $('groq-preview').addEventListener('click',event=>act(event.currentTarget,async()=>{
    if(dirty)throw new Error('Hãy lưu cấu hình trước khi xem trước.');
    const data=await api(base+'preview',payload()),root=$('groq-preview-result');root.hidden=false;root.replaceChildren();
    root.append(el('h3','','Nội dung sẽ gửi · '+data.characters+' ký tự'+(data.truncated?' · Đã cắt bớt':'')));
    for(const segment of data.segments)root.append(el('h4','',segment.source_id),el('pre','groq-preview',segment.text));
  }));
  $('groq-analyze').addEventListener('submit',event=>{
    event.preventDefault();act($('groq-run'),async()=>{
      if(dirty||!configured)throw new Error('Hãy lưu cấu hình và API key trước.');
      historyRequest++;
      $('groq-run').textContent='Đang phân tích…';
      try{
        const record=await analyzeGroq(payload());renderGroqResult($('groq-result'),record);
        if(record.cached){
          const again=el('button','text-button','Phân tích lại bằng API (dùng token)');again.type='button';
          again.addEventListener('click',()=>act(again,async()=>renderGroqResult($('groq-result'),await analyzeGroq({...payload(),force:true}))));
          $('groq-result').append(again);
        }
        status(record.cached?'Đã dùng kết quả có sẵn.':'Đã nhận kết quả Groq. Bạn có thể mở bài để duyệt.');
      }finally{$('groq-run').textContent='Phân tích bằng Groq';}
    });
  });
}
