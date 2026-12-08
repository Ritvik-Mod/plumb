"""Bid Leveler: put every bid on the same scope so the comparison is fair.

Paper totals are not comparable. One bidder excludes freight, another says nothing
about training, a third has an arithmetic slip. The leveler reads each bid (PDF,
scan, spreadsheet or email), maps every price and exclusion onto the RFQ's scope
checklist with a quote, and fills each gap with a plug priced from what the other
bidders actually quoted. If nobody priced an item, it asks an estimator instead of
guessing.
"""

from __future__ import annotations

import re
import statistics
from calendar import month_abbr, month_name
from collections import Counter
from datetime import date, timedelta
from typing import Literal, Optional

from pydantic import BaseModel, Field

from ..confidence import confidence, decide_handoff, weakest
from ..config import settings
from ..ingest import as_prompt, load_documents, render_pdf_page
from ..llm import get_llm, metered, run_parallel, warn
from ..schemas import (
    BidLevelingReport,
    BidLine,
    Document,
    LeveledBid,
    Plug,
    Recommendation,
    ScopeCoverage,
    ScopeItem,
    Statement,
    Term,
)
from ..trust import normalize, number_supported
from .common import CITE_RULES, Cite, as_paths, money, parse_date, signals_for, to_evidence
from .leadtime import _as_lead_time

# --------------------------------------------------------------------------- what the model fills in


class XScopeItem(BaseModel):
    scope_id: str = Field(description="The RFQ's own number or letter for the item (e.g. 'S2', '3', 'B'); if it has none, S1, S2, ... in order")
    name: str = Field(description="Short name of the scope item")
    main_item: bool = Field(description="True for the equipment itself, which the base price always covers")
    cite: Optional[Cite]


class XNote(BaseModel):
    text: str
    cite: Optional[Cite]


class XRfq(BaseModel):
    package_name: Optional[str] = Field(description="Bid package name or number")
    scope: list[XScopeItem] = Field(description="Every item bidders are asked to price or include")
    by_others: list[XNote] = Field(description="Work the RFQ says is by others or not part of this package")
    key_requirements: list[str] = Field(description="Technical requirements the RFQ states outright (ratings, materials, listings), a few words each")
    award_date: Optional[str] = Field(description="Planned award / purchase order date as YYYY-MM-DD, if stated")
    award_cite: Optional[Cite]


class XScopeFromBids(BaseModel):
    scope: list[XScopeItem]


class XLine(BaseModel):
    description: str = Field(description="Line description as printed")
    scope_id: Optional[str] = Field(description="Checklist id this line prices, or null if it matches none")
    amount: Optional[float] = Field(description="Dollar amount printed on this line; null if none is printed")
    included_no_charge: bool = Field(description="True when the line says included, no charge, N/C or $0")
    cite: Cite


class XStatement(BaseModel):
    kind: Literal["exclusion", "qualification", "alternate", "inclusion", "clarification"]
    text: str = Field(description="One short plain-English sentence")
    scope_ids: list[str] = Field(description="Checklist ids this statement affects; empty if none")
    amount: Optional[float] = Field(description="Dollar amount printed with this statement, as a positive number")
    direction: Optional[Literal["add", "deduct"]] = Field(description="For a priced statement: whether the amount adds to or deducts from the price")
    restores_rfq_requirement: bool = Field(
        description="True only when this priced add replaces the bidder's standard offer with what the RFQ or spec asks for "
        "(for example 'copper bus in lieu of aluminum, add $9,800' when copper is required)"
    )
    cite: Cite


class XTerm(BaseModel):
    name: Literal["validity", "escalation", "payment", "freight", "warranty", "lead_time", "taxes", "other"]
    text: str = Field(description="The term in a few words, as printed")
    cite: Cite


