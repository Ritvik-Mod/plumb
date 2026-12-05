"""Turn PDFs, scans, spreadsheets, Word files and emails into page-numbered text.

Page numbers are what citations point at, so every format is mapped onto "pages":
PDF pages, spreadsheet sheets, or fixed-size chunks of an email or text file.
Pages with no text layer (scans, photos) are transcribed by the model's vision and
marked source="ocr", which lowers the confidence of anything quoted from them.
"""

from __future__ import annotations

import email
import email.policy
import hashlib
import io
import re
from datetime import date, datetime
from pathlib import Path

from .schemas import Document, Page

PDF_MIN_TEXT = 40  # characters; below this a PDF page is treated as a scan
CHUNK = 3500


def slug(name: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "_", name).strip("_").lower()
    return s[:48] or "doc"


def _chunks(text: str, size: int = CHUNK) -> list[str]:
    paras = re.split(r"(\n\s*\n)", text)
    out, cur = [], ""
    for p in paras:
        if len(cur) + len(p) > size and cur.strip():
            out.append(cur)
            cur = ""
        cur += p
    if cur.strip():
        out.append(cur)
    return out or [""]


def _fmt_cell(v) -> str:
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, (int, float)):
        if float(v).is_integer():
            return f"{int(v):,}"
        return f"{v:,.2f}"
    if isinstance(v, (datetime, date)):
        return v.strftime("%Y-%m-%d")
    return str(v).strip()


def render_pdf_page(path: str | Path, page_number: int, scale: float = 2.0) -> bytes:
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(str(path))
    page = pdf[page_number - 1]
    img = page.render(scale=scale).to_pil()
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _load_pdf(path: Path, llm) -> list[Page]:
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(str(path))
    pages: list[Page] = []
    file_id = None
    for i in range(len(pdf)):
        text = pdf[i].get_textpage().get_text_range().replace("\r\n", "\n").replace("\r", "\n")
        if len(text.strip()) >= PDF_MIN_TEXT or llm is None:
            pages.append(Page(number=i + 1, text=text, source="text"))
            continue
        img = render_pdf_page(path, i + 1, scale=2.0)
        file_id = file_id or hashlib.sha256(path.read_bytes()).hexdigest()
        pages.append(Page(number=i + 1, text=llm.transcribe(img, hint=f"Page {i + 1} of {path.name}.", image_id=f"pdf:{file_id}:p{i + 1}:x2.0"),
                          source="ocr"))
    return pages


def _load_xlsx(path: Path) -> list[Page]:
    import openpyxl

    wb = openpyxl.load_workbook(path, data_only=True)
    pages = []
    for n, ws in enumerate(wb.worksheets, start=1):
        lines = [f"[Sheet: {ws.title}]"]
        for row in ws.iter_rows():
            cells = [_fmt_cell(c.value) for c in row if c.value not in (None, "")]
            if cells:
                lines.append(f"Row {row[0].row}: " + " | ".join(cells))
        pages.append(Page(number=n, text="\n".join(lines), source="sheet"))
    return pages


def _load_email(path: Path) -> list[Page]:
    msg = email.message_from_bytes(path.read_bytes(), policy=email.policy.default)
    head = "\n".join(f"{h}: {msg[h]}" for h in ("From", "To", "Cc", "Date", "Subject") if msg[h])
    body_part = msg.get_body(preferencelist=("plain", "html"))
    body = body_part.get_content() if body_part else ""
    if body_part is not None and body_part.get_content_subtype() == "html":
        body = re.sub(r"<[^>]+>", " ", body)
    attachments = [p.get_filename() for p in msg.iter_attachments() if p.get_filename()]
    if attachments:
        body += "\n\n[Attachments: " + ", ".join(attachments) + "]"
    texts = _chunks(head + "\n\n" + body)
    return [Page(number=i + 1, text=t, source="email") for i, t in enumerate(texts)]


def _load_docx(path: Path) -> list[Page]:
    import docx

    d = docx.Document(str(path))
    parts = [p.text for p in d.paragraphs]
    for t in d.tables:
        for r in t.rows:
            parts.append(" | ".join(c.text.strip() for c in r.cells))
    return [Page(number=i + 1, text=t) for i, t in enumerate(_chunks("\n".join(parts)))]


def _load_image(path: Path, llm) -> list[Page]:
    if llm is None:
        raise ValueError(f"{path.name} is an image; a model is needed to read it")
    from PIL import Image

    img = Image.open(path).convert("RGB")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    image_id = "img:" + hashlib.sha256(path.read_bytes()).hexdigest()
    return [Page(number=1, text=llm.transcribe(buf.getvalue(), hint=path.name, image_id=image_id), source="ocr")]


def load_document(path: str | Path, llm=None, doc_id: str | None = None) -> Document:
    """Load any supported file. Pass an LLM to enable OCR of scanned pages and images."""
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(p)
    ext = p.suffix.lower()
    data = p.read_bytes()
    if ext == ".pdf":
        kind, pages = "pdf", _load_pdf(p, llm)
    elif ext in (".xlsx", ".xlsm"):
        kind, pages = "xlsx", _load_xlsx(p)
    elif ext in (".eml", ".msg"):
        kind, pages = "email", _load_email(p)
    elif ext == ".docx":
        kind, pages = "docx", _load_docx(p)
    elif ext in (".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff"):
        kind, pages = "image", _load_image(p, llm)
    else:
        kind = "text"
        pages = [Page(number=i + 1, text=t) for i, t in enumerate(_chunks(data.decode("utf-8", errors="replace")))]
    return Document(
        doc_id=doc_id or slug(p.stem),
        filename=p.name,
        path=str(p.resolve()),
        kind=kind,
        sha256=hashlib.sha256(data).hexdigest(),
        pages=pages,
    )


def load_documents(paths, llm=None) -> list[Document]:
    docs, seen = [], set()
    for path in paths:
        d = load_document(path, llm)
        base, n = d.doc_id, 2
        while d.doc_id in seen:
            d.doc_id = f"{base}_{n}"
            n += 1
        seen.add(d.doc_id)
        docs.append(d)
    return docs


def as_prompt(doc: Document, pages: list[int] | None = None) -> str:
    """Render a document for the model with explicit page markers it must cite."""
    out = [f'<document id="{doc.doc_id}" name="{doc.filename}" pages="{doc.n_pages}">']
    for pg in doc.pages:
        if pages and pg.number not in pages:
            continue
        tag = ' source="ocr"' if pg.source == "ocr" else ""
        out.append(f'<page number="{pg.number}"{tag}>\n{pg.text.strip()}\n</page>')
    out.append("</document>")
    return "\n".join(out)
