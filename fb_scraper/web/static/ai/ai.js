import {$,api,el,toast} from './shell.js';
import {loadAIHistory,renderAIResult} from './ai-result.js';
import {batchActive,configureBatch,initBatch,loadBatch} from './ai-batch.js';

const base='/api/analysis/ai/';
let configured=false,dirty=false,busy=false,loadingConfig=true,keySource='none',historyRequest=0;
let postOffset=0,postTotal=0,selectedPost=null,configInitialized=false;
let providerProfiles=[],connectionProfiles=[],selectedConnection=null,creatingConnection=false;
let editorialEnabled=true;
let serverOutdated=false,autoStages=null;
const aiName=()=>({'9router':'9Router',openai:'OpenAI compatible',freellmapi:'FreeLLMAPI'}[$('ai-provider').value]||'AI');
const runLabel=()=>autoStages?'Phân tích theo từng bước':'Phân tích bằng '+aiName();
function analysisMode(mode){
  const batch=mode==='batch';
  document.querySelector('.ai-connection-picker').hidden=batch;
  $('ai-connection').hidden=batch||autoStages===true;
  $('ai-single-panel').hidden=batch;$('ai-batch-panel').hidden=!batch;$('ai-result-panel').hidden=batch;
  for(const [id,selected] of [['ai-single-tab',!batch],['ai-batch-tab',batch]]){
    $(id).setAttribute('aria-selected',String(selected));$(id).tabIndex=selected?0:-1;
  }
}
function followAnchor(){
  if(location.hash==='#batch')analysisMode('batch');
  if(location.hash==='#connection'){$('ai-connection').open=true;$('ai-connection').scrollIntoView({block:'start'});}
}
function providerHelp(){
  const router=$('ai-provider').value==='9router';
  if($('ai-provider').value==='openai'){
    $('ai-key-label').textContent='API key của kết nối';$('ai-endpoint-help').textContent='Nhập Base URL của API tương thích OpenAI. Dùng HTTPS hoặc địa chỉ cục bộ.';$('ai-model-help').textContent='Nhập đúng ID model của API này hoặc kiểm tra kết nối để lấy danh sách model.';return;
  }
  $('ai-key-label').textContent=router?'API key 9Router':'Unified API key FreeLLMAPI';
  $('ai-endpoint-help').textContent=router?'9Router cục bộ: http://127.0.0.1:20128/v1. Với máy chủ riêng, nhập địa chỉ HTTPS kết thúc bằng /v1.':'Sao chép từ Keys → Unified API key trong FreeLLMAPI.';
  $('ai-model-help').textContent=router?'Nhập đúng ID model hoặc tên combo đã tạo trong 9Router. Lưu kết nối rồi bấm Kiểm tra kết nối để lấy danh sách model.':'Dùng auto, auto:osint-fast, auto:osint-deep hoặc ID model trong FreeLLMAPI.';
}
function status(text){$('ai-status').textContent=text;}
function paintModels(models){
  const ids=[...new Set(models.filter(model=>typeof model==='string'))];
  $('ai-available-models').replaceChildren(...ids.map(model=>new Option(model,model)));
  $('ai-model-picker').replaceChildren(new Option('Chọn model từ gateway…',''),...ids.map(model=>new Option(model,model)));
  $('ai-model-picker').hidden=!ids.length;
  $('ai-model-picker').value=ids.includes($('ai-model').value)?$('ai-model').value:'';
}
async function analyzeAI(request){
  $('ai-error').hidden=true;
  try{return await api(base+'analyze',request);}
  catch(error){
    $('ai-error').textContent='Lần phân tích này chưa có kết quả mới. '+error.message;
    $('ai-error').hidden=false;throw error;
  }
}
function updateRun(){
  const running=batchActive();
  $('ai-profile-picker').disabled=busy||running||loadingConfig;
  const autoReady=autoStages&&Object.entries(connectionProfiles.stageAssignments||{}).some(([key,id])=>key!=='comments'&&connectionProfiles.find(row=>row.id===id)?.configured);
  $('ai-run').disabled=serverOutdated||!(configured||autoReady)||dirty||busy||running;
  $('ai-dirty').hidden=!dirty;
  $('ai-config').querySelectorAll('input,select,button').forEach(control=>{control.disabled=serverOutdated||busy||running||loadingConfig;});
  $('ai-clear-key').disabled=serverOutdated||keySource!=='local'||dirty||busy||running;
  $('ai-test').disabled=serverOutdated||!configured||dirty||busy||running;
  $('ai-prev').disabled=busy||postOffset===0;
  $('ai-next').disabled=busy||postOffset+50>=postTotal;
  configureBatch(configured&&!serverOutdated,dirty||busy);
}
function paintConfig(data){
  loadingConfig=false;dirty=false;configured=data.configured;keySource=data.key_source;
  editorialEnabled=Boolean(data.editorial_enabled);
  serverOutdated=data.editorial_enabled===undefined;
  $('ai-legacy-options').hidden=editorialEnabled||serverOutdated;$('ai-profile').hidden=!editorialEnabled&&!serverOutdated;
  $('ai-profile').textContent=serverOutdated?'Máy chủ đang chạy mã cũ. Hãy khởi động lại main.py web để dùng bộ tiêu chí nội dung mới.':'Tiêu chí nội dung T0–T5 / C1–C9 · Bài viết và thái độ bình luận được phân tích riêng · Bạn duyệt kết quả.';
  creatingConnection=false;connectionProfiles=data.connection_profiles?.items||[];connectionProfiles.stageAssignments=data.connection_profiles?.stage_assignments||{};if(autoStages===null)autoStages=location.hash!=='#connection'&&Object.values(connectionProfiles.stageAssignments).some(Boolean);selectedConnection=autoStages?null:data.profile_id||null;
  $('ai-profile-picker').replaceChildren(new Option('Theo cấu hình từng bước',''),...connectionProfiles.map(row=>new Option(row.name+' · '+row.model,row.id)));$('ai-profile-picker').value=selectedConnection||'';$('ai-connection').hidden=autoStages===true;
  providerProfiles=data.providers||[];$('ai-provider').value=data.provider||'freellmapi';providerHelp();
  if(!configInitialized){
    $('ai-connection').open=!configured||location.hash==='#connection';configInitialized=true;
  }
  $('ai-connection-model').textContent=configured?'Đang dùng '+aiName()+' · '+data.model+' · Mở để thay đổi':'Chưa có kết nối · nhập thông tin bên dưới';
  $('ai-limit').value=data.max_input_chars;$('ai-timeout').value=data.timeout;
  $('ai-base-url').value=data.base_url;$('ai-model').value=data.model;
  $('ai-redact').checked=data.redact_contacts;$('ai-comments').checked=data.include_author_comments;
  $('ai-comment-sentiment').checked=data.comment_sentiment_enabled!==false;$('ai-comment-limit').value=data.comment_sentiment_max_comments||100;
  $('ai-auto-repair').checked=data.auto_repair;
  $('ai-two-axis').checked=Boolean(data.two_axis_enabled);$('ai-two-axis-consensus').checked=Boolean(data.two_axis_consensus);
  $('ai-gate').checked=data.gate_enabled;
  $('ai-key-help').textContent='Lưu cục bộ: '+data.key_storage+'. Key không được trả lại trình duyệt.';
  paintModels(data.models);
  $('ai-key').value='';$('ai-key').placeholder=configured?'Đã có key · để trống để giữ':'Nhập API key '+aiName();
  $('ai-run').textContent=runLabel();
  status(autoStages?'Model được chọn theo loại nội dung; bình luận dùng phân công riêng trong Cấu hình AI.':configured?'Đã cấu hình '+aiName()+' ('+(keySource==='environment'?'biến môi trường':'lưu trên máy')+').':'Chưa có API key '+aiName()+'.');
  updateRun();
}
function payload(){
  if ($('ai-mode').value==='paste') return {text:$('ai-text').value,...(selectedConnection?{profile_id:selectedConnection}:{})};
  const id=Number($('ai-post').value);if(!id)throw new Error('Hãy chọn một bài đã thu thập.');return {post_id:id,...(selectedConnection?{profile_id:selectedConnection}:{})};
}
async function act(button,callback){
  if(busy)return;
  const controls=[...document.querySelectorAll('.ai-layout input,.ai-layout select,.ai-layout textarea,.ai-layout button')];
  const previous=controls.map(control=>control.disabled);
  busy=true;controls.forEach(control=>{control.disabled=true;});button.disabled=true;updateRun();
  try{await callback();}catch(error){toast(error.message);status(error.message);}
  finally{busy=false;controls.forEach((control,index)=>{control.disabled=previous[index];});button.disabled=false;updateRun();}
}
async function showHistory(){
  const sequence=++historyRequest;
  $('ai-error').hidden=true;
  const root=$('ai-result');$('ai-preview-result').hidden=true;
  if($('ai-mode').value==='paste'){root.replaceChildren(el('p','empty','Dán văn bản rồi bấm nút Phân tích.'));return;}
  const id=Number($('ai-post').value);
  $('ai-post-link').href='/posts'+(id?'?post_id='+id:'');
  if(!id){root.replaceChildren(el('p','empty','Chưa có bài để phân tích. Hãy thu thập hoặc dán văn bản.'));return;}
  const content=el('div');await loadAIHistory(content,id);
  if(editorialEnabled&&!content.querySelector('.editorial-result')&&content.querySelector('.ai-verdict')){
    content.prepend(el('p','ai-status','Đây là kết quả theo tiêu chí cũ. Bấm Phân tích để tạo kết quả theo bộ tiêu chí hiện hành.'));
  }
  if(sequence===historyRequest)root.replaceChildren(content);
}
async function searchPosts(selected){
  const params=new URLSearchParams({limit:'50',offset:String(postOffset),q:$('ai-search').value});
  if(selected)params.set('ids',String(selected));
  const data=await api(base+'posts?'+params);
  postTotal=data.total;
  $('ai-post').replaceChildren(...data.items.map(p=>new Option('#'+p.post_id+' · '+(p.preview||'(Không có văn bản)').slice(0,100),p.post_id)));
  if(!data.items.length)$('ai-post').append(new Option('Không tìm thấy bài',''));
  $('ai-page-info').textContent=postTotal ? (postOffset+1)+'–'+Math.min(postOffset+50,postTotal)+' / '+postTotal+' bài' : '0 bài';
  updateRun();
  await showHistory();
}
export async function loadAIPage(){
  paintConfig(await api(base+'config'));
  await loadBatch();
  selectedPost=Number(new URLSearchParams(location.search).get('selected'))||null;
  await searchPosts(selectedPost);
  followAnchor();
}
export function initAIPage(){
  $('ai-profile-picker').addEventListener('change',()=>{const identity=$('ai-profile-picker').value,previous=selectedConnection,previousAuto=autoStages;autoStages=!identity;act($('ai-profile-picker'),async()=>{try{paintConfig(await api(base+'config'+(identity?'?'+new URLSearchParams({profile_id:identity}):'')));await showHistory();}catch(error){autoStages=previousAuto;$('ai-profile-picker').value=selectedConnection||previous||'';throw error;}});});
  for(const mode of ['single','batch']){
    const tab=$('ai-'+mode+'-tab');
    tab.addEventListener('click',()=>analysisMode(mode));
    tab.addEventListener('keydown',event=>{
      if(!['ArrowLeft','ArrowRight','Home','End'].includes(event.key))return;
      event.preventDefault();const next=event.key==='Home'?'single':event.key==='End'?'batch':mode==='single'?'batch':'single';
      analysisMode(next);$('ai-'+next+'-tab').focus();
    });
  }
  if(new URLSearchParams(location.search).has('crawl_run_id'))analysisMode('batch');
  addEventListener('hashchange',followAnchor);
  initBatch((_active,finished)=>{updateRun();if(finished)showHistory().catch(error=>toast(error.message));});
  $('ai-config').addEventListener('input',()=>{dirty=true;updateRun();});
  $('ai-provider').addEventListener('change',()=>{
    const id=$('ai-provider').value,existing=connectionProfiles.find(item=>item.provider===id),profile=existing||providerProfiles.find(item=>item.id===id);selectedConnection=existing?.id||null;creatingConnection=!existing;
    $('ai-base-url').value=profile?.base_url||(id==='9router'?'http://127.0.0.1:20128/v1':'http://127.0.0.1:31415/v1');
    $('ai-model').value=profile?.model||'auto';$('ai-key').value='';paintModels([]);
    $('ai-key').placeholder=profile?.configured?'Đã có key riêng của '+aiName()+' · để trống để giữ':'Nhập API key '+aiName();
    dirty=true;providerHelp();updateRun();status('Đang chọn '+aiName()+'. Lưu cấu hình trước khi kiểm tra hoặc phân tích.');
  });
  $('ai-model-picker').addEventListener('change',()=>{
    if(!$('ai-model-picker').value)return;
    $('ai-model').value=$('ai-model-picker').value;dirty=true;updateRun();
    status('Đã chọn model '+$('ai-model').value+'. Bấm Lưu cấu hình trước khi phân tích.');
  });
  $('ai-config').addEventListener('submit',event=>{
    event.preventDefault();act(event.submitter,async()=>{
      const settings={provider:$('ai-provider').value,base_url:$('ai-base-url').value,
        api_key:$('ai-key').value,model:$('ai-model').value,...(selectedConnection?{profile_id:selectedConnection}:{}),
        max_input_chars:Number($('ai-limit').value),timeout:Number($('ai-timeout').value),
        redact_contacts:$('ai-redact').checked,include_author_comments:$('ai-comments').checked,
        comment_sentiment_enabled:$('ai-comment-sentiment').checked,comment_sentiment_max_comments:Number($('ai-comment-limit').value),
        auto_repair:$('ai-auto-repair').checked,gate_enabled:$('ai-gate').checked,
        editorial_enabled:editorialEnabled,two_axis_enabled:editorialEnabled?false:$('ai-two-axis').checked,two_axis_consensus:editorialEnabled?false:$('ai-two-axis-consensus').checked,
        rag_enabled:false,require_kb:false};
      let identity=selectedConnection;if(creatingConnection){const created=await api(base+'profiles',{...settings,name:aiName(),action:'save'});identity=created.saved_id;}else await api(base+'config',settings);if(identity)await api(base+'profiles',{action:'activate',id:identity});paintConfig(await api(base+'config'));toast('Đã lưu cấu hình '+aiName()+'.');
    });
  });
  $('ai-test').addEventListener('click',event=>act(event.currentTarget,async()=>{
    const data=await api(base+'test',selectedConnection?{profile_id:selectedConnection}:{});status(data.message);
    paintModels(data.models);
  }));
  $('ai-clear-key').addEventListener('click',event=>act(event.currentTarget,async()=>{paintConfig(await api(base+'clear-key',selectedConnection?{profile_id:selectedConnection}:{}));toast('Đã xóa key lưu cục bộ.');}));
  $('ai-mode').addEventListener('change',()=>{
    const paste=$('ai-mode').value==='paste';$('ai-saved').hidden=paste;$('ai-paste').hidden=!paste;
    showHistory().catch(error=>toast(error.message));
  });
  $('ai-post').addEventListener('change',()=>showHistory().catch(error=>toast(error.message)));
  $('ai-search-button').addEventListener('click',event=>act(event.currentTarget,()=>{postOffset=0;selectedPost=null;return searchPosts();}));
  for(const [id,direction] of [['ai-prev',-1],['ai-next',1]])$(id).addEventListener('click',event=>act(event.currentTarget,()=>{
    postOffset=Math.max(0,postOffset+direction*50);return searchPosts(selectedPost);
  }));
  $('ai-search').addEventListener('keydown',event=>{if(event.key==='Enter'){event.preventDefault();$('ai-search-button').click();}});
  $('ai-preview').addEventListener('click',event=>act(event.currentTarget,async()=>{
    if(dirty)throw new Error('Hãy lưu cấu hình trước khi xem trước.');
    const data=await api(base+'preview',payload()),root=$('ai-preview-result');root.hidden=false;root.replaceChildren();
    root.append(el('h3','','Nội dung sẽ gửi · '+data.characters+' ký tự'+(data.truncated?' · Đã cắt bớt':'')));
    for(const segment of data.segments)root.append(el('h4','',segment.source_id),el('pre','ai-preview',segment.text));
    if(data.comment_sentiment_input){
      const comments=data.comment_sentiment_input;
      root.append(el('h3','','Lượt phân tích thái độ bình luận · '+comments.selected.length+' / '+comments.text_comments+' bình luận văn bản'));
      if(comments.post_context)root.append(el('h4','','Ngữ cảnh bài viết'),el('pre','ai-preview',comments.post_context));
      for(const comment of comments.selected)root.append(el('h4','','Bình luận '+comment.id),el('pre','ai-preview',comment.text));
    }
  }));
  $('ai-analyze').addEventListener('submit',event=>{
    event.preventDefault();act($('ai-run'),async()=>{
      if(dirty||!configured)throw new Error('Hãy lưu cấu hình và API key trước.');
      historyRequest++;
      $('ai-run').textContent='Đang phân tích…';
      try{
        const record=await analyzeAI(payload());renderAIResult($('ai-result'),record);
        if(record.cached){
          const again=el('button','text-button','Phân tích lại bằng API (dùng token)');again.type='button';
          again.addEventListener('click',()=>act(again,async()=>renderAIResult($('ai-result'),await analyzeAI({...payload(),force:true}))));
          $('ai-result').append(again);
        }
        status(record.cached?'Đã dùng kết quả có sẵn.':'Đã nhận kết quả từ '+(record.config_snapshot?.profile_name||record.provider||aiName())+'. Mở bài để xem nội dung và bằng chứng.');
      }finally{$('ai-run').textContent=runLabel();}
    });
  });
  updateRun();
}
