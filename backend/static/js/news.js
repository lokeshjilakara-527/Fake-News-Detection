/* news.js — category chips + live news grid. Cards show a verdict badge when the
   backend has already analysed the article; pending cards poll briefly for a result. */
(function () {
  const { el, escapeHtml, timeAgo, verdictTheme } = window.VFUI;
  const grid = () => el('#newsGrid');
  let current = 'technology';

  function skeletons(n) {
    return Array.from({ length: n }, () =>
      `<div class="skel"><div class="sk thumb"></div><div class="sk line"></div><div class="sk line short"></div></div>`).join('');
  }

  function chips() {
    const box = el('#catChips'); if (!box) return;
    box.innerHTML = window.VF.categories.map(c =>
      `<button class="cat ${c === current ? 'active' : ''}" data-cat="${c}">${c}</button>`).join('');
    box.onclick = (e) => { const b = e.target.closest('[data-cat]'); if (!b) return;
      current = b.dataset.cat; chips(); load(current); };
  }

  function badge(an) {
    if (!an || !an.verdict) return `<span class="vbadge pending">analysing…</span>`;
    const cls = verdictTheme(an.verdict);
    return `<span class="${cls}"><span class="vbadge">${escapeHtml(an.verdict)}</span></span>
            <span class="pct">${an.confidence != null ? an.confidence + '%' : ''}</span>
            ${an.credibility_score != null ? `<span class="cred">cred ${an.credibility_score}</span>` : ''}`;
  }

  function card(a) {
    const url = a.url && a.url.startsWith('http') ? a.url : null;
    const read = url ? `<a href="${escapeHtml(url)}" target="_blank" rel="noopener">Read →</a>`
                     : `<a aria-disabled="true" style="opacity:.4;pointer-events:none">Read →</a>`;
    return `<article class="ncard" data-hash="${escapeHtml(a.url_hash || '')}">
      <div class="thumb">${a.image ? `<img loading="lazy" src="${escapeHtml(a.image)}" alt="" onerror="this.style.display='none'">` : ''}
        <span class="cat-tag">${escapeHtml(a.category || 'news')}</span></div>
      <div class="body">
        <div class="verdict-row" data-badge>${badge(a.analysis)}</div>
        <h3>${escapeHtml(a.title || '')}</h3>
        <div class="meta"><b>${escapeHtml(a.source || 'Unknown')}</b><span>${timeAgo(a.publishedAt)}</span></div>
        <div class="actions">${read}
          <button class="an" data-url="${escapeHtml(url || '')}">Analyze →</button></div>
      </div>
    </article>`;
  }

  // poll pending cards a couple of times to pick up background analysis
  function pollPending() {
    document.querySelectorAll('.ncard[data-hash]').forEach(cardEl => {
      const badgeEl = cardEl.querySelector('[data-badge]');
      if (!badgeEl || !badgeEl.querySelector('.pending')) return;
      const hash = cardEl.dataset.hash; if (!hash) return;
      let tries = 0;
      const tick = async () => {
        if (tries++ > 3) return;
        const r = await window.VFApi.analysis(hash).catch(() => null);
        if (r && r.verdict) { badgeEl.innerHTML = badge(r); return; }
        setTimeout(tick, 5000);
      };
      setTimeout(tick, 5000);
    });
  }

  async function load(cat) {
    const g = grid(); if (!g) return;
    g.innerHTML = skeletons(6);
    const data = await window.VFApi.news(cat);
    const note = el('#newsSource');
    if (data.error) {
      g.innerHTML = `<p style="color:var(--muted)">${escapeHtml(data.error)}</p>`;
      if (note) note.textContent = 'live news needs NEWSDATA_API_KEY';
      return;
    }
    const arts = data.articles || [];
    g.innerHTML = arts.length ? arts.map(card).join('') : `<p style="color:var(--muted)">No headlines right now.</p>`;
    if (note) note.textContent = 'live · NewsData.io';
    g.onclick = (e) => { const b = e.target.closest('[data-url]'); if (!b || !b.dataset.url) return;
      if (window.VF.analyzeUrl) window.VF.analyzeUrl(b.dataset.url); };
    pollPending();
  }

  window.VF.initNews = () => { chips(); load(current); };
})();
