import {$} from './shell.js';

// Tùy chọn của lượt sắp chạy; mở/đóng không gửi lệnh crawl hoặc đổi kết nối đã lưu.
export function initCrawlConfig(onChange){
 const dialog=$('crawl-config-dialog'),form=$('crawl-config-form'),trigger=$('open-crawl-config');
 function open(){if(!dialog.open){document.body.classList.add('crawl-config-open');dialog.showModal();}}
 function validate(){
  if(form.checkValidity())return true;
  open();form.reportValidity();return false;
 }
 trigger.addEventListener('click',open);
 $('close-crawl-config').addEventListener('click',()=>dialog.close());
 dialog.addEventListener('close',()=>{document.body.classList.remove('crawl-config-open');trigger.focus({preventScroll:true});});
 dialog.addEventListener('keydown',event=>{
  if(event.key!=='Tab')return;
  const controls=[...dialog.querySelectorAll('a[href],button,input,select,textarea,[tabindex]')]
   .filter(node=>node.tabIndex>=0&&!node.matches(':disabled')&&node.getClientRects().length);
  const first=controls[0],last=controls.at(-1);
  if(event.shiftKey&&document.activeElement===first){event.preventDefault();last?.focus();}
  else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first?.focus();}
 });
 form.addEventListener('submit',event=>{event.preventDefault();if(validate())dialog.close();});
 form.addEventListener('input',onChange);form.addEventListener('change',onChange);
 function update({locked,ready,model}){
  const engine=document.querySelector('input[name=crawler]:checked')?.value==='browser_use'?'Browser Use · AI':'Playwright · DOM';
  const comments=$('all-comments').checked?'Tất cả bình luận':($('max-comments').value||'0')+' bình luận/bài';
  $('crawl-config-summary').textContent=engine+' · '+($('max-posts').value||'—')+' bài/nguồn · '+comments;
  const media=[];
  if($('ocr').checked)media.push('OCR ảnh');
  if($('video-text').checked)media.push('Lời nói trong video');
  if($('video-text').checked&&$('video-frame-ocr').checked)media.push('OCR video');
  const ai=document.querySelector('input[name=analysis_mode]:checked');
  $('crawl-config-summary-details').textContent=(media.length?media.join(' + '):'Chưa bật trích xuất media')+' · '+(ai?model?'AI · '+model:'AI theo từng bước':'Chỉ thu thập, phân tích sau');
  const state=$('crawl-config-state');state.hidden=!locked&&ready;
  state.textContent=locked?'Lượt đang chạy. Bạn có thể xem cấu hình.':'Mở Cấu hình để hoàn tất lựa chọn mô hình AI.';
  $('apply-crawl-config').textContent=locked?'Đóng':'Áp dụng cấu hình';
 }
 return {validate,update};
}
