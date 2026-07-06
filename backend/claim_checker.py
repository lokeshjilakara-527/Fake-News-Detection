"""
claim_checker.py — cross-source verification, credibility scoring, verdict + highlights.

Pipeline:
  1. cross_check(): search live news for the article's key terms, keep hits from
     TRUSTED_SOURCES, measure textual agreement (embeddings if available, else
     token-overlap). More independent trusted agreement -> higher credibility.
  2. credibility_score(): a TRANSPARENT weighted blend of six inputs (see config).
  3. map_verdict(): turn the score + the LLM label into one of six verdicts.
  4. highlight_evidence(): mark claim sentences green/yellow/red for the UI.

Nothing here treats the LLM (or any single source) as ground truth — every input
is one weighted signal, and the exact breakdown is returned for the UI to show.
"""
import logging
import difflib

import config
from utils import domain_of, clamp, normalize_spaces

log = logging.getLogger("verifact.claims")

# optional semantic similarity; falls back to token overlap if unavailable
try:
    from sentence_transformers import SentenceTransformer, util as st_util
    _EMB = SentenceTransformer("all-MiniLM-L6-v2")
except Exception:
    _EMB = None


# --------------------------------------------------------------------------- #
# similarity                                                                   #
# --------------------------------------------------------------------------- #
def _similarity(a: str, b: str) -> float:
    a, b = normalize_spaces(a).lower(), normalize_spaces(b).lower()
    if not a or not b:
        return 0.0
    if _EMB is not None:
        e = _EMB.encode([a, b], convert_to_tensor=True, normalize_embeddings=True)
        return float(st_util.cos_sim(e[0], e[1]).item())
    # overlap coefficient: robust when matching a short candidate against a long article
    from analysis import _STOP
    ta = {w for w in a.split() if w not in _STOP and len(w) > 2}
    tb = {w for w in b.split() if w not in _STOP and len(w) > 2}
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / min(len(ta), len(tb))


def source_reputation(domain: str) -> float:
    """0..1 reputation from the curated list; government/intl TLDs get a floor."""
    if not domain:
        return 0.3
    if domain in config.TRUSTED_SOURCES:
        return config.TRUSTED_SOURCES[domain]
    if domain.endswith(config.GOV_TLDS):
        return 0.9
    return 0.4      # unknown source — neutral-low, not zero


# --------------------------------------------------------------------------- #
# cross-source check                                                           #
# --------------------------------------------------------------------------- #
def cross_check(article: dict, keywords, search_fn=None, threshold=0.45):
    """
    `search_fn(query)->list[article]` is injectable (news_api.search in prod, a stub
    in tests). Returns agreement details + a 0..1 agreement score.
    """
    query = " ".join(keywords[:5]) or (article.get("headline") or "")[:120]
    reference = f"{article.get('headline','')} {article.get('body','')[:600]}"
    matches, disagreements = [], []
    try:
        candidates = search_fn(query) if search_fn else []
    except Exception as e:
        log.warning("cross-source search failed: %s", e)
        candidates = []

    own = article.get("url_hash")
    seen_domains = set()
    for c in candidates:
        if c.get("url_hash") == own:
            continue
        dom = c.get("domain") or domain_of(c.get("url", ""))
        cand_text = f"{c.get('title','')} {c.get('description','')}"
        sim = _similarity(reference, cand_text)
        rep = source_reputation(dom)
        row = {"source": c.get("source") or dom, "domain": dom, "url": c.get("url"),
               "similarity": round(sim, 3), "reputation": rep}
        if sim >= threshold and rep >= 0.7 and dom not in seen_domains:
            matches.append(row)
            seen_domains.add(dom)
        elif sim < 0.2 and rep >= 0.7:
            disagreements.append(row)

    # agreement grows with the number of DISTINCT trusted corroborations (diminishing)
    n = len(matches)
    agreement = clamp(1 - 0.55 ** n) if n else 0.0
    return {"query": query, "agreement": round(agreement, 3),
            "trusted_matches": matches[:8], "disagreements": disagreements[:5],
            "n_trusted": n}


