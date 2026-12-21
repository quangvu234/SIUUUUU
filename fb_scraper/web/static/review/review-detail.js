import {$,api,el,session} from './shell.js';
import {initLayout,date,priorityPill,EDITORIAL_LABELS,editorialTone} from './workspace.js';
import {renderArticle} from './post-detail.js';
import {renderAIResult} from './ai-result.js';
import {alertReview,alertReviewLabels} from './alert-review.js';
import {listURL} from './review-links.js';

initLayout('posts');
const params=new URLSearchParams(location.search),back=listURL(params),tabs=[...document.querySelectorAll('[data-detail-tab]')];
$('detail-back').href=$('detail-list-link').href=back;
let sequence=0;
function activate(name,update=true){
 if(!tabs.some(tab=>tab.dataset.detailTab===name))name='content';
 for(const tab of tabs){const active=tab.dataset.detailTab===name;tab.setAttribute('aria-selected',String(active));tab.tabIndex=active?0:-1;$(tab.getAttribute('aria-controls')).hidden=!active;}
 if(update)history.replaceState(null,'',location.pathname+location.search+'#'+name);
}
for(const [index,tab] of tabs.entries()){
 tab.addEventListener('click',()=>activate(tab.dataset.detailTab));
 tab.addEventListener('keydown',event=>{
  if(!['ArrowLeft','ArrowRight','Home','End'].includes(event.key))return;
  event.preventDefault();const next=event.key==='Home'?0:event.key==='End'?tabs.length-1:(index+(event.key==='ArrowRight'?1:-1)+tabs.length)%tabs.length;
  activate(tabs[next].dataset.detailTab);tabs[next].focus();
 });
}
async function load(){
 const ticket=++sequence;$('detail-error').hidden=true;$('detail-refresh').disabled=true;
 try{
  const selected=params.get('selected'),postId=params.get('post_id'),postKey=params.get('post');
  let record=null,post;
  if(selected){
   if(!/^\d+$/.test(selected))throw new Error('Mã lần phân tích không hợp lệ.');
   record=await api('/api/analysis/ai/assessments/'+selected);
   if(postId&&String(record.post_id)!==postId)throw new Error('Kết quả không thuộc bài viết đã chọn.');
   post=await api('/api/analysis/posts/'+record.post_id);
  }else{
   if(postId&&/^\d+$/.test(postId))post=await api('/api/analysis/posts/'+postId);
   else if(postKey)post=await api('/api/posts/'+encodeURIComponent(postKey));
   else throw new Error('Thiếu mã bài viết. Hãy chọn bài từ danh sách.');
   const history=await api('/api/analysis/ai/posts/'+post.id);record=history.items[0]||null;
  }
  if(ticket!==sequence)return;
  if(record&&post.ai_assessment?.legacy_profile)record.can_review=false;
  if(record&&['scam','legit','uncertain'].includes(record.result.suggested_label))record.can_review=false;
  if(record&&post.data_version!==record.data_version){record.stale=true;record.can_review=false;}
  $('detail-analyze').href='/analysis/ai?selected='+post.id;
  $('detail-subtitle').textContent=(post.author||'Nguồn chưa rõ')+' · '+date(post.posted_at||post.collected_at);
  const level=$('detail-level'),decision=record?.result.alert?.decision;
  level.className='risk-pill '+(decision&&!record.stale?'signal-'+editorialTone(decision):'unassessed');
  level.textContent=post.ai_assessment?.legacy_profile?'Chưa phân tích theo tiêu chí hiện hành':record?.stale?'Cần phân tích lại':EDITORIAL_LABELS[decision]||(record?'Đã phân tích':'Chưa phân tích');
  $('detail-priority').replaceChildren(...(record?.result.alert?.priority?[priorityPill(record.result.alert.priority)]:[]));
  const reviewState=()=>{const verdict=record?.human_review?.verdict;$('detail-review-status').textContent=['correct','incorrect'].includes(verdict)?'Đã kiểm duyệt · '+alertReviewLabels[verdict]:'Chưa kiểm duyệt'+(verdict==='needs_evidence'?' · Cần thêm bằng chứng':'');};reviewState();
  $('detail-saved').hidden=true;
  renderArticle(post,$('queue-content'),{includeAI:false,initialTab:'content'});
  if(record){
   renderAIResult($('queue-decision'),record,{includeReview:false,includeSupplementary:false});
   $('detail-review').replaceChildren(alertReview(record,{headingText:'Bạn đánh giá kết quả phân tích này thế nào?',reload:load,onSaved:()=>{reviewState();$('detail-saved').hidden=false;}}));
  }else{
   for(const id of ['queue-decision','detail-review']){
    const link=el('a','primary-button','Phân tích bài này');link.href='/analysis/ai?selected='+post.id;
    $(id).replaceChildren(el('p','empty','Bài viết chưa có kết quả phân tích hiện hành. Phân tích trước khi kiểm duyệt.'),link);
   }
  }
  $('detail-body').hidden=false;activate(location.hash.slice(1)||(params.get('tab')==='ai'?'analysis':'content'),false);
 }catch(error){if(ticket!==sequence)return;$('detail-body').hidden=true;$('detail-error').textContent=error.message;$('detail-error').hidden=false;$('detail-subtitle').textContent='Chưa mở được chi tiết bài viết.';}
 finally{if(ticket===sequence)$('detail-refresh').disabled=false;}
}
$('detail-refresh').addEventListener('click',load);
api('/api/state').then(state=>{session.token=state.token;return load();}).catch(error=>{$('detail-error').textContent=error.message;$('detail-error').hidden=false;});
