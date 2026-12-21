import {api, el, iconEl} from './shell.js';
import {date, editorialTone, priorityPill, EDITORIAL_LABELS} from './workspace.js';
import {timedEvidence} from './media.js';
import {alertReview} from './alert-review.js';
import {commentSentiment} from './comment-sentiment.js';

const labels={needs_verification:'Có tuyên bố cần kiểm chứng',no_claims:'Không có tuyên bố cần kiểm chứng',insufficient_data:'Thiếu dữ liệu',scam:'Kết quả lừa đảo lịch sử',legit:'Kết quả lừa đảo lịch sử',uncertain:'Kết quả lừa đảo lịch sử'};
const intents={news:'Đưa tin',opinion:'Bình luận / ý kiến',quotation:'Trích dẫn / phản bác',satire:'Châm biếm',call_to_action:'Kêu gọi hành động',other:'Nội dung khác',mixed_unknown:'Chưa rõ / nhiều hình thức'};
const stances={endorse:'Tán thành phát biểu trong văn bản',rebut:'Trích để phản bác',report_neutral:'Tường thuật trung lập',unclear:'Chưa rõ'};
const signalNames={incitement_violence:'Kêu gọi / đe dọa bạo lực',call_unlawful_action:'Hành động cụ thể cần đối chiếu pháp luật',hate_speech:'Lời thù ghét nhóm được bảo vệ',defamation:'Cáo buộc cá nhân cần đối chiếu',disinformation_claim:'Tuyên bố cần nguồn bác bỏ độc lập',coordinated_amplification:'Phát tán phối hợp cần bằng chứng độc lập'};

