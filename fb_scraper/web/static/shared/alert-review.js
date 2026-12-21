import {api, el, session} from './shell.js';
import {date} from './workspace.js';

export const alertReviewLabels={correct:'Chính xác',needs_evidence:'Cần thêm bằng chứng',incorrect:'Không chính xác',pending:'Chưa duyệt'};

export function alertReview(record,{reload=async()=>{},onSaved=()=>{},headingText='Bạn đánh giá cảnh báo này thế nào?'}={}){
  const section=el('section','alert-review');section.setAttribute('aria-label','Đánh giá ALERT');
  const heading=el('div','alert-review-heading'),status=el('span','alert-review-status');status.setAttribute('role','status');
  heading.append(el('strong','',headingText),status);
  const actions=el('div','alert-review-actions');actions.setAttribute('role','group');actions.setAttribute('aria-label','Kết luận của người duyệt');
  const options=el('details','alert-review-options'),fields=el('div','alert-review-fields');
  options.append(el('summary','','Người duyệt và ghi chú (tùy chọn)'),fields);
  const reviewer=el('input'),note=el('textarea');reviewer.type='text';reviewer.maxLength=100;reviewer.value=record.human_review?.reviewer||'Người dùng';
  note.rows=2;note.maxLength=2000;note.value=record.human_review?.note||'';
  for(const [caption,input] of [['Người duyệt',reviewer],['Ghi chú',note]]){
    const label=el('label');label.append(el('span','',caption),input);fields.append(label);
  }
  const metadata=el('p','alert-review-meta'),error=el('p','alert-review-error');error.setAttribute('role','alert');error.hidden=true;
  const refresh=el('button','text-button','Tải lại đánh giá');refresh.type='button';refresh.hidden=true;
  refresh.addEventListener('click',()=>reload().catch(failure=>{error.textContent=failure.message;error.hidden=false;}));
  const history=el('details','alert-review-history');
  const edit=el('button','text-button','Sửa đánh giá');edit.type='button';
  let busy=false,editing=false;
  edit.addEventListener('click',()=>{editing=true;paint();});
  reviewer.addEventListener('input',paint);note.addEventListener('input',paint);
  const buttons=[];
  for(const verdict of ['correct','needs_evidence','incorrect']){
    const button=el('button','alert-review-choice review-'+verdict,alertReviewLabels[verdict]);button.type='button';
    button.addEventListener('click',()=>save(verdict));buttons.push([button,verdict]);actions.append(button);
  }
  function paint(){
    const current=record.human_review,verdict=current?.verdict||'pending';section.dataset.verdict=verdict;
    status.textContent=busy?'Đang lưu…':alertReviewLabels[verdict]||'Chưa duyệt';
    const unchanged=current&&reviewer.value.trim()===current.reviewer&&note.value.trim()===current.note;
    const resolved=['correct','incorrect'].includes(verdict);
    actions.hidden=resolved&&!editing;edit.hidden=!resolved||!record.can_review||editing;
    for(const [button,value] of buttons){button.disabled=busy||!record.can_review||(unchanged&&value===verdict);button.setAttribute('aria-pressed',String(value===verdict));}
    reviewer.disabled=note.disabled=busy||!record.can_review;options.hidden=!record.can_review||(resolved&&!editing);
    metadata.textContent=current?current.reviewer+' · '+date(current.reviewed_at):'Chọn một đánh giá để lưu.';
    if(!record.can_review)metadata.textContent=record.id||record.assessment_id?'Kết quả lịch sử hoặc nội dung đã thay đổi. Mở kết quả mới nhất để duyệt.':'Lưu bài vào dữ liệu để ghi nhận đánh giá.';
    history.replaceChildren();history.hidden=!record.review_history?.length;
    if(!history.hidden){
      const list=el('ol');history.append(el('summary','','Lịch sử đánh giá ('+record.review_history.length+')'),list);
      for(const entry of record.review_history){
        const row=el('li');row.append(el('strong','',alertReviewLabels[entry.verdict]||'Chưa duyệt'),el('p','',entry.reviewer+' · '+date(entry.reviewed_at)));
        if(entry.note)row.append(el('p','',entry.note));list.append(row);
      }
    }
  }
  async function save(verdict){
    if(busy||!record.can_review)return;
    if(record.human_review?.verdict===verdict&&reviewer.value.trim()===record.human_review.reviewer&&note.value.trim()===record.human_review.note)return;
    if(!reviewer.value.trim()){error.textContent='Hãy nhập tên người duyệt.';error.hidden=false;options.open=true;reviewer.focus();return;}
    busy=true;error.hidden=true;refresh.hidden=true;paint();
    try{
      if(!session.token)session.token=(await api('/api/state')).token;
      const saved=await api('/api/analysis/ai/review',{assessment_id:record.assessment_id??record.id,
        expected_review_id:record.human_review?.id??null,verdict,reviewer:reviewer.value,note:note.value});
      Object.assign(record,saved);editing=false;await onSaved(saved);
    }catch(failure){error.textContent=failure.message;error.hidden=false;refresh.hidden=false;}
    finally{busy=false;paint();}
  }
  section.append(heading,actions,metadata,edit,options,error,refresh,history);paint();return section;
}
