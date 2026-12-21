import {$,api} from './shell.js';

let loading=false,ready=false,locked=false,loaded=false,changed=()=>{},profileId=null;
const selected=()=>document.querySelector('input[name="crawler"]:checked')?.value||'dom';
export const crawlerReady=()=>selected()==='dom'||(!loading&&ready&&Boolean($('browser-use-model').value.trim()));
export const crawlerPayload=()=>({crawler:selected(),browser_use_model:selected()==='browser_use'?$('browser-use-model').value.trim():null,
  browser_use_profile_id:selected()==='browser_use'?profileId:null,browser_use_max_steps:Number($('browser-use-steps').value)});
export function lockCrawlerOptions(value){
  locked=value;
  document.querySelectorAll('input[name="crawler"]').forEach(input=>{input.disabled=value;});
  const active=selected()==='browser_use';$('browser-use-options').hidden=!active;
  $('browser-use-refresh').disabled=value||loading;
  for(const id of ['browser-use-model','browser-use-steps','browser-use-profile']){$(id).disabled=value||!active;$(id).required=active;}
}
async function load(){
  loading=true;ready=false;changed();
  try{
    const [packages,settings]=await Promise.all([api('/api/collectors'),api('/api/analysis/ai/config'+(profileId?'?'+new URLSearchParams({profile_id:profileId}):''))]);
    ready=packages.browser_use.ready&&settings.configured;loaded=true;profileId=settings.profile_id||null;const rows=settings.connection_profiles?.items||[];$('browser-use-profile').replaceChildren(...rows.map(row=>new Option(row.name+' · '+row.model,row.id)));if(profileId)$('browser-use-profile').value=profileId;
    const gateway=settings.profile_name||settings.provider;
    if(settings.provider!=='freellmapi')$('browser-use-model').value=settings.model;
    const models=[...new Set([...(settings.provider!=='freellmapi'?[]:['auto:browser-agent']),...settings.models,settings.model])];
    $('browser-use-models').replaceChildren(...models.map(model=>new Option(model,model)));
    $('browser-use-status').textContent=!packages.browser_use.ready?'Chưa cài Browser Use đúng phiên bản. Xem hướng dẫn trong README.':
      !settings.configured?'Chưa có API key. Mở Cấu hình AI để thiết lập.':
      'Browser Use '+packages.browser_use.installed_version+' đã sẵn sàng. Dùng kết nối '+gateway+' đã lưu.';
  }catch(error){ready=false;$('browser-use-status').textContent=error.message;}
  finally{loading=false;changed();}
}
export function initCrawlerOptions(onChange){
  changed=onChange;
  $('browser-use-profile').addEventListener('change',()=>{profileId=$('browser-use-profile').value;load();});
  document.querySelectorAll('input[name="crawler"]').forEach(input=>input.addEventListener('change',()=>{
    if(selected()==='browser_use'&&!loaded&&!loading)load();changed();
  }));
  $('browser-use-model').addEventListener('input',changed);
  $('browser-use-refresh').addEventListener('click',()=>{if(!loading&&!locked)load();});
}