function disclosure(title,className='ai-disclosure',open=false){
  const node=el('details',className);node.open=open;node.append(el('summary','',title));return node;
}
function stageAudit(root,record){
  const steps=record.config_snapshot?.stage_routing;if(!steps)return;
  const names={post:'Bài viết',image:'Ảnh · OCR',video:'Âm thanh/video · phiên âm, OCR'};
  for(const [label,profile] of [[names[steps.primary_stage]||'Nội dung',steps.primary],['Bình luận',steps.comments]]){
    if(profile)root.append(el('p','muted',label+': '+profile.name+' · '+profile.model+' · '+profile.provider));
  }
}
function sourceLabel(id){
  if(id==='title')return 'Tiêu đề';
  return id.startsWith('kb:')?'Tài liệu KB đối chiếu':id.startsWith('transcript:')?'Lời phiên âm':id.startsWith('frame_ocr:')?'Chữ trong khung hình video':id==='post'||id==='post:tail'?'Nội dung bài viết':id.startsWith('ocr:')?'Chữ trong ảnh bài viết':id.includes(':ocr:')?'Chữ trong ảnh bình luận tác giả':'Bình luận tác giả';
}
const evidenceKey=item=>JSON.stringify([item.source_id,item.quote,item.media||null]);
export function evidenceNode(record,item){
  const quote=el('blockquote','ai-quote');
  const kind=item.source_id.startsWith('kb:')?'kb':item.source_id.startsWith('transcript:')?'audio':item.source_id.includes('ocr:')?'image':'text';
  quote.dataset.sourceKind=kind;
  quote.append(el('small','evidence-source',sourceLabel(item.source_id)),el('p','',item.quote));
  quote.title='Nguồn: '+item.source_id;
  const playback=timedEvidence(record,item);if(playback)quote.append(playback);
  const reference=record.input_snapshot?.kb_snapshot?.items.find(entry=>entry.source_id===item.source_id);
  if(reference){
    const info=el('p','muted',reference.title+' · phiên bản '+reference.revision);
    try{const url=new URL(reference.source_url);if(['http:','https:'].includes(url.protocol)){const link=el('a','','Mở tài liệu đối chiếu');link.href=url.href;link.target='_blank';link.rel='noopener noreferrer';info.append(' · ',link);}}catch{}
    quote.append(info);
  }
  return quote;
}
function renderAxes(root,record){
  const value=record.result;
  if(value.analysis_version!=='two-axis-v1')return;
  const panel=el('section','two-axis-result');panel.setAttribute('aria-label','Hai trục phân tích');
  const triage={no_action:'Không yêu cầu xử lý bổ sung',low:'Ưu tiên thấp',review:'Cần người duyệt',priority_review:'Ưu tiên người duyệt xem trước'};
  const uncertainty={low:'Thấp',medium:'Trung bình',high:'Cao'};
  const summary=el('div','ai-context-summary');
  summary.append(el('span','ai-context-label',triage[value.triage]||'Chưa xếp ưu tiên'),el('span','muted','Mức bất định: '+(uncertainty[value.uncertainty]||'Chưa đánh giá')));panel.append(summary);
  if(value.insufficient_reason)panel.append(el('p','ai-status','Thiếu dữ liệu: '+({missing_context:'Thiếu ngữ cảnh',ocr_unreadable:'Chưa đọc được chữ trong ảnh',truncated:'Nội dung đã bị cắt',too_short:'Văn bản quá ngắn'}[value.insufficient_reason]||value.insufficient_reason)));
  if(value.attribution_warning)panel.append(el('p','ai-status','Bài chia sẻ lại chưa tách rõ lời dẫn và nội dung gốc.'));
  const signals=value.risk_signals||[],flagged=signals.filter(s=>s.present===true||s.candidate_present===true);
  const checklist=disclosure('Tín hiệu và ngữ cảnh · '+flagged.length+' chi tiết cần xem','ai-disclosure ai-checklist',flagged.length>0);
  checklist.append(el('p','muted','Quan hệ với phát biểu: '+stances[value.author_stance]),el('p','muted','Các dấu hiệu cần đối chiếu nguồn, chưa phải kết luận vi phạm.'));
  for(const signal of signals){
    const row=disclosure(signalNames[signal.type]+' · '+(signal.assessment_status==='not_assessed'?'Chưa đánh giá':signal.present===true?'Có dấu hiệu trong nguồn':signal.present===false?'Không quan sát thấy':signal.candidate_present?'Cần đối chiếu độc lập':'Chưa xác minh độc lập'),'two-axis-signal');
    row.append(el('p','','Ngữ cảnh: '+stances[signal.stance]+(signal.explicitness?' · '+(signal.explicitness==='explicit'?'Thể hiện trực tiếp':'Cần suy giải ngữ cảnh'):'')));
    if(signal.assessment_status==='requires_external_verification')row.append(el('p','muted','Cần người duyệt và bằng chứng độc lập; AI chưa xác nhận pháp lý, tính sai lệch hay sự phối hợp.'));
    const seen=new Set();
    for(const proof of [signal.evidence,signal.stance_evidence].filter(Boolean)){
      const key=evidenceKey(proof);if(seen.has(key))continue;seen.add(key);row.append(evidenceNode(record,proof));
    }
    checklist.append(row);
  }
  panel.append(checklist);root.append(panel);
}
export function renderAIResult(root,record,{includeReview=true,includeSupplementary=true}={}){
  root.replaceChildren();root.classList.add('ai-report');
  const media=record.input_snapshot?.media_coverage;
  if(media)root.append(el('p',media.without_text?'ai-status':'muted','Âm thanh/video có văn bản: '+media.with_text+' / '+media.total+(media.without_text?'. Còn nội dung media chưa đọc được; kết quả chỉ dựa trên phần đã trích xuất.':'. Đã đưa phiên âm/OCR vào đầu vào phân tích.')));
  if(record.result.analysis_version==='editorial-alert-v1'){renderEditorial(root,record,{includeReview,includeSupplementary});return;}
  const result=record.result,input=record.input_snapshot||{},claims=result.claims||[];
  const overview=el('div','ai-result-summary'),reason=el('p','ai-reason',result.reason);
  overview.append(el('p','ai-verdict ai-'+result.suggested_label,'Đề xuất AI: '+(labels[result.suggested_label]||'Chưa rõ')),reason);
  if(result.reason?.length>260){
    reason.classList.add('ai-reason-short');const more=el('button','text-button ai-read-more','Đọc đầy đủ nhận định');more.type='button';more.setAttribute('aria-expanded','false');
    more.addEventListener('click',()=>{const expanded=more.getAttribute('aria-expanded')!=='true';more.setAttribute('aria-expanded',String(expanded));reason.classList.toggle('ai-reason-short',!expanded);more.textContent=expanded?'Thu gọn nhận định':'Đọc đầy đủ nhận định';});overview.append(more);
  }
  root.append(overview);
  if(record.stale)root.append(el('p','ai-status','Nội dung đã thay đổi sau lần phân tích này. Hãy xem lại hoặc phân tích lại.'));
  if(input.truncated)root.append(el('p','ai-status','Đầu vào bị cắt theo giới hạn ký tự. Kết quả chỉ dựa trên phần đã gửi.'));
  if(result.media_flags?.length)root.append(el('p','ai-status','Cần đối chiếu lại số liệu trong OCR/phiên âm: '+result.media_flags.join(', ')+'.'));
  renderAxes(root,record);
  const seen=new Set();
  const additional=[...(result.evidence||[]),...claims].filter(item=>{if(!item.source_id||!item.quote)return false;const key=evidenceKey(item);if(seen.has(key))return false;seen.add(key);return true;});
  if(additional.length){root.append(el('h3','ai-section-title','Đoạn nguồn được trích'),evidenceNode(record,additional.shift()));}
  if(additional.length){
    const extra=disclosure('Trích dẫn bổ sung ('+additional.length+')');
    for(const item of additional)extra.append(evidenceNode(record,item));root.append(extra);
  }
  if(!(result.evidence||[]).length&&!claims.length)root.append(el('p','ai-status','AI chưa cung cấp trích dẫn ở lần phân tích này. Chưa có đoạn nguồn để đối chiếu nhận định.'));
  if(result.missing_information?.length){
    const missing=disclosure('Cần kiểm tra thêm ('+result.missing_information.length+')','ai-disclosure ai-missing',result.suggested_label==='insufficient_data'),list=el('ul');
    for(const item of result.missing_information)list.append(el('li','',item));missing.append(list);root.append(missing);
  }
  if(includeReview&&record.id&&record.post_id){const feedback=disclosure('Phản hồi về chất lượng AI');feedback.append(humanReview({...record,can_review:record.can_review&&!['scam','legit','uncertain'].includes(result.suggested_label)},()=>loadAIHistory(root,record.post_id)));root.append(feedback);}
  if(record.cached)root.append(el('p','ai-status','Đang dùng kết quả đã có, không gọi lại API.'));
  const audit=disclosure('Thông tin lần phân tích','ai-disclosure ai-technical'),snapshot=record.config_snapshot||{},route=snapshot.routing||{},processing=snapshot.response_processing;
  audit.append(el('p','muted',date(record.created_at)+' · '+record.model+' · '+record.prompt_version+(record.usage?.total_tokens!==undefined?' · '+record.usage.total_tokens+' token':'')),el('p','muted','Hình thức nội dung: '+(intents[result.intent]||'Lịch sử đề tài cũ')));
  if(result.topics?.length)audit.append(el('p','muted','Chủ đề: '+result.topics.map(topic=>({public_policy:'Chính sách công',economy:'Kinh tế',health:'Sức khỏe',science:'Khoa học',environment:'Môi trường',society:'Xã hội',other:'Khác'}[topic]||topic)).join(', ')));
  if(result.analysis_version!=='two-axis-v1')audit.append(el('p','muted','Lượt này chưa có checklist hai trục; lịch sử cũ được giữ nguyên.'));
  if(result.triage_rules)audit.append(el('p','muted','Quy tắc ưu tiên: '+result.triage_rules.version+'. Mức bất định là định tính, chưa hiệu chỉnh bằng tập vàng.'));
  if(result.consensus)audit.append(el('p','muted','Checklist: '+result.consensus.completed_runs+'/'+result.consensus.requested_runs+' lượt'+(result.consensus.disagreement?' · Các lượt bất đồng, cần người duyệt.':'')));
  if(record.provider)audit.append(el('p','muted','Kết nối: '+record.provider+(record.served_provider?' · Upstream: '+record.served_provider:'')));
  if(input.kb_snapshot)audit.append(el('p','muted','RAG: '+input.kb_snapshot.items.length+' đoạn tài liệu · '+input.kb_snapshot.retrieval_version));
  for(const item of input.kb_snapshot?.items||[])audit.append(el('p','muted',item.source_id+' · '+item.title+' · phiên bản '+item.revision+' · SHA-256: '+item.content_sha256));
  if(processing?.pipeline==='two-axis-staged-v1')audit.append(el('p','muted','Phân tích hai trục · '+processing.request_count+' yêu cầu model · '+(processing.preflight?'Dừng ở kiểm tra đầu vào cục bộ.':'Checklist trước, trích tuyên bố khi cần.')));
  else if(processing?.repair_attempted)audit.append(el('p','muted','Đã tự hiệu chỉnh phản hồi AI một lần · '+processing.request_count+' yêu cầu. Token cộng các lượt có số liệu.'+(processing.usage_complete?'':' Một số lượt không trả thống kê token.')));
  else if(processing?.normalized?.length)audit.append(el('p','muted','Đã chuẩn hóa phản hồi tại máy; không gọi thêm API.'));
  if(processing?.pipeline==='two-axis-staged-v1'&&processing.usage_complete===false)audit.append(el('p','muted','Một số lượt không trả thống kê token; tổng token chỉ gồm các lượt có số liệu.'));
  if(['freellmapi','9router'].includes(snapshot.provider))audit.append(el('p','muted','Qua '+(snapshot.provider==='9router'?'9Router':'FreeLLMAPI')+' · Yêu cầu: '+record.requested_model+(route.served_provider?' · Provider thực tế: '+route.served_provider:'')+(route.routed_via?' · Tuyến: '+route.routed_via:'')));
  if(record.config_snapshot?.profile_name)audit.append(el('p','muted','Cấu hình: '+record.config_snapshot.profile_name));
  stageAudit(audit,record);
  root.append(audit,el('p','ai-footnote','AI đưa ra gợi ý và bằng chứng; bạn là người duyệt kết quả.'));
  if(result.media_status==='described_unverified')root.append(el('p','ai-footnote','Media đang được đọc qua OCR/phiên âm; cần mở nguồn để kiểm tra hình ảnh và lời nói.'));
}

