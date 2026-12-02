// Mỗi URL chỉ khởi tạo chức năng của trang đang mở.
import {$, api, toast} from './shell.js';
import {initLayout, paintState} from './workspace.js';
import {guard, initReview, loadPosts, openPost, setFilters} from './analysis-review.js';
import {loadOverview, renderTimeline} from './analysis-overview.js';
import {openReview} from './analysis-navigation.js';
import {initCheck} from './analysis-check.js';
import {initActors, loadActors} from './analysis-actors.js';
import {initResearch, loadRuns, loadEntities} from './analysis-provenance.js';
import {fillSettings, initConfig, loadImports, loadKeywords, loadRules, loadSimilar, loadSources} from './analysis-config.js';

const page=document.body.dataset.analysisPage || 'overview';
const loaders={
  overview:loadOverview, review:loadPosts, tools:async()=>{},
  check:async()=>{}, actors:loadActors, similar:loadSimilar, entities:loadEntities,
  keywords:loadKeywords, expansion:loadKeywords, sources:loadSources,
  rules:loadRules, settings:loadRules, import:loadImports, runs:loadRuns
};
async function refresh() { await loaders[page](); }
async function poll() {
  try {
    const state=await api('/api/state'); paintState(state);
    const running=state.current && ['running','stopping'].includes(state.current.status);
    if ($('job-pill')) $('job-pill').hidden=!running;
  } catch { $('connection-error').hidden=false; }
}

async function boot() {
  const legacy=location.hash.slice(1);
  if (Object.hasOwn(loaders,legacy)) {
    const target=legacy==='overview' ? '/analysis' : '/analysis/'+legacy;
    location.replace(target+location.search);
    return;
  }
  initLayout('analysis',()=>{ if (page==='overview') renderTimeline(); });
  await poll();
  const timer=setInterval(poll,5000);
  addEventListener('pagehide',()=>clearInterval(timer),{once:true});
  initReview(()=>guard(refresh)());
  initConfig(()=>guard(refresh)());
  initResearch();
  if (page==='check') initCheck();
  if (page==='actors') initActors(openReview);
  if (page==='review') {
    const params=new URLSearchParams(location.search), values=Object.fromEntries(params);
    if (params.has('ids')) values.ids=params.get('ids').split(',').filter(id=>/^\d+$/.test(id)).map(Number);
    if (params.has('period')) {
      const range=values.period==='custom' ? values.from+' – '+values.to : 'Mọi thời điểm';
      values.dashboard={...values,label:[range,values.sourceName || 'Mọi nguồn'].join(' · ')};
      values.level=values.level || 'FLAGGED'; values.review=values.review || 'PENDING';
    }
    setFilters(values);
    const data=await api('/api/analysis/overview');
    for (const [key,label] of Object.entries(data.categories)) $('filter-category').append(new Option(label,key));
    if (values.category) $('filter-category').value=values.category;
  }
  if (page==='similar') {
    const data=await api('/api/analysis/rules');
    fillSettings(data.settings);
  }
  document.querySelectorAll('[data-goto]').forEach(button=>button.addEventListener('click',()=>{
    openReview({level:button.dataset.level,review:button.dataset.review});
  }));
  document.querySelector('.overview-more')?.addEventListener('toggle',event=>{
    if (event.target.open) renderTimeline();
  });
  let resizeTimer;
  if (page==='overview') addEventListener('resize',()=>{
    clearTimeout(resizeTimer); resizeTimer=setTimeout(renderTimeline,120);
  });
  $('run-analysis')?.addEventListener('click',guard(async()=>{
    const button=$('run-analysis'); button.disabled=true;
    try {
      const result=await api('/api/analysis/run',{force:true});
      toast('Đã phân tích lại '+result.analyzed+' bài.');
      await refresh();
    } finally { button.disabled=false; }
  }));
  await refresh();
  const shared=Number(new URLSearchParams(location.search).get('post'));
  if (shared) await openPost(shared);
}
guard(boot)();
