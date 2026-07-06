/* config.js — static app config + copy. */
window.VF = {
  API: '',
  categories: ['technology','business','sports','health','science','entertainment','politics','world'],
  how: [
    { n:'01', t:'Fetch live news', d:'Latest headlines from NewsData.io across eight categories — no stored datasets.' },
    { n:'02', t:'Extract full article', d:'newspaper3k downloads the body; BeautifulSoup is the fallback. Never headline-only.' },
    { n:'03', t:'NLP preprocessing', d:'Entities, checkable claims, keywords, dates and writing-style signals are pulled out.' },
    { n:'04', t:'LLM fact-check', d:'Gemini (or Claude) returns a JSON verdict, per-claim statuses, reasons and manipulation flags.' },
    { n:'05', t:'Cross-source check', d:'Key terms are searched across trusted outlets; independent agreement raises credibility.' },
    { n:'06', t:'Transparent score', d:'A weighted 0–100 credibility score — every input and its contribution is shown on the report.' },
  ],
};
