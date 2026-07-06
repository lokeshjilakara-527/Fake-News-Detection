"""
routes.py — request handlers + the analysis orchestrator.

Pipeline:  extract -> detect language -> NLP -> LLM reason -> cross-check
           -> credibility score -> verdict -> highlight -> store.

/api/analyze is UNIVERSAL: it accepts JSON {url} or {text}, or multipart file upload,
auto-detects the input type, extracts text, and runs the same pipeline. All previously
existing endpoints (news, history, stats, health, analysis) are unchanged.
"""
import logging
from concurrent.futures import ThreadPoolExecutor

from flask import Blueprint, request, jsonify

import config
import db
import news_api
import model
import analysis
import extractors
import llm
import claim_checker as cc
from utils import url_hash, normalize_spaces

log = logging.getLogger("verifact.routes")
bp = Blueprint("api", __name__)

_pool = ThreadPoolExecutor(max_workers=config.MAX_WORKERS)
_inflight = set()


def _search_fn():
    return news_api.search if (config.CROSS_CHECK and config.NEWSDATA_API_KEY) else None


# --------------------------------------------------------------------------- #
# orchestrator                                                                 #
# --------------------------------------------------------------------------- #
def analyze_article(article, llm_client=None):
    body = article.get("body") or ""
    lang = analysis.detect_language(body)
    article.setdefault("language", lang["name"])

    nlp = analysis.preprocess(body)
    llm_result = llm.analyze_content(article, client=llm_client)   # raises without a provider

    cross = cc.cross_check(article, nlp["keywords"], search_fn=_search_fn())
    segments, counts = cc.highlight_evidence(body, llm_result["claims"])
    ev_ratio = cc.evidence_ratio(counts, len(llm_result["claims"]))
    consistency = cc.consistency(nlp["style"], llm_result)
    rep = cc.source_reputation(article.get("domain", ""))

    score, breakdown = cc.credibility_score(
        source_rep=rep, agreement=cross["agreement"], llm_conf=llm_result["confidence"],
        clickbait_score=nlp["style"]["clickbait"]["score"],
        evidence_ratio=ev_ratio, consistency=consistency)
    verdict = cc.map_verdict(score, llm_result["verdict"])

    return {
        "url": article.get("url"), "url_hash": article.get("url_hash"),
        "input_kind": article.get("input_kind", "url"),
        "headline": article.get("headline"), "source": article.get("source"),
        "domain": article.get("domain"), "author": article.get("author"),
        "publishedAt": article.get("publish_date") or article.get("publishedAt"),
        "image": article.get("top_image") or article.get("image"),
        "category": article.get("category"), "extractor": article.get("extractor"),
        "language": llm_result.get("language") or lang["name"], "language_code": lang["code"],
        # verdict + scores
        "verdict": verdict, "llm_verdict": llm_result["verdict"],
        "confidence": round(llm_result["confidence"] * 100, 1),
        "credibility_score": score, "score_breakdown": breakdown, "source_reputation": rep,
        # explainability (LLM)
        "summary": llm_result["summary"], "reasons": llm_result["reasons"],
        "evidence": llm_result["evidence"], "unsupported_claims": llm_result["unsupported_claims"],
        "sensational_language": llm_result["sensational_language"],
        "emotional_manipulation": llm_result["emotional_manipulation"],
        "misinformation_indicators": llm_result["misinformation_indicators"],
        "sentiment": llm_result["sentiment"], "emotion": llm_result["emotion"],
        "writing_style": llm_result["writing_style"],
        "internal_consistency": llm_result["internal_consistency"],
        "hallucination_risk": llm_result["hallucination_risk"],
        "claims": llm_result["claims"],
        "highlighted_segments": segments, "highlight_counts": counts,
        # nlp
        "keywords": nlp["keywords"], "entities": nlp["entities"],
        "dates": nlp["dates"], "style": nlp["style"],
        # cross-source
        "cross_source": cross,
    }


def _article_from_extract(res, url=None, category=None):
    """Build the pipeline's article dict from an ExtractResult."""
    meta = res.get("meta", {})
    body = res["text"]
    kind = res["kind"]
    headline = meta.get("headline") or normalize_spaces(body[:110])
    key = url or f"{kind}:{meta.get('filename','')}:{url_hash(body[:400])}"
    return {
        "url": url, "url_hash": url_hash(key), "input_kind": kind,
        "body": body, "headline": headline,
        "source": meta.get("source") or (meta.get("filename") or kind),
        "domain": meta.get("domain") or "", "author": meta.get("author"),
        "extractor": meta.get("extractor") or kind, "category": category,
    }


