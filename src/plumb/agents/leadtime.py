"""Lead-time forecast: P10 / P50 / P90 weeks for one piece of equipment.

Two inputs, both cited: the vendor's quoted lead time (from their bid, with its quote)
and public reference ranges for that equipment category (publisher, date, URL and a
verbatim sentence, in data/lead_time_refs.yaml). A quote is a promise, so it sets the
middle of the forecast; the published ranges set how long the tail is. If there is no
quote and no published source, the forecaster says so and asks a person.
"""

from __future__ import annotations

import math
import re
import statistics
from functools import lru_cache
from pathlib import Path

import yaml
from rapidfuzz import fuzz, process

from ..confidence import decide_handoff
from ..schemas import LeadTime, LeadTimeForecast, RefRange
from ..units import lead_time_basis, parse_weeks_all, quote_includes_delivery, split_transit

REFS_FILE = Path(__file__).parents[1] / "data" / "lead_time_refs.yaml"
Z10, Z25 = 1.2816, 0.6745
MIN_QUOTED_WEEKS = 1 / (24 * 7)
MAX_QUOTED_WEEKS = 520
_OPEN_ENDED_DURATION = re.compile(r"\b(?:at least|at most|up to|minimum(?: of)?|maximum(?: of)?|or longer|or more|or less)\b")

# most specific first: "15 kV metal-clad switchgear" must not land in low-voltage switchgear
_ALIASES: list[tuple[str, tuple[str, ...]]] = [
    ("mv_switchgear", ("medium voltage switchgear", "mv switchgear", "metal-clad", "metal clad", "15 kv", "5 kv", "13.8 kv", "mvs")),
    ("pad_mount_transformer", ("pad mount", "pad-mount", "padmount", "pad mounted", "pad-mounted")),
    ("power_transformer", ("power transformer", "gsu", "step-up transformer", "step up transformer", "mva transformer", "69 kv", "115 kv", "138 kv", "230 kv")),
    ("unit_substation_transformer", ("unit substation", "substation transformer", "unit sub", "kva transformer", "transformer")),
    ("lv_switchgear", ("low voltage switchgear", "low-voltage switchgear", "lv switchgear", "480 v switchgear", "swgr", "switchgear")),
    ("switchboard", ("switchboard", "swbd")),
    ("generator", ("generator", "genset", "gen set", "dg set", "diesel")),
    ("ups", ("ups", "uninterruptible")),
    ("chiller", ("chiller",)),
    ("busway", ("busway", "bus duct", "busduct", "bus way")),
    ("panelboard", ("panelboard", "panel board")),
    ("ats", ("transfer switch", "ats")),
    ("mcc", ("motor control center", "mcc")),
    ("crah", ("crah", "computer room air handler")),
    ("crac", ("crac", "computer room air conditioner")),
]


@lru_cache(maxsize=1)
def load_refs() -> dict:
    if not REFS_FILE.exists():
        return {"categories": {}}
    data = yaml.safe_load(REFS_FILE.read_text()) or {}
    data.setdefault("categories", {})
    return data


def resolve_category(text: str | None) -> str | None:
    if not text:
        return None
    cats = load_refs()["categories"]
    t = re.sub(r"[_\-]+", " ", text.lower()).strip()
    if t.replace(" ", "_") in cats:
        return t.replace(" ", "_")
    for key, words in _ALIASES:
        if any(re.search(rf"\b{re.escape(w)}\b", t) for w in words):
            return key
    if cats:
        best = process.extractOne(t, list(cats), scorer=fuzz.token_set_ratio)
        if best and best[1] >= 80:
            return best[0]
    return None


def reference_ranges(category: str | None) -> tuple[list[RefRange], str]:
    entry = load_refs()["categories"].get(category or "", {})
    out = []
    for r in entry.get("ranges", []) or []:
        src = r.get("source", {}) or {}
        out.append(
            RefRange(
                low_weeks=float(r["low_weeks"]), high_weeks=float(r["high_weeks"]), as_of=str(r.get("as_of") or src.get("published") or ""),
                publisher=src.get("publisher"), title=src.get("title"), url=src.get("url"), quote=src.get("quote"),
                verified=bool(src.get("verified", False)),
            )
        )
    return out, entry.get("status", "no_public_source" if not out else "ok")


def _usable_range(lo: float, hi: float) -> bool:
    return MIN_QUOTED_WEEKS <= lo <= hi <= MAX_QUOTED_WEEKS


def _as_lead_time(quoted) -> LeadTime | None:
    if quoted is None:
        return None
    if isinstance(quoted, LeadTime):
        return quoted if _usable_range(quoted.low_weeks, quoted.high_weeks) else None
    text = str(quoted).strip()
    manufacturing, _ = split_transit(text)
    if _OPEN_ENDED_DURATION.search(manufacturing):
        return None
    found = parse_weeks_all(manufacturing)
    if not found and re.fullmatch(r"[+-]?[\d.,]+(?:\s*(?:-|–|—|to)\s*[\d.,]+)?", text):
        found = parse_weeks_all(text + " weeks")
    if not found or not all(_usable_range(lo, hi) for lo, hi in found):
        return None
    return LeadTime(low_weeks=min(lo for lo, _ in found), high_weeks=max(hi for _, hi in found), basis=lead_time_basis(manufacturing),
                    text=text, options=len(found))


def lognormal_params(f: LeadTimeForecast) -> tuple[float, float, float]:
    """mu, and the log-spread below and above it, that reproduce the forecast's P10, P50 and P90.

    The two sides differ when published ranges stretch the slow tail: market delays make a late
    delivery more likely, not an early one."""
    mu = math.log(f.p50_weeks)
    lo = max((mu - math.log(f.p10_weeks)) / Z10, 0.02)
    hi = max((math.log(f.p90_weeks) - mu) / Z10, 0.02)
    return mu, lo, hi


