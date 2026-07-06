"""
analysis.py — NLP preprocessing and writing-style signals.

Deliberately dependency-light (regex + heuristics) so it runs anywhere; if spaCy
is installed it is used for higher-quality NER. Everything here is explainable —
no opaque scores.

Produces, for a body of text:
  sentences, keywords, entities {people, organizations, locations},
  dates, claims (checkable sentences),
  style {clickbait, sensational_terms, emotion, readability}
"""
import re
import logging
from collections import Counter

from utils import sentence_segment, normalize_spaces

log = logging.getLogger("verifact.analysis")

try:
    import spacy
    _NLP = spacy.load("en_core_web_sm")
except Exception:
    _NLP = None

_STOP = set("""a an the of to in on for and or but with without from by as at is are was were
be been being this that these those it its their his her our your my we you they he she them
has have had do does did will would can could should may might must not no nor so than then
into over under more most some such only own same other about after before between during
said says say according reported report also just like new latest news today year years""".split())

CLICKBAIT_CUES = [
    "you won't believe", "you wont believe", "shocking", "shock", "miracle", "secret",
    "the truth about", "will blow your mind", "doctors hate", "one weird", "what happens next",
    "goes viral", "must see", "before it's deleted", "before its deleted", "share before",
    "this is why", "gone wrong", "exposed", "the real reason", "number will surprise you",
]
SENSATIONAL = [
    "outrageous", "explosive", "bombshell", "unbelievable", "insane", "terrifying",
    "horrifying", "devastating", "catastrophic", "stunning", "jaw-dropping", "epic",
    "destroyed", "slammed", "blasted", "erupts", "chaos", "meltdown",
]
EMO_POS = set("hope success win breakthrough progress relief joy победа recovery".split())
EMO_NEG = set("""fear panic anger outrage hate crisis disaster tragedy threat danger scandal
fraud corruption betrayal shocking terrifying""".split())

_DATE_RE = re.compile(
    r"\b(?:\d{1,2}\s+)?(?:January|February|March|April|May|June|July|August|September|"
    r"October|November|December)\s+\d{1,2}(?:,\s*\d{4})?\b"
    r"|\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}/\d{1,2}/\d{2,4}\b", re.I)

_CAP_SEQ = re.compile(r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,3})\b")
_ORG_HINT = re.compile(r"\b(Inc|Ltd|Corp|Company|University|Ministry|Department|Agency|"
                       r"Commission|Council|Bank|Group|Organization|Organisation)\b")
_LOC_HINT = set("""India China Russia America Europe Africa Asia London Paris Berlin Tokyo
Beijing Moscow Delhi Mumbai Washington California Texas York Ukraine Israel Gaza Britain
England France Germany Japan Canada Australia Pakistan Iran Iraq""".split())


def keywords(text, k=12):
    words = re.findall(r"[a-zA-Z][a-zA-Z\-']+", (text or "").lower())
    freq = Counter(w for w in words if len(w) > 3 and w not in _STOP)
    return [w for w, _ in freq.most_common(k)]


def _entities_spacy(text):
    doc = _NLP(text[:100000])
    people, orgs, locs = set(), set(), set()
    for ent in doc.ents:
        if ent.label_ == "PERSON":
            people.add(ent.text)
        elif ent.label_ in ("ORG",):
            orgs.add(ent.text)
        elif ent.label_ in ("GPE", "LOC"):
            locs.add(ent.text)
    return {"people": sorted(people)[:15], "organizations": sorted(orgs)[:15],
            "locations": sorted(locs)[:15]}


def _entities_heuristic(text):
    people, orgs, locs = set(), set(), set()
    for m in _CAP_SEQ.finditer(text):
        span = m.group(1)
        if _ORG_HINT.search(span):
            orgs.add(span)
        elif any(w in _LOC_HINT for w in span.split()):
            locs.add(span)
        elif len(span.split()) >= 2:      # two capitalized words → likely a person/name
            people.add(span)
    return {"people": sorted(people)[:15], "organizations": sorted(orgs)[:15],
            "locations": sorted(locs)[:15]}


def entities(text):
    return _entities_spacy(text) if _NLP else _entities_heuristic(text)


