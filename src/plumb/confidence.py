"""Confidence from signals that code can check, never from the model rating itself.

Every answer Plumb gives rests on quotes from the documents. The score asks:
were those quotes found where the model said, do the numbers in the answer appear
in them, did deterministic code or the model make the call, did the evidence come
from a scanned page, and did a second independent read agree? `plumb bench` fits a
calibration on hand-labelled answers so that 0.8 means "right about 8 times in 10".
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .config import settings
from .schemas import Handoff

CALIBRATION_FILE = Path(__file__).parent / "data" / "calibration.json"

# Starting points before penalties: code-made calls are the most reliable,
# model judgments less so, and "nothing found" can be a missed passage.
BASE = {"rule": 0.95, "llm": 0.82, "none": 0.75}
CRITICAL_BAR = 0.80  # handoff bar for ratings, materials, listings and safety features


@dataclass
class Signals:
    method: str = "llm"  # "rule": code decided; "llm": model judgment; "none": no evidence found
    evidence_verified: bool = False  # every quote the answer rests on was found in its document
    match_score: float = 0.0  # weakest quote alignment, 0-100
    from_ocr: bool = False  # evidence came from a scanned page read by the model
    value_checked: bool | None = None  # numbers in the answer appear in its quote (None: no numbers)
    passes_agree: bool | None = None  # a second independent read gave the same answer (None: not run)


def raw_confidence(s: Signals) -> float:
    c = BASE.get(s.method, 0.7)
    if s.method != "none":
        if not s.evidence_verified:
            c = min(c, 0.35)
        elif s.match_score < 97:
            c -= 0.04
    if s.from_ocr:
        c -= 0.07
    if s.value_checked is False:
        c = min(c, 0.40)
    if s.passes_agree is False:
        c = min(c, 0.50)
    elif s.passes_agree is True:
        c += 0.03
    return round(max(0.01, min(c, 0.99)), 3)


@lru_cache(maxsize=1)
def _calibration() -> dict | None:
    if CALIBRATION_FILE.exists():
        return json.loads(CALIBRATION_FILE.read_text())
    return None


def calibrate(raw: float) -> float:
    """Platt scaling fitted by `plumb bench --fit`; the identity until a fit exists."""
    p = _calibration()
    if not p:
        return raw
    raw = min(max(raw, 1e-4), 1 - 1e-4)
    z = p["a"] * math.log(raw / (1 - raw)) + p["b"]
    return 1 / (1 + math.exp(-z))


def confidence(s: Signals) -> float:
    return round(calibrate(raw_confidence(s)), 3)


def weakest(values, default: float = 0.9) -> float:
    """A conclusion that needs all of its parts to hold is only as sure as its weakest part."""
    vals = [v for v in values if v is not None]
    return round(min(vals), 3) if vals else default


def decide_handoff(
    confidence: float,
    *,
    verdict: str | None = None,
    critical: bool = False,
    reason: str = "",
    question: str = "",
) -> Handoff:
    """Decide whether a person must check this answer before anyone relies on it."""
    if verdict == "NEEDS_REVIEW":
        return Handoff(needs_human=True, reason=reason or "The documents do not settle this.", question=question)
    threshold = settings().handoff_threshold
    bar = handoff_bar(threshold, critical=critical, verdict=verdict)
    if confidence < bar:
        why = f"Confidence {confidence:.2f} is below {bar:.2f}" + (", the bar for a critical requirement." if bar > threshold else ".")
        return Handoff(needs_human=True, reason=reason or why, question=question)
    return Handoff()


def handoff_bar(threshold: float, *, critical: bool, verdict: str | None) -> float:
    """The confidence an answer must reach to go out without a person checking it.

    `threshold` is the general bar (PLUMB_HANDOFF_THRESHOLD, 0.70 by default). `critical` marks
    ratings, conductor material, listings, safety features, breaker type and warranty length.
    `verdict` is COMPLIES, DEVIATES or MISSING for submittal checks, None for other answers.
    """
    # A wrong call on a rating, material or listing reaches the factory or rejects a good submittal,
    # so critical items need 0.80: rule calls (0.91+) and clean model reads (0.82+) pass, while
    # "nothing found" (0.75), scanned pages and loose quote matches go to a person.
    if critical:
        return max(threshold, CRITICAL_BAR)
    return threshold
