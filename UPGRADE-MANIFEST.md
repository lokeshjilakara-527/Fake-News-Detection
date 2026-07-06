# VeriFact AI → Universal Fact Checker — Upgrade Manifest

This upgrade converts the URL-only analyzer into a **universal** one (URL · text · file · image OCR),
multilingual, behind a single `POST /api/analyze`. No existing feature was removed; all current
JS element IDs (`#inputUrl`, `#analyzeBtn`, `#result`, `#report`, `#newsGrid`, `#historyBody`,
dashboard IDs, etc.) are preserved.

## Files — what to do with each

| File | Action | What changed |
|---|---|---|
| `backend/extractors.py` | **CREATE** | Universal extraction: url, text, pdf, docx, ppt/pptx, xls/xlsx, csv, txt, image(OCR). Each with graceful fallback. |
| `backend/routes.py` | **REPLACE** | `/api/analyze` now accepts `{url}` / `{text}` / multipart `file`; orchestrator adds language + sentiment/emotion/style/misinformation/consistency. All other endpoints unchanged. |
| `backend/llm.py` | **REPLACE** | Added **OpenAI** + **Groq** providers (ordered fallback via `LLM_ORDER`); extended strict-JSON schema (language, sentiment, emotion, writing_style, evidence, misinformation, hallucination_risk, consistency). |
| `backend/config.py` | **REPLACE** | Added OpenAI/Groq keys+models, `LLM_ORDER`, upload settings (`MAX_UPLOAD_MB`, `ALLOWED_EXT`). |
| `backend/analysis.py` | **REPLACE** | Added `detect_language()` (langdetect) + language-name map. Existing NLP untouched. |
| `backend/static/index.html` | **REPLACE** | Only the analyzer block changed: tabs (URL/Text/Upload), textarea + char counter, drag-&-drop dropzone, file preview, progress bar, language badge. Everything else identical. |
| `backend/static/js/analyze.js` | **REPLACE** | Tabbed analyzer, drag-&-drop upload, progress, language badge; report now renders language, sentiment, emotion, style, misinformation, consistency, input kind. |
| `backend/static/js/api.js` | **REPLACE** | Added `analyzeText()` and `analyzeFile()` (multipart). `analyze(url)` unchanged. |
| `backend/static/css/style.css` | **REPLACE** | Appended styles for tabs, textarea, dropzone, file preview, progress, language badge, report signal row. Nothing removed. |
| `backend/requirements.txt` | **REPLACE** | Added pdfplumber, python-docx, python-pptx, openpyxl, pandas, Pillow, pytesseract, langdetect, trafilatura, openai. |
| `backend/.env.example` | **REPLACE** | Added OpenAI/Groq/`LLM_ORDER` + `MAX_UPLOAD_MB`. |
| `backend/tests/test_extractors.py` | **CREATE** | Offline tests: every file extractor + the universal endpoint (fake LLM). |
| `README.md` | **REPLACE** | Documents universal inputs, providers, OCR requirement. |

**Unchanged / preserved:** `app.py`, `db.py`, `model.py`, `news_api.py`, `utils.py`,
`claim_checker.py`, and `static/js/{config,ui,news,dashboard,app}.js`.

## Install the new dependencies

```bash
pip install pdfplumber python-docx python-pptx openpyxl pandas Pillow pytesseract langdetect trafilatura openai
# OCR also needs the system binary:
#   Ubuntu/Debian: sudo apt-get install tesseract-ocr
#   macOS:         brew install tesseract
```

## What was verified in the build sandbox

- Every file extractor (PDF, DOCX, PPTX, XLSX, CSV, TXT) on real generated files — **pass**.
- Language detection across English / Hindi / Spanish — **pass**.
- The universal `/api/analyze` for **text** and **file** inputs, end-to-end with an injected
  fake LLM (no key/network) — **pass**.
- Graceful behaviour with no keys: `/api/analyze` returns a clear error, never crashes.

## What needs your environment (couldn't run here)

- **Live URL fetch** and **real LLM calls** (Gemini/OpenAI/Groq/Claude) — add keys and run.
- **Image OCR** — install the Tesseract binary as above.