def extract_dates(text):
    return sorted(set(m.group(0) for m in _DATE_RE.finditer(text or "")))[:15]


def extract_claims(text, max_claims=8):
    """
    Heuristic 'checkable claim' selection: sentences that assert facts —
    contain a number, a date, a quote, or reporting verbs / named entities.
    """
    claims = []
    for s in sentence_segment(text):
        low = s.lower()
        score = 0
        if re.search(r"\d", s):
            score += 2
        if re.search(r"\b(said|announced|confirmed|reported|found|claims?|according to|"
                     r"warned|revealed|denied|accused)\b", low):
            score += 2
        if '"' in s or "\u201c" in s:
            score += 1
        if _CAP_SEQ.search(s):
            score += 1
        if 6 <= len(s.split()) <= 60 and score >= 2:
            claims.append(s)
        if len(claims) >= max_claims:
            break
    return claims


def clickbait(text):
    low = (text or "").lower()
    hits = [c for c in CLICKBAIT_CUES if c in low]
    caps = len(re.findall(r"\b[A-Z]{4,}\b", text or ""))
    bangs = (text or "").count("!")
    score = min(100, len(hits) * 22 + caps * 6 + bangs * 5)
    level = "High" if score >= 60 else "Elevated" if score >= 30 else "Low"
    return {"score": score, "level": level, "hits": hits[:6], "caps": caps, "exclaims": bangs}


def sensational_terms(text):
    low = (text or "").lower()
    return sorted({w for w in SENSATIONAL if w in low})


def emotion(text):
    words = re.findall(r"[a-z']+", (text or "").lower())
    pos = sum(w in EMO_POS for w in words)
    neg = sum(w in EMO_NEG for w in words)
    if pos + neg == 0:
        return {"label": "Neutral / Informative", "polarity": 0.0}
    pol = round((pos - neg) / (pos + neg), 2)
    label = "Positive" if pol > 0.25 else "Negative / Alarmist" if pol < -0.25 else "Mixed"
    return {"label": label, "polarity": pol}


def flesch(text):
    words = re.findall(r"[A-Za-z]+", text or "")
    sents = sentence_segment(text)
    if not words or not sents:
        return {"score": None, "label": "n/a"}
    syl = sum(max(1, len(re.findall(r"[aeiouy]+", w.lower()))) for w in words)
    s = 206.835 - 1.015 * (len(words) / len(sents)) - 84.6 * (syl / len(words))
    s = int(max(0, min(100, round(s))))
    label = "Very easy" if s >= 80 else "Easy" if s >= 60 else "Moderate" if s >= 40 else "Difficult"
    return {"score": s, "label": label}


def preprocess(text):
    """Full NLP bundle for an article body."""
    text = normalize_spaces(text)
    return {
        "sentences": sentence_segment(text),
        "keywords": keywords(text),
        "entities": entities(text),
        "dates": extract_dates(text),
        "claims": extract_claims(text),
        "style": {
            "clickbait": clickbait(text),
            "sensational_terms": sensational_terms(text),
            "emotion": emotion(text),
            "readability": flesch(text),
        },
    }


# ---- language detection ----
_LANG_NAMES = {
    "en": "English", "hi": "Hindi", "te": "Telugu", "ta": "Tamil", "ml": "Malayalam",
    "kn": "Kannada", "es": "Spanish", "fr": "French", "de": "German", "ar": "Arabic",
    "zh-cn": "Chinese", "zh": "Chinese", "ja": "Japanese", "ru": "Russian", "pt": "Portuguese",
    "it": "Italian", "bn": "Bengali", "ur": "Urdu", "gu": "Gujarati", "mr": "Marathi",
    "pa": "Punjabi", "ko": "Korean", "tr": "Turkish", "nl": "Dutch", "id": "Indonesian",
}


def detect_language(text):
    """Return {'code','name'} using langdetect; falls back to 'unknown'."""
    t = (text or "").strip()
    if len(t) < 8:
        return {"code": "unknown", "name": "Unknown"}
    try:
        from langdetect import detect, DetectorFactory
        DetectorFactory.seed = 0
        code = detect(t)
        return {"code": code, "name": _LANG_NAMES.get(code, code.upper())}
    except Exception:
        return {"code": "unknown", "name": "Unknown"}
