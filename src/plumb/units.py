"""Deterministic parsing and comparison of engineering quantities ("65 kA", "65,000 A", "480Y/277 V").

The model reads documents; this module does the arithmetic. A spec asking for
">= 65,000 rms symmetrical amperes" and a datasheet stating "50 kA" are compared here,
not by the model.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# unit alias -> (canonical unit, multiplier to canonical)
_UNITS: dict[str, tuple[str, float]] = {
    "a": ("A", 1), "amp": ("A", 1), "amps": ("A", 1), "ampere": ("A", 1), "amperes": ("A", 1),
    "ka": ("A", 1e3), "kaic": ("A", 1e3), "kair": ("A", 1e3), "ka rms": ("A", 1e3),
    "v": ("V", 1), "vac": ("V", 1), "volt": ("V", 1), "volts": ("V", 1), "kv": ("V", 1e3),
    "va": ("VA", 1), "kva": ("VA", 1e3), "mva": ("VA", 1e6),
    "w": ("W", 1), "kw": ("W", 1e3), "mw": ("W", 1e6),
    "%": ("%", 1), "percent": ("%", 1), "pct": ("%", 1),
    "year": ("yr", 1), "years": ("yr", 1), "yr": ("yr", 1), "yrs": ("yr", 1),
    "month": ("yr", 1 / 12), "months": ("yr", 1 / 12), "mo": ("yr", 1 / 12),
    "week": ("wk", 1), "weeks": ("wk", 1), "wk": ("wk", 1), "wks": ("wk", 1),
    "day": ("day", 1), "days": ("day", 1),
    "mm": ("mm", 1), "in": ("mm", 25.4), "inch": ("mm", 25.4), "inches": ("mm", 25.4),
    "hz": ("Hz", 1), "ton": ("ton", 1), "tons": ("ton", 1),
    "gauge": ("gauge", 1), "awg": ("gauge", 1),
}

_QTY = re.compile(
    r"(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s*(?P<y>[yY]/\d+)?\s*"
    r"(?:rms\s+)?(?:symmetrical\s+)?(?P<unit>kaic|kair|ka|kva|mva|kw|mw|kv|vac|volts?|amperes?|amps?|a|v|va|w|%|percent|pct|years?|yrs?|yr|months?|mo|weeks?|wks?|wk|days?|mm|inch(?:es)?|in|hz|tons?)(?!\w)",
    re.I,
)


@dataclass
class Quantity:
    value: float  # in canonical units
    unit: str
    raw: str


def parse_quantities(text: str | None) -> list[Quantity]:
    if not text:
        return []
    out = []
    for m in _QTY.finditer(text):
        num = float(m.group("num").replace(",", ""))
        unit = m.group("unit").lower()
        canon, mult = _UNITS.get(unit, (unit, 1.0))
        out.append(Quantity(num * mult, canon, m.group(0)))
    return out


def parse_quantity(text: str | None, want_unit: str | None = None) -> Quantity | None:
    qs = parse_quantities(text)
    if want_unit:
        canon = _UNITS.get(want_unit.lower(), (want_unit, 1))[0]
        qs = [q for q in qs if q.unit == canon]
    return qs[0] if qs else None


def canonical_unit(unit: str | None) -> str | None:
    if not unit:
        return None
    return _UNITS.get(unit.lower().strip(), (unit, 1))[0]


def to_canonical(value: str | float | None, unit: str | None) -> Quantity | None:
    """Build a quantity from a separate value and unit, e.g. ("65,000", "A") or ("65", "kA")."""
    if value is None:
        return None
    if isinstance(value, str):
        q = parse_quantity(f"{value} {unit or ''}")
        if q:
            return q
        nums = re.findall(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?", value)
        if not nums:
            return None
        value = float(nums[0].replace(",", ""))
    canon, mult = _UNITS.get((unit or "").lower().strip(), (unit or "", 1.0))
    return Quantity(float(value) * mult, canon, f"{value} {unit or ''}".strip())


def compare(required: Quantity, offered: Quantity, operator: str) -> bool | None:
    """Return True/False when comparable, None when units differ."""
    if required.unit != offered.unit:
        return None
    tol = max(abs(required.value) * 1e-6, 1e-9)
    if operator == ">=":
        return offered.value + tol >= required.value
    if operator == "<=":
        return offered.value - tol <= required.value
    if operator == "==":
        return abs(offered.value - required.value) <= max(abs(required.value) * 0.005, tol)
    return None


def parse_weeks(text: str | None) -> tuple[float, float] | None:
    """'36-40 weeks', '42 weeks ARO', '9-10 months', '30 to 32 wks' -> (low, high) in weeks."""
    if not text:
        return None
    t = text.lower().replace("–", "-").replace("—", "-")
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:-|to)\s*(\d+(?:\.\d+)?)\s*(weeks?|wks?|months?|mos?)", t)
    if m:
        lo, hi, u = float(m.group(1)), float(m.group(2)), m.group(3)
    else:
        m = re.search(r"(\d+(?:\.\d+)?)\s*(weeks?|wks?|months?|mos?)", t)
        if not m:
            return None
        lo = hi = float(m.group(1))
        u = m.group(2)
    if u.startswith("mo"):
        lo, hi = lo * 4.345, hi * 4.345
    return (round(lo, 1), round(hi, 1))


_UNIT = r"(weeks?|wks?|months?|mos?)\b"
_N0 = r"(?<![\w./-])(\d+(?:\.\d+)?)"  # not part of an identifier such as BP-26-01
_N = r"(\d+(?:\.\d+)?)"
_LEAD_PATTERNS = (
    rf"{_N0}\s*-\s*{_N}\s*to\s*{_N}\s*-\s*{_N}\s*{_UNIT}",  # a spread of ranges: '30-32 to 52-56 wks'
    rf"{_N0}\s*(?:-|to)\s*{_N}\s*{_UNIT}",
    rf"{_N0}\s*{_UNIT}",
)


def parse_weeks_all(text: str | None) -> list[tuple[float, float]]:
    """Every lead time a text names, in weeks, in reading order.

    'bids: 30-32 to 52-56 wks after approval; 42 wks ARO' -> [(30.0, 56.0), (42.0, 42.0)].
    A spread of ranges ('A-B to C-D') counts as one span from the lowest to the highest figure.
    """
    if not text:
        return []
    t = text.lower().replace("–", "-").replace("—", "-")
    found = []
    for pat in _LEAD_PATTERNS:
        for m in re.finditer(pat, t):
            *nums, unit = m.groups()
            k = 4.345 if unit.startswith("mo") else 1.0
            vals = [float(x) * k for x in nums]
            found.append((m.start(), round(min(vals), 1), round(max(vals), 1)))
        t = re.sub(pat, lambda m: " " * len(m.group(0)), t)  # blank it so shorter patterns do not re-read it
    out: list[tuple[float, float]] = []
    for _, lo, hi in sorted(found):
        if (lo, hi) not in out:
            out.append((lo, hi))
    return out


def lead_time_basis(text: str | None) -> str:
    """When the lead-time clock starts. A text naming both the order and approval reads as
    'after_approval', the later start, so an ambiguous quote is never read optimistically."""
    t = (text or "").lower()
    if re.search(r"approv|released? (?:for|to) (?:manufactur|production|fabricat)|return of", t):
        return "after_approval"
    if re.search(r"\baro\b|receipt of (?:the )?(?:purchase )?order|after (?:the )?order|from (?:the )?(?:po|order)\b", t):
        return "aro"
    return "unknown"
