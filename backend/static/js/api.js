/* api.js — backend wrappers. */
(function () {
  const base = window.VF.API;
  async function j(path, opts) {
    const res = await fetch(base + path, opts);
    const data = await res.json().catch(() => ({}));
    if (!res.ok && !data.error) data.error = 'Request failed (' + res.status + ')';
    return data;
  }
  window.VFApi = {
    health: () => j('/api/health'),
    news: (cat) => j('/api/news?category=' + encodeURIComponent(cat || 'technology')),
    analysis: (hash) => j('/api/analysis/' + hash),
    stats: () => j('/api/stats'),
    history: () => j('/api/history'),
    del: (hash) => j('/api/history/' + hash, { method: 'DELETE' }),
    analyze: (url, category) => j('/api/analyze', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ url, category }),
    }),
    analyzeText: (text) => j('/api/analyze', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text }),
    }),
    analyzeFile: (file) => {
      const fd = new FormData(); fd.append('file', file);
      return j('/api/analyze', { method: 'POST', body: fd });
    },
  };
})();
