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
import re
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np

from ..confidence import decide_handoff
from ..config import settings
from ..llm import metered
from ..schemas import DeliveryRiskReport, EquipmentItem, Evidence, LeadTimeForecast, RiskItem
from .common import as_paths, parse_date
from .leadtime import _as_lead_time, forecast_lead_time, lognormal_params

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

_HEADERS = {
    "tag": ("tag", "equipment tag", "equip tag", "item tag", "equipment id", "mark", "id"),
    "description": ("description", "desc", "equipment description", "equipment", "item"),
    "category": ("category", "equipment type", "type", "class"),
    "vendor": ("vendor", "supplier", "manufacturer", "awarded to"),
    "order_date": ("po date", "po issued", "order date", "ordered", "purchase order date", "po_date"),
    "planned_order_date": ("planned po", "planned order", "order by", "target po", "planned po date"),
    "quoted_lead_time": ("quoted lead time", "lead time", "quoted weeks", "lead"),
    "submittal_status": ("submittal status", "submittal", "submittals", "status"),
    "required_on_job": ("required on job", "roj", "need by", "required on site", "required date", "delivery required"),
    "activity": ("activity id", "activity", "schedule activity"),
}


def _norm(h) -> str:
    return re.sub(r"[^a-z0-9 ]+", " ", str(h or "").lower()).strip()


def _map_headers(row: list) -> dict[str, int]:
    found: dict[str, int] = {}
    cells = [_norm(c) for c in row]
    for field, names in _HEADERS.items():
        for name in names:  # earlier names are more specific
            idx = next((i for i, c in enumerate(cells) if c and (c == name or c.startswith(name + " ") or name in c)), None)
            if idx is not None and idx not in found.values():
                found[field] = idx
                break
    return found