class XBid(BaseModel):
    bidder: str = Field(description="Name of the bidding company as printed")
    bid_date: Optional[str] = Field(description="Date of the bid as YYYY-MM-DD")
    base_total: Optional[float] = Field(description="The bid's own stated total for the base bid, exactly as printed: not your sum, no alternates")
    base_total_cite: Optional[Cite]
    lines: list[XLine] = Field(description="Only the price breakdown that makes up the base bid")
    statements: list[XStatement]
    terms: list[XTerm]
    lead_time: Optional[str] = Field(description="Lead time exactly as printed, e.g. '36-40 weeks after approved submittals'")
    lead_time_cite: Optional[Cite]
    validity_days: Optional[int] = Field(description="Number of days the price is valid, if stated in days")
    validity_until: Optional[str] = Field(description="Date the price expires as YYYY-MM-DD, if a date is printed")
    validity_cite: Optional[Cite]
    contact_email: Optional[str] = Field(description="The bidder's contact email address exactly as printed, if any")


class XPrinted(BaseModel):
    printed: Optional[str] = Field(description="The value exactly as printed on the page, or null if it is not shown")


# --------------------------------------------------------------------------- prompts

SYSTEM_RFQ = f"""You read a construction RFQ (request for quotation) for a general contractor's buyer.
List the scope checklist bidders are asked to price or include, in the RFQ's own order and numbering,
the work it says is by others, the technical requirements it states outright, and the planned award date.
Do not add items the RFQ does not ask for.

{CITE_RULES}"""

SYSTEM_SCOPE_FROM_BIDS = """There is no RFQ. From these supplier bids for one package, build the scope checklist a buyer
would level them against: the equipment itself first (main_item = true), then each separately priced or
excluded service or item that appears in at least one bid (freight, testing, startup, training, spare parts,
manuals, warranty, ...). Name items generically, not by one bidder's wording. Use ids S1, S2, ... and set
every cite to null."""

SYSTEM_BID = f"""You are a procurement analyst at a general contractor. You read one supplier bid (a proposal
letter, quote table, bid-form spreadsheet, email or scanned page) and record exactly what it says, so it can
be leveled against the RFQ scope checklist.

- Record only what the document states. Never infer, assume, add up, or fill gaps from general knowledge.
- base_total is the bid's own stated total for the base bid, exactly as printed. Do not compute it and do not include alternates.
- lines: only the price breakdown that makes up the base bid (no alternates, unit rates or options). Map a line to a
  checklist id only when it clearly prices that item. Items marked included, no charge, N/C or $0 get included_no_charge = true.
- statements: every exclusion, qualification (a substitution or condition that changes what is offered compared with the
  RFQ/spec), alternate (an optional add or deduct), inclusion (says an item is included without a separate price) and
  clarification. Link each to the checklist ids it affects.
  A warranty shorter than the RFQ asks for is an exclusion of the extended-warranty item.
  "FOB factory", "ex works" or "freight prepaid and add" is an exclusion of freight.
  If an exclusion comes with the bidder's own price to add the item back, put that price in amount with direction "add".
- terms: validity, escalation (firm price or not), payment, freight, warranty, lead time, taxes.

{CITE_RULES}"""


# --------------------------------------------------------------------------- reading


def _norm_sid(sid: str | None, valid: dict[str, str]) -> str | None:
    """Match the model's id to a checklist id ('s2', '2' and 'S2' are the same item)."""
    if not sid:
        return None
    k = re.sub(r"[^a-z0-9]", "", str(sid).lower())
    if k in valid:
        return valid[k]
    for vk, v in valid.items():
        if re.sub(r"^[a-z]+", "", vk) == k:
            return v
    return None


def _date_printed(day: date, text: str) -> bool:
    """Match printed dates without assuming the order of two ambiguous numeric fields."""
    year, month, number = day.year, day.month, day.day
    separator = r"[-/.]"
    m, d = rf"0?{month}", rf"0?{number}"
    name = rf"(?:{month_name[month]}|{month_abbr[month]}\.?)"
    ordinal = rf"{d}(?:st|nd|rd|th)?"
    forms = [rf"{year}{separator}{m}{separator}{d}", rf"{ordinal}[\s-]+{name}[\s,-]+{year}",
             rf"{name}[\s-]+{ordinal}[\s,-]+{year}"]
    if number > 12 or number == month:
        forms += [rf"{d}{separator}{m}{separator}{year}", rf"{m}{separator}{d}{separator}{year}"]
    return bool(re.search(rf"(?<!\d)(?:{'|'.join(forms)})(?!\d)", text, re.IGNORECASE))