def analyze_url(url, category=None):
    h = url_hash(url)
    cached = db.get_cached_analysis(h)
    if cached:
        return dict(cached, cached=True)
    res = extractors.from_url(url)
    if not res["ok"]:
        return {"error": res["error"], "url": url}
    art = _article_from_extract(res, url=url, category=category)
    db.save_article(art)
    result = analyze_article(art)
    db.save_analysis(result)
    return result


def _bg_analyze(a):
    h = a.get("url_hash")
    if not h or h in _inflight or db.get_cached_analysis(h):
        return
    _inflight.add(h)
    try:
        res = extractors.from_url(a["url"])
        if not res["ok"]:
            return
        art = _article_from_extract(res, url=a["url"], category=a.get("category"))
        db.save_article(art)
        db.save_analysis(analyze_article(art))
    except Exception as e:
        log.warning("bg analyze failed: %s", e)
    finally:
        _inflight.discard(h)


# --------------------------------------------------------------------------- #
# routes                                                                        #
# --------------------------------------------------------------------------- #
@bp.get("/api/health")
def health():
    return jsonify(status="ok", newsdata=bool(config.NEWSDATA_API_KEY),
                   llm_provider=config.LLM_PROVIDER,
                   llm_ready=bool(config.GEMINI_API_KEY or config.OPENAI_API_KEY
                                  or config.GROQ_API_KEY or config.ANTHROPIC_API_KEY),
                   mongo=db.enabled(), categories=config.CATEGORIES,
                   accepts=sorted(config.ALLOWED_EXT))


@bp.post("/api/analyze")
def analyze():
    """Universal: JSON {url|text} or multipart file upload."""
    try:
        # 1) multipart file upload
        if request.files.get("file"):
            f = request.files["file"]
            data = f.read()
            res = extractors.from_file(f.filename, data)
            if not res["ok"]:
                return jsonify(error=res["error"], input_kind=res["kind"]), 400
            art = _article_from_extract(res, category=(request.form.get("category")))
            db.save_article(art)
            result = analyze_article(art)
            db.save_analysis(result)
            return jsonify(result)

        # 2) JSON or form: url or text
        body = request.get_json(silent=True) or request.form or {}
        url = (body.get("url") or "").strip()
        text = (body.get("text") or "").strip()
        if url:
            result = analyze_url(url, body.get("category"))
            return jsonify(result), (200 if "error" not in result else 400)
        if text:
            res = extractors.from_text(text)
            if not res["ok"]:
                return jsonify(error=res["error"]), 400
            art = _article_from_extract(res, category=body.get("category"))
            db.save_article(art)
            result = analyze_article(art)
            db.save_analysis(result)
            return jsonify(result)
        return jsonify(error="Provide a url, text, or file."), 400
    except Exception as e:
        log.exception("analyze failed")
        return jsonify(error=f"Analysis failed: {e}"), 500


@bp.get("/api/news")
def news():
    category = request.args.get("category", "technology")
    try:
        items = news_api.fetch_latest(category)
    except news_api.NewsDataError as e:
        return jsonify(error=str(e), articles=[]), 502
    out = []
    for a in items:
        cached = db.get_cached_analysis(a["url_hash"])
        if cached:
            a = dict(a, analysis=_card_view(cached))
        else:
            a = dict(a, analysis=None)
            if config.AUTO_ANALYZE and (config.GEMINI_API_KEY or config.OPENAI_API_KEY
                                        or config.GROQ_API_KEY or config.ANTHROPIC_API_KEY):
                _pool.submit(_bg_analyze, a)
        out.append(a)
    return jsonify(source="newsdata", category=category, articles=out)


def _card_view(r):
    return {k: r.get(k) for k in ("verdict", "confidence", "credibility_score",
                                  "keywords", "summary", "highlight_counts")}


@bp.get("/api/analysis/<url_hash_value>")
def get_analysis(url_hash_value):
    doc = db.get_cached_analysis(url_hash_value)
    return (jsonify(doc), 200) if doc else (jsonify(error="Not analyzed yet."), 404)


@bp.get("/api/history")
def history():
    return jsonify(db.list_history())


@bp.delete("/api/history/<url_hash_value>")
def del_history(url_hash_value):
    db.delete_history(url_hash_value)
    return jsonify(ok=True)


@bp.get("/api/stats")
def stats():
    return jsonify(db.stats())
