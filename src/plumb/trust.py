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
    for match in re.finditer(re.escape(quote_n), page_n):
        span = _numeric_span(page_n, *match.span())
        if _numbers_match(quote_n, span):
            return 100.0, span
    if len(quote_n) > len(page_n):
        return fuzz.ratio(quote_n, page_n), page_n
    al = fuzz.partial_ratio_alignment(quote_n, page_n)
    return al.score, _numeric_span(page_n, al.dest_start, al.dest_end)


def _numeric_span(text: str, start: int, end: int) -> str:
    """Keep a number whole if quote alignment falls inside it."""
    if (start and text[start - 1] in _NUMBER_CHARACTERS) or (end < len(text) and text[end] in _NUMBER_CHARACTERS):
        for match in _NUM.finditer(text):
            low, high = match.span()
            if low < start < high:
                start = low
            if low < end < high:
                end = high
            if low >= end:
                break
    return text[start:end]


def _numbers_match(quote_n: str, span: str) -> bool:
    """A fuzzy match is not enough when the quote carries numbers: each must appear on the page as written.

    This catches the most damaging kind of fabrication, a real sentence with a changed
    value ("rated 65 kA" when the page says "rated 50 kA"), which fuzzy matching alone accepts.
    """
    return numbers_in(quote_n) == numbers_in(span)


def _quote_matches(quote: str, span: str, score: float, page_source: str) -> bool:
    threshold = ACCEPT_OCR if page_source == "ocr" else ACCEPT_TEXT
    return score >= threshold and _numbers_match(quote, span)


def verify(ev: Evidence | None, docs: dict[str, Document]) -> Evidence | None:
    """Check a quote against its document. Fixes the page number when the quote is on another page."""
    if ev is None:
        return None
    doc = docs.get(ev.doc_id)
    if doc is None:
        ev.verified, ev.match_score, ev.note = False, 0.0, "unknown document"
        return ev
    q = normalize(ev.quote)
    if len(q) < 3:
        ev.verified, ev.match_score, ev.note = False, 0.0, "quote too short to verify"
        return ev
    by_page = {p.number: p for p in doc.pages}
    cited = by_page.get(ev.page)
    best_page, best, span, supported = None, 0.0, "", False
    if cited is not None:
        best_page = cited.number
        best, span = _score(q, normalize(cited.text))
        supported = _quote_matches(q, span, best, cited.source)
    if not supported or best < 100.0:
        for p in doc.pages:
            if cited is not None and p.number == cited.number:
                continue
            sc, sp = _score(q, normalize(p.text))
            found = _quote_matches(q, sp, sc, p.source)
            better_score = sc > best + 2.0 or (sc == 100.0 and best < 100.0)
            if (found and not supported) or (found == supported and better_score):
                best_page, best, span, supported = p.number, sc, sp, found
    page = by_page.get(best_page) if best_page else None
    threshold = ACCEPT_OCR if page is not None and page.source == "ocr" else ACCEPT_TEXT
    ev.match_score = round(best, 1)
    ev.verified = supported
    if not supported and best >= threshold and not _numbers_match(q, span):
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


_NUMBER_CHARACTERS = "0123456789.,-−"
_NUM = re.compile(r"(?<![\d.,])[-−]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?!\d|[.,]\d)")


def numbers_in(text: str | None) -> list[float]:
    if not text:
        return []
    return [float(m.group().replace(",", "").replace("−", "-")) for m in _NUM.finditer(text)]


def number_supported(value: float, quote: str, tolerance: float = 0.005, *, allow_scaled: bool = True) -> bool:
    """True when `value` (or the same value in thousands, e.g. 65 vs 65,000) appears in the quote."""
    for n in numbers_in(quote):
        for cand in (n, n * 1000, n / 1000) if allow_scaled else (n,):
            if abs(cand - value) <= max(abs(value) * tolerance, 1e-9):
                return True
    return False


def handoff_if_low(confidence: float, threshold: float, reason: str, question: str) -> Handoff:
    if confidence < threshold:
        return Handoff(needs_human=True, reason=reason, question=question)
    return Handoff()