def sample_weeks(rng, f: LeadTimeForecast, n: int):
    """n draws of the manufacturing lead time in weeks (a lognormal with a separate spread on each side of the median)."""
    import numpy as np

    mu, lo, hi = lognormal_params(f)
    z = rng.standard_normal(n)
    return np.exp(mu + z * np.where(z < 0, lo, hi))


def forecast_lead_time(item: str, category: str | None = None, quoted=None) -> LeadTimeForecast:
    """Forecast manufacturing lead time in weeks. `quoted` is the vendor's text (e.g. '36-40 weeks ARO') or a LeadTime."""
    cat = resolve_category(category) or resolve_category(item)
    refs, _ = reference_ranges(cat)
    q = _as_lead_time(quoted)
    basis: list[str] = []
    if quoted and q is None:
        basis.append(f"The quoted lead time is unreadable, open-ended or outside the supported range of 1 hour to {MAX_QUOTED_WEEKS} weeks.")
    valid_refs = [r for r in refs if _usable_range(r.low_weeks, r.high_weeks)]
    usable = [r for r in valid_refs if r.verified] or valid_refs

    ref_lo = ref_hi = None
    if usable:
        ref_lo = statistics.median(r.low_weeks for r in usable)
        ref_hi = statistics.median(r.high_weeks for r in usable)
        pubs = ", ".join(sorted({r.publisher for r in usable if r.publisher}))
        basis.append(f"Published ranges for {cat.replace('_', ' ')}: {ref_lo:g}-{ref_hi:g} weeks (median of {len(usable)} source(s): {pubs}).")

    several = bool(q and q.options > 1)
    wide = bool(q and q.high_weeks >= 4 * q.low_weeks)
    sigma_hi = None  # set when published ranges stretch the slow tail beyond the quote's
    if q:
        z = Z10 if several else Z25  # a spread of competing quotes is wider than one vendor's promise
        mu = (math.log(q.low_weeks) + math.log(q.high_weeks)) / 2
        sigma = (math.log(q.high_weeks) - math.log(q.low_weeks)) / (2 * z) if q.high_weeks > q.low_weeks else 0.10
        sigma = max(sigma, 0.06)
        if several:
            basis.append(f"'{q.text}' names {q.options} different lead times: until one is chosen, the whole span "
                         f"({q.low_weeks:g}-{q.high_weeks:g} weeks) is treated as P10-P90.")
        else:
            basis.append(f"Vendor quote '{q.text}' is treated as the middle half (P25-P75) of likely outcomes.")
        if split_transit(q.text)[1]:
            basis.append("The explicitly quoted shipping time is handled separately from manufacturing in delivery risk.")
        elif quote_includes_delivery(q.text):
            basis.append("The quote includes delivery. Its duration is used without separating transit time.")
        method = "vendor quote"
        if ref_hi is not None:
            p90_q = math.exp(mu + Z10 * sigma)
            if ref_hi > p90_q:
                p90 = (p90_q + ref_hi) / 2  # the market's long tail pulls the quote's tail out halfway
                sigma_hi = max(sigma, (math.log(p90) - mu) / Z10)
                basis.append(f"Published ranges run longer than the quote, so the P90 is moved halfway toward {ref_hi:g} weeks.")
                method = "vendor quote, tail widened by published ranges"
            if q.high_weeks < ref_lo:
                basis.append(f"The quote is shorter than every published range (from {ref_lo:g} weeks): get the ship date in writing.")
        conf = (0.8 if ref_hi is not None else 0.65) - (0.15 if several else 0.0)
        if wide:
            conf = min(conf, 0.6)
            basis.append("The quoted range spans at least four times its lower bound. Confirm the expected range with the vendor.")
    elif ref_lo is not None:
        mu = (math.log(ref_lo) + math.log(ref_hi)) / 2
        sigma = max((math.log(ref_hi) - math.log(ref_lo)) / (2 * Z10), 0.06)
        basis.append("No vendor quote: the published range is treated as P10-P90.")
        method = "published ranges only"
        conf = 0.6
    else:
        return LeadTimeForecast(
            item=item, category=cat or (category or "unknown"), quoted=None, p10_weeks=None, p50_weeks=None, p90_weeks=None,
            method="none", basis=basis + ["No usable vendor quote or published lead-time range for this category."], references=refs,
            confidence=0.0,
            handoff=decide_handoff(0.0, reason="Nothing to forecast from.", question=f"Ask the vendor for a written lead time for {item}."),
        )

    if refs and not any(r.verified for r in refs):
        conf -= 0.1
        basis.append("The published sources' quotes have not been re-checked against the live pages.")
    sigma_hi = sigma_hi or sigma
    percentiles = (math.exp(mu - Z10 * sigma), math.exp(mu), math.exp(mu + Z10 * sigma_hi))
    p10, p50, p90 = (round(value, 1) if value >= 1 else float(f"{value:.3g}") for value in percentiles)
    reason = "Several lead times are quoted and none is chosen yet." if several else "The quoted range is unusually wide." if wide else "Thin evidence for this forecast."
    question = f"Which of the quoted lead times applies to {item}?" if several else f"Ask the vendor to confirm the lead time for {item} in writing."
    return LeadTimeForecast(
        item=item, category=cat or (category or "unknown"), quoted=q, p10_weeks=p10, p50_weeks=p50, p90_weeks=p90,
        method=method, basis=basis, references=refs, confidence=round(conf, 3),
        handoff=decide_handoff(conf, verdict="NEEDS_REVIEW" if several or wide else None, reason=reason, question=question),
    )
