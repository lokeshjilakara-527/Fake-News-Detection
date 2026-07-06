/* analyze.js — tabbed analyzer (URL / Text / Upload) + full report renderer. */
(function () {
  const { el, escapeHtml, toast, verdictTheme } = window.VFUI;
  const RING = 339.29;
  let mode = 'url';
  let pickedFile = null;
  const BD_LABELS = {
    source_reputation: 'Source reputation', cross_source_agreement: 'Cross-source agreement',
    llm_confidence: 'LLM confidence', style_quality: 'Writing style',
    evidence_found: 'Evidence found', consistency: 'Consistency',
  };
  const KIND_ICON = { pdf:'📄', docx:'📝', pptx:'📊', xlsx:'📈', csv:'🧮', txt:'📃', image:'🖼️', text:'✍️', url:'🔗' };

  /* ---------- tabs ---------- */
  function setTab(next) {
    mode = next;
    document.querySelectorAll('.an-tab').forEach(t => {
      const on = t.dataset.tab === next; t.classList.toggle('active', on); t.setAttribute('aria-selected', on);
    });
    document.querySelectorAll('.an-panel').forEach(p => p.classList.toggle('hidden', p.dataset.panel !== next));
  }

  /* ---------- run ---------- */
  async function run(payload) {
    const btn = el('#analyzeBtn'), err = el('#analyzeErr'), prog = el('#progress');
    err.classList.remove('show'); prog.classList.remove('hidden');
    btn.disabled = true; btn.classList.add('loading'); el('.btn-label').textContent = 'Analysing…';
    el('#langBadge').classList.add('hidden');
    try {
      let d;
      if (payload.file) d = await window.VFApi.analyzeFile(payload.file);
      else if (payload.text != null) d = await window.VFApi.analyzeText(payload.text);
      else d = await window.VFApi.analyze(payload.url);
      if (!d || d.error) { err.textContent = (d && d.error) || 'Analysis failed.'; err.classList.add('show'); return; }
      showLang(d.language); render(d);
      if (window.VF.afterAnalyze) window.VF.afterAnalyze();
    } catch (e) {
      err.textContent = 'Could not reach the server.'; err.classList.add('show');
    } finally {
      btn.disabled = false; btn.classList.remove('loading'); el('.btn-label').textContent = 'Analyze';
      prog.classList.add('hidden');
    }
  }

  function showLang(lang) {
    if (!lang) return;
    const b = el('#langBadge'); b.textContent = '🌐 ' + lang; b.classList.remove('hidden');
  }

  /* ---------- report ---------- */
  function list(items, cls) { return (items || []).map(x => `<span class="${cls}">${escapeHtml(x)}</span>`).join(''); }

  function render(d) {
    const theme = verdictTheme(d.verdict);
    const cred = Math.round(d.credibility_score || 0);
    const bd = d.score_breakdown || {};
    const bdHtml = Object.keys(BD_LABELS).map(k => {
      const b = bd[k] || { value: 0, weight: 0, contribution: 0 };
      return `<div class="bd"><div class="bd-h"><span>${BD_LABELS[k]}</span><b>${b.contribution} pts</b></div>
        <div class="meter"><i style="width:${Math.round((b.value || 0) * 100)}%"></i></div>
        <div class="w">weight ${Math.round((b.weight || 0) * 100)}%</div></div>`;
    }).join('');

    const segs = (d.highlighted_segments || []).map(s => `<span class="seg ${s.mark || ''}">${escapeHtml(s.text)}</span>`).join(' ')
      || '<span style="color:#666">Extracted text unavailable.</span>';

    const claims = (d.claims || []).map(c =>
      `<div class="claim ${c.status}"><span class="st">${escapeHtml((c.status || '').replace('needs_verification', 'check'))}</span>
        <div><div class="ct">${escapeHtml(c.text)}</div>${c.reason ? `<div class="cr">${escapeHtml(c.reason)}</div>` : ''}</div></div>`).join('')
      || '<p style="color:var(--faint);font-size:13px">No discrete claims extracted.</p>';

    const cs = d.cross_source || {};
    const matches = (cs.trusted_matches || []).map(m =>
      `<div class="xrow"><b>${escapeHtml(m.source || m.domain)}</b><span class="sim">${Math.round((m.similarity || 0) * 100)}% match</span><span class="rep">rep ${Math.round((m.reputation || 0) * 100)}</span></div>`).join('')
      || '<p style="color:var(--faint);font-size:13px">No corroborating trusted sources found (or cross-check disabled). Absence of corroboration is not proof of falsehood.</p>';

    const ent = d.entities || {};
    const entCol = (t, a) => `<div class="ent"><h4>${t}</h4><div class="chips">${(a || []).length ? list(a, 'chip-s') : '<span class="chip-s" style="opacity:.5">none</span>'}</div></div>`;

    const flags = [...(d.sensational_language || []), ...(d.emotional_manipulation || [])];
    const ic = d.internal_consistency || {};
    const kindTag = d.input_kind ? `<span class="kind-tag">${KIND_ICON[d.input_kind] || '•'} ${escapeHtml(d.input_kind)}</span>` : '';

    const report = el('#report');
    report.className = 'report ' + theme;
    report.innerHTML = `
      <div class="rep-top">
        <div class="rep-verdict">
          <span class="verdict-stamp">${escapeHtml(d.verdict)}</span>
          <h2>${escapeHtml(verdictLead(d.verdict))}</h2>
          <p class="rep-src">${kindTag} ${escapeHtml(d.source || d.domain || 'user input')}${d.url ? ` · <a href="${escapeHtml(d.url)}" target="_blank" rel="noopener">original ↗</a>` : ''}${d.cached ? ' · cached' : ''}</p>
        </div>
        <div class="ring-col">
          <svg class="ring" viewBox="0 0 128 128" aria-hidden="true"><circle class="ring-bg" cx="64" cy="64" r="54"/><circle class="ring-fg" id="ringFg" cx="64" cy="64" r="54"/></svg>
          <div class="ring-center"><b>${cred}</b><span>credibility</span></div>
        </div>
      </div>

      <div class="sig-row">
        <span class="sig"><em>Language</em>${escapeHtml(d.language || '—')}</span>
        <span class="sig"><em>Sentiment</em>${escapeHtml(d.sentiment || '—')}</span>
        <span class="sig"><em>Emotion</em>${escapeHtml(d.emotion || '—')}</span>
        <span class="sig"><em>Style</em>${escapeHtml(d.writing_style || '—')}</span>
        <span class="sig"><em>Confidence</em>${d.confidence != null ? d.confidence + '%' : '—'}</span>
        <span class="sig hr-${escapeHtml(d.hallucination_risk || 'low')}"><em>Hallucination risk</em>${escapeHtml(d.hallucination_risk || '—')}</span>
      </div>

      ${d.summary ? `<div class="rep-summary">${escapeHtml(d.summary)}</div>` : ''}

      <p class="section-label">Credibility breakdown — every input is shown</p>
      <div class="breakdown">${bdHtml}</div>

      <p class="section-label">Content with evidence marked
        <span class="lgnd"><i class="green"></i>verified <i class="yellow"></i>needs check <i class="red"></i>likely false</span></p>
      <div class="evidence">${segs}</div>

      <p class="section-label">Claims checked</p>
      <div class="claims">${claims}</div>

      <p class="section-label">Cross-source corroboration${cs.n_trusted != null ? ` — ${cs.n_trusted} trusted match${cs.n_trusted === 1 ? '' : 'es'} · agreement ${Math.round((cs.agreement || 0) * 100)}%` : ''}</p>
      <div class="crosslist">${matches}</div>

      ${(d.reasons || []).length ? `<p class="section-label">Why this verdict</p><ul class="reasons">${(d.reasons).map(r => `<li>${escapeHtml(r)}</li>`).join('')}</ul>` : ''}
      ${flags.length ? `<p class="section-label">Sensational / emotive language</p><div class="flags">${list(flags.slice(0, 12), 'flag')}</div>` : ''}
      ${(d.misinformation_indicators || []).length ? `<p class="section-label">Misinformation indicators</p><div class="flags">${list(d.misinformation_indicators, 'flag')}</div>` : ''}
      ${(d.unsupported_claims || []).length ? `<p class="section-label">Claims stated without cited evidence</p><div class="flags">${list(d.unsupported_claims.slice(0, 8), 'flag')}</div>` : ''}
      ${ic.notes ? `<p class="section-label">Internal consistency — ${ic.consistent ? 'consistent' : 'issues found'}</p><p class="ic-note">${escapeHtml(ic.notes)}</p>` : ''}

      <p class="section-label">Entities & keywords</p>
      <div class="ent-cols">${entCol('People', ent.people)}${entCol('Organisations', ent.organizations)}${entCol('Locations', ent.locations)}</div>
      <div class="chips" style="margin-top:12px">${list(d.keywords, 'chip-s')}</div>

      <p class="disclaimer">AI-assisted assessment combining an LLM judgement with source-reputation and cross-source signals — <b>not</b> a verified fact-check. It can be wrong, especially on breaking or niche items. Always confirm against primary sources.</p>`;

    const ring = el('#ringFg');
    requestAnimationFrame(() => { ring.style.strokeDashoffset = RING * (1 - cred / 100); });
    const res = el('#result');
    res.classList.remove('show'); void res.offsetWidth; res.classList.add('show');
    res.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  function verdictLead(v) {
    return ({ 'REAL':'Reads as real','LIKELY REAL':'Likely real','PARTIALLY TRUE':'Partially true',
      'MISLEADING':'Potentially misleading','SUSPICIOUS':'Suspicious','FAKE':'Likely fabricated',
      'LIKELY FAKE':'Likely fake' }[(v || '').toUpperCase()] || v);
  }

  /* ---------- file handling ---------- */
  function humanSize(n) { return n < 1024 ? n + ' B' : n < 1048576 ? (n / 1024).toFixed(0) + ' KB' : (n / 1048576).toFixed(1) + ' MB'; }
  function extKind(name) {
    const e = (name.split('.').pop() || '').toLowerCase();
    return ({ pdf:'pdf', docx:'docx', doc:'docx', pptx:'pptx', ppt:'pptx', xlsx:'xlsx', xls:'xlsx', csv:'csv',
      txt:'txt', md:'txt', png:'image', jpg:'image', jpeg:'image', webp:'image', bmp:'image', tiff:'image' }[e]) || 'file';
  }
  function pickFile(file) {
    pickedFile = file;
    const k = extKind(file.name);
    const pv = el('#filePreview');
    pv.innerHTML = `<span class="fp-ico">${KIND_ICON[k] || '📎'}</span>
      <span class="fp-name">${escapeHtml(file.name)}</span><span class="fp-size">${humanSize(file.size)}</span>
      <button class="fp-x" id="fpClear" aria-label="Remove">✕</button>`;
    pv.classList.remove('hidden');
    el('#dropzone').classList.add('has-file');
    el('#fpClear').addEventListener('click', clearFile);
  }
  function clearFile() {
    pickedFile = null; el('#filePreview').classList.add('hidden'); el('#filePreview').innerHTML = '';
    el('#dropzone').classList.remove('has-file'); el('#fileInput').value = '';
  }

  /* ---------- init ---------- */
  function init() {
    document.querySelectorAll('.an-tab').forEach(t => t.addEventListener('click', () => setTab(t.dataset.tab)));

    const ta = el('#inputText');
    if (ta) ta.addEventListener('input', () => el('#charCount').textContent = ta.value.length.toLocaleString() + ' characters');

    // dropzone
    const dz = el('#dropzone'), fi = el('#fileInput');
    dz.addEventListener('click', () => fi.click());
    dz.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); fi.click(); } });
    fi.addEventListener('change', () => { if (fi.files[0]) pickFile(fi.files[0]); });
    ['dragenter', 'dragover'].forEach(ev => dz.addEventListener(ev, e => { e.preventDefault(); dz.classList.add('drag'); }));
    ['dragleave', 'drop'].forEach(ev => dz.addEventListener(ev, e => { e.preventDefault(); if (ev === 'dragleave' && e.target !== dz) return; dz.classList.remove('drag'); }));
    dz.addEventListener('drop', e => { const f = e.dataTransfer.files[0]; if (f) pickFile(f); });

    // analyze button — acts on the active tab
    el('#analyzeBtn').addEventListener('click', () => {
      const err = el('#analyzeErr'); err.classList.remove('show');
      if (mode === 'url') {
        const url = el('#inputUrl').value.trim();
        if (!/^https?:\/\//.test(url)) return fail('Paste a valid article URL (http/https).');
        run({ url });
      } else if (mode === 'text') {
        const text = ta.value.trim();
        if (text.split(/\s+/).length < 3) return fail('Enter at least a few words of text.');
        run({ text });
      } else {
        if (!pickedFile) return fail('Choose or drop a file first.');
        run({ file: pickedFile });
      }
    });
    el('#inputUrl').addEventListener('keydown', e => { if (e.key === 'Enter') el('#analyzeBtn').click(); });
  }
  function fail(m) { const e = el('#analyzeErr'); e.textContent = m; e.classList.add('show'); }

  window.VF.analyzeUrl = (url) => { setTab('url'); const i = el('#inputUrl'); if (i) i.value = url; run({ url }); };
  window.VF.initAnalyze = init;
})();