def _read_rfq(doc: Document) -> tuple[list[ScopeItem], set[str], list[str], list[str], date | None, str | None]:
    x = get_llm().json(system=SYSTEM_RFQ, prompt=f"{as_prompt(doc)}\n\nList the scope checklist.", schema=XRfq, task="rfq")
    scope, main = [], set()
    for i, it in enumerate(x.scope, start=1):
        sid = (it.scope_id or f"S{i}").strip()
        scope.append(ScopeItem(scope_id=sid, name=it.name, evidence=to_evidence(it.cite, doc)))
        if it.main_item:
            main.add(sid)
    if scope and not main:
        main.add(scope[0].scope_id)
    by_others = [n.text for n in x.by_others]
    award_ev = to_evidence(x.award_cite, doc)
    award = parse_date(x.award_date)
    if award and (not award_ev or not award_ev.verified or not _date_printed(award, award_ev.quote)):
        warn("The proposed award date could not be confirmed in the cited RFQ text.")
        award = None
    return scope, main, by_others, x.key_requirements, award, x.package_name


def _scope_from_bids(docs: list[Document]) -> tuple[list[ScopeItem], set[str]]:
    text = "\n\n".join(as_prompt(d, pages=[p.number for p in d.pages[:4]]) for d in docs)
    x = get_llm().json(system=SYSTEM_SCOPE_FROM_BIDS, prompt=f"{text}\n\nBuild the scope checklist.", schema=XScopeFromBids, task="scope_from_bids")
    scope = [ScopeItem(scope_id=f"S{i}", name=it.name) for i, it in enumerate(x.scope, start=1)]
    main = {f"S{i}" for i, it in enumerate(x.scope, start=1) if it.main_item} or ({"S1"} if scope else set())
    warn("No RFQ was given, so the scope checklist was built from the bids themselves.")
    return scope, main


def _read_bid(doc: Document, scope: list[ScopeItem], by_others: list[str], key_reqs: list[str]) -> XBid:
    checklist = "\n".join(f"{s.scope_id}: {s.name}" for s in scope)
    context = f"Scope checklist from the RFQ:\n{checklist}\n\nWork by others (not in this package): {'; '.join(by_others) or 'none stated'}"
    if key_reqs:
        context += "\nRequirements stated in the RFQ: " + "; ".join(key_reqs)
    prompt = f"{context}\n\nBid document:\n{as_prompt(doc)}\n\nRecord this bid."
    return get_llm().json(system=SYSTEM_BID, prompt=prompt, schema=XBid, task=f"bid:{doc.doc_id}")


def _confirm_on_image(doc: Document, page: int, value: float, what: str) -> bool | None:
    """Numbers read from a scan are read a second time straight from the page image."""
    if doc.kind != "pdf":
        return None
    img = render_pdf_page(doc.path, page)
    out = get_llm().json(
        system="You read values from scanned business documents. Copy exactly what is printed; never compute.",
        prompt=f"What is the {what} printed on this page? Copy it exactly as printed.",
        schema=XPrinted,
        images=[img],
        image_ids=[f"pdf:{doc.sha256}:p{page}:x2.0"],
        task=f"confirm:{doc.doc_id}",
    )
    return number_supported(value, out.printed or "", tolerance=0, allow_scaled=False)


# --------------------------------------------------------------------------- leveling (deterministic)

