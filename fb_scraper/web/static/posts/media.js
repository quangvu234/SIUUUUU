import {$,api,el,session,toast} from './shell.js';
import {facebookLink} from './comments.js';
import {initMediaLibrary,loadMediaLibrary} from './media-library.js';

export function mediaTime(milliseconds){
  const seconds=Math.max(0,Math.floor(milliseconds/1000));
  return [Math.floor(seconds/3600),Math.floor(seconds/60)%60,seconds%60].map(value=>String(value).padStart(2,'0')).join(':');
}

function fileURL(id,runId,kind='original'){
  return '/api/av/file?'+new URLSearchParams({media_id:id,...(runId?{run_id:runId}:{}),kind});
}

function evidenceImage(url,location){
  const frame=el('div','evidence-image'),image=el('img');image.src=url;image.alt='Ảnh nguồn bằng chứng';frame.append(image);
  if(location?.bbox){const [x1,y1,x2,y2]=location.bbox,region=el('span','evidence-bbox');region.style.left=x1*100+'%';region.style.top=y1*100+'%';region.style.width=(x2-x1)*100+'%';region.style.height=(y2-y1)*100+'%';region.setAttribute('aria-label','Vùng OCR liên quan');frame.append(region);}
  return frame;
}

export function mediaPlayer(record,{runId,start=0,end=null,audioOnly=false}={}){
  const box=el('div','media-playback'),player=el(audioOnly||record.media_type==='audio'?'audio':'video');
  player.controls=true;player.preload='metadata';player.src=fileURL(record.id,runId,audioOnly?'audio':'original');
  player.setAttribute('aria-label','Phát media tại '+mediaTime(start));
  if(player.tagName==='VIDEO')player.playsInline=true;
  player.addEventListener('loadedmetadata',()=>{if(start>0)player.currentTime=start/1000;},{once:true});
  if(end!==null&&end>start)player.addEventListener('timeupdate',()=>{if(player.currentTime>=end/1000&&!player.paused)player.pause();});
  const error=el('p','muted');error.hidden=true;
  player.addEventListener('error',()=>{error.textContent='Trình duyệt không phát được codec này. Bạn có thể tải tệp gốc'+(runId?' hoặc nghe bản âm thanh WAV sau xử lý.':'.');error.hidden=false;});
  const download=el('a','secondary-button','Tải tệp gốc');download.href=fileURL(record.id);download.download=record.metadata?.original_name||'media';
  box.append(player,error,download);
  return {box,player};
}

// Snapshot giữ ID run để bằng chứng cũ luôn mở đúng phiên bản và mốc thời gian.
export function timedEvidence(record,item){
  const location=item.media;
  if(location?.kind==='image'){
    const details=el('details','timed-evidence');details.append(el('summary','','Xem vùng bằng chứng trong ảnh #'+location.media_id));
    details.addEventListener('toggle',()=>{
      if(!details.open||details.dataset.loaded)return;details.dataset.loaded='true';
      const url='/api/media/'+location.media_id+(location.file_hash?'?sha256='+encodeURIComponent(location.file_hash):'');
      details.append(evidenceImage(url,location),el('p','muted',location.bbox?'Vùng OCR chứa đoạn trích; chữ nhận dạng có thể sai.':'Kết quả cũ chưa có bbox. Xem toàn ảnh hoặc chạy OCR lại.'));
    });return details;
  }
  const source=record.input_snapshot?.media_sources?.[item.source_id];
  if(!source)return null;
  const box=el('details','timed-evidence'),summary=el('summary','',
    (source.kind==='transcript'?'Nghe lời phiên âm':'Xem chữ trong khung hình')+' · '+mediaTime(source.start_ms)+'–'+mediaTime(source.end_ms));
  box.append(summary);
  box.addEventListener('toggle',async()=>{
    if(!box.open||box.dataset.loaded)return;
    box.dataset.loaded='true';
    try{
      const media=await api('/api/av/'+source.media_id+'?run_id='+source.run_id);
      const {box:playback}=mediaPlayer(media,{runId:source.run_id,start:source.start_ms,end:source.end_ms});
      box.append(playback,el('p','muted','Văn bản do máy nhận dạng, có thể sai. Hãy nghe/xem lại để kiểm tra nội dung.'));
      const run=media.runs.find(run=>run.id===source.run_id);
      if(source.kind==='frame_ocr'&&run?.result_metadata.frames?.length){
        const frames=run.result_metadata.frames,index=frames.findIndex((frame,i)=>location?.frame_index!==undefined?(frame.frame_index??i)===location.frame_index:frame.timestamp_ms===source.start_ms);
        if(index>=0)box.append(evidenceImage(fileURL(source.media_id,source.run_id,'frame')+'&index='+index,location));
      }
      if(run?.result_metadata.audio_path&&media.media_type==='video'){
        const audio=el('details');audio.append(el('summary','','Nghe bản âm thanh WAV'),mediaPlayer(media,{runId:source.run_id,start:source.start_ms,end:source.end_ms,audioOnly:true}).box);box.append(audio);
      }
    }catch(error){box.append(el('p','',error.message));delete box.dataset.loaded;}
  });
  return box;
}

