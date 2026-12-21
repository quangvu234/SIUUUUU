import {$,api} from './shell.js';

let callback=()=>{},loaded=false,loading=false,fetchingModels=false,touched=false,locked=false;
let gateway='FreeLLMAPI',profileId=null,autoStages=null;
export const hasAI=mode=>mode==='ai';
export const analysisName=mode=>(mode==='ai'?'AI':'Không phân tích ngay');
export function analysisMode(){
  return document.querySelector('input[name="analysis_mode"]:checked')?'ai':'none';
}
export function analysisReady(){return !hasAI(analysisMode())||(!loading&&loaded&&(autoStages||Boolean($('crawl-ai-model').value.trim())));}
export const selectedAIProfile=()=>hasAI(analysisMode())?profileId:null;
export function selectedAIModel(){return hasAI(analysisMode())?autoStages?null:$('crawl-ai-model').value.trim():null;}
export function lockAnalysisOptions(value){
  locked=value;
  document.querySelectorAll('input[name="analysis_mode"]').forEach(input=>{input.disabled=locked;});
  $('crawl-ai-options').hidden=!hasAI(analysisMode());
  $('crawl-ai-profile').disabled=locked||!hasAI(analysisMode())||loading;
  $('crawl-ai-model').disabled=locked||!hasAI(analysisMode())||autoStages===true;
  $('crawl-ai-model').required=hasAI(analysisMode())&&!autoStages;
  $('crawl-ai-load-models').disabled=locked||fetchingModels||autoStages===true;
  $('crawl-ai-config').hidden=!hasAI(analysisMode());
  $('analysis-mode-help').textContent=hasAI(analysisMode())?autoStages?'AI dùng các cấu hình từng bước đã lưu. Phân công được giữ cho lượt này.':'AI dùng token qua '+gateway+'. Model/profile chỉ áp dụng cho lượt này.':'Chỉ thu thập và lưu dữ liệu. Có thể phân tích AI sau tại trang Phân tích AI.';
}
async function loadConfig(){
  loading=true;loaded=false;callback();
  try{
    const data=await api('/api/analysis/ai/config'+(profileId?'?'+new URLSearchParams({profile_id:profileId}):''));
    if(autoStages===null)autoStages=Object.values(data.connection_profiles?.stage_assignments||{}).some(Boolean);profileId=autoStages?null:data.profile_id||null;const choices=data.connection_profiles?.items||[];$('crawl-ai-profile').replaceChildren(new Option('Theo cấu hình từng bước',''),...choices.map(row=>new Option(row.name+' · '+row.model,row.id)));$('crawl-ai-profile').value=profileId||'';
    gateway=data.profile_name||data.provider;
    if(!touched)$('crawl-ai-model').value=data.model;
    $('crawl-ai-models').replaceChildren(...[...new Set([...data.models,data.model])].map(model=>new Option(model,model)));
    $('crawl-ai-model-status').textContent=data.configured?'Đang dùng cấu hình '+gateway+' đã lưu. Có thể đổi model/profile cho lượt này.':'Chưa có API key. Hãy cấu hình gateway trước khi bắt đầu.';
    if(autoStages)$('crawl-ai-model-status').textContent='Model được chọn theo từng bước: video/ảnh/bài viết; bình luận dùng cấu hình riêng đã phân công.';loaded=true;
  }catch(error){$('crawl-ai-model-status').textContent=error.message;}
  finally{loading=false;callback();}
}
export function initAnalysisOptions(onChange){
  callback=onChange;
  $('crawl-ai-profile').addEventListener('change',()=>{profileId=$('crawl-ai-profile').value||null;autoStages=!profileId;touched=false;loadConfig();});
  if(hasAI(analysisMode()))loadConfig();
  document.querySelectorAll('input[name="analysis_mode"]').forEach(input=>input.addEventListener('change',()=>{
    if(hasAI(analysisMode())&&!loaded&&!loading)loadConfig();
    callback();
  }));
  $('crawl-ai-model').addEventListener('input',()=>{touched=true;callback();});
  $('crawl-ai-load-models').addEventListener('click',async()=>{
    if(fetchingModels||locked)return;
    fetchingModels=true;callback();$('crawl-ai-model-status').textContent='Đang đọc danh sách model từ '+gateway+'…';
    try{
      const data=await api('/api/analysis/ai/test',profileId?{profile_id:profileId}:{});
      const models=[...new Set([...data.models,'auto',...Array.from($('crawl-ai-models').options).map(option=>option.value)])];
      $('crawl-ai-models').replaceChildren(...models.map(model=>new Option(model,model)));
      $('crawl-ai-model-status').textContent='Đã đọc '+data.models.length+' model/profile. Thao tác này không phân tích bài hoặc dùng token suy luận.';
    }catch(error){$('crawl-ai-model-status').textContent=error.message;}
    finally{fetchingModels=false;callback();}
  });
}