function renderEditorial(root,record,{includeReview=true,includeSupplementary=true}={}){
  const value=record.result,alert=value.alert,title=value.title_analysis;
  const panel=el('section','editorial-result');panel.setAttribute('aria-label','Phân tích theo tiêu chí nội dung');
  panel.dataset.decision=alert.decision;
  const decisions=EDITORIAL_LABELS;
  const voices={author_endorsed:'Tác giả trực tiếp thể hiện / tán thành',quoted_only:'Chỉ là nội dung được trích dẫn',reported_event:'Thuật lại sự kiện',rejected_by_author:'Tác giả trích để phản bác',unclear:'Chưa rõ người thể hiện quan điểm'};
  const sentiments={positive:'Tích cực',neutral:'Trung lập',negative:'Tiêu cực',mixed:'Có nhiều sắc thái',unclear:'Chưa rõ'};
  const names={C1:'Phê bình chính sách',C2:'Phản ánh bất cập',C3:'Yêu cầu giải trình',C4:'Miệt thị / xúc phạm',C5:'Cáo buộc sai phạm',C6:'Khái quát tiêu cực',C7:'Mỉa mai / chế giễu',C8:'Kêu gọi hành động ôn hòa',C9:'Đe dọa / kêu gọi bạo lực'};
  const support={supported_in_body:'Phần thân có trình bày căn cứ',partially_supported:'Phần thân trình bày một phần căn cứ',not_demonstrated_in_body:'Phần thân chưa chứng minh sự gắn kết / quy trách nhiệm',unclear:'Chưa đủ ngữ cảnh để đối chiếu',not_applicable:'Không có nhận định tiêu đề cần đối chiếu'};
  const header=el('div','ai-result-summary editorial-summary signal-'+editorialTone(alert.decision));
  const heading=el('div','editorial-summary-heading'),verdict=el('div');
  verdict.append(el('span','editorial-eyebrow','KẾT QUẢ AI · BẠN LÀ NGƯỜI DUYỆT'),el('p','ai-verdict',decisions[alert.decision]||alert.decision));
  heading.append(iconEl(alert.decision==='ALERT'?'alert':alert.decision==='NO_ALERT'?'shield':'info','editorial-decision-icon'),verdict,priorityPill(alert.priority));header.append(heading);
  const badges=el('div','ai-context-summary');
  badges.append(el('span','editorial-code',alert.decision),el('span','','Mức chắc chắn: '+({high:'Cao',medium:'Trung bình',low:'Thấp'}[alert.certainty]||'Chưa rõ')));
  header.append(badges,el('p','ai-reason',value.summary),el('p','muted',alert.reason));panel.append(header);
  if(includeReview&&alert.decision==='ALERT')panel.append(alertReview(record,{reload:()=>loadAIHistory(root,record.post_id,{includeReview,includeSupplementary})}));
  const counts=el('div','editorial-counts');counts.setAttribute('aria-label','Tóm tắt kết quả');
  for(const [count,label] of [[value.findings?.length||0,'Phát hiện nội dung'],[value.targets?.length||0,'Đối tượng được nhắc']]){
    const item=el('div');item.append(el('strong','',String(count)),el('span','',label));counts.append(item);
  }panel.append(counts,commentSentiment(record));
  const origins=alert.negative_content_origin||[];
  if(origins.some(voice=>['quoted_only','reported_event','rejected_by_author'].includes(voice)))panel.append(el('p','ai-status','Có nội dung được trích dẫn, thuật lại hoặc phản bác. Không mặc định đây là quan điểm người đăng.'));
  if(record.stale)panel.append(el('p','ai-status','Nội dung nguồn đã thay đổi sau lần phân tích này.'));
  if(record.input_snapshot?.truncated)panel.append(el('p','ai-status','Đầu vào đã bị cắt; kết quả chỉ áp dụng cho phần được gửi.'));
  if(title?.title_text){
    const box=disclosure('Đối chiếu tiêu đề và phần thân','ai-disclosure editorial-title',title.body_support==='not_demonstrated_in_body');
    box.dataset.support=title.body_support;
    box.append(el('p','muted',title.title_origin==='inferred'?'Tiêu đề suy đoán từ hình thức văn bản':'Tiêu đề được cung cấp'),el('blockquote','ai-quote',title.title_text),el('p','',support[title.body_support]),el('p','muted',title.explanation));
    if(title.body_evidence?.length){const body=disclosure('Căn cứ được trích từ phần thân');for(const proof of title.body_evidence)body.append(evidenceNode(record,proof));box.append(body);}
    panel.append(box);
  }
  if(value.targets?.length){
    const targets=disclosure('Đối tượng trong bài ('+value.targets.length+')');
    for(const target of value.targets){const entry=disclosure(target.code+' · '+target.name_as_written+' · '+sentiments[target.sentiment],'two-axis-signal');if(target.proof)entry.append(evidenceNode(record,target.proof));targets.append(entry);}panel.append(targets);
  }
  if(value.findings?.length){
    panel.append(el('h3','ai-section-title','Phát hiện nội dung ('+value.findings.length+')'));
    value.findings.forEach((finding,index)=>{
      const row=disclosure(finding.label+' · '+names[finding.label]+' · '+finding.target,'ai-disclosure editorial-finding',index===0&&title?.body_support!=='not_demonstrated_in_body');
      row.dataset.label=finding.label;
      row.append(el('p','editorial-voice',voices[finding.voice]),el('p','muted',finding.reason));
      if(finding.proof)row.append(evidenceNode(record,finding.proof));panel.append(row);
    });
  }
  if(includeSupplementary&&value.evidence?.length){const proofs=disclosure('Trích dẫn nguồn ('+value.evidence.length+')');for(const proof of value.evidence)proofs.append(evidenceNode(record,proof));panel.append(proofs);}
  if(includeSupplementary&&value.reviewer_questions?.length){const questions=disclosure('Câu hỏi cho người duyệt ('+value.reviewer_questions.length+')'),list=el('ul');for(const question of value.reviewer_questions)list.append(el('li','',question));questions.append(list);panel.append(questions);}
  if(includeSupplementary&&value.limitations?.length){const limitations=disclosure('Giới hạn phân tích ('+value.limitations.length+')'),list=el('ul');for(const limitation of value.limitations)list.append(el('li','',limitation));limitations.append(list);panel.append(limitations);}
  if(includeReview&&alert.decision!=='ALERT'&&record.id&&record.post_id){const feedback=disclosure('Phản hồi về chất lượng AI');feedback.append(humanReview(record,()=>loadAIHistory(root,record.post_id,{includeReview,includeSupplementary})));panel.append(feedback);}
  const audit=disclosure('Thông tin lần phân tích','ai-disclosure ai-technical'),processing=record.config_snapshot?.response_processing;
  audit.append(el('p','muted',date(record.created_at)+' · '+record.model+' · '+record.prompt_version),el('p','muted','Quy tắc: '+(value.priority_policy?.rules_sha256||record.config_snapshot?.request_contract?.rules_sha256||'')));
  if(record.usage?.total_tokens!==undefined)audit.append(el('p','muted',record.usage.total_tokens+' token'));
  if(processing)audit.append(el('p','muted',processing.request_count+' yêu cầu model'+(processing.comment_request_count!==undefined?' · Bài viết: '+processing.post_request_count+' · Bình luận: '+processing.comment_request_count:processing.preflight?' · Kiểm tra đầu vào cục bộ':'')));
  if(record.provider)audit.append(el('p','muted','Gateway: '+record.provider+' · Yêu cầu: '+record.requested_model));
  if(record.cached)panel.append(el('p','muted','Đang dùng kết quả đã lưu, không gọi lại API.'));
  if(record.config_snapshot?.profile_name)audit.append(el('p','muted','Cấu hình: '+record.config_snapshot.profile_name));
  stageAudit(audit,record);
  panel.append(audit,el('p','ai-footnote','Cảnh báo mô tả nội dung và thứ tự duyệt, không phải kết luận sai sự thật, vi phạm pháp luật hay động cơ người đăng.'));
  root.append(panel);
}