export function postMediaPanel(post){
  const box=el('div','media-post-panel');
  for(const record of post.media||[]){
    if(!['audio','video'].includes(record.media_type))continue;
    const link=el('a','secondary-button','Mở lời thoại và các đoạn bằng chứng');link.href='/posts/media?media_id='+record.id;
    const kind=record.media_type==='video'?'Video':'Âm thanh';
    box.append(el('h3','',record.metadata?.original_name||kind));
    if(record.file_path)box.append(mediaPlayer(record).box,link);
    else{
      box.append(el('p','muted',kind+' chưa tải được về máy.'));
      const original=facebookLink(post.url,'Mở '+kind.toLocaleLowerCase('vi')+' trong bài gốc');
      if(original)box.append(original);
    }
  }
  return box;
}

const names={queued:'Đang chờ',running:'Đang xử lý',completed:'Hoàn tất',failed:'Có lỗi',cancelled:'Đã dừng',interrupted:'Gián đoạn'};
const stages={queued:'Chờ xử lý',starting:'Khởi động',probing:'Đọc thông tin tệp',extracting_audio:'Tách âm thanh',loading_model:'Nạp/tải model phiên âm',transcribing:'Nhận dạng lời nói',selecting_frames:'Chọn khung hình',fingerprinting:'Đánh dấu vân tay',frame_ocr:'OCR khung hình',publishing:'Lưu bằng chứng',completed:'Hoàn tất'};
let selected=null,selectedRun=null,version='',timer=null,refreshing=false,viewSequence=0,viewedSelection='';
const query=new URLSearchParams(location.search);

function settings(){
  const form=$('media-import-form');return {model:form.elements.model.value,language:form.elements.language.value,frame_ocr:form.elements.frame_ocr.checked};
}

function uploadFile(file,postId){
  return new Promise((resolve,reject)=>{
    const xhr=new XMLHttpRequest(),params=new URLSearchParams({filename:file.name});
    if(postId)params.set('post_id',postId);
    xhr.open('POST','/api/av/upload?'+params);xhr.setRequestHeader('X-Scraper-Token',session.token);
    xhr.upload.addEventListener('progress',event=>{if(event.lengthComputable)$('media-upload-progress').value=event.loaded/event.total*100;});
    xhr.addEventListener('load',()=>{try{const result=JSON.parse(xhr.responseText);if(xhr.status>=200&&xhr.status<300)resolve(result);else reject(new Error(result.error||'Không nhập được tệp.'));}catch(error){reject(error);}});
    xhr.addEventListener('error',()=>reject(new Error('Mất kết nối khi tải tệp.')));
    xhr.send(file);
  });
}

async function selectMedia(id,runId=null){
  selected=Number(id);selectedRun=runId;version='';
  const current=++viewSequence;
  const media=await api('/api/av/'+selected+(selectedRun?'?run_id='+selectedRun:''));
  if(current!==viewSequence)return;
  renderDetail(media);
}

