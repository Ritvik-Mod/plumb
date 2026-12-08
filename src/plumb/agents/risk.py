"""Delivery risk: will each long-lead item reach site before it is needed?

For every item on the equipment list, a Monte Carlo run (20,000 draws) adds up what is
still ahead of it: preparing and reviewing submittals (with a chance of being sent back),
manufacturing (the lead-time forecast) and shipping. The output is the chance of arriving
after the required-on-job date, the P10/P50/P90 arrival dates, the latest order date that
still gives an 80% chance of being on time, and the actions that would help.
"""

from __future__ import annotations

import csv
import hashlib
import math
import re
from collections.abc import Iterator, Sequence
from contextlib import closing
from datetime import date, datetime
from itertools import groupby
from pathlib import Path

import numpy as np

from ..confidence import decide_handoff
from ..config import settings
from ..llm import metered, warn
from ..schemas import DeliveryRiskReport, EquipmentItem, Evidence, LeadTimeForecast, RiskItem
from ..units import quote_includes_delivery, split_transit
from .common import as_paths
from .leadtime import MAX_QUOTED_WEEKS, _as_lead_time, forecast_lead_time, sample_weeks

N = 20_000
WEEK = 7.0

# submittal review assumptions, in weeks (triangular: low, most likely, high)
PREP = (2, 3, 5)  # vendor prepares the first submittal after the PO
RESUBMIT = (1, 2, 4)  # vendor revises a returned submittal
REVIEW = (1.5, 2, 3)  # engineer's review of one submission
SHIP = (0.5, 1, 2)
P_RETURN_FIRST = 0.30  # chance a first submission comes back Revise & Resubmit
P_RETURN_AGAIN = 0.20  # chance a resubmission comes back again
P_RETURN_PRECLEARED = 0.10  # product data already approved before award: fewer surprises in shop drawings

# ----------------------------------------------------------------------------- reading the equipment list

# A column claimed by one field cannot be claimed by another, so a field whose headers contain
# another field's words comes first: "Planned PO Date" before "PO Date", "Submittal Status Date"
# before "Submittal Status".
_HEADERS = {
    "tag": ("tag", "equipment tag", "equip tag", "item tag", "equipment id", "mark", "id"),
    "description": ("description", "desc", "equipment description", "equipment", "item"),
    "category": ("category", "equipment type", "type", "class"),
    "vendor": ("vendor", "supplier", "manufacturer", "awarded to"),
    "planned_order_date": ("planned po", "planned order", "order by", "target po"),
    "order_date": ("po date", "po issued", "order date", "ordered", "purchase order date"),
    "quoted_lead_time": ("quoted lead time", "lead time", "quoted weeks", "delivery period", "quoted delivery", "lead"),
    "submittal_date": ("submittal status date", "submittal date", "status date", "approval date", "date approved", "date returned", "date submitted"),
    "submittal_status": ("submittal status", "approval status", "drawing status", "submittal", "submittals", "status"),
    "required_on_job": ("required on job", "roj date", "roj", "required at site", "required on site", "need by", "need date",
                        "required date", "required by", "delivery required"),
    "activity": ("activity id", "activity", "schedule activity"),
}
_DATE_FIELDS = ("required_on_job", "order_date", "planned_order_date", "submittal_date")
_NO_DATE = {"", "tbd", "n/a", "na", "none", "-", "not ordered"}
_SLASH_DATE = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})")
_MIN_ORDINAL, _MAX_ORDINAL = date.min.toordinal(), date.max.toordinal()
_TAG_HEADER = re.compile(r"\b(?:" + "|".join(map(re.escape, _HEADERS["tag"])) + r")\b")


def _norm(h) -> str:
    return re.sub(r"[^a-z0-9 ]+", " ", str(h or "").lower()).strip()


def _map_headers(row: Sequence) -> dict[str, int]:
    """Assign exact aliases first, then match remaining fields to longer header text."""
    found: dict[str, int] = {}
    cells = [_norm(c) for c in row]
    for field, names in _HEADERS.items():
        exact = [(names.index(c), i) for i, c in enumerate(cells) if c in names and i not in found.values()]
        if exact:
            found[field] = min(exact)[1]
    for field, names in _HEADERS.items():
        if field in found:
            continue
        hits = [(not c.startswith(name + " "), priority, i) for priority, name in enumerate(names)
                for i, c in enumerate(cells) if c and i not in found.values() and re.search(rf"\b{re.escape(name)}\b", c)]
        if hits:
            found[field] = min(hits)[2]
    return found