_NOT_FIRM = re.compile(r"not firm|subject to|surcharge|escalat|adjust|index|at time of (release|shipment)", re.I)
_VALIDITY_TERM = re.compile(r"\b(?:valid\w*|expires?|firm|hold)\b", re.I)
UNVERIFIED_VALIDITY = "Bid validity could not be verified."
DUPLICATE_BIDS = "Multiple bids from the same bidder need reconciliation."
_OTHER_VALIDITY_ANCHOR = re.compile(
    r"\b(?:from|after|following)\s+(?:the\s+)?(?:bid (?:due|closing|submission)|(?:planned\s+)?award|(?:purchase\s+)?order|submission|receipt)\b", re.I
)


def _validity_expiry(doc: Document, x: XBid, bid_date: date | None) -> date | None:
    evidence = to_evidence(x.validity_cite, doc)
    if not evidence or not evidence.verified or not _VALIDITY_TERM.search(evidence.quote):
        return None
    explicit = parse_date(x.validity_until)
    if explicit and not _date_printed(explicit, evidence.quote):
        explicit = None
    days = x.validity_days
    derived = None
    if bid_date and days is not None and 0 <= days <= (date.max - bid_date).days:
        if re.search(rf"(?<![\d.-])(?:\({days}\)|{days})\s*-?\s*days?\b", evidence.quote, re.I) and not _OTHER_VALIDITY_ANCHOR.search(evidence.quote):
            derived = bid_date + timedelta(days=days)
    if explicit and derived and explicit != derived:
        return None
    return explicit or derived