function renderDetail(media){
  $('media-detail-panel').hidden=false;
  const root=$('media-detail');root.replaceChildren(el('h2','',media.metadata.original_name||'Âm thanh/video'));
  const current=media.runs[0],chosen=media.selected_run_id;
  const run=media.runs.find(item=>item.id===chosen);
  version=JSON.stringify([media.id,current?.id,current?.status,chosen]);
  const metadata=run?.result_metadata||{};
  const playback=mediaPlayer(media,{runId:chosen,start:Number(query.get('t')||0)*1000});
  root.append(playback.box);
  const status=el('p','media-run-status');status.id='media-run-status';root.append(status);paintRun(current);
  if(current?.error)root.append(el('p','alert',current.error));
  const actions=el('div','ai-actions'),process=el('button','primary-button',current?'Xử lý lại theo tùy chọn trích xuất':'Phiên âm / OCR theo tùy chọn trích xuất');process.type='button';
  process.disabled=['queued','running'].includes(current?.status);
  process.addEventListener('click',async()=>{process.disabled=true;try{await api('/api/av/'+media.id+'/process',{...settings(),force:true});await loadMediaPage();}catch(error){toast(error.message);process.disabled=false;}});
  actions.append(process);
  if(['queued','running'].includes(current?.status)){
    const cancel=el('button','secondary-button','Dừng');cancel.type='button';
    cancel.addEventListener('click',async()=>{cancel.disabled=true;try{await api('/api/av/runs/'+current.id+'/cancel',{});await loadMediaPage();}catch(error){toast(error.message);cancel.disabled=false;}});actions.append(cancel);
  }
  const ai=el('a','secondary-button','Phân tích và kiểm chứng AI');ai.href='/analysis/ai?selected='+media.post_id;actions.append(ai);
  const post=el('a','secondary-button','Mở bài viết');post.href='/posts?post_id='+media.post_id;
  actions.append(post);
  root.append(actions);
  if(chosen){
    const label=el('label','','Phiên bản bằng chứng '),select=el('select');select.setAttribute('aria-label','Phiên bản bằng chứng');
    for(const item of media.runs.filter(item=>item.status==='completed'))select.append(new Option('Lần #'+item.id+' · '+item.config.model+' · '+new Date(item.created_at).toLocaleString('vi-VN'),item.id));
    select.value=String(chosen);select.addEventListener('change',()=>selectMedia(media.id,Number(select.value)).catch(error=>toast(error.message)));label.append(select);root.append(label);
    if(metadata.audio_path&&media.media_type==='video'){
      const fallback=el('details');fallback.append(el('summary','','Nghe bản âm thanh WAV'),mediaPlayer(media,{runId:chosen,audioOnly:true}).box);root.append(fallback);
    }
    root.append(el('p','muted','Lời phiên âm và OCR do máy nhận dạng, có thể sai. Kết quả chỉ dựa trên track âm thanh đầu tiên và khung hình được lấy mẫu.'));
    if(metadata.coverage_note)root.append(el('p','muted',metadata.coverage_note));
    root.append(el('h3','','Lời thoại và chữ trong khung hình'));
    const filter=el('input');filter.type='search';filter.placeholder='Tìm trong lời thoại và chữ OCR';filter.setAttribute('aria-label','Tìm trong bằng chứng');
    const list=el('div','media-transcript');root.append(filter,list);
    const renderSegments=()=>{
      list.replaceChildren();
      const search=filter.value.toLocaleLowerCase('vi');
      for(const item of media.segments.filter(item=>item.text.toLocaleLowerCase('vi').includes(search))){
        const row=el('article','media-segment'),seek=el('button','secondary-button',mediaTime(item.start_ms)+'–'+mediaTime(item.end_ms));seek.type='button';
        seek.addEventListener('click',()=>{playback.player.currentTime=item.start_ms/1000;playback.player.play().catch(()=>{});});
        row.append(seek,el('small','muted',item.kind==='transcript'?'Lời phiên âm':'Chữ OCR'),el('p','',item.text));list.append(row);
      }
      if(!list.childElementCount)list.append(el('p','empty',search?'Không có đoạn khớp từ tìm kiếm.':'Không nhận dạng được lời nói hoặc chữ từ lần xử lý này.'));
    };filter.addEventListener('input',renderSegments);renderSegments();
    if(metadata.frames?.length){
      const frames=el('details'),grid=el('div','media-frames');frames.append(el('summary','','Khung hình đã kiểm tra ('+metadata.frames.length+')'),grid);
      metadata.frames.forEach((frame,index)=>{const button=el('button','media-frame');button.type='button';const image=el('img');image.loading='lazy';image.src=fileURL(media.id,chosen,'frame')+'&index='+index;image.alt='Khung hình tại '+mediaTime(frame.timestamp_ms);button.append(image,el('span','',mediaTime(frame.timestamp_ms)));button.addEventListener('click',()=>{playback.player.currentTime=frame.timestamp_ms/1000;playback.player.play().catch(()=>{});});grid.append(button);});root.append(frames);
      const previous=el('button','secondary-button','Khung trước'),next=el('button','secondary-button','Khung sau');previous.type=next.type='button';
      const frameText=el('p','media-frame-text');let currentFrame=-1;
      const showFrame=index=>{currentFrame=Math.max(0,Math.min(metadata.frames.length-1,index));const frame=metadata.frames[currentFrame];playback.player.currentTime=frame.timestamp_ms/1000;
        frameText.textContent='Khung '+(currentFrame+1)+' · '+mediaTime(frame.timestamp_ms)+' · '+(media.segments.find(item=>item.kind==='frame_ocr'&&item.start_ms===frame.timestamp_ms)?.text||'Chưa nhận dạng được chữ OCR.');};
      previous.addEventListener('click',()=>showFrame(currentFrame-1));next.addEventListener('click',()=>showFrame(currentFrame+1));frames.append(previous,next,frameText);
    }
  }else root.append(el('p','empty','Chưa có phiên bản bằng chứng hoàn tất.'));
  const selection=media.id+':'+(selectedRun||'');if(viewedSelection!==selection){viewedSelection=selection;$('media-detail-panel').scrollIntoView({behavior:'smooth',block:'start'});}
}