# --------------------------------------------------------------------------- #
# credibility score (transparent)                                             #
# --------------------------------------------------------------------------- #
def credibility_score(*, source_rep, agreement, llm_conf, clickbait_score,
                      evidence_ratio, consistency):
    """
    Weighted 0..100 blend. Returns (score, breakdown) so the UI can show the math.
    """
    style_quality = 1 - clamp(clickbait_score / 100.0)
    inputs = {
        "source_reputation": clamp(source_rep),
        "cross_source_agreement": clamp(agreement),
        "llm_confidence": clamp(llm_conf),
        "style_quality": clamp(style_quality),
        "evidence_found": clamp(evidence_ratio),
        "consistency": clamp(consistency),
    }
    w = config.SCORE_WEIGHTS
    score = sum(inputs[k] * w[k] for k in inputs) * 100
    breakdown = {k: {"value": round(inputs[k], 3), "weight": w[k],
                     "contribution": round(inputs[k] * w[k] * 100, 1)} for k in inputs}
    return round(score, 1), breakdown


def map_verdict(score: float, llm_verdict: str) -> str:
    """Blend the numeric score with the LLM's own label (the LLM can veto downward)."""
    band = next(label for thr, label in config.VERDICT_BANDS if score >= thr)
    lv = (llm_verdict or "").upper()
    # if the model is confident it's fake/misleading, don't let a high score over-rate it
    if lv in ("FAKE",) and band in ("REAL", "LIKELY REAL", "PARTIALLY TRUE"):
        return "SUSPICIOUS"
    if lv in ("MISLEADING", "SUSPICIOUS") and band in ("REAL", "LIKELY REAL"):
        return "PARTIALLY TRUE"
    return band


# --------------------------------------------------------------------------- #
# evidence highlighting                                                         #
# --------------------------------------------------------------------------- #
_STATUS_CLASS = {"verified": "green", "needs_verification": "yellow",
                 "unclear": "yellow", "false": "red"}


def highlight_evidence(body: str, claims):
    """
    Mark each LLM claim onto its best-matching sentence in the body.
    Returns (segments, counts) where segments = [{text, mark}] and mark in
    {None,'green','yellow','red'} — the frontend renders the colours.
    """
    from utils import sentence_segment
    sentences = sentence_segment(body)
    marks = [None] * len(sentences)
    for c in claims:
        ctext, status = c.get("text", ""), c.get("status", "unclear")
        cls = _STATUS_CLASS.get(status)
        if not ctext or not cls:
            continue
        best_i, best_r = -1, 0.0
        for i, s in enumerate(sentences):
            r = difflib.SequenceMatcher(None, ctext.lower(), s.lower()).ratio()
            if r > best_r:
                best_i, best_r = i, r
        if best_i >= 0 and best_r >= 0.35:
            # red beats yellow beats green if a sentence matches multiple claims
            prio = {"red": 3, "yellow": 2, "green": 1, None: 0}
            if prio[cls] > prio[marks[best_i]]:
                marks[best_i] = cls
    segments = [{"text": s, "mark": m} for s, m in zip(sentences, marks)]
    counts = {"green": marks.count("green"), "yellow": marks.count("yellow"),
              "red": marks.count("red")}
    return segments, counts


def evidence_ratio(counts, n_claims):
    """Share of checked claims that came back verified (0..1)."""
    if not n_claims:
        return 0.5
    return clamp(counts.get("green", 0) / max(1, n_claims))


def consistency(style, llm_result):
    """
    Do the surface signals agree with the LLM? e.g. high clickbait + 'REAL' verdict
    is internally inconsistent and should lower confidence in the score.
    """
    cb = style["clickbait"]["score"] / 100.0
    verdict = (llm_result.get("verdict") or "").upper()
    positive = verdict in ("REAL", "LIKELY REAL", "PARTIALLY TRUE")
    # consistent when: low clickbait & positive verdict, OR high clickbait & negative verdict
    return clamp(1 - abs((1 - cb) - (1.0 if positive else 0.0)))
