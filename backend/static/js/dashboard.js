/* dashboard.js — stat cards, Chart.js visuals, source/keyword bars, history table. */
(function () {
  const { el, escapeHtml, timeAgo, countUp, toast, verdictTheme } = window.VFUI;
  let verdictChart, catChart;
  const POS = ['REAL', 'LIKELY REAL'], NEG = ['FAKE', 'LIKELY FAKE'];

  function donut(canvasId, labels, data, colors, ref) {
    const cv = el('#' + canvasId); if (!cv || !window.Chart) return ref;
    const empty = data.reduce((a, b) => a + b, 0) === 0;
    if (ref) { ref.data.labels = labels; ref.data.datasets[0].data = empty ? [1] : data;
      ref.data.datasets[0].backgroundColor = empty ? ['#263043'] : colors; ref.update(); return ref; }
    return new window.Chart(cv, {
      type: 'doughnut',
      data: { labels: empty ? ['no data'] : labels,
        datasets: [{ data: empty ? [1] : data, backgroundColor: empty ? ['#263043'] : colors,
          borderColor: '#0F1729', borderWidth: 3, hoverOffset: 5 }] },
      options: { cutout: '66%', responsive: true, maintainAspectRatio: false,
        plugins: { legend: { position: 'bottom', labels: { color: '#94A3B8', boxWidth: 12, font: { size: 11 } } },
          tooltip: { enabled: !empty } } },
    });
  }

  function bars(elId, rows, key, valKey) {
    const box = el('#' + elId); if (!box) return;
    if (!rows || !rows.length) { box.innerHTML = '<p style="color:var(--faint);font-size:13px">No data yet.</p>'; return; }
    const max = Math.max(...rows.map(r => r[valKey]));
    box.innerHTML = rows.map(r => `<div class="barrow"><span class="nm">${escapeHtml(r[key])}</span>
      <span class="track"><i style="width:${Math.round(r[valKey] / max * 100)}%"></i></span>
      <span class="n">${r[valKey]}</span></div>`).join('');
  }

  function tags(rows) {
    const box = el('#topKeywords'); if (!box) return;
    box.innerHTML = (rows && rows.length)
      ? rows.map(r => `<span class="tag">${escapeHtml(r.keyword)} <b>${r.count}</b></span>`).join('')
      : '<p style="color:var(--faint);font-size:13px">No data yet.</p>';
  }

  function historyRows(rows) {
    const body = el('#historyBody'); if (!body) return;
    if (!rows || !rows.length) { body.innerHTML = `<tr class="empty-row"><td colspan="6">No analyses yet — paste a URL above.</td></tr>`; return; }
    body.innerHTML = rows.map(r => `<tr>
      <td class="hl" data-url="${escapeHtml(r.url || '')}" title="Re-open">${escapeHtml(r.headline || '(untitled)')}</td>
      <td>${escapeHtml(r.source || '')}</td>
      <td><span class="res ${verdictTheme(r.verdict)}">${escapeHtml(r.verdict || '')}</span></td>
      <td>${r.credibility_score != null ? Math.round(r.credibility_score) : '—'}</td>
      <td>${timeAgo(r.created_at)}</td>
      <td><button class="del" data-del="${escapeHtml(r.url_hash || '')}" aria-label="Delete">
        <svg viewBox="0 0 24 24" width="15" height="15"><path d="M4 7h16M9 7V5a2 2 0 012-2h2a2 2 0 012 2v2m2 0v12a2 2 0 01-2 2H8a2 2 0 01-2-2V7" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/></svg>
      </button></td></tr>`).join('');
    body.onclick = async (e) => {
      const del = e.target.closest('[data-del]');
      if (del) { await window.VFApi.del(del.dataset.del); toast('Deleted'); refresh(); return; }
      const hl = e.target.closest('[data-url]');
      if (hl && hl.dataset.url && window.VF.analyzeUrl) window.VF.analyzeUrl(hl.dataset.url);
    };
  }

  async function refresh() {
    const s = await window.VFApi.stats();
    const v = s.verdicts || {};
    const sum = (keys) => keys.reduce((a, k) => a + (v[k] || 0), 0);
    countUp(el('#dTotal'), s.total || 0); countUp(el('#dReal'), sum(POS)); countUp(el('#dFake'), sum(NEG));
    el('#dAvg').textContent = s.avg_credibility || 0;
    const hero = el('#statTotal'); if (hero) countUp(hero, s.total || 0);
    const hc = el('#statCred'); if (hc) hc.textContent = (s.avg_credibility || 0) || '—';

    const order = ['REAL', 'LIKELY REAL', 'PARTIALLY TRUE', 'MISLEADING', 'SUSPICIOUS', 'FAKE', 'LIKELY FAKE'];
    const vl = order.filter(k => v[k]); const vd = vl.map(k => v[k]);
    const vc = vl.map(k => verdictTheme(k) === 'v-real' ? '#22C55E' : verdictTheme(k) === 'v-fake' ? '#EF4444' : '#F59E0B');
    verdictChart = donut('verdictChart', vl, vd, vc, verdictChart);

    const cats = s.categories || {};
    const cl = Object.keys(cats); const cd = cl.map(k => cats[k]);
    const palette = ['#3B82F6', '#22C55E', '#F59E0B', '#A855F7', '#06B6D4', '#EC4899', '#84CC16', '#EF4444'];
    catChart = donut('catChart', cl, cd, cl.map((_, i) => palette[i % palette.length]), catChart);

    bars('topSources', s.top_sources, 'source', 'count');
    tags(s.top_keywords);
    historyRows(await window.VFApi.history());
  }

  window.VF.initDashboard = refresh;
  window.VF.afterAnalyze = refresh;
})();
