"""
config.py — central configuration, environment, and tunable constants.

All secrets come from environment variables (.env). Nothing sensitive is hardcoded.
"""
import os
import logging

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass


def _get(name, default=""):
    return os.getenv(name, default).strip()


# ---- API keys / providers ----
NEWSDATA_API_KEY = _get("NEWSDATA_API_KEY")
LLM_PROVIDER = _get("LLM_PROVIDER", "gemini").lower()          # "gemini" | "anthropic"
GEMINI_API_KEY = _get("GEMINI_API_KEY")
GEMINI_MODEL = _get("GEMINI_MODEL", "gemini-1.5-flash")
ANTHROPIC_API_KEY = _get("ANTHROPIC_API_KEY")
ANTHROPIC_MODEL = _get("ANTHROPIC_MODEL", "claude-3-5-sonnet-latest")
OPENAI_API_KEY = _get("OPENAI_API_KEY")
OPENAI_MODEL = _get("OPENAI_MODEL", "gpt-4o-mini")
GROQ_API_KEY = _get("GROQ_API_KEY")
GROQ_MODEL = _get("GROQ_MODEL", "llama-3.3-70b-versatile")
# provider fallback order (first available wins); primary is LLM_PROVIDER
LLM_ORDER = [p.strip() for p in _get("LLM_ORDER", "gemini,openai,groq,anthropic").split(",") if p.strip()]

# ---- MongoDB ----
MONGO_URI = _get("MONGO_URI", "mongodb://localhost:27017")
MONGO_DB = _get("MONGO_DB", "verifact")

# ---- HTTP / performance ----
HTTP_TIMEOUT = int(_get("HTTP_TIMEOUT", "8"))                  # per-article extraction timeout (s)
MAX_WORKERS = int(_get("MAX_WORKERS", "6"))
CACHE_TTL = int(_get("CACHE_TTL", "1800"))                    # 30 minutes
USER_AGENT = "Mozilla/5.0 (compatible; VeriFactAI/1.0; +https://example.com/bot)"

# ---- NewsData.io ----
NEWSDATA_BASE = "https://newsdata.io/api/1/news"
CATEGORIES = ["technology", "business", "sports", "health",
              "science", "entertainment", "politics", "world"]

# ---- Trusted sources and their reputation weight (0..1) ----
# Used by the credibility model as ONE input among several (never the whole story).
TRUSTED_SOURCES = {
    "reuters.com": 0.98, "apnews.com": 0.98, "bbc.com": 0.95, "bbc.co.uk": 0.95,
    "npr.org": 0.93, "theguardian.com": 0.9, "nytimes.com": 0.9, "washingtonpost.com": 0.9,
    "who.int": 0.97, "un.org": 0.96, "nature.com": 0.95, "nasa.gov": 0.97,
    "gov.uk": 0.95, "cdc.gov": 0.95, "aljazeera.com": 0.85, "bloomberg.com": 0.9,
    "wsj.com": 0.9, "economist.com": 0.9, "ft.com": 0.9, "pbs.org": 0.9,
}
GOV_TLDS = (".gov", ".gov.uk", ".gov.in", ".int")

# ---- Credibility score weights (must sum to 1.0) ----
SCORE_WEIGHTS = {
    "source_reputation": 0.20,
    "cross_source_agreement": 0.25,
    "llm_confidence": 0.25,
    "style_quality": 0.10,        # = 1 - clickbait
    "evidence_found": 0.15,
    "consistency": 0.05,
}

# ---- Verdict thresholds (credibility 0..100) ----
VERDICT_BANDS = [
    (85, "REAL"), (70, "LIKELY REAL"), (55, "PARTIALLY TRUE"),
    (40, "SUSPICIOUS"), (25, "LIKELY FAKE"), (0, "FAKE"),
]


# ---- uploads ----
MAX_UPLOAD_MB = int(_get("MAX_UPLOAD_MB", "20"))
ALLOWED_EXT = {"pdf","docx","doc","pptx","ppt","xlsx","xls","csv","txt","md",
               "png","jpg","jpeg","webp","bmp","tiff"}

# ---- feature flags ----
AUTO_ANALYZE = _get("AUTO_ANALYZE", "true").lower() == "true"     # background-analyze fetched news
CROSS_CHECK = _get("CROSS_CHECK", "true").lower() == "true"       # use NewsData search for corroboration

# ---- logging ----
def configure_logging():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
