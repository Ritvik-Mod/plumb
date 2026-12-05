"""The trust layer: code-checked citations, value checks, confidence and human handoff.

The model is asked to quote its evidence verbatim. Nothing it says is trusted until
`verify()` finds that quote on the cited page of the cited document. A quote that cannot
be found is marked unverified, and anything resting on it gets low confidence and goes
to a person.
"""

from __future__ import annotations

import re
import unicodedata

from rapidfuzz import fuzz

from .schemas import Document, Evidence, Handoff

_LIGATURES = {"ﬁ": "fi", "ﬂ": "fl", "ﬀ": "ff", "ﬃ": "ffi", "ﬄ": "ffl"}
_DASHES = dict.fromkeys(map(ord, "‐‑‒–—―−"), "-")
_QUOTES = {ord("“"): '"', ord("”"): '"', ord("‘"): "'", ord("’"): "'", ord("´"): "'"}

ACCEPT_TEXT = 90.0  # alignment score needed on a text page
ACCEPT_OCR = 85.0  # OCR text is noisier, so allow a little more slack


def normalize(s: str) -> str:
    s = unicodedata.normalize("NFKC", s or "")
    for a, b in _LIGATURES.items():
        s = s.replace(a, b)
    s = s.translate(_DASHES).translate(_QUOTES)
    s = s.replace("­", "")
    s = re.sub(r"-\s*\n\s*", "", s)  # words hyphenated across a line break
    s = re.sub(r"(?:\s*[.·…_]\s*){3,}", " ", s)  # dot leaders in price lists ("Freight ....... $21,500")
    s = re.sub(r"[\s|]+", " ", s)  # whitespace and table pipes
    return s.strip().lower()


def _score(quote_n: str, page_n: str) -> tuple[float, str]:
    """Alignment score (0-100) and the stretch of the page the quote lines up with."""
    if not quote_n or not page_n:
        return 0.0, ""
    if quote_n in page_n:
        return 100.0, quote_n
    if len(quote_n) > len(page_n):
        return fuzz.ratio(quote_n, page_n), page_n
    al = fuzz.partial_ratio_alignment(quote_n, page_n)
    pad = 24  # numbers at the edge of the aligned span still count
    return al.score, page_n[max(0, al.dest_start - pad) : al.dest_end + pad]


def _numbers_match(quote_n: str, span: str) -> bool:
    """A fuzzy match is not enough when the quote carries numbers: each must appear on the page as written.

    This catches the most damaging kind of fabrication, a real sentence with a changed
    value ("rated 65 kA" when the page says "rated 50 kA"), which fuzzy matching alone accepts.
    """
    on_page = numbers_in(span)
    return all(any(abs(n - m) < 1e-9 for m in on_page) for n in numbers_in(quote_n))


def verify(ev: Evidence | None, docs: dict[str, Document]) -> Evidence | None:
    """Check a quote against its document. Fixes the page number when the quote is on another page."""
    if ev is None:
        return None
    doc = docs.get(ev.doc_id)
    if doc is None and len(docs) == 1:
        doc = next(iter(docs.values()))
        ev.doc_id = doc.doc_id
    if doc is None:
        ev.verified, ev.match_score, ev.note = False, 0.0, "unknown document"
        return ev
    q = normalize(ev.quote)
    if len(q) < 3:
        ev.verified, ev.match_score, ev.note = False, 0.0, "quote too short to verify"
        return ev
    by_page = {p.number: p for p in doc.pages}
    cited = by_page.get(ev.page)
    best_page, best, span = None, 0.0, ""
    if cited is not None:
        best_page = cited.number
        best, span = _score(q, normalize(cited.text))
    if best < 100.0:
        for p in doc.pages:
            if cited is not None and p.number == cited.number:
                continue
            sc, sp = _score(q, normalize(p.text))
            if sc > best + 2.0:  # prefer the cited page on ties
                best_page, best, span = p.number, sc, sp
    page = by_page.get(best_page) if best_page else None
    threshold = ACCEPT_OCR if page is not None and page.source == "ocr" else ACCEPT_TEXT
    ev.match_score = round(best, 1)
    ev.verified = best >= threshold
    if ev.verified and best < 100.0 and not _numbers_match(q, span):
        ev.verified = False
        ev.note = "quote's wording is on the page but a number in it is not"
        return ev
    if ev.verified and best_page != ev.page:
        ev.note = f"page corrected from {ev.page} to {best_page}"
        ev.page = best_page
    elif not ev.verified:
        ev.note = "quote not found in document"
    return ev


def is_ocr(ev: Evidence | None, docs: dict[str, Document]) -> bool:
    if ev is None or ev.doc_id not in docs:
        return False
    for p in docs[ev.doc_id].pages:
        if p.number == ev.page:
            return p.source == "ocr"
    return False


_NUM = re.compile(r"(?<![\w.])\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?")


def numbers_in(text: str | None) -> list[float]:
    if not text:
        return []
    return [float(m.group().replace(",", "")) for m in _NUM.finditer(text)]


def number_supported(value: float, quote: str, tolerance: float = 0.005) -> bool:
    """True when `value` (or the same value in thousands, e.g. 65 vs 65,000) appears in the quote."""
    for n in numbers_in(quote):
        for cand in (n, n * 1000, n / 1000):
            if abs(cand - value) <= max(abs(value) * tolerance, 1e-9):
                return True
    return False


def handoff_if_low(confidence: float, threshold: float, reason: str, question: str) -> Handoff:
    if confidence < threshold:
        return Handoff(needs_human=True, reason=reason, question=question)
    return Handoff()