const reviewLabels={correct:'AI nhận định đúng',needs_evidence:'Cần thêm bằng chứng',incorrect:'AI nhận định sai',pending:'Chưa xác nhận'};
function humanReview(record,reload) {
  const section=el('section','human-review'),current=record.human_review;
  section.setAttribute('aria-label','Xác nhận của con người');
  const status=el('p','human-review-status',reviewLabels[current?.verdict]||'Chưa xác nhận');status.setAttribute('role','status');
  section.append(el('h3','','Xác nhận của con người'),status);
  if(current) {
    section.append(el('p','muted',current.reviewer+' · '+date(current.reviewed_at)));
    if(current.note)section.append(el('p','human-review-note',current.note));
  }
  if(record.can_review) {
    const form=el('form','human-review-form'),choices=el('fieldset'),legend=el('legend','','Bạn đánh giá kết quả AI này thế nào?');
    choices.append(legend);
    for(const value of ['correct','needs_evidence','incorrect']) {
      const label=el('label','human-review-choice'),input=el('input');
      input.type='radio';input.name='verdict';input.value=value;input.required=true;input.checked=current?.verdict===value;
      label.append(input,el('span','',reviewLabels[value]));choices.append(label);
    }
    const extra=el('details'),fields=el('div','human-review-fields'),who=el('label'),name=el('input'),why=el('label'),note=el('textarea');
    name.type='text';name.maxLength=100;name.required=true;name.value=current?.reviewer||'Người dùng';
    who.append(el('span','','Người xác nhận'),name);
    note.rows=3;note.maxLength=2000;note.value=current?.note||'';note.placeholder='Ví dụ: bằng chứng chưa đủ để kết luận';
    why.append(el('span','','Ghi chú (tùy chọn)'),note);
    fields.append(who,why);extra.append(el('summary','','Người xác nhận & ghi chú'),fields);
    const actions=el('div','ai-actions'),save=el('button','primary-button','Lưu xác nhận');save.type='submit';actions.append(save);
    const clear=el('button','secondary-button','Bỏ xác nhận');clear.type='button';
    if(current&&current.verdict!=='pending')actions.append(clear);
    const error=el('p','ai-status');error.setAttribute('role','alert');error.hidden=true;
    const refresh=el('button','secondary-button','Tải lại kết quả');refresh.type='button';refresh.hidden=true;
    refresh.addEventListener('click',()=>reload().catch(failure=>{error.textContent=failure.message;error.hidden=false;}));
    async function persist(verdict) {
      const controls=[...form.querySelectorAll('input,textarea,button')];controls.forEach(node=>node.disabled=true);
      error.hidden=true;refresh.hidden=true;
      try {
        const saved=await api('/api/analysis/ai/review',{assessment_id:record.id,expected_review_id:current?.id??null,
          verdict,reviewer:name.value,note:note.value});
        Object.assign(record,saved);section.replaceWith(humanReview(record,reload));
      }catch(failure){error.textContent=failure.message;error.hidden=false;refresh.hidden=false;}
      finally{controls.forEach(node=>node.disabled=false);}
    }
    form.addEventListener('submit',event=>{event.preventDefault();persist(new FormData(form).get('verdict'));});
    clear.addEventListener('click',()=>persist('pending'));
    form.append(choices,extra,actions,error,refresh,
      el('p','muted','Xác nhận nhận định và bằng chứng của lần phân tích này. Kết quả AI gốc được giữ nguyên.'));
    if(current&&current.verdict!=='pending') {
      const edit=el('details','human-review-edit');edit.append(el('summary','','Sửa xác nhận'),form);section.append(edit);
    }else section.append(form);
  }else section.append(el('p','muted',record.stale?'Nội dung đã thay đổi. Phân tích lại trước khi xác nhận.':'Đây là lần phân tích cũ. Hãy xác nhận ở kết quả mới nhất.'));
  if(record.review_history?.length) {
    const history=el('details'),list=el('ol','human-review-history');
    history.append(el('summary','','Lịch sử xác nhận ('+record.review_history.length+')'),list);
    for(const review of record.review_history) {
      const item=el('li');item.append(el('strong','',reviewLabels[review.verdict]),
        el('p','muted',review.reviewer+' · '+date(review.reviewed_at)));
      if(review.note)item.append(el('p','human-review-note',review.note));list.append(item);
    }
    section.append(history);
  }
  return section;
}

