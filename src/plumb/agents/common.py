"""Pieces every specialist shares: the citation format the model fills in, and turning it into checked evidence."""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

from pydantic import BaseModel, Field

from ..confidence import Signals
from ..schemas import Document, Evidence
from ..trust import is_ocr, number_supported, verify

CITE_RULES = """
Evidence rules (these are checked by code, so follow them exactly):
- Every item you return carries a citation: `page` is the number in the <page number="..."> tag the words are on, and `quote` is 5 to 30 consecutive words copied character for character from that page.
- Copy numbers exactly as printed, including $ signs, commas and units. A number you report must appear inside its quote.
- Never paraphrase inside a quote, never join words from two different places, never quote from memory.
- If the document does not state something, return null (or an empty list). Do not guess, assume or fill in typical values.
""".strip()


class Cite(BaseModel):
    page: int = Field(description='Page number from the <page number="..."> tag the quoted words are on')
    quote: str = Field(description="5 to 30 consecutive words copied exactly from that page")


def to_evidence(cite: Cite | None, doc: Document, amount: float | None = None) -> Evidence | None:
    """Check a model citation against the document. When `amount` is given, the number must be in the quote."""
    if cite is None:
        return None
    if not (cite.quote or "").strip():
        return Evidence(doc_id=doc.doc_id, page=cite.page, quote="", verified=False, note="no quote given")
    ev = verify(Evidence(doc_id=doc.doc_id, page=cite.page, quote=cite.quote.strip()), {doc.doc_id: doc})
    if amount is not None and ev.verified and not number_supported(amount, ev.quote, tolerance=0, allow_scaled=False):
        ev.verified = False
        ev.note = f"{amount:,.2f} does not appear in the quoted words"
    return ev


def signals_for(ev: Evidence | None, doc: Document | None, method: str = "llm", value_checked: bool | None = None,
                passes_agree: bool | None = None) -> Signals:
    if ev is None:
        return Signals(method="none")
    return Signals(
        method=method,
        evidence_verified=ev.verified,
        match_score=ev.match_score,
        from_ocr=bool(doc and is_ocr(ev, {doc.doc_id: doc})),
        value_checked=value_checked,
        passes_agree=passes_agree,
    )


def parse_date(value: str | date | None) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if value is None or isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value).strip()[:10])
    except ValueError:
        return None


def money(x: float | None) -> str:
    return "n/a" if x is None else f"${x:,.0f}"


def as_paths(value) -> list[Path]:
    """Accept one path, a list of paths, or a folder (every supported file inside it)."""
    if value is None:
        return []
    items = value if isinstance(value, (list, tuple)) else [value]
    out: list[Path] = []
    for item in items:
        p = Path(item).expanduser()
        if p.is_dir():
            out += sorted(f for f in p.iterdir() if f.is_file() and not f.name.startswith(".") and f.suffix.lower() in SUPPORTED)
        else:
            out.append(p)
    return out


SUPPORTED = {".pdf", ".xlsx", ".xlsm", ".eml", ".docx", ".txt", ".md", ".csv", ".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff"}
