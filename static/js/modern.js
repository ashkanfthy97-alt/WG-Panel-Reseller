(() => {
  'use strict';
  const root=document.documentElement;
  const designButtons = document.querySelectorAll('[data-design-choice]');
  const studioGuide = document.querySelector('.studio-guide-link');

  function choose(mode, persist = true) {
    if (mode !== 'legacy' && mode !== 'studio') mode = 'modern';
    const layout = mode === 'legacy' ? 'legacy' : 'modern';
    if (persist) {
      document.cookie = `wg-design=${mode}; Path=/; Max-Age=31536000; SameSite=Lax${location.protocol === 'https:' ? '; Secure' : ''}`;
      try { localStorage.setItem('wg-design', mode); } catch (_) {}
    }

    const url = new URL(location.href);
    if (document.body.dataset.page === 'index' && root.dataset.renderDesign !== layout) {
      // The dashboard renders different markup for the classic layout.
      url.searchParams.set('design', mode);
      location.replace(url.href);
      return;
    }

    root.dataset.design = layout;
    if (mode === 'studio') root.dataset.portalSkin = mode;
    else delete root.dataset.portalSkin;
    designButtons.forEach(button => {
      button.setAttribute('aria-pressed', String(button.dataset.designChoice === mode));
    });
    if (studioGuide) studioGuide.hidden = mode !== 'studio';
    if (url.searchParams.has('design') && url.searchParams.get('design') !== mode) {
      url.searchParams.set('design', mode);
      history.replaceState(history.state, '', url.href);
    }
    window.dispatchEvent(new CustomEvent('wg-design-change', { detail: { mode } }));
    window.dispatchEvent(new Event('resize'));
  }

  designButtons.forEach(button => {
    button.addEventListener('click', () => choose(button.dataset.designChoice));
  });
  window.addEventListener('storage', event => {
    if (event.key === 'wg-design') choose(event.newValue, false);
  });
  window.addEventListener('pageshow', event => {
    if (!event.persisted) return;
    const mode = document.cookie.match(/(?:^|;\s*)wg-design=(modern|legacy|studio)(?:;|$)/)?.[1];
    if (mode) choose(mode, false);
  });
  choose(root.dataset.portalSkin || root.dataset.design);
  const dialog=document.getElementById('nx-command'), input=document.getElementById('nx-command-input'), results=document.getElementById('nx-command-results');
  if(dialog&&input&&results){
    const entries=[...document.querySelectorAll('.nx-nav a')].map(a=>({name:a.textContent.trim(),href:a.getAttribute('href')})).filter((a,i,all)=>all.findIndex(x=>x.href===a.href)===i);
    const render=()=>{results.replaceChildren();const q=input.value.toLowerCase().trim();entries.filter(e=>e.name.toLowerCase().includes(q)).forEach(e=>{const a=document.createElement('a');a.href=e.href;a.textContent=e.name;results.appendChild(a);});document.getElementById('nx-command-empty').hidden=!!results.children.length;};
    const open=()=>{render();dialog.showModal();input.focus();};
    document.querySelectorAll('[data-nx-search]').forEach(b=>b.addEventListener('click',open));
    input.addEventListener('input',render);input.addEventListener('keydown',e=>{if(e.key==='Enter'){const first=results.querySelector('a');if(first)first.click();}});
    document.querySelector('[data-nx-search-close]')?.addEventListener('click',()=>dialog.close());
    dialog.addEventListener('click',e=>{if(e.target===dialog){const r=dialog.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)dialog.close();}});
    document.addEventListener('keydown',e=>{if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'&&root.dataset.design==='modern'){e.preventDefault();dialog.open?dialog.close():open();}});
  }
  document.addEventListener('DOMContentLoaded',()=>{
    if(root.dataset.design==='modern'&&document.body.dataset.page==='settings_page'){const connection=document.getElementById('tg-acc-token');if(connection)connection.open=true;}
    if(document.body.dataset.page==='users'&&new URLSearchParams(location.search).get('create')==='1')setTimeout(()=>document.getElementById('create-peer-btn')?.click(),0);
  });
})();