def _build_bid(doc: Document, x: XBid, scope: list[ScopeItem], main: set[str], award: date | None,
               today: date | None = None) -> tuple[LeveledBid, list]:
    valid = {re.sub(r"[^a-z0-9]", "", s.scope_id.lower()): s.scope_id for s in scope}
    bid_date = parse_date(x.bid_date)
    if bid_date and not any(_date_printed(bid_date, p.text) for p in doc.pages):
        bid_date = None
    lb = LeveledBid(bidder=x.bidder.strip() or doc.filename, doc_id=doc.doc_id, bid_date=bid_date)
    email = (x.contact_email or "").strip()
    if email and any(email.lower() in p.text.lower() for p in doc.pages):  # never an address the bid does not show
        lb.contact = email
    sigs = []

    # stated total, checked against its quote (and the page image when it came from a scan)
    lb.base_total = x.base_total
    lb.base_evidence = to_evidence(x.base_total_cite, doc, amount=x.base_total)
    agree = None
    if lb.base_evidence and x.base_total is not None and signals_for(lb.base_evidence, doc).from_ocr:
        agree = _confirm_on_image(doc, lb.base_evidence.page, x.base_total, "total base bid price")
        if agree is False:
            lb.base_evidence.verified, lb.base_evidence.note = False, "The second read of the scanned page did not confirm the total."
    sigs.append(signals_for(lb.base_evidence, doc, method="rule", value_checked=bool(lb.base_evidence and lb.base_evidence.verified), passes_agree=agree))
    if x.base_total is None:
        lb.risk_flags.append("No stated base bid total was found.")
        lb.clarifications.append("Please confirm your total base bid price.")

    for ln in x.lines:
        lb.line_items.append(
            BidLine(
                description=ln.description,
                scope_id=_norm_sid(ln.scope_id, valid),
                amount=ln.amount,
                included_no_charge=ln.included_no_charge or ln.amount == 0,
                evidence=to_evidence(ln.cite, doc, amount=ln.amount),
            )
        )
    for st in x.statements:
        amt = st.amount if st.amount else None
        lb.statements.append(
            Statement(
                kind=st.kind,
                text=st.text,
                scope_ids=list(dict.fromkeys(s for s in (_norm_sid(i, valid) for i in st.scope_ids) if s)),
                amount=(-amt if amt and st.direction == "deduct" else amt),
                brings_to_spec=st.restores_rfq_requirement and st.direction != "deduct",
                evidence=to_evidence(st.cite, doc, amount=amt),
            )
        )
    for t in x.terms:
        lb.terms.append(Term(name=t.name, text=t.text, evidence=to_evidence(t.cite, doc)))

    # arithmetic: do the printed lines add up to the printed total?
    priced_lines = [ln for ln in lb.line_items if ln.amount]
    priced = [ln.amount for ln in priced_lines if ln.evidence.verified]
    if priced and len(priced) == len(priced_lines):
        lb.line_items_sum = round(sum(priced), 2)
    if len(priced) >= 2 and lb.line_items_sum is not None and lb.base_total and lb.base_evidence and lb.base_evidence.verified and 0.5 * lb.base_total <= lb.line_items_sum <= 1.5 * lb.base_total:
        diff = lb.base_total - lb.line_items_sum
        if abs(diff) > 1:
            lb.arithmetic_flag = f"Line items add up to {money(lb.line_items_sum)} but the stated total is {money(lb.base_total)} (difference {money(abs(diff))})."
            lb.clarifications.append(f"Your line items add up to {money(lb.line_items_sum)} but your total is {money(lb.base_total)}. Which is correct?")

    # coverage of every checklist item
    names = {s.scope_id: s.name for s in scope}
    for s in scope:
        sid = s.scope_id
        lines = [ln for ln in lb.line_items if ln.scope_id == sid]
        priced_lines = [ln for ln in lines if ln.amount and ln.amount > 0]
        about = [st for st in lb.statements if sid in st.scope_ids]
        excl = [st for st in about if st.kind == "exclusion"]
        qual = [st for st in about if st.kind == "qualification"]
        incl = [st for st in about if st.kind == "inclusion"] + [ln for ln in lines if ln.included_no_charge]
        if priced_lines:
            weakest_source = min((ln.evidence for ln in priced_lines), key=lambda ev: (ev.verified, ev.match_score))
            cov = ScopeCoverage(scope_id=sid, status="INCLUDED", price=sum(ln.amount for ln in priced_lines), evidence=weakest_source)
            if excl:
                cov.note = "priced in the breakdown but also listed as excluded"
                lb.clarifications.append(f"You price {names[sid]} but also list it as excluded. Is it in your base bid?")
        elif excl:
            cov = ScopeCoverage(scope_id=sid, status="EXCLUDED", evidence=excl[0].evidence, note=excl[0].text)
        elif qual:
            cov = ScopeCoverage(scope_id=sid, status="QUALIFIED", evidence=qual[0].evidence, note=qual[0].text)
        elif incl:
            cov = ScopeCoverage(scope_id=sid, status="INCLUDED", evidence=incl[0].evidence, note="included, no separate price")
        elif sid in main:
            cov = ScopeCoverage(scope_id=sid, status="INCLUDED", evidence=lb.base_evidence, note="covered by the base bid price")
        else:
            cov = ScopeCoverage(scope_id=sid, status="SILENT", note="the bid does not mention this item")
            lb.clarifications.append(f"Your bid does not mention {names[sid]}. Is it included in your base bid?")
        lb.coverage.append(cov)
        sigs.append(signals_for(cov.evidence, doc) if cov.status != "SILENT" else signals_for(None, None))

    for st in lb.statements:
        if st.kind == "qualification":
            lb.risk_flags.append(f"Qualification: {st.text}")
            lb.clarifications.append(f"Your bid qualifies: \"{st.text}\". Can you furnish exactly what the specification requires, and at what price?")

    # commercial terms
    lead = next((t for t in lb.terms if t.name == "lead_time"), None)
    lt_text = x.lead_time or (lead.text if lead else None)
    quoted = _as_lead_time(lt_text)
    if quoted:
        lead_evidence = to_evidence(x.lead_time_cite, doc) or (lead.evidence if lead else None)
        if lead_evidence and lead_evidence.verified and normalize(lt_text) not in normalize(lead_evidence.quote):
            lead_evidence = lead_evidence.model_copy(update={"verified": False, "note": "The quoted words do not show the stated lead time."})
        quoted.evidence = lead_evidence
        lb.lead_time = quoted
        if lead_evidence is None or not lead_evidence.verified:
            lb.clarifications.append("Can you confirm the quoted manufacturing lead time in writing?")
        if lb.lead_time.basis == "unknown":
            lb.clarifications.append("Is your lead time counted from purchase order or from approved submittals?")
    else:
        lb.clarifications.append("Please state your lead time in weeks and whether it runs from order or from submittal approval.")

    expires = _validity_expiry(doc, x, lb.bid_date)
    if expires is None:
        lb.clarifications.append("Until what date will you hold the quoted base bid price?")
        if x.validity_until or x.validity_days is not None:
            lb.risk_flags.append(UNVERIFIED_VALIDITY)
    else:
        lb.validity_expires = expires
        today = today or settings().today
        if expires < today:
            lb.risk_flags.append(f"Bid validity expired on {expires.isoformat()}.")
            lb.clarifications.append("Your bid validity has expired. Will you hold your price?")
        elif award and expires < award:
            lb.risk_flags.append(f"Bid validity ends {expires.isoformat()}, before the planned award on {award.isoformat()}.")
            lb.clarifications.append(f"Can you extend your bid validity to at least {(award + timedelta(days=30)).isoformat()}?")
        elif award and (expires - award).days < 14:
            lb.risk_flags.append(f"Bid validity ends {expires.isoformat()}, only {(expires - award).days} days after the planned award.")
            lb.clarifications.append(f"Please extend your bid validity to at least {(award + timedelta(days=30)).isoformat()} so award paperwork can complete.")
    for t in lb.terms:
        if t.name == "escalation" and _NOT_FIRM.search(t.text):
            lb.risk_flags.append(f"Price is not firm: {t.text}")
            lb.clarifications.append(f"Your price is subject to \"{t.text}\". Can you offer a firm price through delivery?")
    return lb, sigs


