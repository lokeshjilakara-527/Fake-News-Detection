"""
db.py — MongoDB persistence layer.

Collections (database `verifact`):
  articles  — one document per unique article (deduped by url_hash)
  analysis  — one analysis result per article (verdict, scores, claims)
  history   — lightweight feed of recent analyses (for the UI)
  sources   — rolling reputation/among-seen stats per domain

If MongoDB is unreachable, every function degrades to a safe no-op so the rest
of the app keeps serving. No data is fabricated when the DB is down.
"""
import logging
import datetime as dt

import config
from utils import url_hash, utcnow, iso

log = logging.getLogger("verifact.db")

_db = None
_ObjectId = None
articles = analysis = history = sources = None


def init_db():
    """Connect and create indexes. Never raises — logs and disables persistence on failure."""
    global _db, _ObjectId, articles, analysis, history, sources
    try:
        from pymongo import MongoClient, ASCENDING, DESCENDING
        from bson import ObjectId
        _ObjectId = ObjectId
        client = MongoClient(config.MONGO_URI, serverSelectionTimeoutMS=3000)
        client.admin.command("ping")
        _db = client[config.MONGO_DB]
        articles = _db["articles"]
        analysis = _db["analysis"]
        history = _db["history"]
        sources = _db["sources"]
        articles.create_index([("url_hash", ASCENDING)], unique=True)
        analysis.create_index([("url_hash", ASCENDING)], unique=True)
        history.create_index([("created_at", DESCENDING)])
        sources.create_index([("domain", ASCENDING)], unique=True)
        log.info("MongoDB connected: %s/%s", config.MONGO_URI, config.MONGO_DB)
        return True
    except Exception as e:
        log.warning("MongoDB unavailable (%s) — persistence disabled.", e)
        _db = None
        return False


def enabled():
    return _db is not None


# --------------------------------------------------------------------------- #
# writes                                                                       #
# --------------------------------------------------------------------------- #
def save_article(article: dict):
    """Insert the raw extracted article once (idempotent by url_hash)."""
    if not enabled():
        return None
    h = article.get("url_hash") or url_hash(article.get("url", ""))
    doc = dict(article, url_hash=h, created_at=utcnow())
    articles.update_one({"url_hash": h}, {"$setOnInsert": doc}, upsert=True)
    return h


def get_cached_analysis(url_hash_value: str):
    """Return a previous analysis for this URL if we already have one."""
    if not enabled():
        return None
    doc = analysis.find_one({"url_hash": url_hash_value}, {"_id": 0})
    return doc


def save_analysis(result: dict):
    """Persist a full analysis result + a compact history row; update source stats."""
    if not enabled():
        return None
    h = result["url_hash"]
    doc = dict(result, updated_at=utcnow())
    analysis.update_one({"url_hash": h}, {"$set": doc}, upsert=True)

    history.update_one(
        {"url_hash": h},
        {"$set": {
            "url_hash": h, "headline": result.get("headline"), "url": result.get("url"),
            "source": result.get("source"), "domain": result.get("domain"),
            "verdict": result.get("verdict"), "confidence": result.get("confidence"),
            "credibility_score": result.get("credibility_score"),
            "category": result.get("category"),
            "created_at": utcnow(),
        }},
        upsert=True,
    )

    dom = result.get("domain")
    if dom:
        sources.update_one(
            {"domain": dom},
            {"$inc": {"count": 1},
             "$set": {"last_seen": utcnow(),
                      "reputation": result.get("source_reputation")}},
            upsert=True,
        )
    return h


# --------------------------------------------------------------------------- #
# reads                                                                        #
# --------------------------------------------------------------------------- #
def list_history(limit=30):
    if not enabled():
        return []
    rows = history.find({}, {"_id": 0}).sort("created_at", -1).limit(limit)
    return [dict(r, created_at=iso(r.get("created_at"))) for r in rows]


def delete_history(url_hash_value: str):
    if not enabled():
        return
    history.delete_one({"url_hash": url_hash_value})
    analysis.delete_one({"url_hash": url_hash_value})


def stats():
    """Dashboard aggregations, computed live from MongoDB."""
    if not enabled():
        return {"total": 0, "verdicts": {}, "avg_credibility": 0,
                "top_sources": [], "top_keywords": [], "categories": {}, "daily": []}

    total = analysis.count_documents({})

    def _counts(field):
        return {d["_id"]: d["count"] for d in analysis.aggregate([
            {"$match": {field: {"$ne": None}}},
            {"$group": {"_id": f"${field}", "count": {"$sum": 1}}},
        ])}

    verdicts = _counts("verdict")
    categories = _counts("category")

    avg = list(analysis.aggregate([
        {"$group": {"_id": None, "a": {"$avg": "$credibility_score"}}}]))
    avg_cred = round(avg[0]["a"], 1) if avg and avg[0].get("a") is not None else 0

    top_sources = [{"source": d["_id"], "count": d["count"]} for d in analysis.aggregate([
        {"$match": {"domain": {"$ne": None}}},
        {"$group": {"_id": "$domain", "count": {"$sum": 1}}},
        {"$sort": {"count": -1}}, {"$limit": 8}])]

    top_keywords = [{"keyword": d["_id"], "count": d["count"]} for d in analysis.aggregate([
        {"$unwind": "$keywords"},
        {"$group": {"_id": "$keywords", "count": {"$sum": 1}}},
        {"$sort": {"count": -1}}, {"$limit": 12}])]

    daily = [{"date": d["_id"], "count": d["count"]} for d in analysis.aggregate([
        {"$group": {"_id": {"$dateToString": {"format": "%Y-%m-%d", "date": "$updated_at"}},
                    "count": {"$sum": 1}}},
        {"$sort": {"_id": 1}}, {"$limit": 30}])]

    return {"total": total, "verdicts": verdicts, "avg_credibility": avg_cred,
            "top_sources": top_sources, "top_keywords": top_keywords,
            "categories": categories, "daily": daily}