export async function loadAIHistory(root, postId, options={}) {
  const data=await api('/api/analysis/ai/posts/'+postId);
  if (!data.items.length) {root.replaceChildren(el('p','empty','Bài này chưa có kết quả phân tích AI.'));return;}
  renderAIResult(root,data.items[0],options);
  if (data.items.length>1) {
    const history=el('details'),body=el('div');history.append(el('summary','','Các lần phân tích trước ('+(data.items.length-1)+', tối đa 20 lần gần nhất)'),body);
    for (const item of data.items.slice(1)) {
      const entry=el('details'),result=el('div');entry.append(el('summary','',date(item.created_at)+' · '+item.model),result);
      entry.addEventListener('toggle',()=>{if(entry.open&&!result.dataset.loaded){renderAIResult(result,item,options);result.dataset.loaded='true';}});body.append(entry);
    }
    root.append(history);
  }
}

// Chỉ đọc lịch sử đã lưu; không gọi mô hình AI.
export function aiPostPanel(postId) {
  const panel=el('div','ai-form'),link=el('a','primary-button','Mở phân tích AI cho bài này');
  link.href='/analysis/ai?selected='+encodeURIComponent(postId);
  const result=el('div','ai-inline-result');result.append(el('p','muted','Đang đọc kết quả AI đã lưu…'));
  panel.append(result,link);
  api('/api/analysis/ai/posts/'+encodeURIComponent(postId)).then(data=>{
    if(data.items.length)renderAIResult(result,data.items[0],{includeSupplementary:false});
    else result.replaceChildren(el('p','empty','Bài này chưa có kết quả AI đã lưu.'));
  }).catch(error=>result.replaceChildren(el('p','empty','Chưa đọc được kết quả AI. '+error.message)));
  return panel;
}
