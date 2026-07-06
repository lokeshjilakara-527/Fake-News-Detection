/* app.js — bootstrap: nav, scrollspy, reveals, health, how-grid, module init. */
(function () {
  const { el, observeReveal } = window.VFUI;
  let booted = false;
  document.addEventListener('DOMContentLoaded', boot);
  if (document.readyState !== 'loading') boot();

  function boot() {
    if (booted) return; booted = true;
    el('#year').textContent = new Date().getFullYear();

    const nav = el('#nav');
    const onScroll = () => nav.classList.toggle('scrolled', window.scrollY > 8);
    onScroll(); window.addEventListener('scroll', onScroll, { passive: true });

    const menuBtn = el('#menuBtn'), links = el('#navLinks');
    menuBtn.addEventListener('click', () => { const o = links.classList.toggle('open'); menuBtn.setAttribute('aria-expanded', o); });
    links.addEventListener('click', e => { if (e.target.tagName === 'A') links.classList.remove('open'); });

    document.querySelectorAll('[data-scroll="analyzer"]').forEach(a =>
      a.addEventListener('click', e => { e.preventDefault();
        el('#analyzer').scrollIntoView({ behavior: 'smooth', block: 'center' });
        setTimeout(() => el('#inputUrl').focus(), 400); }));

    const spy = new IntersectionObserver(es => es.forEach(en => {
      if (!en.isIntersecting) return;
      document.querySelectorAll('.nav-links a').forEach(a =>
        a.classList.toggle('active', a.getAttribute('href') === '#' + en.target.id));
    }), { rootMargin: '-45% 0px -50% 0px' });
    ['live-news', 'dashboard', 'how'].forEach(id => { const s = document.getElementById(id); if (s) spy.observe(s); });

    observeReveal();

    // how-it-works grid
    const hg = el('#howGrid');
    if (hg) hg.innerHTML = window.VF.how.map(h =>
      `<div class="how reveal"><div class="n">${h.n}</div><h3>${h.t}</h3><p>${h.d}</p></div>`).join('');
    observeReveal();

    // health -> status pill, provider, categories
    window.VFApi.health().then(h => {
      const pill = el('#modelStatus'), ok = h && h.status === 'ok';
      const ready = h && (h.llm_ready && h.newsdata);
      pill.classList.toggle('ok', !!ready); pill.classList.toggle('off', !ready && ok ? true : !ok);
      pill.querySelector('span').textContent = !h ? 'offline'
        : ready ? 'live' : `setup needed${h.mongo ? '' : ' · no db'}`;
      const prov = el('#statProvider'); if (prov) prov.textContent = h && h.llm_provider ? h.llm_provider : '—';
      if (h && h.categories && h.categories.length) window.VF.categories = h.categories;
      window.VF.initNews && window.VF.initNews();
    }).catch(() => { const p = el('#modelStatus'); p.classList.add('off'); p.querySelector('span').textContent = 'offline';
      window.VF.initNews && window.VF.initNews(); });

    window.VF.initAnalyze && window.VF.initAnalyze();
    window.VF.initDashboard && window.VF.initDashboard();
  }
})();
