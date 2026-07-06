"""
extractors.py — universal input extraction for the fact checker.

Turns ANY supported input into plain text + metadata:
  url · text · pdf · docx · ppt/pptx · xls/xlsx · csv · txt · image (OCR)

Every extractor is defensive: optional deps are imported lazily and missing ones
produce a clear error rather than a crash. Nothing here calls the LLM — it only
produces the text that the analysis pipeline consumes.
"""
import io
import os
import logging

import config
from utils import normalize_spaces, strip_html, domain_of, url_hash

log = logging.getLogger("verifact.extract")

# extension -> logical kind
EXT_KIND = {
    "pdf": "pdf", "docx": "docx", "doc": "docx", "pptx": "pptx", "ppt": "pptx",
    "xlsx": "xlsx", "xls": "xlsx", "csv": "csv", "txt": "txt", "md": "txt",
    "png": "image", "jpg": "image", "jpeg": "image", "webp": "image", "bmp": "image", "tiff": "image",
}
TEXT_KINDS = set(EXT_KIND.values())


class ExtractResult(dict):
    """dict with keys: ok, text, kind, meta, error."""
    @classmethod
    def ok_(cls, text, kind, **meta):
        return cls(ok=True, text=normalize_spaces(text), kind=kind, meta=meta, error=None)

    @classmethod
    def err(cls, message, kind="unknown"):
        return cls(ok=False, text="", kind=kind, meta={}, error=message)


def ext_of(filename):
    return (os.path.splitext(filename or "")[1].lstrip(".") or "").lower()


def allowed(filename):
    return ext_of(filename) in EXT_KIND


# --------------------------------------------------------------------------- #
# URL                                                                          #
# --------------------------------------------------------------------------- #
def from_url(url):
    """trafilatura -> newspaper3k/BeautifulSoup (via model.fetch_article)."""
    try:
        import trafilatura
        downloaded = trafilatura.fetch_url(url)
        if downloaded:
            text = trafilatura.extract(downloaded, include_comments=False, include_tables=False)
            meta = trafilatura.extract_metadata(downloaded) if text else None
            if text and len(text.split()) >= 40:
                return ExtractResult.ok_(
                    text, "url", url=url, domain=domain_of(url),
                    headline=(meta.title if meta else "") or "",
                    author=(meta.author if meta else None),
                    source=(meta.sitename if meta else None) or domain_of(url),
                    extractor="trafilatura")
    except Exception as e:
        log.debug("trafilatura failed: %s", e)
    # fall back to the existing article extractor
    import model
    art = model.fetch_article(url)
    if art.get("success"):
        return ExtractResult.ok_(art["body"], "url", url=url, domain=art.get("domain"),
                                 headline=art.get("headline"), author=art.get("author"),
                                 source=art.get("source") or art.get("domain"),
                                 extractor=art.get("extractor"))
    return ExtractResult.err(art.get("reason", "Could not extract article."), "url")


# --------------------------------------------------------------------------- #
# documents                                                                    #
# --------------------------------------------------------------------------- #
def from_pdf(data):
    try:
        import pdfplumber
        out = []
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            for page in pdf.pages:
                out.append(page.extract_text() or "")
        text = normalize_spaces("\n".join(out))
        if not text:
            return ExtractResult.err("PDF has no extractable text (it may be scanned — try image OCR).", "pdf")
        return ExtractResult.ok_(text, "pdf", pages=len(out))
    except Exception as e:
        return ExtractResult.err(f"PDF read failed: {e}", "pdf")


def from_docx(data):
    try:
        import docx
        d = docx.Document(io.BytesIO(data))
        paras = [p.text for p in d.paragraphs if p.text and p.text.strip()]
        for table in d.tables:
            for row in table.rows:
                cells = [c.text.strip() for c in row.cells if c.text.strip()]
                if cells:
                    paras.append(" | ".join(cells))
        text = normalize_spaces("\n".join(paras))
        return ExtractResult.ok_(text, "docx", paragraphs=len(paras)) if text \
            else ExtractResult.err("DOCX contained no text.", "docx")
    except Exception as e:
        return ExtractResult.err(f"DOCX read failed: {e}", "docx")


