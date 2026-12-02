// Shared keyboard access and form feedback; no data or scoring changes.
export function initMaterialUX() {
  const main = document.querySelector('main');
  if (main) {
    main.id = 'main-content'; main.tabIndex = -1;
    const skip = document.createElement('a');
    skip.href = '#main-content'; skip.className = 'skip-link'; skip.textContent = 'Bỏ qua menu, đến nội dung';
    document.body.prepend(skip);
  }
  const toast = document.getElementById('toast');
  if (toast) { toast.setAttribute('aria-live','polite'); toast.setAttribute('aria-atomic','true'); }
  const source = document.getElementById('sources');
  source?.setAttribute('aria-describedby','source-hint source-count');
  const theme = document.getElementById('theme-toggle');
  const header = document.querySelector('.page-header');
  if (theme && header) {
    const mobileTheme = document.createElement('button');
    mobileTheme.type='button';mobileTheme.className='page-button mobile-theme-toggle';
    const paint = () => {
      mobileTheme.setAttribute('aria-label',theme.getAttribute('aria-label'));
      mobileTheme.replaceChildren(theme.firstElementChild.cloneNode(true));
    };
    mobileTheme.addEventListener('click',()=>{theme.click();paint();});
    header.append(mobileTheme);paint();
    const observer=new MutationObserver(paint);
    observer.observe(theme,{attributes:true,attributeFilter:['aria-label']});
    addEventListener('pagehide',()=>observer.disconnect(),{once:true});
  }
  document.querySelectorAll('form').forEach(form => {
    form.addEventListener('invalid', event => {
      const input = event.target;
      input.setAttribute('aria-invalid','true');
    },true);
    form.addEventListener('input', event => {
      if (event.target.validity?.valid) event.target.removeAttribute('aria-invalid');
    });
  });
  // Icons already have accessible button names; replace textual direction glyphs.
  for (const id of ['detail-prev','risk-prev','detail-next','risk-next']) {
    const button = document.getElementById(id);
    if (button) {
      const previous = id.endsWith('prev');
      button.textContent = previous ? '‹' : '›';
      button.setAttribute('aria-label', id.startsWith('detail') ? (previous ? 'Bài trước' : 'Bài sau') : (previous ? 'Trang trước' : 'Trang sau'));
    }
  }
  const settings = document.getElementById('settings-form');
  if (settings) {
    const update = () => {
      const medium = Number(settings.medium.value), high = Number(settings.high.value);
      const ranges = document.getElementById('risk-ranges');
      if (ranges && medium > 0 && high > medium && high <= 100) {
        ranges.querySelector('.low').textContent = `Thấp: 0–${medium - 1}`;
        ranges.querySelector('.medium').textContent = `Trung bình: ${medium}–${high - 1}`;
        ranges.querySelector('.high').textContent = `Cao: ${high}–100`;
      }
    };
    settings.addEventListener('input',update);
  }
}
