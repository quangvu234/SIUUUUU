import {el} from './shell.js';

const labels={positive:'Tích cực',negative:'Tiêu cực',neutral:'Trung lập',unclear:'Chưa rõ'};
const trends={positive:'Tích cực là nhóm nhiều nhất',negative:'Tiêu cực là nhóm nhiều nhất',
  neutral:'Trung lập là nhóm nhiều nhất',unclear:'Phần lớn chưa xác định rõ thái độ',mixed:'Chưa có xu hướng nổi trội'};

export function commentSentiment(record){
  const value=record.result.comment_sentiment,panel=el('section','comment-sentiment');panel.setAttribute('aria-label','Thái độ bình luận');
  panel.append(el('h3','','Thái độ bình luận'));
  if(!value){
    panel.append(el('p','muted',record.config_snapshot?.comment_sentiment_enabled===false?'Phân tích bình luận đã tắt trong lần này.':'Lần phân tích này chưa có thống kê bình luận. Phân tích lại bài để bổ sung.'));return panel;
  }
  if(value.status==='not_applicable'){panel.append(el('p','muted','Văn bản thử không có dữ liệu bình luận đã thu thập.'));return panel;}
  if(value.profile_name)panel.append(el('p','muted','Cấu hình: '+value.profile_name+' · '+value.requested_model+(value.model&&value.model!==value.requested_model?' · Trả về: '+value.model:'')));
  panel.append(el('p','comment-coverage','Đã đọc '+value.analyzed+' / '+value.text_comments+' bình luận có văn bản · Tổng thu thập: '+value.collected));
  if(value.status==='failed'||value.status==='not_analyzed'){
    panel.append(el('p','ai-status',value.status==='failed'?'Chưa phân loại được bình luận ('+value.error_code+'). Kết quả bài viết vẫn được lưu.':'Chưa có bình luận vừa giới hạn đầu vào để gửi AI.'));
    return panel;
  }
  if(!value.analyzed){panel.append(el('p','muted','Chưa có bình luận văn bản để thống kê.'));return panel;}
  const stats=el('div','comment-sentiment-counts'),bar=el('div','comment-sentiment-bar');bar.setAttribute('role','img');
  const description=[];
  for(const [label,name] of Object.entries(labels)){
    const count=value.counts[label],percent=Math.round(count/value.analyzed*1000)/10;
    const item=el('div','comment-tone-'+label);item.append(el('span','',name),el('strong','',String(count)),el('small','',percent+'%'));stats.append(item);
    const slice=el('span','comment-tone-'+label);slice.style.width=(count/value.analyzed*100)+'%';slice.title=name+': '+count;bar.append(slice);
    description.push(name+': '+count);
  }
  bar.setAttribute('aria-label',description.join(', '));panel.append(stats,bar,el('p','comment-trend',trends[value.trend]||''));
  if(value.unprocessed)panel.append(el('p','muted','Còn '+value.unprocessed+' bình luận văn bản chưa được đọc do giới hạn số lượng hoặc ký tự. Tỷ lệ chỉ tính trên phần đã đọc.'));
  if(value.collected>value.text_comments)panel.append(el('p','muted',(value.collected-value.text_comments)+' bình luận không có văn bản chưa được phân loại (ví dụ ảnh hoặc sticker).'));
  if(value.collection_status!=='complete')panel.append(el('p','muted','Lượt thu thập bình luận chưa được đánh dấu đầy đủ.'));
  panel.append(el('p','muted','Sắc thái tích cực/tiêu cực không phải kết luận thông tin đúng/sai.'));
  const details=el('details'),list=el('div','comment-tone-list');details.append(el('summary','','Xem phân loại từng bình luận ('+value.analyzed+')'),list);
  const sources=new Map((record.input_snapshot?.comment_sentiment_input?.selected||[]).map(item=>[item.id,item.text]));
  value.items.forEach((item,index)=>{
    const row=el('div','comment-tone-item'),heading=el('div');
    heading.append(el('strong','','Bình luận '+(index+1)),el('span','comment-tone-label comment-tone-'+item.sentiment,labels[item.sentiment]));
    row.append(heading,el('p','',sources.get(item.id)||'Không có văn bản nguồn trong bản lưu này.'));list.append(row);
  });panel.append(details);return panel;
}
