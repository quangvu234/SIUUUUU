import {api, el, fmt} from './shell.js';
import {date} from './workspace.js';
import {groqPostPanel} from './groq-result.js';

function disclosure(title, content) {
  const details=el('details','analysis-disclosure');
  details.append(el('summary','',title),content);
  return details;
}

function facts(p) {
  const f=p.features, ctx=p.context, cc=p.comment_context;
  const rows=[
    ['Ngày đăng',date(p.posted_at)],['Nguồn',p.source_label],
    ['Thuật toán',p.model_name+' · '+p.model_version],['Phiên bản luật',p.ruleset_hash],
    ['Số lần đánh giá',p.assessment_count],['Bình luận đã thu',p.comments_collected ?? 0],
    ['Trạng thái bình luận',p.comments_status],['Liên kết',f.urls.join(', ')],
    ['Bình luận khớp định danh tác giả',f.author_comment_count],
    ['Số điện thoại',f.phones.join(', ')],['Kênh liên hệ',f.contact_channels.join(', ')],
    ['Thu nhập công bố',f.money_rates.map(r=>r.text+' ≈ '+fmt(r.per_day)+'đ/ngày').join(' · ')],
    ['Lợi nhuận công bố',f.return_rates.map(r=>r.text).join(' · ')],
    ['Từ cảnh báo',ctx.warning_terms.join(', ')],['Kêu gọi liên hệ',ctx.promotion_terms.join(', ')],
    ['Trùng nội dung với',p.duplicate_of ? '#'+p.duplicate_of : ''],
    ['Quảng cáo',f.is_sponsored===true ? 'Có' : ''],
    ['Từ khóa tìm kiếm',f.search_keyword],
    ['Mức liên quan từ khóa',f.keyword_relevance===undefined ? '' : Math.round(f.keyword_relevance*100)+'%'],
    ['Bình luận nhắc lừa đảo',cc.warning_mentions],['Bình luận khen hoặc nhắc đã rút tiền',cc.shill_like],
    ['Bình luận mời inbox',cc.solicitation]
  ];
  const dl=el('dl','facts');
  for (const [label,value] of rows) if (value!==null && value!==undefined && value!=='') dl.append(el('dt','',label),el('dd','',value));
  return disclosure('Thông tin trích xuất và phiên bản',dl);
}

function history(p) {
  const body=el('div','assessment-history'), details=disclosure('Lịch sử đánh giá ('+p.assessment_count+')',body);
  let pending=false;
  details.addEventListener('toggle',async()=>{
    if (!details.open || pending || body.childElementCount) return;
    pending=true; body.textContent='Đang tải…';
    try {
      const data=await api('/api/analysis/history/'+p.post_id); body.replaceChildren();
      for (const a of data.assessments) body.append(el('p','',date(a.assessed_at)+' · '+a.risk_score+'/100 · '+a.model_version+' · '+a.ruleset_hash));
      for (const label of data.labels) body.append(el('p','',date(label.labeled_at)+' · '+(label.label || 'Chưa duyệt')+' · '+label.labeler+(label.note ? ' · '+label.note : '')));
    } catch(error) { body.textContent=error.message; } finally { pending=false; }
  });
  return details;
}

export function detailViews(p, renderEvidence) {
  const root=el('section','detail-reading'), nav=el('div','detail-tabs'), panel=el('div','detail-view');
  nav.setAttribute('role','tablist'); nav.setAttribute('aria-label','Thông tin bài viết');
  panel.setAttribute('role','tabpanel'); panel.id='assessment-panel-'+p.post_id;
  const evidence=el('div');
  evidence.append(el('p','detail-caption',p.evidence.length+' dấu hiệu · Mở từng mục để đối chiếu đoạn nội dung liên quan.'));
  p.evidence.forEach((match,index)=>{
    const body=el('div','signal-content'); renderEvidence(body,[match]);
    const item=disclosure('',body), summary=item.querySelector('summary');
    item.classList.add('signal-disclosure'); item.open=index===0;
    const sourceFactor=match.source_multiplier ?? 1;
    const points=match.counted ? '+'+match.points+(sourceFactor!==1 ? ' · ×'+sourceFactor : '') : 'Không cộng';
    summary.append(el('span','',match.rule_id+' · '+match.name),el('b',match.counted ? 'signal-points' : 'muted',points));
    evidence.append(item);
  });
  if (!p.evidence.length) evidence.append(el('p','empty','Chưa ghi nhận dấu hiệu rủi ro.'));
  evidence.append(disclosure('Cách tính điểm',el('p','explanation',p.explanation)),facts(p),history(p));
  const content=el('div','content reading-content',p.content || '(Bài viết không có nội dung chữ)');
  const ocr=el('div','content reading-content',p.ocr_text || 'Chưa có chữ OCR trong ảnh đính kèm bài viết này.');
  const views=[['Bằng chứng',evidence],['Nội dung bài',content],['Chữ trong ảnh',ocr],['Phân tích AI',groqPostPanel(p.post_id)]];
  function activate(index) {
    [...nav.children].forEach((button,i)=>{ button.setAttribute('aria-selected',String(i===index)); button.tabIndex=i===index ? 0 : -1; });
    panel.setAttribute('aria-labelledby',nav.children[index].id);
    panel.replaceChildren(views[index][1]);
  }
  views.forEach(([name],index)=>{
    const button=el('button','',name); button.type='button'; button.id='assessment-tab-'+p.post_id+'-'+index;
    button.setAttribute('role','tab'); button.setAttribute('aria-controls',panel.id);
    button.addEventListener('click',()=>activate(index));
    button.addEventListener('keydown',event=>{
      if (!['ArrowLeft','ArrowRight','Home','End'].includes(event.key)) return;
      event.preventDefault();
      const next=event.key==='Home' ? 0 : event.key==='End' ? views.length-1 : (index+(event.key==='ArrowRight' ? 1 : -1)+views.length)%views.length;
      activate(next); nav.children[next].focus();
    });
    nav.append(button);
  });
  root.append(nav,panel); activate(0); return root;
}
