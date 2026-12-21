import {$,api,el,fmt,toast} from './shell.js';
import {date,aiPill,analysisMethods} from './workspace.js';
import {renderArticle} from './post-detail.js';

// Small read-only preview on the collection page; the main library is /posts.
export function initPosts({limit=5}={}){
 let offset=0,request=0,selectionRequest=0,selected='',timer;
 function filters(){const params=new URLSearchParams();for(const [key,value] of [['q',$('search-posts').value.trim()],['source',$('source-filter').value],['level',$('level-filter').value]])if(value)params.set(key,value);return params;}
 const safeLoad=()=>load().catch(error=>toast(error.message));
 async function open(identity){
  const sequence=++selectionRequest;
  try{const post=await api('/api/posts/'+encodeURIComponent(identity));if(sequence!==selectionRequest)return;selected=post.post_id;$('detail-title').textContent='Xem nhanh';renderArticle(post,$('post-detail'),{initialTab:'content'});if(!$('post-dialog').open)$('post-dialog').showModal();}
  catch(error){toast(error.message);}
 }
 async function load(){
  const sequence=++request,params=filters();params.set('offset',offset);params.set('limit',limit);
  const data=await api('/api/posts?'+params);if(sequence!==request)return;
  if(offset&&offset>=data.total){offset=0;return load();}
  const source=$('source-filter'),value=source.value;source.replaceChildren(new Option('Mọi nguồn',''),...(data.sources||[]).map(row=>new Option(row.label||'Nguồn #'+row.id,row.id)));source.value=value;
  $('result-count').textContent=fmt(data.total);const list=$('post-list');list.replaceChildren();
    for (const post of data.items) {
      const row = el('div', `post-row ${selected === post.post_id ? 'selected' : ''}`); row.dataset.postId = post.post_id;row.setAttribute('role','row');
      const main=el('button','post-row-main');main.type='button';main.setAttribute('aria-label',`Xem bài viết của ${post.author||'tác giả chưa rõ'}`);
      const cell = el('span', 'post-identity'); const text = el('span', 'post-copy');
      text.append(el('strong', '',post.text?.slice(0,160)||post.media?.find(item=>['audio','video'].includes(item.media_type))?.metadata?.original_name||'(Bài không có nội dung chữ)'),el('small','',(post.author||'Chưa rõ tác giả')+' · '+(post.posted_raw||date(post.collected_at))));
      text.append(analysisMethods(post.analysis_methods));
      cell.append(el('span', 'avatar', (post.author || '?').slice(0,1)), text);
      const sourceName = post.source_label || post.source || 'Facebook'; const chip = el('span', 'source-chip', sourceName); chip.title = sourceName;
      const assessments=el('span','post-assessments');

      assessments.append(aiPill(post.ai_assessment));
      main.append(cell, chip, assessments, el('span', 'post-comments', fmt(post.comments_collected ?? post.top_comments?.length ?? 0)));
      main.addEventListener('click', () => open(post.post_id));row.append(main);list.append(row);
    }
  $('empty-results').hidden=data.total>0;$('pagination').hidden=!data.total;
  $('page-label').textContent=`${data.total?offset+1:0}–${Math.min(offset+limit,data.total)} / ${fmt(data.total)} bài viết`;
  $('page-number').textContent=String(Math.floor(offset/limit)+1);$('previous-page').disabled=offset===0;$('next-page').disabled=offset+limit>=data.total;
 }
 $('search-posts').addEventListener('input',()=>{clearTimeout(timer);timer=setTimeout(()=>{offset=0;safeLoad();},250);});
 for(const id of ['source-filter','level-filter'])$(id).addEventListener('change',()=>{offset=0;safeLoad();});
 $('previous-page').addEventListener('click',()=>{offset=Math.max(0,offset-limit);safeLoad();});$('next-page').addEventListener('click',()=>{offset+=limit;safeLoad();});
 $('close-dialog').addEventListener('click',()=>{$('post-dialog').close();++selectionRequest;});
 $('post-dialog').addEventListener('click',event=>{if(event.target!==$('post-dialog'))return;const box=$('post-dialog').getBoundingClientRect();if(event.clientX<box.left||event.clientX>box.right||event.clientY<box.top||event.clientY>box.bottom)$('post-dialog').close();});
 return {load,open};
}
