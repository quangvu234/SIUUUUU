import {api, el} from './shell.js';
import {date} from './workspace.js';

const labels={scam:'Có dấu hiệu lừa đảo',legit:'Có vẻ hợp lệ',uncertain:'Chưa đủ thông tin'};
const intents={job_seeking:'Người tìm việc',recruitment:'Tuyển dụng',investment:'Đầu tư',warning_or_news:'Cảnh báo / tin tức',other:'Nội dung khác',mixed_unknown:'Chưa rõ / nhiều mục đích'};
export function renderGroqResult(root, record) {
  root.replaceChildren();
  const result=record.result;
  root.append(el('p','groq-verdict groq-'+result.suggested_label,'Đề xuất AI: '+labels[result.suggested_label]),
    el('p','muted','Mục đích bài: '+intents[result.intent]),el('p','groq-reason',result.reason));
  if (record.cached) root.append(el('p','groq-status','Đang dùng kết quả đã có, không gọi lại API.'));
  if (record.stale) root.append(el('p','groq-status','Nội dung đã thay đổi sau lần phân tích này. Hãy xem lại hoặc phân tích lại.'));
  if (record.input_snapshot.truncated) root.append(el('p','groq-status','Đầu vào bị cắt theo giới hạn ký tự. Kết quả chỉ dựa trên phần đã gửi.'));
  if (result.evidence.length) {
    root.append(el('h3','','Bằng chứng được trích'));
    for (const item of result.evidence) {
      const quote=el('blockquote','groq-quote');quote.append(el('small','muted',item.source_id),el('p','',item.quote));root.append(quote);
    }
  }
  if (result.missing_information.length) {
    root.append(el('h3','','Cần kiểm tra thêm'));const list=el('ul');
    for (const item of result.missing_information) list.append(el('li','',item));root.append(list);
  }
  root.append(el('p','muted',date(record.created_at)+' · '+record.model+' · '+record.prompt_version+
    (record.usage.total_tokens!==undefined ? ' · '+record.usage.total_tokens+' token' : '')));
  root.append(el('p','muted','Đây là gợi ý từ AI, có thể sai. Hãy đối chiếu nội dung trước khi lưu nhãn thủ công.'));
}

export async function loadGroqHistory(root, postId) {
  const data=await api('/api/analysis/groq/posts/'+postId);
  if (!data.items.length) {root.replaceChildren(el('p','empty','Bài này chưa được phân tích bằng Groq.'));return;}
  renderGroqResult(root,data.items[0]);
  if (data.items.length>1) {
    const history=el('details'),body=el('div');history.append(el('summary','','Các lần phân tích trước ('+(data.items.length-1)+', tối đa 20 lần gần nhất)'),body);
    for (const item of data.items.slice(1)) {
      const entry=el('details'),result=el('div');entry.append(el('summary','',date(item.created_at)+' · '+item.model),result);
      renderGroqResult(result,item);body.append(entry);
    }
    root.append(history);
  }
}

// Chỉ tạo liên kết khi mở chi tiết; không gọi Groq và không tự suy luận.
export function groqPostPanel(postId) {
  const panel=el('div','groq-form'),link=el('a','primary-button','Mở phân tích AI cho bài này');
  link.href='/analysis/groq?selected='+encodeURIComponent(postId);
  panel.append(el('h3','','Phân tích AI bằng Groq'),
    el('p','','Dùng key Groq của bạn để phân tích nội dung, chữ OCR và bình luận khớp định danh tác giả. Kết quả AI được lưu riêng để đối chiếu khi duyệt.'),link);
  return panel;
}
