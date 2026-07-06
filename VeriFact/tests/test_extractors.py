"""
Offline tests for the universal extractors + the /api/analyze endpoint.
Creates real docx/pptx/xlsx/csv/txt/pdf files in-memory and extracts them.
The endpoint test injects a fake LLM so no network/key is needed.
"""
import os, sys, io, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import extractors, analysis, llm


def check(n, c):
    print(f"  [{'PASS' if c else 'FAIL'}] {n}"); assert c, n


def make_docx():
    import docx
    d = docx.Document(); d.add_heading("Rate decision", 0)
    d.add_paragraph("The central bank held interest rates steady on Wednesday, according to officials.")
    d.add_paragraph("Inflation eased to 3.1 percent in February, the committee said.")
    b = io.BytesIO(); d.save(b); return b.getvalue()


def make_pptx():
    from pptx import Presentation
    from pptx.util import Inches
    p = Presentation(); s = p.slides.add_slide(p.slide_layouts[1])
    s.shapes.title.text = "Quarterly results"
    s.placeholders[1].text = "Revenue rose 8 percent. The company confirmed the figures on Monday."
    b = io.BytesIO(); p.save(b); return b.getvalue()


def make_xlsx():
    import openpyxl
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Data"
    ws.append(["City", "Cases"]); ws.append(["Delhi", 120]); ws.append(["Mumbai", 90])
    b = io.BytesIO(); wb.save(b); return b.getvalue()


def make_pdf():
    text = (
        "Officials said the new metro line will open in June after safety checks. "
        "The transport authority confirmed the schedule on Tuesday."
    )
    content = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("latin-1")
    header = b"%PDF-1.4\n"
    objs = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        b"4 0 obj\n<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"\nendstream\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\nendobj\n",
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
    ]
    pdf = header + b"".join(objs)
    offset = len(header)
    entries = [b"0000000000 65535 f \n"]
    for obj in objs:
        entries.append(f"{offset:010d} 00000 n \n".encode())
        offset += len(obj)
    xref = b"xref\n0 6\n" + b"".join(entries)
    trailer = b"trailer\n<< /Root 1 0 R /Size 6 >>\nstartxref\n" + str(len(pdf)).encode() + b"\n%%EOF\n"
    return pdf + xref + trailer


def main():
    print("== language detection ==")
    check("english", analysis.detect_language("The government announced a new policy today.")["code"] == "en")
    hi = analysis.detect_language("सरकार ने आज एक नई नीति की घोषणा की।")["code"]
    check("hindi detected", hi in ("hi", "mr", "ne"))   # devanagari family
    es = analysis.detect_language("El gobierno anunció una nueva política hoy en la capital.")["code"]
    check("spanish detected", es == "es")

    print("== file extractors ==")
    r = extractors.from_file("note.txt", b"Officials confirmed the bridge reopened after inspection.")
    check("txt", r["ok"] and "bridge" in r["text"])
    r = extractors.from_file("data.csv", b"city,cases\nDelhi,120\nMumbai,90\n")
    check("csv rows", r["ok"] and "Delhi" in r["text"] and r["meta"]["rows"] == 2)
    r = extractors.from_file("report.docx", make_docx())
    check("docx", r["ok"] and "interest rates" in r["text"])
    r = extractors.from_file("deck.pptx", make_pptx())
    check("pptx slides", r["ok"] and "Revenue" in r["text"] and r["meta"]["slides"] >= 1)
    r = extractors.from_file("sheet.xlsx", make_xlsx())
    check("xlsx cells", r["ok"] and "Delhi" in r["text"])
    r = extractors.from_file("doc.pdf", make_pdf())
    check("pdf text", r["ok"] and "metro" in r["text"])
    r = extractors.from_file("evil.exe", b"MZ...")
    check("rejects unsupported ext", (not r["ok"]) and "Unsupported" in r["error"])
    r = extractors.from_text("hi")
    check("rejects too-short text", not r["ok"])

    print("== /api/analyze universal endpoint (fake LLM) ==")
    FAKE = {"verdict": "LIKELY REAL", "confidence": 0.8, "language": "English",
            "summary": "Rates held steady.", "reasons": ["attributed to officials"],
            "claims": [{"text": "rates held steady", "status": "verified", "reason": "consistent"}],
            "evidence": ["according to officials"], "unsupported_claims": [],
            "sensational_language": [], "emotional_manipulation": [], "misinformation_indicators": [],
            "sentiment": "Neutral", "emotion": "Neutral", "writing_style": "neutral reportage",
            "internal_consistency": {"consistent": True, "notes": ""}, "hallucination_risk": "low"}

    class FakeLLM:
        def complete(self, prompt): return json.dumps(FAKE)

    # inject fake provider so no key/network is needed
    llm._client = FakeLLM()

    import app as appmod
    client = appmod.app.test_client()

    # (a) text input
    resp = client.post("/api/analyze", json={"text": "The central bank held interest rates steady on Wednesday, according to officials, citing easing inflation and a review of economic data."})
    d = resp.get_json()
    check("text analyze 200", resp.status_code == 200)
    check("has verdict", "verdict" in d and d["credibility_score"] >= 0)
    check("language present", bool(d.get("language")))
    check("input_kind=text", d.get("input_kind") == "text")

    # (b) file upload (docx)
    resp = client.post("/api/analyze", content_type="multipart/form-data",
                       data={"file": (io.BytesIO(make_docx()), "report.docx")})
    d = resp.get_json()
    check("file analyze 200", resp.status_code == 200)
    check("file verdict present", "verdict" in d)
    check("input_kind=docx", d.get("input_kind") == "docx")

    # (c) unsupported file -> 400
    resp = client.post("/api/analyze", content_type="multipart/form-data",
                       data={"file": (io.BytesIO(b"MZ"), "x.exe")})
    check("bad file -> 400", resp.status_code == 400)

    # (d) empty -> 400
    check("empty body -> 400", client.post("/api/analyze", json={}).status_code == 400)

    print("\nALL EXTRACTOR + ENDPOINT TESTS PASSED")


if __name__ == "__main__":
    main()
