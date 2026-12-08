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
    return next(iter(parse_weeks_all(text)), None)


_UNIT = r"(weeks?|wks?|months?|mos?|(?:business\s+|working\s+|calendar\s+)?days?)\b"
_NUMBER = r"[+-]?(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+)"
_N = rf"({_NUMBER})"
_N0 = rf"(?<![\w./,+-]){_N}"  # exclude suffixes of identifiers, numbers and dates
_LEAD_PATTERNS = (
    (rf"{_N0}\s*-\s*{_N}\s*to\s*{_N}\s*-\s*{_N}\s*{_UNIT}", False),
    (rf"{_N0}\s*{_UNIT}\s*(?:-|to)\s*{_N}\s*{_UNIT}", True),
    (rf"{_N0}\s*(?:-|to)\s*{_N}\s*{_UNIT}", False),
    (rf"{_N0}\s*{_UNIT}", False),
)
_DURATION = rf"{_N}\s*(?:(?:-|to)\s*{_N}\s*)?{_UNIT}"
_EXTRA_TRANSIT = re.compile(
    rf"(?:\b(?:plus|and)\s+|\+\s*)(?P<added>{_DURATION})"
    r"(?:\s+(?:for|in))?\s+(?:in[- ]transit|transit|shipping|freight|transport)\b"
    rf"|\b(?:shipping|transit|freight|transport)(?:\s+time)?\s*:\s*(?P<labelled>{_DURATION})"
)
_DELIVERED_DURATION = re.compile(
    r"\b(?:(?:delivery|delivered) (?:to|at) (?:the )?(?:job\s*site|site)|includes? (?:shipping|transit))\b"
)


def _duration_text(text: str) -> str:
    return text.lower().translate(str.maketrans("–—−", "---"))


def _duration_weeks(number: str, unit: str) -> float:
    value = float(number.replace(",", ""))
    if unit.startswith("mo"):
        return round(value * 4.345, 1)
    if unit.startswith(("business", "working")):
        return value / 5
    if unit.endswith(("day", "days")):
        return value / 7
    return value


def split_transit(text: str) -> tuple[str, list[tuple[float, float]]]:
    """Separate explicitly additive shipping periods from the manufacturing quote."""
    text = _duration_text(text)
    ranges: list[tuple[float, float]] = []

    def extract(match: re.Match[str]) -> str:
        ranges.extend(parse_weeks_all(match["added"] or match["labelled"]))
        return " " * len(match[0])

    return _EXTRA_TRANSIT.sub(extract, text), ranges


def quote_includes_delivery(text: str) -> bool:
    return bool(_DELIVERED_DURATION.search(_duration_text(text)))


def parse_weeks_all(text: str | None) -> list[tuple[float, float]]:
    """Every lead time a text names, in weeks, in reading order.

    'bids: 30-32 to 52-56 wks after approval; 42 wks ARO' -> [(30.0, 56.0), (42.0, 42.0)].
    A spread of ranges ('A-B to C-D') counts as one span from the lowest to the highest figure.
    """
    if not text:
        return []
    t = _duration_text(text)
    found = []
    for pat, mixed_units in _LEAD_PATTERNS:
        for m in re.finditer(pat, t):
            if mixed_units:
                lo, lo_unit, hi, hi_unit = m.groups()
                vals = [_duration_weeks(lo, lo_unit), _duration_weeks(hi, hi_unit)]
            else:
                *nums, unit = m.groups()
                vals = [_duration_weeks(num, unit) for num in nums]
            if len(vals) == 4:
                # Either individual range may be reversed even if the two outer values look plausible.
                lo, hi = (min(vals), max(vals)) if vals[0] <= vals[1] and vals[2] <= vals[3] else (max(vals), min(vals))
            else:
                lo, hi = vals[0], vals[-1]
            found.append((m.start(), lo, hi))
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
