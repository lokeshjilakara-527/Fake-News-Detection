/* ui.js — shared DOM helpers + verdict theming. */
(function () {
  const el = (s, r = document) => r.querySelector(s);
  const escapeHtml = (s) => String(s == null ? '' : s).replace(/[&<>"]/g,
    c => ({ '&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;' }[c]));

  function timeAgo(iso) {
    if (!iso) return '';
    const t = new Date(iso).getTime(); if (isNaN(t)) return '';
    const s = Math.max(1, (Date.now() - t) / 1000);
    if (s < 60) return Math.floor(s) + 's ago';
    if (s < 3600) return Math.floor(s / 60) + 'm ago';
    if (s < 86400) return Math.floor(s / 3600) + 'h ago';
    return Math.floor(s / 86400) + 'd ago';
  }

  function countUp(node, to, dur = 1000) {
    if (!node) return; const start = performance.now();
    const step = (t) => {
      const p = Math.min(1, (t - start) / dur), e = 1 - Math.pow(1 - p, 3);
      node.textContent = Math.round(to * e).toLocaleString();
      if (p < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }

  let tt;
  function toast(msg) { const t = el('#toast'); if (!t) return;
    t.textContent = msg; t.classList.add('show'); clearTimeout(tt);
    tt = setTimeout(() => t.classList.remove('show'), 2400); }

  function observeReveal() {
    const io = new IntersectionObserver((es) => es.forEach(e => {
      if (e.isIntersecting) { e.target.classList.add('in'); io.unobserve(e.target); }
    }), { threshold: 0.12 });
    document.querySelectorAll('.reveal').forEach(n => io.observe(n));
  }

  function verdictTheme(v) {
    v = (v || '').toUpperCase();
    if (v === 'REAL' || v === 'LIKELY REAL') return 'v-real';
    if (v === 'FAKE' || v === 'LIKELY FAKE') return 'v-fake';
    return 'v-mid';
  }

  window.VFUI = { el, escapeHtml, timeAgo, countUp, toast, observeReveal, verdictTheme };
})();