def _apply_plugs(bids: list[LeveledBid], scope: list[ScopeItem]) -> None:
    """Price each gap from what the other bidders actually quoted for the same item."""
    names = {s.scope_id: s.name for s in scope}
    bidder_counts = Counter(normalize(b.bidder) for b in bids)
    donors = [b for b in bids if bidder_counts[normalize(b.bidder)] == 1]
    for b in bids:
        if bidder_counts[normalize(b.bidder)] > 1:
            b.risk_flags.append(DUPLICATE_BIDS)
            b.clarifications.append("Which quote should be used for your bid evaluation?")
        restorations = [st for st in b.statements if st.kind in ("qualification", "alternate")
                        and st.brings_to_spec and st.amount and st.amount > 0 and st.evidence.verified]
        gaps = {cov.scope_id for cov in b.coverage if cov.status in ("EXCLUDED", "SILENT")}
        for cov in b.coverage:
            if cov.scope_id not in gaps:
                continue
            if any(cov.scope_id in st.scope_ids and len(st.scope_ids) > 1 for st in restorations):
                b.plugs.append(Plug(scope_id=cov.scope_id, amount=None,
                                    basis="Confirm the scope covered by the bidder's lump-sum adjustment", needs_estimator=True))
                continue
            own_amounts = {st.amount for st in b.statements if st.scope_ids == [cov.scope_id] and st.kind == "exclusion"
                           and st.amount and st.amount > 0 and st.evidence.verified}
            own_amounts.update(st.amount for st in restorations if st.scope_ids == [cov.scope_id])
            if len(own_amounts) > 1:
                b.plugs.append(Plug(scope_id=cov.scope_id, amount=None,
                                    basis="More than one verified price is quoted for this adjustment", needs_estimator=True))
                continue
            if own_amounts:
                b.plugs.append(Plug(scope_id=cov.scope_id, amount=own_amounts.pop(), basis=f"{b.bidder}'s own add price for {names[cov.scope_id]}"))
                continue
            others = [
                (o.bidder, c.price)
                for o in donors if o is not b
                for c in o.coverage
                if c.scope_id == cov.scope_id and c.status == "INCLUDED" and not c.note and c.price and c.price > 0 and c.evidence and c.evidence.verified
            ]
            if others:
                amt = round(statistics.median(p for _, p in others), 2)
                listed = ", ".join(f"{n} {money(p)}" for n, p in others)
                b.plugs.append(Plug(scope_id=cov.scope_id, amount=amt, basis=f"median of {len(others)} other bids ({listed})"))
            else:
                b.plugs.append(Plug(scope_id=cov.scope_id, amount=None, basis="no other bidder priced this item", needs_estimator=True))
        for st in restorations:
            if gaps.isdisjoint(st.scope_ids):
                b.plugs.append(Plug(scope_id=(st.scope_ids or ["ADJ"])[0], amount=st.amount, basis=f"bidder's own price to meet the RFQ: {st.text}"))


