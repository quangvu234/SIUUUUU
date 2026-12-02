// Nhật ký cào và tìm thực thể trong dữ liệu đã thu thập.
import {$, api, el, fmt} from './shell.js';
import {day, empty, guard, openPost} from './analysis-review.js';

const STATUS = {running:'Đang chạy', completed:'Hoàn tất', partial:'Một phần', failed:'Lỗi', cancelled:'Đã dừng', interrupted:'Gián đoạn'};

export async function loadRuns() {
  const data = await api('/api/analysis/runs');
  const body = $('runs-table').tBodies[0]; body.replaceChildren();
  for (const run of data.runs) {
    const tr = el('tr');
    for (const value of [`#${run.id}`, day(run.started_at, true), STATUS[run.status] || run.status,
      fmt(run.posts_found), fmt(run.posts_saved), fmt(run.posts_filtered), fmt(run.comments_found), fmt(run.errors)]) tr.append(el('td', '', value));
    const action = el('td'); const button = el('button', 'text-button', 'Chi tiết'); button.type = 'button';
    button.addEventListener('click', () => {
      const box = $('run-detail'); box.hidden = false; box.replaceChildren(el('h3', '', `Lượt #${run.id}`),
        el('p', '', `Kết thúc: ${day(run.finished_at, true)} · ${run.stop_reason || 'Đang chạy'}`),
        el('pre', 'content', JSON.stringify({configuration: run.config, errors: run.error_details}, null, 2)));
    }); action.append(button); tr.append(action); body.append(tr);
  }
  $('runs-note').textContent = data.runs.length ? `${data.runs.length} lượt gần nhất. Bài tìm thấy gồm cả bài cũ và bài bị lọc; bình luận là số mới được lưu.` : 'Chưa có lượt cào nào.';
}

export async function loadEntities() {
  const params = new URLSearchParams({type: $('entity-type').value, value: $('entity-value').value.trim()});
  const data = await api(`/api/analysis/entities?${params}`);
  const box = $('entity-results'); box.replaceChildren();
  if (!data.entities.length) { box.append(empty('Không có thực thể phù hợp.')); return; }
  const table = el('table'); const body = el('tbody'); table.append(body);
  for (const item of data.entities) {
    const tr = el('tr'); const link = el('button', 'link-button', `Bài #${item.owner_post_id}`); link.type = 'button';
    link.addEventListener('click', guard(() => openPost(item.owner_post_id)));
    const owner = el('td'); owner.append(link);
    tr.append(el('td', 'mono', item.entity_type), el('td', 'mono', item.value_norm), owner,
      el('td', '', item.comment_id ? 'Bình luận' : item.evidence_source === 'ocr' ? 'OCR' : 'Bài viết')); body.append(tr);
  }
  box.append(table);
}

export function initResearch() {
  $('refresh-runs')?.addEventListener('click', guard(loadRuns));
  $('entity-form')?.addEventListener('submit', guard(async event => { event.preventDefault(); await loadEntities(); }));
}
