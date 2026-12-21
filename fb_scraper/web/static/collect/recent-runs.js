import {$,api,el,fmt} from './shell.js';
import {date,statusPill} from './workspace.js';

export async function loadRecentRuns(){
 const target=$('recent-run-list');if(!target)return;
 const result=await api('/api/analysis/runs?limit=6');target.replaceChildren();
 for(const run of result.runs.slice(0,5)){
  const row=el('tr'),identity=el('td'),label=el('strong','','#'+run.id),source=el('td');
  identity.append(label,el('small','table-secondary',date(run.started_at)));
  const plan=run.config?.plan||[];source.textContent=plan.map(item=>item.label||item.value||item.url||'').filter(Boolean).join(', ')||'Thu thập trực tiếp';
  const state=el('td');state.append(statusPill(run.status));const actions=el('td'),link=el('a','','Chi tiết');link.href='/history?run='+run.id;actions.append(link);
  row.append(identity,source,el('td','',fmt(run.posts_saved||0)+' bài · '+fmt(run.comments_found||0)+' bình luận'),state,actions);target.append(row);
 }
 if(!target.children.length){const row=el('tr'),cell=el('td','empty','Chưa có lượt thu thập.');cell.colSpan=5;row.append(cell);target.append(row);}
}
