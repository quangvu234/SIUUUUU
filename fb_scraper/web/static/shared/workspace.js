// Khung điều hướng và trạng thái dùng chung; dữ liệu từ API được gán bằng textContent.
import {$, api, el, fmt, iconEl, initTheme, renderIcons, session, showBrowserState, toast} from './shell.js';
import {initMaterialUX} from './material-ux.js';

export const STATUS = {running:'Đang chạy', completed:'Hoàn tất', partial:'Một phần', failed:'Có lỗi', cancelled:'Đã dừng', interrupted:'Gián đoạn', idle:'Sẵn sàng', stopping:'Đang dừng'};
export const date = value => value && !Number.isNaN(new Date(value).getTime()) ? new Date(value).toLocaleString('vi-VN', {day:'2-digit',month:'2-digit',year:'numeric',hour:'2-digit',minute:'2-digit'}) : '—';
export function statusPill(status) { return el('span', `status-badge ${status}`, STATUS[status] || status); }
export const EDITORIAL_LABELS = {ALERT:'Cảnh báo',CONTEXT_REVIEW:'Cần thêm bằng chứng',NO_ALERT:'Bình thường'};
export const editorialTone = decision => ({ALERT:'alert',CONTEXT_REVIEW:'context',NO_ALERT:'clear'}[decision]||'pending');
export const PRIORITY_LABELS = {P1:'Ưu tiên cao',P2:'Ưu tiên trung bình',P3:'Ưu tiên thấp',NONE:'Không xếp ưu tiên'};
export function priorityPill(priority){
  const descriptions={P1:'Cần xem trước các cảnh báo khác.',P2:'Xem sau các bài ưu tiên cao.',P3:'Xem sau các bài ưu tiên cao và trung bình.'};
  const badge=el('span','priority-pill priority-'+(PRIORITY_LABELS[priority]?priority.toLowerCase():'none'),PRIORITY_LABELS[priority]||'Chưa xếp ưu tiên');
  if(descriptions[priority])badge.title=descriptions[priority];
  return badge;
}
export function aiPill(value){
  if(!value)return el('span','risk-pill unassessed','Chưa phân tích');
  if(value.legacy_profile)return el('span','risk-pill unassessed','Chưa phân tích theo tiêu chí mới');
  if(value.editorial){
    const names=EDITORIAL_LABELS;
    return el('span','risk-pill '+(value.stale?'unassessed':'signal-'+editorialTone(value.editorial.decision)),
      value.stale?'AI: Cần phân tích lại':(names[value.editorial.decision]||'Chưa rõ')+(value.editorial.priority!=='NONE'&&PRIORITY_LABELS[value.editorial.priority]?' · '+PRIORITY_LABELS[value.editorial.priority]:''));
  }
  const names={needs_verification:'AI: Có tuyên bố cần kiểm chứng',no_claims:'AI: Không có tuyên bố cần kiểm chứng',insufficient_data:'AI: Thiếu dữ liệu'};
  const levels={needs_verification:'medium',no_claims:'low',insufficient_data:'unassessed'};
  return el('span',value.stale?'risk-pill unassessed':'risk-pill risk-'+(levels[value.label]||'medium'),value.stale?'AI: Cần phân tích lại':names[value.label]||'AI: Chưa rõ');
}
export function analysisMethods(items=[]){
  const box=el('span','analysis-methods');
  if(!items.length)return box;
  box.setAttribute('aria-label','Phương pháp đã phân tích');
  box.append(el('span','analysis-method-caption','Đã phân tích bằng:'));
  for(const item of items){
    if(item.method!=='ai')continue;
    const name='AI';
    const badge=el('span','analysis-method-badge method-'+item.method+(item.stale?' method-stale':''),name+(item.stale?' · Cần phân tích lại':''));
    badge.title='Đã phân tích bằng '+name+(item.analyzed_at?' · '+date(item.analyzed_at):'')+(item.model?' · '+item.model:'')+
      (item.stale?' · Nội dung đã thay đổi sau lần phân tích.':item.stale===null?' · Chưa có thông tin đối chiếu phiên bản nội dung.':'');
    box.append(badge);
  }
  return box;
}

