# VeriFact AI — Universal AI Fact Checker

VeriFact AI verifies **any content** the way a careful analyst would. Give it a **URL, pasted
text, or an uploaded file** (PDF, DOCX, PPTX, XLSX, CSV, TXT, or an image via OCR) in **any of
100+ languages**; it extracts the text, detects the language, reasons over it with an **LLM**,
**cross-checks** trusted outlets, and returns an **explainable credibility verdict** — every
input shown.

There is **no trained dataset classifier** here (no Fake.csv / TF-IDF / Logistic Regression).
The system reasons over live content instead.

![Python](https://img.shields.io/badge/Python-3.10+-3776AB?logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-3.x-000000?logo=flask&logoColor=white)
![LLM](https://img.shields.io/badge/LLM-Gemini%20%7C%20Claude-8E75FF)
![MongoDB](https://img.shields.io/badge/MongoDB-PyMongo-47A248?logo=mongodb&logoColor=white)
![License](https://img.shields.io/badge/license-MIT-22C55E)

---

## An honest framing (read this first)

VeriFact AI produces an **AI-assisted assessment, not a verified fact-check.** Two design
principles keep it defensible:

- **No single input is treated as truth.** The LLM's judgement, source reputation, and
  cross-source agreement are each *one weighted signal*. The credibility score is a
  transparent blend, and the full breakdown is shown on every report.
- **Uncertainty is surfaced, not hidden.** Claims are labelled `verified` /
  `needs_verification` / `false` / `unclear`; the model is instructed never to guess
  "verified". Corroboration counts are shown, and absence of corroboration is *not* treated
  as proof of falsehood.

An LLM can still be confidently wrong, especially on breaking or niche stories. Treat the
verdict as a prompt to verify, never as a final ruling.

## Universal input (new)

`POST /api/analyze` accepts **one** of: a URL, pasted text, or a file upload — auto-detected.

| Input | How |
|---|---|
| URL | `{"url": "..."}` → trafilatura → newspaper3k → BeautifulSoup |
| Text / social post | `{"text": "..."}` |
| PDF | multipart `file` → pdfplumber |
| DOCX | python-docx (paragraphs + tables) |
| PPT / PPTX | python-pptx (all slides) |
| XLS / XLSX | openpyxl (all sheets) |
| CSV | pandas (header + rows) |
| TXT / MD | decoded text |
| Images (PNG/JPG/JPEG/WEBP/BMP/TIFF) | Pillow + pytesseract **OCR** |

Language is auto-detected (`langdetect`); no translation is required — the LLM reasons natively.
**OCR requires the Tesseract binary** on the host (`apt-get install tesseract-ocr`); without it,
image uploads return a clear error instead of failing silently.

## How it works



```
URL ─▶ model.py          download + extract full article (newspaper3k → BeautifulSoup)
    ─▶ analysis.py        NLP: entities, claims, keywords, dates, writing-style signals
    ─▶ llm.py             Gemini/Claude → JSON {verdict, confidence, claims[], reasons[]}
    ─▶ claim_checker.py   cross-source search + similarity, credibility score, verdict, highlights
    ─▶ db.py              persist article + analysis + history (dedupe by URL hash)
    ─▶ routes.py          orchestrates the above and serves JSON to the frontend
```

### Credibility score (transparent, 0–100)

A weighted blend (weights in `config.SCORE_WEIGHTS`, must sum to 1.0):

| Input | Weight | Source |
|---|---|---|
| Source reputation | 0.20 | curated trusted-source list + gov/intl TLD floor |
| Cross-source agreement | 0.25 | # of distinct trusted outlets corroborating (diminishing returns) |
| LLM confidence | 0.25 | the model's own calibrated confidence |
| Writing style | 0.10 | `1 − clickbait` (rule-based, inspectable) |
| Evidence found | 0.15 | share of checked claims returned `verified` |
| Consistency | 0.05 | do surface signals agree with the LLM verdict? |

`map_verdict()` turns the score into one of: **REAL · LIKELY REAL · PARTIALLY TRUE ·
SUSPICIOUS · LIKELY FAKE · FAKE**, and lets a confident LLM "FAKE" veto an otherwise high score.

## Project structure

```
verifact-ai/
├── README.md
└── backend/
    ├── app.py            # Flask app factory; serves API + frontend
    ├── routes.py         # endpoints + the analysis orchestrator
    ├── config.py         # env, constants, trusted sources, score weights
    ├── utils.py          # url hashing, JSON extraction, sentence split, helpers
    ├── news_api.py       # NewsData.io client (live only; no mock fallback)
    ├── model.py          # article download + extraction (newspaper3k / BeautifulSoup)
    ├── extractors.py      # universal extraction: url/text/pdf/docx/pptx/xlsx/csv/txt/image(OCR)
    ├── analysis.py       # NLP + writing-style signals (spaCy optional)
    ├── llm.py            # Gemini/Claude provider abstraction + fact-check prompt
    ├── claim_checker.py  # cross-source verification, scoring, verdict, highlighting
    ├── db.py             # MongoDB: articles / analysis / history / sources
    ├── requirements.txt
    ├── .env.example
    ├── tests/
    │   ├── test_pipeline.py   # offline end-to-end pipeline test (fake LLM, no network)
    │   └── test_extractors.py # file extraction + universal /api/analyze (fake LLM)
    └── static/           # frontend (index.html, css/, js/)
```

## Quickstart

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env        # then fill in the keys below
python app.py               # → http://localhost:5000
```

### Required keys (in `.env`)

- `NEWSDATA_API_KEY` — free at https://newsdata.io/register (live headlines).
- An LLM key for at least one provider: **Gemini** (preferred), **OpenAI**, **Groq**, or
  **Anthropic**. Order is controlled by `LLM_ORDER`; the first available provider is used.
- `MONGO_URI` — local Mongo or an Atlas connection string.

Without a NewsData key the newsroom returns a clear error (no demo articles — by design).
Without an LLM key, `/api/analyze` returns an error rather than a fabricated verdict.

## API

| Method | Route | Purpose |
|---|---|---|
| GET | `/api/health` | capability flags (newsdata / llm / mongo), categories |
| GET | `/api/news?category=technology` | live headlines; each includes cached `analysis` if present |
| POST | `/api/analyze` | universal: `{url}` **or** `{text}` **or** multipart `file` → complete report |
| GET | `/api/analysis/<url_hash>` | fetch a stored analysis (used by card polling) |
| GET | `/api/history` | recent analyses |
| DELETE | `/api/history/<url_hash>` | remove one |
| GET | `/api/stats` | dashboard aggregations (verdicts, categories, top sources/keywords, daily) |

```bash
# URL
curl -X POST localhost:5000/api/analyze -H 'Content-Type: application/json' \
     -d '{"url":"https://www.reuters.com/world/..."}'
# pasted text (any language)
curl -X POST localhost:5000/api/analyze -H 'Content-Type: application/json' \
     -d '{"text":"सरकार ने आज ब्याज दरें स्थिर रखीं..."}'
# file upload (PDF/DOCX/image/…)
curl -X POST localhost:5000/api/analyze -F 'file=@article.pdf'
```

## Performance & cost notes (important)

- **Auto-analysis is a background job.** When `/api/news` returns headlines, uncached ones are
  queued to a `ThreadPoolExecutor` (bounded by `MAX_WORKERS`) and analysed asynchronously; the
  UI polls `/api/analysis/<hash>` and fills badges in as results land. This keeps page loads
  responsive instead of blocking on 8–10 LLM calls.
- **Each analysis costs money** (one LLM call, plus a NewsData search if `CROSS_CHECK=true`).
  For a public deployment, add rate-limiting and consider a scheduled pre-analysis worker
  rather than analysing on demand. `CROSS_CHECK=false` cuts NewsData quota use.
- **Extraction is best-effort.** Paywalled or heavily-JS sites won't yield clean text;
  those return an extraction error rather than a low-quality guess.
- **Latency:** first analysis of a URL is a few seconds; repeat URLs are served from Mongo.

## Testing

```bash
cd backend && python tests/test_pipeline.py
```

The test runs the **entire pipeline offline** — extraction → NLP → LLM (injected fake client)
→ cross-source (stubbed) → scoring → verdict → highlighting — with no network, no real API keys,
and no MongoDB, asserting the shape and bounds of every stage.

## Deployment

- Backend on **Render / Railway / Fly.io**: `gunicorn "app:app"` from `backend/`; set all env
  vars; use **MongoDB Atlas** for `MONGO_URI`.
- The frontend is static and served by Flask; no separate build step.

## Optional upgrades

- `sentence-transformers` (in requirements) enables semantic cross-source similarity; without
  it, a token-overlap metric is used automatically.
- Install a spaCy model (`en_core_web_sm`) for higher-quality NER; a regex heuristic is the fallback.

## License

MIT.
