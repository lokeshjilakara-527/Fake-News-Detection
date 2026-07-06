"""
utils.py — small, dependency-light helpers shared across modules.
"""
import re
import json
import hashlib
import logging
import datetime as dt
from urllib.parse import urlparse

log = logging.getLogger("verifact.utils")


def url_hash(url: str) -> str:
    """Stable SHA-256 hash of a URL — used to dedupe articles in MongoDB."""
    return hashlib.sha256((url or "").strip().lower().encode("utf-8")).hexdigest()


def domain_of(url: str) -> str:
    try:
        net = urlparse(url).netloc.lower()
        return net[4:] if net.startswith("www.") else net
    except Exception:
        return ""


def normalize_spaces(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()


def strip_html(html: str) -> str:
    html = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", html or "")
    return normalize_spaces(re.sub(r"(?s)<[^>]+>", " ", html))


def sentence_segment(text: str):
    """Lightweight sentence splitter (no heavy NLP dependency)."""
    text = normalize_spaces(text)
    if not text:
        return []
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'])", text)
    return [p.strip() for p in parts if len(p.strip()) > 1]


def extract_json(text: str):
    """
    Robustly pull a JSON object out of an LLM response that may be wrapped in
    ```json fences or contain prose around it. Returns dict or None.
    """
    if not text:
        return None
    cleaned = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    try:
        return json.loads(cleaned)
    except Exception:
        pass
    # fall back to the first balanced {...} block
    start = cleaned.find("{")
    if start == -1:
        return None
    depth = 0
    for i in range(start, len(cleaned)):
        if cleaned[i] == "{":
            depth += 1
        elif cleaned[i] == "}":
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(cleaned[start:i + 1])
                except Exception:
                    return None
    return None


def clamp(x, lo=0.0, hi=1.0):
    return max(lo, min(hi, x))


def utcnow():
    return dt.datetime.utcnow()


def iso(d):
    return d.isoformat() + "Z" if isinstance(d, dt.datetime) else d