const mark='<svg viewBox="0 0 40 44" aria-hidden="true"><path fill="#5c79e8" d="M20 1 38 11v21L20 43 2 32V11Z"/><path fill="#7599ff" d="m20 1 18 10-18 11L2 11Z"/><path fill="#3349b3" d="M20 22v21L2 32V11Z"/><path fill="#e7edff" d="m20 13 8 5v9l-8 5-8-5v-9Z"/></svg>';
const destinations=[
 ['dashboard','/dashboard','Tổng quan','grid'],['collect','/','Thu thập','layers'],['posts','/posts','Nội dung & cảnh báo','folder']
];
export function initLayout(page,onTheme){
 document.body.dataset.page=page;
 const sidebar=$('app-sidebar');
 sidebar.innerHTML='<a class="brand" href="/dashboard" aria-label="ContentLens · Tổng quan"><span class="brand-mark">'+mark+'</span><span class="brand-name">ContentLens</span></a><a class="nav-create" href="/" aria-label="Thu thập mới"><span data-icon="plus"></span><span class="nav-text">Thu thập mới</span></a><nav class="nav" aria-label="Điều hướng chính"></nav><div class="nav-section-label">Công cụ làm việc</div><nav class="nav nav-tools" aria-label="Công cụ"></nav><div class="sidebar-bottom"><button id="sidebar-collapse" class="sidebar-button sidebar-collapse" type="button" aria-label="Thu gọn điều hướng"><span data-icon="menu"></span><span class="nav-text">Thu gọn menu</span></button><a class="nav-link" href="/settings" aria-label="Cài đặt"><span data-icon="settings"></span><span class="nav-text">Cài đặt</span></a><button id="theme-toggle" class="sidebar-button" type="button"></button><div class="reviewer-profile"><span class="avatar">ND</span><div><strong>Người duyệt</strong><small>Không gian làm việc cục bộ</small></div></div></div>';
 function link(target,key,href,label,symbol){
  const active=page===key||(key==='ai-config'&&page==='analysis');
  const item=el('a','nav-link'+(active?' active':''));item.href=href;item.title=label;
  if(active)item.setAttribute('aria-current','page');item.append(iconEl(symbol),el('span','nav-text',label));
  target.append(item);
 }
 for(const row of destinations)link(sidebar.querySelector('.nav'),...row);
 for(const row of [['ai-config','/ai-config','Cấu hình AI','settings'],['media','/posts/media','Media','image'],['similar','/analysis/similar','Nội dung tương đồng','copy'],['history','/history','Lịch sử thu thập','clock']])link(sidebar.querySelector('.nav-tools'),...row);
 if(page==='settings'){const settingsLink=sidebar.querySelector('a[href="/settings"]');settingsLink.classList.add('active');settingsLink.setAttribute('aria-current','page');}
 const main=document.querySelector('body>main'),appbar=el('div','mobile-appbar');
 const menu=el('button','icon-button mobile-menu');menu.type='button';menu.setAttribute('aria-label','Mở điều hướng');menu.setAttribute('aria-expanded','false');menu.setAttribute('aria-controls','app-sidebar');menu.append(iconEl('menu'));
 const mobileBrand=el('a','mobile-brand');mobileBrand.href='/dashboard';mobileBrand.style.textDecoration='none';mobileBrand.style.color='var(--ink)';mobileBrand.innerHTML='<span class="brand-mark">'+mark+'</span>ContentLens';
 const search=el('a','icon-button');search.href='/posts';search.setAttribute('aria-label','Tìm nội dung');search.append(iconEl('search'));appbar.append(menu,mobileBrand,search);main.prepend(appbar);
 const scrim=el('button','nav-scrim');scrim.type='button';scrim.setAttribute('aria-label','Đóng điều hướng');document.body.append(scrim);
 const mobile=matchMedia('(max-width:800px)');
 function syncDrawer(){sidebar.inert=mobile.matches&&!document.body.classList.contains('nav-open');}
 function open(value){document.body.classList.toggle('nav-open',value);menu.setAttribute('aria-expanded',String(value));syncDrawer();if(value)sidebar.querySelector('a')?.focus();else menu.focus({preventScroll:true});}
 mobile.addEventListener('change',syncDrawer);syncDrawer();
 menu.addEventListener('click',()=>open(!document.body.classList.contains('nav-open')));scrim.addEventListener('click',()=>open(false));
 addEventListener('keydown',event=>{if(event.key==='Escape'&&document.body.classList.contains('nav-open'))open(false);});
 sidebar.addEventListener('click',event=>{if(event.target.closest('a')&&mobile.matches){document.body.classList.remove('nav-open');syncDrawer();}});
 sidebar.addEventListener('keydown',event=>{if(event.key!=='Tab'||!mobile.matches)return;const controls=[...sidebar.querySelectorAll('a,button')].filter(node=>node.getClientRects().length&&!node.disabled),first=controls[0],last=controls.at(-1);if(event.shiftKey&&document.activeElement===first){event.preventDefault();last.focus();}else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first.focus();}});
 $('sidebar-collapse').addEventListener('click',()=>{document.body.classList.toggle('nav-collapsed');try{localStorage.setItem('contentlens-rail-collapsed',String(document.body.classList.contains('nav-collapsed')));}catch{}});
 try{if(localStorage.getItem('contentlens-rail-collapsed')==='true')document.body.classList.add('nav-collapsed');}catch{}
 const browser=document.querySelector('[data-browser-controls]');
 if(browser)browser.innerHTML='<div class="browser-status"><i id="browser-dot"></i><span id="browser-state">Đang kiểm tra Chrome…</span></div><button id="open-browser" class="secondary-button" type="button"><span data-icon="external"></span>Mở Chrome</button>';
 renderIcons();initTheme(onTheme);initMaterialUX();
 $('open-browser')?.addEventListener('click',async()=>{const button=$('open-browser');button.disabled=true;try{await api('/api/browser',{});toast('Đang mở Chrome của project…');dispatchEvent(new Event('workspace-refresh'));}catch(error){toast(error.message);button.disabled=false;}});

}

export function paintState(state) {
  session.token = state.token;
  for (const key of ['posts','comments','images']) if ($(`stat-${key}`)) $(`stat-${key}`).textContent = fmt(state.stats[key]);
  showBrowserState(state.browser_ready);
  if ($('connection-error')) $('connection-error').hidden = true;
  if ($('open-browser')) $('open-browser').disabled = Boolean(state.current && ['running','stopping'].includes(state.current.status));
}

export function pollState(onState, interval = 3000) {
  let pending = false;
  async function poll() {
    if (pending) return;
    pending = true;
    try { const state = await api('/api/state'); paintState(state); try { await onState?.(state); } catch (error) { toast(error.message); } }
    catch (error) { session.token = ''; if ($('connection-error')) $('connection-error').hidden = false; }
    finally { pending = false; }
  }
  addEventListener('workspace-refresh', poll);
  poll(); const timer = setInterval(poll, interval);
  addEventListener('pagehide', () => clearInterval(timer), {once:true});
  return poll;
}