def _finish(b: LeveledBid, sigs: list, names: dict[str, str]) -> None:
    known = [p.amount for p in b.plugs if p.amount is not None]
    if b.base_total is not None:
        b.leveled_total = round(b.base_total + sum(known), 2)
    missing = [p for p in b.plugs if p.needs_estimator]
    b.confidence = weakest(confidence(s) for s in sigs)
    if missing:
        items = ", ".join(names.get(p.scope_id, p.scope_id) for p in missing)
        b.handoff = decide_handoff(0.0, reason=f"No price basis for {items}.",
                                   question=f"Estimator: what should we carry for {items} in {b.bidder}'s bid?")
        b.risk_flags.append(f"Leveled total is incomplete: no price basis for {items}.")
    elif b.base_evidence is None or not b.base_evidence.verified:
        b.handoff = decide_handoff(min(b.confidence, 0.4), reason="The stated total could not be matched to the document.",
                                   question=f"Please confirm {b.bidder}'s base bid total from the original document.")
    elif DUPLICATE_BIDS in b.risk_flags:
        b.confidence = min(b.confidence, 0.6)
        b.handoff = decide_handoff(b.confidence, verdict="NEEDS_REVIEW", reason=DUPLICATE_BIDS,
                                   question=f"Which of {b.bidder}'s quotes should be evaluated?")
    elif UNVERIFIED_VALIDITY in b.risk_flags:
        b.confidence = min(b.confidence, 0.6)
        b.handoff = decide_handoff(b.confidence, verdict="NEEDS_REVIEW", reason=UNVERIFIED_VALIDITY,
                                   question=f"Until what date will {b.bidder} hold the quoted price?")
    else:
        b.handoff = decide_handoff(b.confidence, reason="Some of this bid's evidence is weak (scanned page or unmatched quote).",
                                   question=f"Please spot-check {b.bidder}'s coverage against the original bid.")


def price_blockers(bid: LeveledBid) -> list[str]:
    reasons = [flag for flag in bid.risk_flags if flag.startswith("Leveled total is incomplete")]
    if not reasons and any(plug.needs_estimator for plug in bid.plugs):
        reasons.append("The leveled total is incomplete because a scope item has no price basis.")
    if bid.base_evidence is None or not bid.base_evidence.verified:
        reasons.append("The stated base bid total could not be verified.")
    if DUPLICATE_BIDS in bid.risk_flags:
        reasons.append(DUPLICATE_BIDS)
    return reasons