function paintRun(run){
  const node=$('media-run-status');if(!node)return;
  node.textContent=run?(names[run.status]||run.status)+' · '+(stages[run.stage]||run.stage)+' · '+Math.round(run.progress*100)+'%':'Chưa xử lý';
}

export async function loadMediaPage(){
  if(refreshing)return;refreshing=true;
  try{
    await loadMediaLibrary();
    if(selected){
      const current=++viewSequence;
      const media=await api('/api/av/'+selected+(selectedRun?'?run_id='+selectedRun:''));
      if(current!==viewSequence)return;
      const fingerprint=JSON.stringify([media.id,media.runs[0]?.id,media.runs[0]?.status,media.selected_run_id]);
      if(version!==fingerprint)renderDetail(media);else paintRun(media.runs[0]);
    }
  }finally{refreshing=false;}
}

export function initMediaPage(){
  initMediaLibrary();
  addEventListener('media-select',event=>selectMedia(event.detail).catch(error=>toast(error.message)));
  const form=$('media-import-form');
  if(query.get('post_id'))form.elements.post_id.value=query.get('post_id');
  if(query.get('media_id')){selected=Number(query.get('media_id'));selectedRun=query.get('run_id')?Number(query.get('run_id')):null;}
  form.addEventListener('submit',async event=>{
    event.preventDefault();const file=form.elements.file.files[0],button=form.querySelector('button[type=submit]'),message=$('media-message');
    if(!file||file.size>512*1024*1024){message.textContent='Chọn tệp không quá 512 MB.';return;}
    button.disabled=true;$('media-upload-progress').hidden=false;message.textContent='Đang tải tệp…';
    try{
      const result=await uploadFile(file,form.elements.post_id.value);
      selected=result.media_id;selectedRun=null;version='';message.textContent='Đã lưu tệp. Đang xếp hàng xử lý…';
      await api('/api/av/'+selected+'/process',settings());
      message.textContent='Đã xếp hàng. Bạn có thể theo dõi tiến độ bên dưới.';await loadMediaPage();
    }catch(error){message.textContent=error.message;}
    finally{button.disabled=false;$('media-upload-progress').hidden=true;}
  });
  if(query.get('media_id'))document.querySelector('.media-extraction').open=true;
  timer=setInterval(()=>loadMediaPage().catch(error=>{$('media-message').textContent=error.message;}),3000);
  addEventListener('pagehide',()=>clearInterval(timer),{once:true});
}
