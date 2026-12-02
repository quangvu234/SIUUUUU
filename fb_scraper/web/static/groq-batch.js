import {$,api,el,toast} from './shell.js';

let configured=false,dirty=false,working=false,state={status:'idle'},onChange=()=>{};
const active=()=>['running','waiting','pausing'].includes(state.status);
const names={idle:'Chưa chạy',running:'Đang phân tích',waiting:'Đang chờ hạn mức',pausing:'Đang tạm dừng',paused:'Đã tạm dừng',completed:'Đã xử lý hết hàng đợi'};
function paint(){
  $('groq-batch-start').disabled=!configured||dirty||working||active();
  $('groq-batch-start').textContent='Phân tích tất cả'+(state.available_posts!==undefined?' '+state.available_posts:'')+' bài viết';
  $('groq-batch-pause').hidden=!active();$('groq-batch-pause').disabled=working||state.status==='pausing';
  $('groq-batch-resume').hidden=state.status!=='paused'||!state.pending;
  $('groq-batch-resume').disabled=!configured||dirty||working;
  $('groq-batch-status').textContent=(names[state.status]||state.status)+(state.total?' · '+state.processed+'/'+state.total+' bài':'')+
    (state.current_post_id?' · Bài #'+state.current_post_id:'');
  $('groq-batch-progress').max=Math.max(1,state.total||0);$('groq-batch-progress').value=state.processed||0;
  $('groq-batch-counts').textContent=state.total ? 'Kết quả mới: '+state.done+' · Dùng cache: '+state.cached+' · Lỗi: '+state.failed+' · Còn chờ: '+state.pending+' · Token đã ghi nhận: '+(state.tokens||0) : '';
  const remaining=state.next_retry_at?Math.max(0,Math.ceil(state.next_retry_at-Date.now()/1000)):0;
  $('groq-batch-message').textContent=(state.message||'')+(remaining?' · Chờ khoảng '+remaining+' giây.':'');
  const errors=$('groq-batch-errors');errors.replaceChildren();
  for(const item of state.errors||[]){
    const row=el('p'),link=el('a','','Bài #'+item.post_id);link.href='/analysis/groq?selected='+item.post_id;
    row.append(link,el('span','',' · '+item.error));errors.append(row);
  }
}
export function configureBatch(ready,changed){configured=ready;dirty=changed;paint();}
export function batchActive(){return active();}
export async function loadBatch(){
  const old=active();state=await api('/api/analysis/groq/batch');paint();
  onChange(active(),old&&!active());
}
export function initBatch(changed){
  onChange=changed;
  for(const [id,action] of [['start','start'],['pause','pause'],['resume','resume']]){
    $('groq-batch-'+id).addEventListener('click',async()=>{
      if(working)return;working=true;paint();
      try{state=await api('/api/analysis/groq/batch/'+action,{});paint();onChange(active(),false);}
      catch(error){toast(error.message);$('groq-batch-message').textContent=error.message;}
      finally{working=false;paint();}
    });
  }
  const timer=setInterval(()=>loadBatch().catch(error=>{$('groq-batch-message').textContent=error.message;}),2000);
  addEventListener('pagehide',()=>clearInterval(timer),{once:true});
}
