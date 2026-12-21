import {api,el,$} from './shell.js';
export async function loadSimilar(){
  const report=await api('/api/analysis/similar');
  $('similar-status').textContent='Đã so sánh '+report.scanned+' / '+report.total+' bài · '+report.groups.length+' cụm · Ngưỡng '+Math.round(report.threshold*100)+'%'+(report.truncated?' · Chỉ xét mẫu bài gần nhất':'');
  const root=$('similar-results');root.replaceChildren();
  if(!report.groups.length)root.append(el('p','empty','Chưa tìm thấy văn bản tương đồng trong mẫu đang xét.'));
  for(const [index,group] of report.groups.entries()){
    const section=el('section','human-review');section.append(el('h3','','Cụm '+(index+1)+' · '+group.items.length+' bài'));
    for(const item of group.items){const link=el('a','', 'Bài #'+item.post_id);link.href='/posts?post_id='+item.post_id;section.append(link,el('p','ai-reason',item.preview));}
    for(const match of group.matches)section.append(el('p','muted','#'+match.left+' ↔ #'+match.right+' · '+Math.round(match.similarity*100)+'%'));
    root.append(section);
  }
}
