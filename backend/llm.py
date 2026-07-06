"""
llm.py — multi-provider LLM reasoning layer.

Providers (ordered fallback via config.LLM_ORDER): Gemini, OpenAI, Groq, Anthropic.
All expose the same `.complete(prompt) -> str`. `analyze_content()` builds the
fact-checking prompt (any language), calls the model, and parses STRICT JSON.

An LLM judgement is one signal, never ground truth — the prompt demands calibrated
confidence and explicit per-claim statuses, and forbids invented citations.
"""
import logging

import config
from utils import extract_json, clamp

log = logging.getLogger("verifact.llm")

SYSTEM = ("You are VeriFact, an expert multilingual fact-checking analyst. You are careful, "
          "neutral, explicit about uncertainty, and you never fabricate sources. Return JSON only.")

PROMPT_TEMPLATE = """Analyze the following content for reliability. It may be a news article, a
social-media post, a document, or arbitrary text, in ANY language.

Work in the content's original language for quotes, but write all explanation fields in English.

Return a SINGLE JSON object, no prose, with EXACTLY these keys:
{{
  "verdict": one of ["REAL","LIKELY REAL","PARTIALLY TRUE","MISLEADING","SUSPICIOUS","LIKELY FAKE","FAKE"],
  "confidence": number 0.0-1.0 (calibrated),
  "language": best guess of the content language (name),
  "summary": "2-3 sentence neutral summary",
  "reasons": [short strings explaining the verdict],
  "claims": [{{"text":"a specific factual claim (quote/paraphrase)","status":one of ["verified","needs_verification","false","unclear"],"reason":"why"}}],
  "evidence": [statements in the text that act as supporting evidence, or []],
  "unsupported_claims": [claims stated without evidence/citation, or []],
  "sensational_language": [sensational phrases, or []],
  "emotional_manipulation": [emotionally manipulative phrases, or []],
  "misinformation_indicators": [concrete red flags e.g. "no date","anonymous source","contradicts itself", or []],
  "sentiment": one of ["Positive","Neutral","Negative","Mixed"],
  "emotion": dominant emotion (e.g. "Neutral/Informative","Fear","Anger","Hope"),
  "writing_style": short description (e.g. "neutral reportage","opinion/editorial","sensational tabloid"),
  "internal_consistency": {{"consistent": true or false, "notes": "brief"}},
  "hallucination_risk": one of ["low","medium","high"]
}}

Rules:
- Judge ONLY on the provided text plus well-established public knowledge.
- If you cannot verify a claim, use "needs_verification" — never guess "verified".
- Never invent citations or sources.

DETECTED LANGUAGE: {language}
SOURCE: {source}   DOMAIN: {domain}
HEADLINE: {headline}

CONTENT:
\"\"\"
{body}
\"\"\"
"""


# --------------------------------------------------------------------------- #
# providers                                                                    #
# --------------------------------------------------------------------------- #
class GeminiClient:
    name = "gemini"
    def __init__(self):
        import google.generativeai as genai
        if not config.GEMINI_API_KEY:
            raise RuntimeError("GEMINI_API_KEY not set.")
        genai.configure(api_key=config.GEMINI_API_KEY)
        self._m = genai.GenerativeModel(config.GEMINI_MODEL, system_instruction=SYSTEM)
    def complete(self, prompt):
        r = self._m.generate_content(prompt, generation_config={
            "temperature": 0.2, "response_mime_type": "application/json"})
        return r.text or ""


class OpenAIClient:
    name = "openai"
    def __init__(self, api_key=None, model=None, base_url=None):
        import openai
        key = api_key or config.OPENAI_API_KEY
        if not key:
            raise RuntimeError("OPENAI_API_KEY not set.")
        self._c = openai.OpenAI(api_key=key, base_url=base_url) if base_url else openai.OpenAI(api_key=key)
        self._model = model or config.OPENAI_MODEL
    def complete(self, prompt):
        r = self._c.chat.completions.create(
            model=self._model, temperature=0.2, response_format={"type": "json_object"},
            messages=[{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}])
        return r.choices[0].message.content or ""


class GroqClient(OpenAIClient):
    name = "groq"
    def __init__(self):
        if not config.GROQ_API_KEY:
            raise RuntimeError("GROQ_API_KEY not set.")
        super().__init__(api_key=config.GROQ_API_KEY, model=config.GROQ_MODEL,
                         base_url="https://api.groq.com/openai/v1")