def _slash_dates(value: str) -> dict[str, date]:
    match = _SLASH_DATE.fullmatch(value)
    if not match:
        return {}
    first, second, year = map(int, match.groups())
    dates = {}
    for order, month, day in (("mdy", first, second), ("dmy", second, first)):
        try:
            dates[order] = date(year, month, day)
        except ValueError:
            pass
    return dates


def _cell_date(v, slash_order: str | None = None) -> date | None:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = str(v or "").strip()
    if s.lower() in _NO_DATE:
        return None
    if _SLASH_DATE.fullmatch(s):
        dates = _slash_dates(s)
        if len(set(dates.values())) == 1:
            return next(iter(dates.values()))
        return dates.get(slash_order)
    try:
        d = date.fromisoformat(s)
    except ValueError:
        try:
            d = datetime.fromisoformat(s).date()
        except ValueError:
            d = None
    if d:
        return d
    for fmt in ("%Y/%m/%d", "%d-%b-%Y", "%b %d, %Y", "%d %b %Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    return None


def _rows(path: Path) -> Iterator[tuple[int, int, Sequence]]:
    """(sheet number, row number, cells) for a spreadsheet or CSV."""
    if path.suffix.lower() == ".csv":
        with path.open(newline="", encoding="utf-8-sig") as fh:
            for i, row in enumerate(csv.reader(fh), start=1):
                yield 1, i, row
        return
    import openpyxl

    with closing(openpyxl.load_workbook(path, data_only=True, read_only=True)) as wb:
        for n, ws in enumerate(wb.worksheets, start=1):
            for i, row in enumerate(ws.iter_rows(values_only=True), start=1):
                yield n, i, row


def _equipment_rows(rows) -> tuple[bool, list[tuple[int, Sequence, dict[str, int]]]]:
    cols = None
    data = []
    for _, rnum, cells in rows:
        candidate = _map_headers(cells) if any(_TAG_HEADER.search(_norm(c)) for c in cells if isinstance(c, str)) else {}
        if "tag" in candidate and "required_on_job" in candidate:
            cols = candidate
        elif cols is not None:
            data.append((rnum, cells, cols))
    return cols is not None, data


def _cell(cells, cols, key):
    col = cols.get(key)
    return cells[col] if col is not None and col < len(cells) else None


def _infer_date_order(rows) -> str | None:
    proposed = set()
    for _, cells, cols in rows:
        for field in _DATE_FIELDS:
            choices = _slash_dates(str(_cell(cells, cols, field) or "").strip())
            if len(choices) == 1:
                proposed.update(choices)
    return next(iter(proposed)) if len(proposed) == 1 else None


def load_equipment(path) -> list[EquipmentItem]:
    """Read an equipment / procurement log (xlsx or csv). Headers are matched by name, wherever the table starts."""
    path = Path(path)
    items: list[EquipmentItem] = []
    found_header = False
    for sheet, group in groupby(_rows(path), key=lambda row: row[0]):
        has_header, rows = _equipment_rows(group)
        found_header |= has_header
        date_order = _infer_date_order(rows)
        for rnum, cells, cols in rows:
            fields = {f: _cell(cells, cols, f) for f in cols}
            tag = _cell_text(fields.get("tag"))
            if tag is None:
                continue
            dates = {}
            for field in _DATE_FIELDS:
                value = fields.get(field)
                dates[field] = _cell_date(value, date_order)
                if dates[field] is None and (_cell_text(value) or "").lower() not in _NO_DATE:
                    warn(f"{path.name}, sheet {sheet}, row {rnum}: {field.replace('_', ' ')} is invalid or ambiguous. Use YYYY-MM-DD.")
            text = " | ".join(str(c) for c in cells if c not in (None, ""))
            items.append(
                EquipmentItem(
                    tag=tag, description=_cell_text(fields.get("description")) or "",
                    category=_cell_text(fields.get("category")), vendor=_cell_text(fields.get("vendor")),
                    quoted_lead_time=_cell_text(fields.get("quoted_lead_time")), submittal_status=_cell_text(fields.get("submittal_status")),
                    activity=_cell_text(fields.get("activity")), **dates,
                    source=Evidence(doc_id=path.stem, page=sheet, quote=text[:300], verified=True, match_score=100.0, locator=f"row {rnum}"),
                )
            )
    if not found_header:
        raise ValueError(f"{path.name}: no header row with an equipment tag and a required-on-job date was found.")
    return items


def _cell_text(value) -> str | None:
    return (str(value).strip() or None) if value is not None else None


# ----------------------------------------------------------------------------- simulation


def submittal_state(status: str | None) -> str:
    s = (status or "").lower()
    if re.search(r"\b(?:not (?:yet )?submitted|unsubmitted|awaiting (?:first )?submission|pending submission)\b", s):
        return "not_started"
    if re.search(r"revise|resubmit|r&r|rejected|returned", s):
        return "returned"
    if re.search(r"\b(?:not (?:yet )?(?:approved|released)|unapproved|awaiting approval|approval pending|pending approval|to be approved|released for review|pending release)\b", s):
        return "in_review"
    if re.search(r"\b(?:approved|released|no exceptions?|aan)\b", s):
        return "approved"
    if re.search(r"submitted|review|pending review", s):
        return "in_review"
    return "not_started"


def _rng(key: str) -> np.random.Generator:
    return np.random.default_rng(int(hashlib.sha256(key.encode()).hexdigest()[:12], 16))


def _tri(rng, lmh, n=N) -> np.ndarray:
    lo, mode, hi = lmh
    return rng.triangular(lo, mode, hi, n) * WEEK


def _left(rng, lmh, elapsed: float) -> np.ndarray:
    """Days still to run on a step that began `elapsed` days ago. A step already past its usual
    length is assumed to finish within one or two weeks, not instantly."""
    return np.maximum(_tri(rng, lmh) - elapsed, _tri(rng, (0.5, 1, 2)))


def _shipping_days(rng, quote: str) -> tuple[np.ndarray | None, str | None]:
    _, ranges = split_transit(quote)
    if ranges:
        if not all(0 <= lo <= hi <= MAX_QUOTED_WEEKS for lo, hi in ranges):
            return None, None
        days = np.zeros(N)
        for lo, hi in ranges:
            days += _tri(rng, (lo, (lo + hi) / 2, hi)) if lo < hi else lo * WEEK
        return days, "The forecast adds the shipping period stated separately in the quote."
    if quote_includes_delivery(quote):
        return np.zeros(N), "The quoted duration includes delivery to site or shipping."
    return _tri(rng, SHIP), None


def _submittal_days(rng, state: str, elapsed: float | None = None) -> tuple[np.ndarray, float]:
    """Days from now (or from the PO) until the submittal is approved, and the expected review cycles left.
    `elapsed`: days since the current step began (submitted, or returned), when the schedule gives it."""
    zero = np.zeros(N)
    if state == "approved":
        return zero, 0.0
    if state == "in_review":
        first = _left(rng, REVIEW, elapsed) if elapsed is not None else _tri(rng, (0.5, 1.5, 3))
        back = rng.random(N) < P_RETURN_FIRST
        return first + back * (_tri(rng, RESUBMIT) + _tri(rng, REVIEW)), 1 + P_RETURN_FIRST
    if state == "returned":
        again = rng.random(N) < P_RETURN_AGAIN
        once = (_left(rng, RESUBMIT, elapsed) if elapsed is not None else _tri(rng, RESUBMIT)) + _tri(rng, REVIEW)
        return once + again * (_tri(rng, RESUBMIT) + _tri(rng, REVIEW)), 1 + P_RETURN_AGAIN
    first = _tri(rng, PREP) + _tri(rng, REVIEW)
    if state == "pre_returned":  # pre-award review already found deviations: one more cycle is certain
        again = rng.random(N) < P_RETURN_AGAIN
        cycle = _tri(rng, RESUBMIT) + _tri(rng, REVIEW)
        return first + cycle + again * (_tri(rng, RESUBMIT) + _tri(rng, REVIEW)), 2 + P_RETURN_AGAIN
    p_back = P_RETURN_PRECLEARED if state == "pre_approved" else P_RETURN_FIRST
    back = rng.random(N) < p_back
    return first + back * (_tri(rng, RESUBMIT) + _tri(rng, REVIEW)), 1 + p_back


def simulate(item: EquipmentItem, as_of: date, forecast: LeadTimeForecast | None = None, state: str | None = None) -> RiskItem:
    """Arrival-date distribution for one item. `state` overrides the submittal status read from the item."""
    fc = forecast or forecast_lead_time(item.description or item.tag, item.category, item.quoted_lead_time)
    state = state or submittal_state(item.submittal_status)
    ordered = item.order_date is not None and item.order_date <= as_of
    future_order = item.order_date if item.order_date and not ordered else None
    start = item.order_date if ordered else max(as_of, item.planned_order_date or as_of, future_order or as_of)
    future_submittal = None
    if item.submittal_date and item.submittal_date > as_of and state in ("approved", "in_review", "returned"):
        future_submittal = item.submittal_date
        state = "not_started"
    lt = fc.quoted or _as_lead_time(item.quoted_lead_time)
    basis = lt.basis if lt else "unknown"
    drivers, actions = [], []

    base = dict(tag=item.tag, description=item.description, category=fc.category, vendor=item.vendor, ordered=ordered,
                order_date=item.order_date if ordered else None, required_on_job=item.required_on_job,
                submittal_status=item.submittal_status, forecast=fc)

    def unavailable(reason: str, question: str) -> RiskItem:
        return RiskItem(**base, review_cycles_expected=0, arrival_p10=None, arrival_p50=None, arrival_p90=None, p_late=None,
                        float_days_p50=None, order_by_p80=None, drivers=[reason], actions=[question], risk_score=0.5,
                        confidence=0.0, handoff=decide_handoff(0.0, verdict="NEEDS_REVIEW", reason=reason, question=question))

    if not item.required_on_job:
        return unavailable("The required-on-job date is missing or ambiguous.", f"What is the required-on-job date for {item.tag}?")
    pcts = (fc.p10_weeks, fc.p50_weeks, fc.p90_weeks)
    if any(weeks is None or not math.isfinite(weeks) or weeks <= 0 for weeks in pcts) or not pcts[0] <= pcts[1] <= pcts[2]:
        return unavailable("No usable manufacturing lead time was found.", f"What is the confirmed lead time for {item.tag}?")

    sub_date = item.submittal_date if item.submittal_date and item.submittal_date <= as_of else None
    rng = _rng(f"{item.tag}|{item.vendor}|{start}|{fc.p50_weeks}|{state}|{sub_date}")
    mfg = sample_weeks(rng, fc, N) * WEEK
    ship, shipping_note = _shipping_days(rng, lt.text if lt else "")
    if ship is None:
        return unavailable("The shipping range in the quote is invalid.", f"What is the shipping period for {item.tag}?")
    subm, cycles = _submittal_days(rng, state, (as_of - sub_date).days if sub_date and state in ("in_review", "returned") else None)
    if state == "approved" and sub_date:
        # approved on a known date: the factory clock started then (or at the PO, if that came later)
        approval = np.full(N, float(max((sub_date - start).days, 0)))
    else:
        # still ahead (or approved on an unknown date, read as today: the latest it could have been)
        approval = np.array([(max(start, as_of) - start).days], dtype=float) + subm  # days after `start`
    if basis == "aro":
        # the clock starts at the order, but the factory cannot ship long before drawings are approved
        duration = np.maximum(mfg, approval + 0.25 * mfg) + ship
    else:
        duration = approval + mfg + ship
    arrivals = start.toordinal() + duration
    overdue = False
    if ordered:
        # the item has not arrived yet, so outcomes that land before today did not happen
        pending = arrivals > as_of.toordinal()
        if pending.mean() >= 0.02:
            arrivals = arrivals[pending]
        else:  # by every forecast it should have shipped already
            overdue = True
            arrivals = as_of.toordinal() + _tri(rng, (0.5, 2, 6))
    roj = item.required_on_job.toordinal()
    arrival_days = np.rint(arrivals)
    p_late = float(np.mean(arrival_days > roj))
    quantiles = np.rint(np.percentile(arrival_days, [10, 50, 90]))
    if not all(_MIN_ORDINAL <= days <= _MAX_ORDINAL for days in quantiles):
        return unavailable("The inputs put the modeled arrival outside the supported calendar.",
                           f"Can you confirm the order date and lead-time range for {item.tag}?")
    p10, p50, p90 = (date.fromordinal(int(x)) for x in quantiles)
    float_days = roj - p50.toordinal()
    last_order = None if ordered else math.floor(roj + 0.5 - np.percentile(duration, 80))
    order_by = date.fromordinal(last_order) if last_order is not None and _MIN_ORDINAL <= last_order <= _MAX_ORDINAL else None

    # what drives the date, in plain words
    drivers.append(f"Ordered {item.order_date.isoformat()}." if ordered else f"Not ordered; simulated as ordered on {start.isoformat()}.")
    if future_order:
        drivers.append(f"The tracker gives {future_order.isoformat()} as the actual PO date, after the review date. It is treated as a future date.")
    if future_submittal:
        drivers.append(f"The submittal milestone is dated {future_submittal.isoformat()}, after the review date. It is treated as pending.")
    if lt:
        drivers.append(f"Quoted lead time {lt.text or f'{lt.low_weeks:g}-{lt.high_weeks:g} weeks'}; forecast P50 {fc.p50_weeks:g} / P90 {fc.p90_weeks:g} weeks.")
    else:
        drivers.append(f"No quoted lead time; published ranges give P50 {fc.p50_weeks:g} / P90 {fc.p90_weeks:g} weeks.")
    if shipping_note:
        drivers.append(shipping_note)
    several = bool(lt and lt.options > 1)
    if several:
        drivers.append(f"{lt.options} different lead times are quoted (no award yet), so the forecast spans {lt.low_weeks:g}-{lt.high_weeks:g} weeks.")
    if basis != "aro" and state != "approved":
        drivers.append("Lead time runs from submittal approval, so review time adds directly to delivery." if basis == "after_approval"
                       else "Lead-time basis unknown; assumed to run from submittal approval (the cautious reading).")
    no_approval_date = state == "approved" and not sub_date and basis != "aro" and ordered
    if state == "approved" and sub_date:
        drivers.append(f"Submittal approved {sub_date.isoformat()}" + (": the quoted lead time runs from then." if basis != "aro" else "."))
    elif no_approval_date:
        drivers.append("Submittal approved, but the schedule gives no approval date: assumed approved today, the latest it could have been.")
    if state == "in_review" and sub_date:
        weeks_in = (as_of - sub_date).days / WEEK
        drivers.append(f"Under review since {sub_date.isoformat()}" + (f" ({weeks_in:.0f} weeks; a review usually takes 2-3)." if weeks_in > 3 else "."))
    if overdue:
        drivers.append("By the forecast it should already have shipped: either it has (and the schedule is out of date) or it is running late.")
    if state == "returned":
        drivers.append(f"Submittal was returned for revision{' on ' + sub_date.isoformat() if sub_date else ''}: at least one more review cycle.")
    elif state == "not_started":
        drivers.append("Submittal not started: preparation plus review still ahead.")
    elif state == "pre_approved":
        drivers.append("Product data was approved before award; shop drawings still need one review after the PO.")
    elif state == "pre_returned":
        drivers.append("The pre-award submittal was returned with deviations: expect at least two review cycles after the PO.")

    if not ordered and order_by:
        if order_by < as_of:
            actions.append(f"The order-by date for 80% on-time ({order_by.isoformat()}) has passed: place the PO now and ask for an expedited production slot.")
        else:
            actions.append(f"Place the PO by {order_by.isoformat()} to keep an 80% chance of on-time delivery.")
    if state == "returned":
        actions.append("Resubmit within a week and ask the engineer for an expedited (5 working day) review.")
    if state == "in_review" and sub_date and (as_of - sub_date).days > 21:
        actions.append(f"Ask the engineer for the review comments on {item.tag}: the review is past its usual length.")
    if no_approval_date:
        actions.append(f"Add the approval date for {item.tag}: the forecast assumes approval today, which may overstate the risk.")
    if overdue:
        actions.append(f"Ask {item.vendor or 'the vendor'} whether {item.tag} has shipped, and for a firm ship date if not.")
    if several:
        actions.append(f"Put the awarded vendor's lead time on the schedule once {item.tag} is ordered.")
    if state in ("not_started", "pre_approved", "pre_returned") and basis != "aro":
        actions.append("Ask the vendor to submit drawings within 2 weeks of PO; schedule the review in advance.")
    if p_late >= 0.2:
        actions.append(f"Ask {item.vendor or 'the vendor'} for a written ship date and a reserved production slot; plan a fallback (temporary equipment, resequencing).")
    if basis == "unknown":
        actions.append("Confirm whether the quoted lead time runs from order or from submittal approval.")
    if future_order or future_submittal:
        actions.append("Confirm whether future dates are planning dates or update the tracker with the actual dates.")

    conf = fc.confidence * (1.0 if lt else 0.85) * (0.9 if no_approval_date else 1.0)
    if overdue:
        conf = min(conf, 0.5)
    reason, question = "Forecast rests on thin evidence.", f"Confirm the lead time and need date for {item.tag}."
    needs_review = bool(future_order or future_submittal or overdue or several or no_approval_date or (lt and basis == "unknown")
                        or fc.handoff.needs_human)
    if future_order or future_submittal:
        conf = min(conf, 0.6)
        reason, question = "The tracker records an actual milestone after the review date.", f"Which PO or submittal dates for {item.tag} are actual?"
    elif overdue:
        reason, question = "The item is past every forecast arrival date.", f"Has {item.tag} shipped? If not, what is the vendor's ship date?"
    elif several:
        reason, question = "Several lead times are quoted and the award will decide which applies.", f"Which lead time applies to {item.tag}?"
    elif no_approval_date:
        reason, question = "The approval date is missing, so the forecast assumes approval today.", f"When was {item.tag}'s submittal approved?"
    elif lt and basis == "unknown":
        reason, question = "The vendor quote does not state when the lead time begins.", f"Does lead time for {item.tag} start at order or approval?"
    elif fc.handoff.needs_human:
        reason = fc.handoff.reason or reason
        question = fc.handoff.question or question
    return RiskItem(
        **base, review_cycles_expected=round(cycles, 2), arrival_p10=p10, arrival_p50=p50, arrival_p90=p90,
        p_late=round(p_late, 3), float_days_p50=int(float_days), order_by_p80=order_by, drivers=drivers, actions=actions,
        risk_score=round(p_late, 3), confidence=round(conf, 3),
        handoff=decide_handoff(conf, verdict="NEEDS_REVIEW" if needs_review else None, reason=reason, question=question),
    )


def assess_delivery_risk(schedule=None, as_of: str | date | None = None, items: list[EquipmentItem] | None = None) -> DeliveryRiskReport:
    """Score every long-lead item on an equipment list (xlsx/csv) for late delivery."""
    with metered("assess_delivery_risk") as meter:
        day = _cell_date(as_of) if as_of is not None else settings().today
        if day is None:
            raise ValueError("The review date is invalid or ambiguous. Use YYYY-MM-DD.")
        eq = list(items or [])
        for p in as_paths(schedule):
            if p.suffix.lower() in (".xlsx", ".xlsm", ".csv"):
                try:
                    eq += load_equipment(p)
                except ValueError as e:
                    meter.warnings.append(str(e))
        if not eq:
            raise ValueError("No equipment rows found. Give an equipment list (xlsx or csv) with tag and required-on-job columns.")
        scored = sorted((simulate(i, day) for i in eq), key=lambda r: -(r.risk_score or 0))
        summary = []
        for r in scored:
            if r.p_late is None:
                summary.append(f"{r.tag}: cannot forecast ({r.drivers[0]})")
            elif r.p_late >= 0.2 or (r.float_days_p50 is not None and r.float_days_p50 < 14):
                summary.append(f"{r.tag}: {r.p_late:.0%} chance of arriving after {r.required_on_job} (P50 {r.arrival_p50}, P90 {r.arrival_p90}).")
        if not summary:
            summary.append("No item has more than a 20% chance of arriving late.")
        return DeliveryRiskReport(as_of=day, items=scored, summary=summary, meta=meter.to_meta(settings()))
