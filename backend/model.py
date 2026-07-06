"""
model.py — article download + content extraction.

Given a URL, produce a structured article:
  headline, body, author, publish_date, source, domain

Strategy: newspaper3k first (best quality); on any failure fall back to a
BeautifulSoup extraction that keeps <p>/<article> text and drops chrome.
There is no ML classifier here — VeriFact AI reasons over live content with an
LLM + cross-source checks, not a trained dataset model.
"""
import logging

import requests

import config
from utils import strip_html, normalize_spaces, domain_of, url_hash

log = logging.getLogger("verifact.model")

try:
    from newspaper import Article
    _HAS_NEWSPAPER = True
except Exception:
    _HAS_NEWSPAPER = False

try:
    from bs4 import BeautifulSoup
    _HAS_BS4 = True
except Exception:
    _HAS_BS4 = False

_HEADERS = {"User-Agent": config.USER_AGENT}


def _with_newspaper(url):
    art = Article(url)
    art.download(); art.parse()
    body = normalize_spaces(art.text or "")
    if len(body.split()) < 40:
        return None
    return {
        "headline": (art.title or "").strip(),
        "body": body,
        "author": ", ".join(art.authors) if art.authors else None,
        "publish_date": art.publish_date.isoformat() if art.publish_date else None,
        "top_image": art.top_image or None,
    }


def extract_from_html(html, url=""):
    """BeautifulSoup fallback — usable directly in tests with a local HTML string."""
    if _HAS_BS4:
        soup = BeautifulSoup(html, "html.parser")
        for tag in soup(["script", "style", "noscript", "header", "footer",
                          "nav", "aside", "form", "figure"]):
            tag.decompose()
        node = soup.find("article") or soup.find("main") or soup.body or soup
        paras = [normalize_spaces(p.get_text(" ")) for p in node.find_all("p")]
        body = normalize_spaces(" ".join(p for p in paras if len(p.split()) > 3))
        h1 = soup.find("h1")
        headline = normalize_spaces(h1.get_text(" ")) if h1 else (
            normalize_spaces(soup.title.get_text()) if soup.title else "")
        author = None
        meta_author = soup.find("meta", attrs={"name": "author"})
        if meta_author and meta_author.get("content"):
            author = meta_author["content"].strip()
        date = None
        meta_date = (soup.find("meta", attrs={"property": "article:published_time"})
                     or soup.find("meta", attrs={"name": "date"}))
        if meta_date and meta_date.get("content"):
            date = meta_date["content"].strip()
        return {"headline": headline, "body": body, "author": author,
                "publish_date": date, "top_image": None}
    # last-resort: crude tag strip
    return {"headline": "", "body": strip_html(html), "author": None,
            "publish_date": None, "top_image": None}


def fetch_article(url):
    """
    Download + extract a single article. Returns a dict with a `success` flag and,
    when extraction fails, a `reason`. Never raises.
    """
    base = {"url": url, "url_hash": url_hash(url), "domain": domain_of(url)}
    if not url or not url.startswith("http"):
        return dict(base, success=False, reason="Invalid URL.")

    if _HAS_NEWSPAPER:
        try:
            parsed = _with_newspaper(url)
            if parsed:
                return dict(base, success=True, extractor="newspaper3k", **parsed)
        except Exception as e:
            log.debug("newspaper3k failed for %s: %s", url, e)

    try:
        html = requests.get(url, headers=_HEADERS, timeout=config.HTTP_TIMEOUT).text
        parsed = extract_from_html(html, url)
        if parsed["body"] and len(parsed["body"].split()) >= 40:
            return dict(base, success=True, extractor="beautifulsoup", **parsed)
        return dict(base, success=False, reason="Could not extract enough article text.",
                    **parsed)
    except Exception as e:
        return dict(base, success=False, reason=f"Download failed: {e}")