def _cell_date(v) -> date | None:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = str(v or "").strip()
    if not s or s.lower() in ("tbd", "n/a", "na", "none", "-", "not ordered"):
        return None
    d = parse_date(s)
    if d:
        return d
    for fmt in ("%m/%d/%Y", "%d/%m/%Y", "%d-%b-%Y", "%b %d, %Y", "%d %b %Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    return None


def _rows(path: Path) -> list[tuple[int, int, list]]:
    """(sheet number, row number, cells) for a spreadsheet or CSV."""
    if path.suffix.lower() == ".csv":
        with path.open(newline="", encoding="utf-8-sig") as fh:
            return [(1, i, row) for i, row in enumerate(csv.reader(fh), start=1)]
    import openpyxl

    wb = openpyxl.load_workbook(path, data_only=True)
    out = []
    for n, ws in enumerate(wb.worksheets, start=1):
        for row in ws.iter_rows():
            out.append((n, row[0].row, [c.value for c in row]))
    return out


def load_equipment(path) -> list[EquipmentItem]:
    """Read an equipment / procurement log (xlsx or csv). Headers are matched by name, wherever the table starts."""
    path = Path(path)
    rows = _rows(path)
    items: list[EquipmentItem] = []
    cols: dict[str, int] | None = None
    sheet_of_header = None
    for sheet, rnum, cells in rows:
        if cols is None or sheet != sheet_of_header:
            m = _map_headers(cells)
            if "tag" in m and "required_on_job" in m and len(m) >= 3:
                cols, sheet_of_header = m, sheet
            continue
        get = lambda f: cells[cols[f]] if f in cols and cols[f] < len(cells) else None  # noqa: E731
        tag = str(get("tag") or "").strip()
        if not tag:
            continue
        text = " | ".join(str(c) for c in cells if c not in (None, ""))
        items.append(
            EquipmentItem(
                tag=tag,
                description=str(get("description") or "").strip(),
                category=(str(get("category")).strip() if get("category") else None),
                vendor=(str(get("vendor")).strip() if get("vendor") else None),
                order_date=_cell_date(get("order_date")),
                planned_order_date=_cell_date(get("planned_order_date")),
                quoted_lead_time=(str(get("quoted_lead_time")).strip() if get("quoted_lead_time") not in (None, "") else None),
                submittal_status=(str(get("submittal_status")).strip() if get("submittal_status") else None),
                required_on_job=_cell_date(get("required_on_job")),
                activity=(str(get("activity")).strip() if get("activity") else None),
                source=Evidence(doc_id=path.stem, page=sheet, quote=text[:300], verified=True, match_score=100.0, locator=f"row {rnum}"),
            )
        )
    if cols is None:
        raise ValueError(f"{path.name}: no header row with an equipment tag and a required-on-job date was found.")
    return items


# ----------------------------------------------------------------------------- simulation


def submittal_state(status: str | None) -> str:
    s = (status or "").lower()
    if re.search(r"revise|resubmit|r&r|rejected|returned", s):
        return "returned"
    if re.search(r"approved|released|no exception|aan", s):
        return "approved"
    if re.search(r"submitted|review|pending review", s):
        return "in_review"
    return "not_started"


def _rng(key: str) -> np.random.Generator:
    return np.random.default_rng(int(hashlib.sha256(key.encode()).hexdigest()[:12], 16))


def _tri(rng, lmh, n=N) -> np.ndarray:
    lo, mode, hi = lmh
    return rng.triangular(lo, mode, hi, n) * WEEK


def _submittal_days(rng, state: str) -> tuple[np.ndarray, float]:
    """Days from now (or from the PO) until the submittal is approved, and the expected review cycles left."""
    zero = np.zeros(N)
    if state == "approved":
        return zero, 0.0
    if state == "in_review":
        first = _tri(rng, (0.5, 1.5, 3))
        back = rng.random(N) < P_RETURN_FIRST
        return first + back * (_tri(rng, RESUBMIT) + _tri(rng, REVIEW)), 1 + P_RETURN_FIRST
    if state == "returned":
        again = rng.random(N) < P_RETURN_AGAIN
        once = _tri(rng, RESUBMIT) + _tri(rng, REVIEW)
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
    start = item.order_date if ordered else max(as_of, item.planned_order_date or as_of)
    lt = fc.quoted or _as_lead_time(item.quoted_lead_time)
    basis = lt.basis if lt else "unknown"
    drivers, actions = [], []

    base = dict(tag=item.tag, description=item.description, category=fc.category, vendor=item.vendor, ordered=ordered,
                order_date=item.order_date if ordered else None, required_on_job=item.required_on_job,
                submittal_status=item.submittal_status, forecast=fc)
    if fc.p50_weeks is None or item.required_on_job is None:
        missing = "a lead time" if fc.p50_weeks is None else "a required-on-job date"
        return RiskItem(**base, review_cycles_expected=0, arrival_p10=None, arrival_p50=None, arrival_p90=None, p_late=None,
                        float_days_p50=None, order_by_p80=None, drivers=[f"No {missing}, so arrival cannot be forecast."],
                        actions=[f"Get {missing} for {item.tag}."], risk_score=0.5, confidence=0.0,
                        handoff=decide_handoff(0.0, reason=f"Missing {missing}.", question=f"What is {missing} for {item.tag}?"))

    rng = _rng(f"{item.tag}|{item.vendor}|{start}|{fc.p50_weeks}|{state}")
    mu, sigma = lognormal_params(fc)
    mfg = rng.lognormal(mu, sigma, N) * WEEK
    ship = _tri(rng, SHIP)
    subm, cycles = _submittal_days(rng, state)
    sub_start = max(start, as_of)
    approval = np.array([(sub_start - start).days], dtype=float) + subm  # days after `start`
    if basis == "aro":
        # the clock starts at the order, but the factory cannot ship long before drawings are approved
        duration = np.maximum(mfg, approval + 0.25 * mfg) + ship
    else:
        duration = approval + mfg + ship
    arrivals = np.array([start.toordinal()]) + duration
    roj = item.required_on_job.toordinal()
    p_late = float(np.mean(arrivals > roj))
    p10, p50, p90 = (date.fromordinal(int(round(x))) for x in np.percentile(arrivals, [10, 50, 90]))
    float_days = roj - p50.toordinal()
    order_by = None if ordered else date.fromordinal(int(roj - np.percentile(duration, 80)))

    # what drives the date, in plain words
    drivers.append(f"Ordered {item.order_date.isoformat()}." if ordered else f"Not ordered; simulated as ordered on {start.isoformat()}.")
    if lt:
        drivers.append(f"Quoted lead time {lt.text or f'{lt.low_weeks:g}-{lt.high_weeks:g} weeks'}; forecast P50 {fc.p50_weeks:g} / P90 {fc.p90_weeks:g} weeks.")
    else:
        drivers.append(f"No quoted lead time; published ranges give P50 {fc.p50_weeks:g} / P90 {fc.p90_weeks:g} weeks.")
    if basis != "aro" and state != "approved":
        drivers.append("Lead time runs from submittal approval, so review time adds directly to delivery." if basis == "after_approval"
                       else "Lead-time basis unknown; assumed to run from submittal approval (the cautious reading).")
    if state == "returned":
        drivers.append("Submittal was returned for revision: at least one more review cycle.")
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
    if state in ("not_started", "pre_approved", "pre_returned") and basis != "aro":
        actions.append("Ask the vendor to submit drawings within 2 weeks of PO; schedule the review in advance.")
    if p_late >= 0.2:
        actions.append(f"Ask {item.vendor or 'the vendor'} for a written ship date and a reserved production slot; plan a fallback (temporary equipment, resequencing).")
    if basis == "unknown":
        actions.append("Confirm whether the quoted lead time runs from order or from submittal approval.")

    conf = fc.confidence * (1.0 if lt else 0.85)
    return RiskItem(
        **base, review_cycles_expected=round(cycles, 2), arrival_p10=p10, arrival_p50=p50, arrival_p90=p90,
        p_late=round(p_late, 3), float_days_p50=int(float_days), order_by_p80=order_by, drivers=drivers, actions=actions,
        risk_score=round(p_late, 3), confidence=round(conf, 3),
        handoff=decide_handoff(conf, reason="Forecast rests on thin evidence.", question=f"Confirm the lead time and need date for {item.tag}."),
    )


def assess_delivery_risk(schedule=None, as_of: str | date | None = None, items: list[EquipmentItem] | None = None) -> DeliveryRiskReport:
    """Score every long-lead item on an equipment list (xlsx/csv) for late delivery."""
    with metered("assess_delivery_risk") as meter:
        day = parse_date(as_of) or settings().today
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
