import {$,api,el,toast} from './shell.js';

let configured=false,dirty=false,working=false,state={status:'idle'},onChange=()=>{},profileId='',profiles=[],profileReady=false;
let selectedRun=new URLSearchParams(location.search).get('crawl_run_id')||'',includeStale=false,selectionReady=false,requestSequence=0,optionsVersion='',errorText='';
const active=()=>['running','waiting','pausing'].includes(state.status);
const names={idle:'Chưa chạy',running:'Đang phân tích',waiting:'Đang chờ hạn mức',pausing:'Đang tạm dừng',paused:'Đã tạm dừng',completed:'Đã xử lý hết hàng đợi'};
function paint(){
  $('ai-batch-summary').textContent=state.requires_new_run?'Hàng đợi thuộc tiêu chí cũ · chọn phạm vi để bắt đầu lượt mới':state.total?(names[state.status]||state.status)+' · '+state.processed+'/'+state.total+' bài · '+state.failed+' lỗi':'Chọn lượt crawl để phân tích các bài còn thiếu kết quả';
  $('ai-batch-start').disabled=!(profileId?profiles.find(row=>row.id===profileId)?.configured:profiles.some(row=>row.configured)||configured)||!profileReady||dirty||working||active()||!selectionReady||!state.selection?.eligible_posts;
  $('ai-batch-start').textContent='Phân tích '+(state.selection?.eligible_posts??0)+(includeStale?' bài cần xử lý':' bài chưa phân tích');
  $('ai-batch-profile').disabled=working||active();
  $('ai-batch-run').disabled=$('ai-batch-include-stale').disabled=working||active();
  const selection=state.selection;
  $('ai-batch-selection').textContent=!selectionReady?'Đang đếm bài trong phạm vi đã chọn…':
    'Tổng: '+selection.total_posts+' · Chưa phân tích: '+selection.unanalysed_posts+' · Đã có kết quả: '+selection.analysed_posts+' · Nội dung thay đổi: '+selection.stale_posts+
    (!selection.eligible_posts?' · Không còn bài cần xử lý trong lựa chọn này.':'');
  const nextOptions=JSON.stringify(state.runs||[]);
  if(optionsVersion!==nextOptions){
    optionsVersion=nextOptions;
    $('ai-batch-run').replaceChildren(new Option('Toàn bộ dữ liệu · chỉ bài chưa phân tích',''),...(state.runs||[]).map(run=>
      new Option('Lượt #'+run.id+' · '+new Date(run.started_at).toLocaleString('vi-VN')+' · '+({completed:'Hoàn tất',failed:'Lỗi',partial:'Có lỗi một phần',interrupted:'Gián đoạn',cancelled:'Đã dừng',running:'Đang thu thập'}[run.status]||run.status)+' · '+run.unanalysed_posts+' chưa phân tích / '+run.total_posts+' bài',run.id)));
  }
  $('ai-batch-run').value=selectedRun;$('ai-batch-include-stale').checked=includeStale;
  $('ai-batch-pause').hidden=!active();$('ai-batch-pause').disabled=working||state.status==='pausing';
  const savedConfigured=state.profile_id?profiles.find(row=>row.id===state.profile_id)?.configured:configured;
  $('ai-batch-resume').hidden=state.requires_new_run||state.status!=='paused'||!state.pending;
  $('ai-batch-resume').disabled=!savedConfigured||dirty||working;
  $('ai-batch-retry').hidden=state.requires_new_run||active()||!state.failed;
  $('ai-batch-retry').disabled=!savedConfigured||dirty||working;
  $('ai-batch-retry').textContent=(state.pending?'Tiếp tục + thử lại ':'Thử lại ')+(state.failed||0)+' bài lỗi';
  $('ai-batch-retry-help').hidden=$('ai-batch-retry').hidden;
  $('ai-batch-status').textContent=(names[state.status]||state.status)+(state.total?' · '+state.processed+'/'+state.total+' bài':'')+
    (state.run_id?' · Lượt crawl #'+state.run_id:'')+(state.current_post_id?' · Bài #'+state.current_post_id:'');
  $('ai-batch-scope').hidden=!state.total;
  $('ai-batch-scope').textContent='Phạm vi hàng đợi đã lưu: '+(state.post_ids?.length?state.post_ids.length+' bài đã chọn':state.run_id?'lượt crawl #'+state.run_id:'toàn bộ dữ liệu')+
    (state.stage_plan?' · Theo cấu hình từng bước':state.profile_name?' · Cấu hình: '+state.profile_name:'')+'. Tiếp tục / Thử lại dùng hàng đợi này; nút Phân tích phía trên tạo hàng đợi theo lựa chọn mới.';
  $('ai-batch-progress').max=Math.max(1,state.total||0);$('ai-batch-progress').value=state.processed||0;
  $('ai-batch-counts').textContent=state.total ? 'Kết quả mới: '+state.done+' · Dùng cache: '+state.cached+' · Lỗi: '+state.failed+' · Còn chờ: '+state.pending+' · Token đã ghi nhận: '+(state.tokens||0) : '';
  const remaining=state.next_retry_at?Math.max(0,Math.ceil(state.next_retry_at-Date.now()/1000)):0;
  if(state.skipped)$('ai-batch-counts').textContent+=' · Gate bỏ qua: '+state.skipped;
  if(state.existing)$('ai-batch-counts').textContent+=' · Đã có kết quả, bỏ qua: '+state.existing;
  $('ai-batch-message').textContent=errorText||(state.requires_new_run?'Kết quả cũ không được tính là đã phân tích theo bộ tiêu chí mới. Bắt đầu tạo hàng đợi mới; chưa tự gửi lại bài nào.':state.message||'')+(remaining?' · Chờ khoảng '+remaining+' giây.':'');
  const errors=$('ai-batch-errors');errors.replaceChildren();
  for(const item of state.errors||[]){
    const row=el('p'),link=el('a','','Bài #'+item.post_id);link.href='/analysis/ai?selected='+item.post_id;
    row.append(link,el('span','',' · '+item.error));errors.append(row);
  }
}
export function configureBatch(ready,changed){configured=ready;dirty=changed;paint();}
export function batchActive(){return active();}
export async function loadBatch(){
  const sequence=++requestSequence,params=new URLSearchParams({include_stale:String(includeStale)});
  if(selectedRun)params.set('run_id',selectedRun);
  const next=await api('/api/analysis/ai/batch?'+params);
  if(sequence!==requestSequence)return;
  const old=active();state=next;selectionReady=Boolean(state.selection);paint();
  onChange(active(),old&&!active());
}
export function initBatch(changed){
  api('/api/analysis/ai/profiles').then(data=>{profiles=data.items;profileId=Object.values(data.stage_assignments||{}).some(Boolean)?'':data.active_id;profileReady=true;$('ai-batch-profile').replaceChildren(new Option('Theo cấu hình từng bước',''),...profiles.map(row=>new Option(row.name+' · '+row.model,row.id)));$('ai-batch-profile').value=profileId;paint();}).catch(error=>toast(error.message));
  $('ai-batch-profile').addEventListener('change',()=>{profileId=$('ai-batch-profile').value;paint();});
  onChange=changed;
  for(const id of ['ai-batch-run','ai-batch-include-stale'])$(id).addEventListener('change',()=>{
    selectedRun=$('ai-batch-run').value;includeStale=$('ai-batch-include-stale').checked;selectionReady=false;errorText='';paint();
    loadBatch().catch(error=>{errorText=error.message;paint();});
  });
  for(const [id,action] of [['start','start'],['pause','pause'],['resume','resume'],['retry','retry-failed']]){
    $('ai-batch-'+id).addEventListener('click',async()=>{
      if(working)return;working=true;errorText='';++requestSequence;paint();
      const payload=action==='start'?{run_id:selectedRun?Number(selectedRun):null,include_stale:includeStale,...(profileId?{profile_id:profileId}:{})}:{};
      try{state={...state,...await api('/api/analysis/ai/batch/'+action,payload)};paint();onChange(active(),false);await loadBatch();}
      catch(error){errorText=error.message;toast(error.message);}
      finally{working=false;paint();}
    });
  }
  const timer=setInterval(()=>loadBatch().catch(error=>{selectionReady=false;errorText=error.message;paint();}),2000);
  addEventListener('pagehide',()=>clearInterval(timer),{once:true});
}
