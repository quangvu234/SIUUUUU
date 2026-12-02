import {$, api, session, toast} from './shell.js';
import {initLayout, pollState, STATUS} from './workspace.js';
import {initPosts} from './posts.js';

initLayout('collect'); const posts = initPosts();
let busy = false, submitting = false, fingerprint = '';
function updateInput() {
  const lines = [...new Set($('sources').value.split('\n').map(line => line.trim()).filter(Boolean))];
  $('source-count').textContent = `${lines.length} nguồn`;
  $('source-hint').textContent = {auto:'Tự nhận diện từ khóa hoặc URL Facebook.',keyword:'Mỗi dòng là một từ khóa tìm bài.',profile:'Nhập URL tài khoản cá nhân.',page:'Nhập URL Trang / Fanpage Facebook.',group:'Nhập URL nhóm Facebook công khai.'}[$('source-mode').value];
  $('start-button').disabled = !session.token || busy || submitting || !lines.length;
}
function updateJob(job) {
  const status = job?.status || 'idle', browser = job?.action === 'browser'; busy = ['running','stopping'].includes(status);
  $('job-badge').className = `status-badge ${status}`; $('job-badge').textContent = browser && busy ? 'Đang mở Chrome' : status === 'running' ? 'Đang thu thập' : STATUS[status] || status;
  $('activity-title').textContent = browser ? (busy ? 'Đang mở Chrome…' : 'Thiết lập trình duyệt') : ({idle:'Sẵn sàng thu thập',running:'Đang thu thập dữ liệu…',stopping:'Đang dừng và lưu dữ liệu…',completed:'Đã hoàn tất lượt thu thập',partial:'Đã thu thập một phần',failed:'Lượt thu thập gặp lỗi',cancelled:'Đã dừng thu thập',interrupted:'Lượt thu thập bị gián đoạn'}[status] || STATUS[status]);
  $('activity-description').textContent = busy ? 'Dữ liệu được lưu trong quá trình thu thập.' : job ? 'Xem kết quả bên dưới hoặc mở Lịch sử để kiểm tra chi tiết.' : 'Nhập nguồn, chọn giới hạn và bắt đầu lượt thu thập mới.';
  $('progress-label').textContent = browser ? 'Thiết lập phiên Facebook' : 'Nguồn đã xử lý';
  $('progress-count').textContent = job && !browser ? `${job.completed || 0} / ${job.total || 0}` : '—';
  $('job-progress').max = Math.max(1, job?.total || 1); $('job-progress').value = job?.completed || 0;
  $('current-source').textContent = job?.label || '';
  for (const [index, id] of ['step-connect','step-collect','step-save'].entries()) {
    const done = Boolean(job && (status === 'completed' || (index === 0 && !browser && (busy || job.completed > 0))));
    $(id).classList.toggle('done', done); $(id).classList.toggle('active', busy && !done && index === (browser ? 0 : 1));
  }
  const logs = $('job-logs'), text = job?.logs?.join('\n') || 'Chưa có nhật ký cho phiên hiện tại.';
  if (logs.textContent !== text) { const bottom = logs.scrollHeight - logs.scrollTop - logs.clientHeight < 50; logs.textContent = text; if (bottom) logs.scrollTop = logs.scrollHeight; }
  $('stop-button').hidden = !busy || browser; $('stop-button').disabled = status === 'stopping'; updateInput();
}
const poll = pollState(async state => {
  updateJob(state.current);
  const next = JSON.stringify([state.stats,state.current?.id,state.current?.status]);
  if (next !== fingerprint) { await posts.load(); fingerprint = next; }
});
$('collect-form').addEventListener('submit', async event => {
  event.preventDefault(); if (busy || submitting || !$('collect-form').reportValidity()) return;
  submitting = true; $('form-error').hidden = true; updateInput();
  try {
    await api('/api/run', {sources:$('sources').value,mode:$('source-mode').value,max_posts:Number($('max-posts').value),max_comments:Number($('max-comments').value),ocr:$('ocr').checked,recent_first:$('recent-first').checked,scam_filter:$('scam-filter').checked});
    await poll(); toast('Đã bắt đầu thu thập.');
  } catch (error) { $('form-error').textContent = error.message; $('form-error').hidden = false; }
  finally { submitting = false; updateInput(); }
});
$('sources').addEventListener('input', updateInput); $('source-mode').addEventListener('change', updateInput);
$('stop-button').addEventListener('click', async () => { $('stop-button').disabled = true; try { await api('/api/stop', {}); await poll(); } catch (error) { toast(error.message); $('stop-button').disabled = false; } });
$('toggle-logs').addEventListener('click', () => { $('job-logs').hidden = !$('job-logs').hidden; $('toggle-logs').textContent = $('job-logs').hidden ? 'Xem nhật ký' : 'Thu gọn nhật ký'; $('toggle-logs').setAttribute('aria-expanded', String(!$('job-logs').hidden)); });
updateInput();
