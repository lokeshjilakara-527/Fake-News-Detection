"""
Offline pipeline test — no network, no real LLM, no MongoDB.
Exercises the full reasoning path with a fake LLM client and a stubbed
cross-source search, proving every module is wired together correctly.
"""
import os, sys, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import utils, analysis, model, llm, claim_checker as cc
import routes

SAMPLE_HTML = """
<html><head><title>Central bank holds rates steady</title>
<meta name="author" content="Jane Doe">
<meta property="article:published_time" content="2026-03-04T10:00:00Z"></head>
<body><nav>menu</nav>
<article><h1>Central bank holds interest rates steady amid easing inflation</h1>
<p>The central bank kept its benchmark interest rate unchanged on Wednesday, according to
officials, citing a review of recent economic data. Inflation eased to 3.1 percent in February.</p>
<p>The committee said the decision would be reassessed at its next meeting in April. Analysts at
several institutions had expected the hold. The bank governor stated the economy remained resilient.</p>
<p>Markets rose modestly after the announcement, with the main index up 0.8 percent.</p>
</article><footer>copyright</footer></body></html>
"""

FAKE_LLM_JSON = {
    "verdict": "LIKELY REAL", "confidence": 0.82,
    "reasons": ["Attributes claims to officials", "Contains specific, checkable figures"],
    "sensational_language": [], "emotional_manipulation": [], "unsupported_claims": [],
    "claims": [
        {"text": "Inflation eased to 3.1 percent in February.", "status": "needs_verification",
         "reason": "Specific statistic that should be checked against official data."},
        {"text": "The central bank kept its benchmark interest rate unchanged on Wednesday.",
         "status": "verified", "reason": "Consistent with reporting from multiple outlets."},
    ],
    "summary": "The central bank held rates steady, citing easing inflation.",
}


class FakeLLM:
    def complete(self, prompt):
        assert "CONTENT:" in prompt and "JSON" in prompt
        return "```json\n" + json.dumps(FAKE_LLM_JSON) + "\n```"


def stub_search(query):
    return [
        {"title": "Central bank holds interest rates steady", "description": "Rate unchanged amid easing inflation",
         "source": "Reuters", "domain": "reuters.com", "url": "https://reuters.com/x", "url_hash": "r1"},
        {"title": "Rates left unchanged as inflation cools", "description": "Bank keeps benchmark rate steady",
         "source": "BBC", "domain": "bbc.com", "url": "https://bbc.com/y", "url_hash": "b1"},
        {"title": "Celebrity gossip roundup", "description": "unrelated entertainment content",
         "source": "TabloidX", "domain": "tabloidx.example", "url": "https://tabloidx.example/z", "url_hash": "t1"},
    ]


def check(name, cond):
    print(f"  [{'PASS' if cond else 'FAIL'}] {name}"); assert cond, name


def main():
    print("== utils ==")
    check("url_hash stable + deduping", utils.url_hash("http://A.com/x") == utils.url_hash("http://a.com/x "))
    check("extract_json handles fences", utils.extract_json("```json\n{\"a\":1}\n```") == {"a": 1})

    print("== extraction (BeautifulSoup on local HTML) ==")
    art = model.extract_from_html(SAMPLE_HTML, "https://news.example/rates")
    art.update({"url": "https://news.example/rates", "url_hash": utils.url_hash("https://news.example/rates"),
                "domain": "news.example", "source": "news.example"})
    check("headline extracted", "interest rates steady" in art["headline"].lower())
    check("body paragraphs merged", len(art["body"].split()) > 60)
    check("author from meta", art["author"] == "Jane Doe")

    print("== NLP ==")
    nlp = analysis.preprocess(art["body"])
    check("keywords found", len(nlp["keywords"]) > 3)
    check("claims found", len(nlp["claims"]) >= 1)
    check("clickbait low on clean text", nlp["style"]["clickbait"]["level"] == "Low")

    print("== LLM (fake client) ==")
    lr = llm.analyze_article(art, client=FakeLLM())
    check("verdict sanitized", lr["verdict"] in llm._ALLOWED_VERDICTS)
    check("claims parsed w/ statuses", all(c["status"] in llm._ALLOWED_STATUS for c in lr["claims"]))

    print("== cross-source check (stub) ==")
    cross = cc.cross_check(art, nlp["keywords"], search_fn=stub_search, threshold=0.2)
    check("trusted matches found (reuters+bbc)", cross["n_trusted"] >= 2)
    check("agreement > 0", cross["agreement"] > 0)

    print("== credibility scoring transparent + bounded ==")
    score, bd = cc.credibility_score(source_rep=0.9, agreement=cross["agreement"], llm_conf=0.82,
                                     clickbait_score=0, evidence_ratio=0.5, consistency=0.9)
    check("score in 0..100", 0 <= score <= 100)
    check("breakdown sums to score", abs(sum(v["contribution"] for v in bd.values()) - score) < 0.5)
    lo, _ = cc.credibility_score(source_rep=0.3, agreement=0.0, llm_conf=0.2,
                                 clickbait_score=90, evidence_ratio=0.0, consistency=0.1)
    check("worse inputs -> lower score", lo < score)

    print("== verdict mapping ==")
    check("high score -> REAL", cc.map_verdict(90, "REAL") == "REAL")
    check("low score -> FAKE", cc.map_verdict(10, "FAKE") == "FAKE")
    check("LLM FAKE vetoes high score", cc.map_verdict(88, "FAKE") == "SUSPICIOUS")

    print("== evidence highlighting ==")
    segs, counts = cc.highlight_evidence(art["body"], lr["claims"])
    check("segments produced", len(segs) >= 3)
    check("at least one mark applied", (counts["green"] + counts["yellow"] + counts["red"]) >= 1)

    print("== full orchestrator ==")
    result = routes.analyze_article(art, llm_client=FakeLLM())
    for key in ("verdict", "credibility_score", "score_breakdown", "claims",
                "highlighted_segments", "keywords", "entities", "cross_source", "summary"):
        check(f"result has '{key}'", key in result)
    check("credibility_score bounded", 0 <= result["credibility_score"] <= 100)
    check("confidence is percent", 0 <= result["confidence"] <= 100)
    print("\nALL PIPELINE TESTS PASSED")


if __name__ == "__main__":
    main()