def _recommend(bids: list[LeveledBid], names: dict[str, str]) -> Recommendation:
    if not names:
        return Recommendation(choice=None, reasons=["No scope items were identified for comparison."], confidence=0.0,
                              handoff=decide_handoff(0.0, verdict="NEEDS_REVIEW", reason="The bid scope is unknown.",
                                                     question="Which scope items should every bid cover?"))
    ranked = sorted((b for b in bids if b.leveled_total is not None), key=lambda b: b.leveled_total)
    if not ranked:
        return Recommendation(choice=None, reasons=["No bid has a usable total."], confidence=0.0,
                              handoff=decide_handoff(0.0, reason="No usable totals.", question="Please check the bid documents."))

    def blocking(b: LeveledBid) -> list[str]:
        return price_blockers(b) + [
            f for f in b.risk_flags if f.startswith(("Qualification", "Bid validity expired"))
            or (f.startswith("Bid validity ends") and "before the planned award" in f)
        ]

    paper_low = min((b for b in bids if b.base_total is not None), key=lambda b: b.base_total)
    choice = next((b for b in ranked if not blocking(b)), None)
    reasons = []
    if paper_low is not ranked[0] or paper_low.leveled_total != paper_low.base_total:
        reasons.append(f"Lowest on paper is {paper_low.bidder} at {money(paper_low.base_total)}; once its gaps are priced it levels to {money(paper_low.leveled_total)}.")
    for b in ranked:
        if b is choice:
            break
        reasons.append(f"{b.bidder} levels lower ({money(b.leveled_total)}) but has open issues: {'; '.join(blocking(b))}.")
    if choice is None:
        return Recommendation(choice=None, reasons=reasons + ["Every bid has a blocking issue."], confidence=0.3,
                              handoff=decide_handoff(0.3, reason="Every bid has a blocking issue.", question="Which issues can be resolved by clarification?"))
    nxt = next((b for b in ranked if b is not choice and not blocking(b)), None)
    reasons.insert(0, f"{choice.bidder} is the lowest bid without blocking issues after leveling: {money(choice.leveled_total)} (paper {money(choice.base_total)}).")
    conf = choice.confidence
    if nxt and nxt.leveled_total - choice.leveled_total < 0.01 * choice.leveled_total:
        reasons.append(f"Close call: {nxt.bidder} is within {money(nxt.leveled_total - choice.leveled_total)}.")
        conf = min(conf, 0.65)
    reasons.append("Leveling compares price and scope only. Check technical compliance and delivery dates (review_package) before award.")
    return Recommendation(choice=choice.bidder, reasons=reasons, confidence=round(conf, 3),
                          handoff=choice.handoff if choice.handoff.needs_human else
                          decide_handoff(conf, reason="Close or uncertain comparison.", question=f"Confirm {choice.bidder} as the apparent low bidder."))


# --------------------------------------------------------------------------- entry point


def level_bids(bids, rfq=None, award_date: str | date | None = None, as_of: str | date | None = None) -> BidLevelingReport:
    """Level supplier bids against the RFQ scope. `bids` may be files or a folder; `rfq` is optional."""
    with metered("level_bids") as meter:
        llm = get_llm()
        bid_paths = as_paths(bids)
        if not bid_paths:
            raise ValueError("No bid files given.")
        rfq_paths = as_paths(rfq)
        docs = load_documents(bid_paths, llm)
        award = parse_date(award_date)
        package, key_reqs, by_others = None, [], []
        if rfq_paths:
            rfq_doc = load_documents(rfq_paths[:1], llm)[0]
            scope, main, by_others, key_reqs, rfq_award, package = _read_rfq(rfq_doc)
            award = award or rfq_award
        else:
            scope, main = _scope_from_bids(docs)
        names = {s.scope_id: s.name for s in scope}

        extracted = run_parallel(lambda d: _read_bid(d, scope, by_others, key_reqs), docs)
        built = [_build_bid(doc, x, scope, main, award, parse_date(as_of)) for doc, x in zip(docs, extracted)]
        bids_out = [b for b, _ in built]
        _apply_plugs(bids_out, scope)
        for b, sigs in built:
            _finish(b, sigs, names)

        ranking = [b.bidder for b in sorted(bids_out, key=lambda b: (b.leveled_total is None, b.leveled_total or 0))]
        return BidLevelingReport(
            package=package,
            award_date=award,
            scope=scope,
            by_others=by_others,
            bids=bids_out,
            ranking=ranking,
            recommendation=_recommend(bids_out, names),
            meta=meter.to_meta(settings()),
        )