def from_pptx(data):
    try:
        from pptx import Presentation
        prs = Presentation(io.BytesIO(data))
        chunks = []
        for i, slide in enumerate(prs.slides, 1):
            texts = []
            for shape in slide.shapes:
                if shape.has_text_frame:
                    for p in shape.text_frame.paragraphs:
                        line = "".join(r.text for r in p.runs).strip()
                        if line:
                            texts.append(line)
            if texts:
                chunks.append(f"[Slide {i}] " + " ".join(texts))
        text = normalize_spaces("\n".join(chunks))
        return ExtractResult.ok_(text, "pptx", slides=len(prs.slides)) if text \
            else ExtractResult.err("Presentation contained no text.", "pptx")
    except Exception as e:
        return ExtractResult.err(f"PPTX read failed: {e}", "pptx")


def from_xlsx(data):
    try:
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        lines, cells = [], 0
        for ws in wb.worksheets:
            lines.append(f"[Sheet: {ws.title}]")
            for row in ws.iter_rows(values_only=True):
                vals = [str(v) for v in row if v is not None]
                if vals:
                    lines.append(" | ".join(vals)); cells += len(vals)
        text = normalize_spaces("\n".join(lines))
        return ExtractResult.ok_(text, "xlsx", sheets=len(wb.worksheets), cells=cells) if text \
            else ExtractResult.err("Spreadsheet had no readable cells.", "xlsx")
    except Exception as e:
        return ExtractResult.err(f"Excel read failed: {e}", "xlsx")


def from_csv(data):
    try:
        import pandas as pd
        df = pd.read_csv(io.BytesIO(data), dtype=str, keep_default_na=False, on_bad_lines="skip")
        header = " | ".join(map(str, df.columns))
        rows = [" | ".join(map(str, r)) for r in df.head(500).itertuples(index=False)]
        text = normalize_spaces(header + "\n" + "\n".join(rows))
        return ExtractResult.ok_(text, "csv", rows=len(df), columns=len(df.columns))
    except Exception as e:
        return ExtractResult.err(f"CSV read failed: {e}", "csv")


def from_txt(data):
    for enc in ("utf-8", "utf-16", "latin-1"):
        try:
            text = data.decode(enc)
            if "<html" in text[:2000].lower():
                text = strip_html(text)
            return ExtractResult.ok_(text, "txt", chars=len(text))
        except Exception:
            continue
    return ExtractResult.err("Could not decode text file.", "txt")


def from_image(data):
    """OCR via pytesseract. Requires the Tesseract binary to be installed on the host."""
    try:
        from PIL import Image
        import pytesseract
        img = Image.open(io.BytesIO(data))
        text = normalize_spaces(pytesseract.image_to_string(img))
        if not text:
            return ExtractResult.err("No text found in image (OCR returned empty).", "image")
        return ExtractResult.ok_(text, "image", ocr=True, size=list(img.size))
    except pytesseract.TesseractNotFoundError:
        return ExtractResult.err(
            "OCR engine not installed. Install Tesseract (e.g. `apt-get install tesseract-ocr`).", "image")
    except Exception as e:
        return ExtractResult.err(f"Image OCR failed: {e}", "image")


_FILE_DISPATCH = {"pdf": from_pdf, "docx": from_docx, "pptx": from_pptx,
                  "xlsx": from_xlsx, "csv": from_csv, "txt": from_txt, "image": from_image}


# --------------------------------------------------------------------------- #
# top-level dispatch                                                           #
# --------------------------------------------------------------------------- #
def from_file(filename, data):
    """Route an uploaded file to the right extractor by extension."""
    if not allowed(filename):
        return ExtractResult.err(f"Unsupported file type: .{ext_of(filename) or '?'}", "unknown")
    max_bytes = config.MAX_UPLOAD_MB * 1024 * 1024
    if len(data) > max_bytes:
        return ExtractResult.err(f"File too large (max {config.MAX_UPLOAD_MB} MB).", EXT_KIND[ext_of(filename)])
    kind = EXT_KIND[ext_of(filename)]
    res = _FILE_DISPATCH[kind](data)
    res["meta"]["filename"] = filename
    return res


def from_text(text):
    text = (text or "").strip()
    if len(text.split()) < 3:
        return ExtractResult.err("Please provide at least a few words of text.", "text")
    return ExtractResult.ok_(text, "text", chars=len(text))
