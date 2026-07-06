"""
news_api.py — NewsData.io client (live news only; no demo/mock fallback).

Exposes:
  fetch_latest(category)  -> list[article dict]      latest headlines by category
  search(query, ...)      -> list[article dict]      used for cross-source checking
A short in-memory TTL cache avoids hammering the API on repeated loads.
"""
import time
import logging

import requests

import config
from utils import domain_of, url_hash

log = logging.getLogger("verifact.news")

_cache = {}   # {key: (ts, data)}


class NewsDataError(RuntimeError):
    pass


def _require_key():
    if not config.NEWSDATA_API_KEY:
        raise NewsDataError(
            "NEWSDATA_API_KEY is not set. Add it to your .env — live news requires a key.")


def _normalize(item: dict, category=None) -> dict:
    url = item.get("link") or ""
    return {
        "title": item.get("title"),
        "description": item.get("description"),
        "content": item.get("content"),           # NewsData sometimes returns body text
        "source": item.get("source_id") or domain_of(url),
        "domain": domain_of(url),
        "url": url,
        "url_hash": url_hash(url),
        "image": item.get("image_url"),
        "author": (item.get("creator") or [None])[0] if item.get("creator") else None,
        "publishedAt": item.get("pubDate"),
        "category": (item.get("category") or [category])[0] if item.get("category") else category,
        "country": (item.get("country") or [None])[0] if item.get("country") else None,
    }


def _get(params, cache_key, ttl=None):
    ttl = config.CACHE_TTL if ttl is None else ttl
    now = time.time()
    hit = _cache.get(cache_key)
    if hit and now - hit[0] < ttl:
        return hit[1]
    _require_key()
    params = dict(params, apikey=config.NEWSDATA_API_KEY, language="en")
    try:
        r = requests.get(config.NEWSDATA_BASE, params=params, timeout=10)
        data = r.json()
    except Exception as e:
        raise NewsDataError(f"NewsData.io request failed: {e}")
    if data.get("status") != "success":
        raise NewsDataError(data.get("results", {}).get("message")
                            or data.get("message") or "NewsData.io returned an error.")
    results = data.get("results", []) or []
    _cache[cache_key] = (now, results)
    return results


def fetch_latest(category="technology", size=10):
    if category not in config.CATEGORIES:
        category = "top"
    raw = _get({"category": category, "size": size}, f"latest:{category}:{size}")
    items = [_normalize(x, category) for x in raw if x.get("link") and x.get("title")]
    return items


def search(query, size=10):
    """Query NewsData for cross-source verification. Cached briefly."""
    raw = _get({"q": query, "size": size}, f"search:{query}:{size}", ttl=600)
    return [_normalize(x) for x in raw if x.get("link") and x.get("title")]


def clear_cache():
    _cache.clear()
