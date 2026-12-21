import {$, api, session, toast} from './shell.js';
import {initLayout, pollState, STATUS} from './workspace.js';
import {initPosts} from './posts.js';
import {analysisMode,analysisReady,analysisName,hasAI,selectedAIModel, selectedAIProfile,lockAnalysisOptions,initAnalysisOptions} from './collection-options.js';
import {crawlerReady,crawlerPayload,lockCrawlerOptions,initCrawlerOptions} from './crawler-options.js';
import {loadRecentRuns} from './recent-runs.js';
import {initCrawlConfig} from './config-dialog.js';

initLayout('collect'); const posts = initPosts();
let busy = false, submitting = false, fingerprint = '', postsLoading = false;
const crawlConfig=initCrawlConfig(updateInput);
function updateInput() {
  const lines = [...new Set($('sources').value.split('\n').map(line => line.trim()).filter(Boolean))];
  $('source-count').textContent = `${lines.length} nguồn`;
  $('source-hint').textContent = {auto:'Nhập URL trang, nhóm hoặc bài viết/video Facebook. URL bài cụ thể chỉ lấy đúng bài đó.',keyword:'Mỗi dòng là một từ khóa tìm bài.',profile:'Nhập URL tài khoản cá nhân.',page:'Nhập URL Trang / Fanpage Facebook.',group:'Nhập URL nhóm Facebook công khai.'}[$('source-mode').value];
  $('start-button').disabled = !session.token || busy || submitting || !lines.length || !analysisReady() || !crawlerReady();
  lockAnalysisOptions(busy||submitting);
  lockCrawlerOptions(busy||submitting);
  $('video-text').disabled=busy||submitting;$('video-frame-ocr').disabled=busy||submitting||!$('video-text').checked;
  $('max-posts').disabled=busy||submitting;
  for(const id of ['ocr','recent-first','source-mode'])$(id).disabled=busy||submitting;
  for(const button of document.querySelectorAll('[data-collect-kind]'))button.disabled=busy||submitting;
  for(const button of document.querySelectorAll('[data-collect-kind]'))button.setAttribute('aria-pressed',String((button.dataset.collectKind==='keyword')===($('source-mode').value==='keyword')));
  const allComments=$('all-comments').checked;
  $('all-comments').disabled=busy||submitting;
  $('max-comments').disabled=allComments||busy||submitting;
  $('max-comments').required=!allComments;
  $('comments-help').textContent=allComments?'Lấy tất cả bình luận và phản hồi Facebook cho phép tải. Có thể mất nhiều thời gian.':'0: không thu thập bình luận. Có kèm phản hồi.';
  crawlConfig.update({locked:busy||submitting,ready:analysisReady()&&crawlerReady(),model:selectedAIModel()});
}
function updateJob(job) {
  const status = job?.status || 'idle', browser = job?.action === 'browser'; busy = ['running','stopping'].includes(status);
  const analyzing=busy&&job?.phase==='analysis',extracting=busy&&job?.phase==='media',report=job?.analysis;
  $('job-badge').className = `status-badge ${status}`; $('job-badge').textContent = browser && busy ? 'Đang mở Chrome' : status === 'running' ? 'Đang thu thập' : STATUS[status] || status;
  $('activity-title').textContent = browser ? (busy ? 'Đang mở Chrome…' : 'Thiết lập trình duyệt') : ({idle:'Sẵn sàng thu thập',running:'Đang thu thập dữ liệu…',stopping:'Đang dừng và lưu dữ liệu…',completed:'Đã hoàn tất lượt thu thập',partial:'Đã thu thập một phần',failed:'Lượt thu thập gặp lỗi',cancelled:'Đã dừng thu thập',interrupted:'Lượt thu thập bị gián đoạn'}[status] || STATUS[status]);
  $('activity-description').textContent = busy ? 'Dữ liệu được lưu trong quá trình thu thập.' : job ? 'Xem kết quả bên dưới hoặc mở Lịch sử để kiểm tra chi tiết.' : 'Nhập nguồn, chọn giới hạn và bắt đầu lượt thu thập mới.';
  if(status==='stopping')$('activity-description').textContent='Đang đóng tác vụ. Nếu worker không phản hồi, hệ thống tự kết thúc riêng worker; dữ liệu đã lưu được giữ.';
  $('progress-label').textContent = browser ? 'Thiết lập phiên Facebook' : 'Nguồn đã xử lý'+(job?.crawler==='browser_use'?' · Browser Use':'');
  $('progress-count').textContent = job && !browser ? `${job.completed || 0} / ${job.total || 0}` : '—';
  $('job-progress').max = Math.max(1, job?.total || 1); $('job-progress').value = job?.completed || 0;
  $('current-source').textContent = job?.label || '';
  if(extracting){const video=job.video_text||{};$('job-badge').textContent='Đang đọc video';$('activity-title').textContent='Đang trích nội dung video…';$('activity-description').textContent='Tải video công khai, phiên âm và OCR theo lựa chọn. AI sẽ chờ bước này hoàn tất.';$('progress-label').textContent='Video đã xử lý';$('progress-count').textContent=((video.completed||0)+(video.failed||0))+' / '+(video.total||0);$('job-progress').max=Math.max(1,video.total||0);$('job-progress').value=(video.completed||0)+(video.failed||0);}
  if(analyzing){
    $('job-badge').textContent=status==='stopping'?'Đang dừng':'Đang phân tích';
    $('activity-title').textContent=status==='stopping'?'Đang dừng phân tích…':'Đang phân tích '+analysisName(report?.stage||job.analysis_mode)+'…';
    $('activity-description').textContent=status==='stopping'?'Đang dừng tác vụ phân tích. Nếu không phản hồi, hệ thống tự kết thúc worker; các kết quả đã lưu được giữ.':'Bài viết đã được lưu. Chỉ xử lý các bài của lượt thu thập này.';
    $('progress-label').textContent='Bài đã phân tích AI';$('progress-count').textContent=(report?.processed||0)+' / '+(report?.total||0);
    $('job-progress').max=Math.max(1,report?.total||0);$('job-progress').value=report?.processed||0;
  }else if(report){$('activity-description').textContent=analysisName(job.analysis_mode)+': '+report.succeeded+' kết quả mới · '+report.cached+' có sẵn · '+report.failed+' lỗi'+(hasAI(job.analysis_mode)?' · '+report.tokens+' token đã ghi nhận':'')+(report.status==='paused'?' · Đã tạm dừng phân tích, dữ liệu thu thập được giữ.':'');}
  if(!busy&&job?.video_text){const video=job.video_text;$('activity-description').textContent+=' · Video có văn bản: '+video.completed+'/'+video.total+' · Chưa xử lý được: '+(video.failed+video.limited);}
  $('crawl-analysis-results').hidden=!report?.total;
  if(!busy&&report?.message)$('activity-description').textContent+=' · '+report.message;
  if(!busy&&report&&report.status!=='completed')$('activity-title').textContent=status==='cancelled'?'Đã dừng phân tích':'Đã lưu bài · Phân tích chưa hoàn tất';
  $('crawl-analysis-results').href=hasAI(job?.analysis_mode)?'/analysis/ai':'/posts';
  for (const [index, id] of ['step-connect','step-collect','step-save','step-analyze'].entries()) {
    const done = Boolean(job && (status === 'completed' || (job.phase==='analysis'&&index<3) || (index === 0 && !browser && (busy || job.completed > 0))));
    $(id).classList.toggle('done', done); $(id).classList.toggle('active', busy && !done && index === (browser ? 0 : analyzing ? 3 : 1));
  }
  const logs = $('job-logs'), text = job?.logs?.join('\n') || 'Chưa có nhật ký cho phiên hiện tại.';
  if (logs.textContent !== text) { const bottom = logs.scrollHeight - logs.scrollTop - logs.clientHeight < 50; logs.textContent = text; if (bottom) logs.scrollTop = logs.scrollHeight; }
  $('stop-button').hidden = !busy || browser; $('stop-button').disabled = status === 'stopping'; updateInput();
  $('stop-button').textContent=analyzing?'Dừng phân tích':'Dừng thu thập';
}
const poll = pollState(state => {
  updateJob(state.current);
  const next = JSON.stringify([state.stats,state.current?.id,state.current?.status,state.current?.analysis?.processed]);
  if (next !== fingerprint && !postsLoading) {
    postsLoading = true;
    Promise.all([posts.load(),loadRecentRuns()]).then(()=>{fingerprint=next;}).catch(error=>toast(error.message)).finally(()=>{postsLoading=false;});
  }
});
$('collect-form').addEventListener('submit', async event => {
  event.preventDefault(); if (busy || submitting || !$('collect-form').reportValidity()) return;
  if(!crawlConfig.validate())return;
  submitting = true; $('form-error').hidden = true; updateInput();
  try {
    await api('/api/run', {...crawlerPayload(),sources:$('sources').value,mode:$('source-mode').value,max_posts:Number($('max-posts').value),max_comments:$('all-comments').checked?0:Number($('max-comments').value),all_comments:$('all-comments').checked,ocr:$('ocr').checked,recent_first:$('recent-first').checked,video_text:$('video-text').checked,video_frame_ocr:$('video-text').checked&&$('video-frame-ocr').checked,analysis_mode:analysisMode(),ai_model:selectedAIModel(),ai_profile_id:selectedAIProfile()});
    await poll(); toast('Đã bắt đầu thu thập.');
  } catch (error) { $('form-error').textContent = error.message; $('form-error').hidden = false; }
  finally { submitting = false; updateInput(); }
});
$('all-comments').addEventListener('change',updateInput);
$('video-text').addEventListener('change',updateInput);
$('sources').addEventListener('input', updateInput); $('source-mode').addEventListener('change', updateInput);
initAnalysisOptions(updateInput);
initCrawlerOptions(updateInput);
$('stop-button').addEventListener('click', async () => { $('stop-button').disabled = true; try { await api('/api/stop', {}, {timeout:8000}); await poll(); } catch (error) { toast(error.message); $('stop-button').disabled = false; } });
$('toggle-logs').addEventListener('click', () => { $('job-logs').hidden = !$('job-logs').hidden; $('toggle-logs').textContent = $('job-logs').hidden ? 'Xem nhật ký' : 'Thu gọn nhật ký'; $('toggle-logs').setAttribute('aria-expanded', String(!$('job-logs').hidden)); });
updateInput();
for(const button of document.querySelectorAll('[data-collect-kind]'))button.addEventListener('click',()=>{
 $('source-mode').value=button.dataset.collectKind==='keyword'?'keyword':'auto';
 for(const item of document.querySelectorAll('[data-collect-kind]'))item.setAttribute('aria-pressed',String(item===button));
 $('sources').placeholder=button.dataset.collectKind==='keyword'?'Nhập từ khóa tìm kiếm, mỗi dòng một từ khóa':'URL trang, nhóm hoặc bài viết/video Facebook; mỗi dòng một URL';updateInput();
});