class AnthropicClient:
    name = "anthropic"
    def __init__(self):
        import anthropic
        if not config.ANTHROPIC_API_KEY:
            raise RuntimeError("ANTHROPIC_API_KEY not set.")
        self._c = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
    def complete(self, prompt):
        m = self._c.messages.create(model=config.ANTHROPIC_MODEL, max_tokens=1600, temperature=0.2,
                                    system=SYSTEM, messages=[{"role": "user", "content": prompt}])
        return "".join(b.text for b in m.content if getattr(b, "type", None) == "text")


_REGISTRY = {"gemini": GeminiClient, "openai": OpenAIClient, "groq": GroqClient, "anthropic": AnthropicClient}
_client = None


def get_client():
    global _client
    if _client is not None:
        return _client
    order = [config.LLM_PROVIDER] + [p for p in config.LLM_ORDER if p != config.LLM_PROVIDER]
    errors = []
    for name in order:
        cls = _REGISTRY.get(name)
        if not cls:
            continue
        try:
            _client = cls()
            log.info("LLM provider: %s", name)
            return _client
        except Exception as e:
            errors.append(f"{name}: {e}")
    raise RuntimeError("No LLM provider available. " + " | ".join(errors))


# --------------------------------------------------------------------------- #
# analysis                                                                      #
# --------------------------------------------------------------------------- #
_ALLOWED_VERDICTS = {"REAL", "LIKELY REAL", "PARTIALLY TRUE", "MISLEADING",
                     "SUSPICIOUS", "LIKELY FAKE", "FAKE"}
_ALLOWED_STATUS = {"verified", "needs_verification", "false", "unclear"}


def _strlist(v, n):
    return [str(x) for x in (v or [])][:n]


def _sanitize(d):
    out = {
        "verdict": str(d.get("verdict", "SUSPICIOUS")).upper().strip(),
        "confidence": clamp(float(d.get("confidence", 0.5) or 0.5)),
        "language": str(d.get("language", "") or "").strip(),
        "summary": str(d.get("summary", "")).strip(),
        "reasons": _strlist(d.get("reasons"), 8),
        "evidence": _strlist(d.get("evidence"), 10),
        "unsupported_claims": _strlist(d.get("unsupported_claims"), 12),
        "sensational_language": _strlist(d.get("sensational_language"), 12),
        "emotional_manipulation": _strlist(d.get("emotional_manipulation"), 12),
        "misinformation_indicators": _strlist(d.get("misinformation_indicators"), 12),
        "sentiment": str(d.get("sentiment", "Neutral")).strip(),
        "emotion": str(d.get("emotion", "Neutral")).strip(),
        "writing_style": str(d.get("writing_style", "")).strip(),
        "hallucination_risk": str(d.get("hallucination_risk", "low")).lower().strip(),
        "internal_consistency": {},
        "claims": [],
    }
    if out["verdict"] not in _ALLOWED_VERDICTS:
        out["verdict"] = "SUSPICIOUS"
    ic = d.get("internal_consistency") or {}
    out["internal_consistency"] = {"consistent": bool(ic.get("consistent", True)),
                                   "notes": str(ic.get("notes", "")).strip()}
    for c in (d.get("claims") or [])[:12]:
        if not isinstance(c, dict):
            continue
        st = str(c.get("status", "unclear")).lower().strip()
        out["claims"].append({"text": str(c.get("text", "")).strip(),
                              "status": st if st in _ALLOWED_STATUS else "unclear",
                              "reason": str(c.get("reason", "")).strip()})
    return out


def analyze_content(article, client=None):
    """Run the LLM fact-check. `client` is injectable for offline testing."""
    client = client or get_client()
    prompt = PROMPT_TEMPLATE.format(
        language=article.get("language") or "unknown",
        source=article.get("source") or "unknown",
        domain=article.get("domain") or "n/a",
        headline=article.get("headline") or "",
        body=(article.get("body") or "")[:12000])
    raw = client.complete(prompt)
    data = extract_json(raw)
    if not data:
        raise ValueError("LLM did not return parseable JSON.")
    return _sanitize(data)


# backward-compatible alias (older code called analyze_article)
analyze_article = analyze_content
