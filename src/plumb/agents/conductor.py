"""Package review: run every specialist on one bid package and cross-check what they found.

Leveling alone ranks bids by price. The conductor adds what price hides: whether each
bidder's submittal meets the specification, whether a bid's qualifications contradict
it, and whether the bidder's lead time can meet the need date. It recommends the lowest
leveled bid with no blocking issue, explains every bid it passed over, flags conflicts
between documents, and drafts the follow-up messages for a person to approve.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from pathlib import Path

import yaml
from rapidfuzz import fuzz

from ..confidence import decide_handoff, weakest
from ..config import settings
from ..ingest import load_documents
from ..llm import get_llm, metered, warn
from ..outbox import make_draft
from ..schemas import (
    BidLevelingReport,
    ComplianceReport,
    EquipmentItem,
    LeveledBid,
    OptionAssessment,
    OutboxDraft,
    PackageReview,
    Recommendation,
)
from .bids import level_bids, price_blockers
from .common import SUPPORTED, as_paths, money, parse_date
from .compliance import check_submittal, extract_requirements, spec_conflicts
from .leadtime import forecast_lead_time, resolve_category
from .risk import load_equipment, simulate

LATE_BLOCKS = 0.5  # a bid more likely late than not cannot be recommended
LATE_WARNS = 0.2
SUBMITTAL_SEVERITY = {"APPROVED": 0, "APPROVED_AS_NOTED": 1, "NEEDS_REVIEW": 2, "REVISE_AND_RESUBMIT": 3, "REJECTED": 4}


# ----------------------------------------------------------------------------- finding the documents


def discover(package_dir) -> dict[str, list[Path]]:
    """Use explicit role folders and classify loose documents by filename."""
    root = Path(package_dir).expanduser()
    if not root.is_dir():
        raise FileNotFoundError(f"Package directory not found: {root}")
    found: dict[str, list[Path]] = {k: [] for k in ("rfq", "bids", "spec", "submittals", "schedule")}
    for key in found:
        sub = root / key
        if sub.is_dir():
            found[key] = as_paths(sub)
    explicit_roles = {key for key, files in found.items() if files}
    for f in as_paths(root):
        n = re.sub(r"[_-]+|(?<=[a-z])(?=[A-Z])", " ", f.stem).lower()
        key = ("rfq" if "rfq" in n or "request for" in n else
               "submittals" if "submittal" in n else
               "spec" if re.search(r"\bspec(?:s|ification[s]?)?\b", n) or re.match(r"(section )?\d{2} ?\d{2} ?\d{2}", n) else
               "schedule" if f.suffix.lower() in (".csv", ".xlsx", ".xlsm") and re.search(r"\b(schedule|equipment|log)\b", n) else
               "bids")
        if key not in explicit_roles and n not in ("readme", "read me"):
            found[key].append(f)
    found["spec"] = [p for p in found["spec"] if p.suffix.lower() in (".pdf", ".docx", ".txt")]
    found["schedule"] = [p for p in found["schedule"] if p.suffix.lower() in (".xlsx", ".xlsm", ".csv")]
    return found


def _clean(name: str | None) -> str:
    s = re.sub(r"\(.*?\)", " ", (name or "").casefold())
    s = re.sub(r"\b(inc|llc|ltd|co|corp|company|pvt|the)\b\.?", " ", s)
    return " ".join(re.sub(r"[\W_]+", " ", s).split())


def _match_bidder(vendor: str | None, filename: str, bids: list[LeveledBid]) -> LeveledBid | None:
    named = [(b, _clean(b.bidder)) for b in bids]
    vendor_name = _clean(vendor)
    filename_words = _clean(Path(filename).stem)
    exact = [bid for bid, name in named if vendor_name and name == vendor_name]
    full = [bid for bid, name in named if name and re.search(rf"\b{re.escape(name)}\b", filename_words)]
    if len(exact) > 1:
        return None
    if exact:
        return exact[0] if not full or any(bid is exact[0] for bid in full) else None
    if not vendor_name and len(full) == 1:
        return full[0]
    if vendor_name:
        scores = sorted(((fuzz.token_sort_ratio(vendor_name, name), bid) for bid, name in named if name),
                        key=lambda scored: scored[0], reverse=True)
        if scores and scores[0][0] >= 80 and (len(scores) == 1 or scores[0][0] - scores[1][0] >= 8):
            candidate = scores[0][1]
            return candidate if not full or any(bid is candidate for bid in full) else None
        if len(full) == 1:
            candidate = full[0]
            vendor_words = set(vendor_name.split())
            bidder_words = set(_clean(candidate.bidder).split())
            if vendor_words <= bidder_words or bidder_words <= vendor_words:
                return candidate
        return None
    prefixes = [bid for bid, name in named if name and name.split()[0] in filename_words.split()]
    return prefixes[0] if len(prefixes) == 1 else None


def _collect_submittals(spec, submittals, reqs, bids, trail):
    """Keep every report and identify which report governs each bidder's award eligibility."""
    matched: dict[str, list[ComplianceReport]] = {}
    unassigned: list[ComplianceReport] = []
    for sub in dict.fromkeys(submittals):
        rep = check_submittal(spec[:1], [sub], requirements=reqs)
        bidder = _match_bidder(rep.vendor, sub.name, bids)
        if bidder is None:
            unassigned.append(rep)
        else:
            matched.setdefault(bidder.bidder, []).append(rep)
        who = bidder.bidder if bidder else "unassigned"
        trail.append(f"check_submittal {sub.name} ({who}): {rep.action_code} - {rep.action_rationale}")

    governing = {
        bidder: max(reports, key=lambda r: (SUBMITTAL_SEVERITY[r.action_code], r.handoff.needs_human, -r.confidence))
        for bidder, reports in matched.items()
    }
    displayed = dict(governing)
    reserved = {bid.bidder for bid in bids} | set(displayed)
    additional = [(bidder, rep) for bidder, reports in matched.items() for rep in reports if rep is not governing[bidder]]
    additional.extend(("Unassigned", rep) for rep in unassigned)
    for bidder, rep in additional:
        label = f"{bidder} · {rep.submittal_doc}"
        key = label
        suffix = 2
        while key in reserved:
            key = f"{label} ({suffix})"
            suffix += 1
        displayed[key] = rep
        reserved.add(key)
    return matched, governing, displayed, [rep.submittal_doc for rep in unassigned]


# ----------------------------------------------------------------------------- review


def _stamp_state(report: ComplianceReport | None) -> str:
    if report is None:
        return "not_started"
    # a pre-award review does not replace the shop-drawing cycle after the PO; it changes its odds
    return {"APPROVED": "pre_approved", "APPROVED_AS_NOTED": "pre_approved", "REVISE_AND_RESUBMIT": "pre_returned",
            "REJECTED": "pre_returned"}.get(report.action_code, "not_started")


def _package_items(items: list[EquipmentItem], leveling: BidLevelingReport, docs_text: str) -> list[EquipmentItem]:
    """Which rows of the equipment list this package supplies: tags named in the RFQ/bids, else the same category."""
    named = [i for i in items if i.tag and re.search(rf"(?<![\w-]){re.escape(i.tag)}(?![\w-])", docs_text, re.I)]
    if named:
        return named
    cat = resolve_category(leveling.package or "")
    return [i for i in items if cat and resolve_category(i.category or i.description) == cat]


def package_settings(package_dir) -> dict:
    """Optional package.yaml in the package folder: as_of, need_by, award_date. Arguments given to a review win."""
    p = Path(package_dir).expanduser() / "package.yaml" if package_dir else None
    if not p or not p.is_file():
        return {}
    try:
        data = yaml.safe_load(p.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ValueError(f"{p.name}: invalid YAML.") from exc
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ValueError(f"{p.name}: expected a mapping of date settings.")
    return {k: data[k] for k in ("as_of", "need_by", "award_date") if data.get(k)}


def review_package(package_dir=None, *, rfq=None, bids=None, spec=None, submittals=None, schedule=None,
                   need_by: str | date | None = None, award_date: str | date | None = None,
                   as_of: str | date | None = None) -> PackageReview:
    """Run bid leveling, submittal compliance and delivery risk on one package and recommend an award.

    `as_of` is the date the package is evaluated on (bid validity, schedule start); it defaults to the
    package's package.yaml, then to today. Pinning it makes a review reproducible on any later day.
    """
    cfg = package_settings(package_dir)
    need_by, award_date = need_by or cfg.get("need_by"), award_date or cfg.get("award_date")
    found = discover(package_dir) if package_dir else {k: [] for k in ("rfq", "bids", "spec", "submittals", "schedule")}
    rfq, bids = as_paths(rfq) or found["rfq"], as_paths(bids) or found["bids"]
    spec, submittals = as_paths(spec) or found["spec"], as_paths(submittals) or found["submittals"]
    schedule = as_paths(schedule) or found["schedule"]
    s = settings()
    today = parse_date(as_of) or parse_date(cfg.get("as_of")) or s.today
    with metered("review_package") as meter:
        trail: list[str] = [f"as of {today.isoformat()}"]
        leveling = level_bids(bids, rfq=rfq[:1] or None, award_date=award_date, as_of=today)
        trail.append(f"level_bids: {len(leveling.bids)} bids on {len(leveling.scope)} scope items; leveled order {' < '.join(leveling.ranking)}.")
        award = leveling.award_date or parse_date(award_date)
        package = leveling.package or (Path(package_dir).name if package_dir else "this package")

        # Every matching report contributes to the award and remains available for review.
        reqs, reports, governing, compliance, unassigned = [], {}, {}, {}, []
        if spec:
            spec_doc = load_documents(spec[:1], get_llm())[0]
            reqs = extract_requirements(spec_doc)
            trail.append(f"extract_requirements: {len(reqs)} submittal-checkable requirements from {spec_doc.filename}.")
            reports, governing, compliance, unassigned = _collect_submittals(spec, submittals, reqs, leveling.bids, trail)
            if unassigned:
                warn(f"Could not match {len(unassigned)} submittal(s) to a bidder: {', '.join(unassigned)}.")
        elif submittals:
            warn("Submittals were given without a specification, so they were not checked.")

        # need date and the equipment this package supplies
        roj = parse_date(need_by)
        pkg_items: list[EquipmentItem] = []
        scope_text = " ".join([leveling.package or ""] + [sc.name for sc in leveling.scope])  # e.g. "Switchgear SWGR-1A and SWGR-1B"
        for f in schedule:
            try:
                items = load_equipment(f)
            except ValueError as exc:
                warn(f"Could not use schedule {f.name}: {exc}")
                continue
            pkg_items = _package_items(items, leveling, scope_text)
            if pkg_items:
                trail.append(f"schedule {f.name}: package supplies {', '.join(i.tag for i in pkg_items)}.")
                break
        lead_item = min(pkg_items, key=lambda i: i.required_on_job or date.max) if pkg_items else None
        if lead_item:
            roj = roj or lead_item.required_on_job
        schedule_order_by = lead_item.planned_order_date if lead_item else None
        category = (lead_item.category if lead_item else None) or resolve_category(package) or "equipment"

        # one assessment per bid
        options: list[OptionAssessment] = []
        conflicts: list[str] = []
        sims = {}
        for b in leveling.bids:
            rep = governing.get(b.bidder)
            opt = OptionAssessment(bidder=b.bidder, leveled_total=b.leveled_total, paper_total=b.base_total,
                                   compliance_action=rep.action_code if rep else None, lead_time=b.lead_time)
            if rep:
                for report in reports[b.bidder]:
                    bad = [f for f in report.findings if f.verdict == "DEVIATES" and f.requirement.critical]
                    issues = [f"{f.requirement.clause} {f.requirement.attribute.replace('_', ' ')}: spec \"{(f.requirement.value or f.requirement.text)[:60]}\", submittal \"{f.submittal_value}\"" for f in bad]
                    opt.compliance_issues.extend(issues)
                    label = f"Submittal {report.submittal_doc}" if len(reports[b.bidder]) > 1 else "Submittal"
                    if report.action_code in ("REVISE_AND_RESUBMIT", "REJECTED"):
                        opt.blocking.append(f"{label} {report.action_code.replace('_', ' ').lower()}: {report.action_rationale}")
                        conflicts.append(f"{b.bidder}'s price is for equipment its own submittal shows does not meet the specification ({'; '.join(issues[:3]) or report.action_rationale}).")
                    elif report.action_code == "NEEDS_REVIEW":
                        opt.blocking.append(f"{label} needs review. {report.action_rationale}")
            elif spec:
                opt.notes.append("No submittal from this bidder: technical compliance not checked.")
            for st in b.statements:
                if st.kind != "qualification" or not st.evidence.verified:
                    continue
                for r in spec_conflicts(st.evidence.quote, [r for r in reqs if r.evidence.verified]):
                    msg = f"{b.bidder}'s qualification \"{st.text}\" conflicts with spec {r.clause}: \"{r.text.strip()[:120]}\"."
                    opt.blocking.append(f"Qualification conflicts with spec {r.clause}.")
                    conflicts.append(msg)
            if any(f.startswith("Bid validity expired") for f in b.risk_flags):
                opt.blocking.append("Bid validity has expired.")
            opt.blocking.extend(price_blockers(b))
            # A price that lapses before the award cannot be accepted as it stands; the clarification asks for an extension.
            lapse = next((f for f in b.risk_flags if f.startswith("Bid validity ends") and "before the planned award" in f), None)
            if b.arithmetic_flag:
                opt.notes.append(b.arithmetic_flag)
            opt.notes += [f for f in b.risk_flags if not f.startswith("Qualification") and f != lapse]

            if roj and b.lead_time and b.lead_time.evidence and b.lead_time.evidence.verified:
                fc = forecast_lead_time(f"{package} ({b.bidder})", category, b.lead_time)
                item = EquipmentItem(tag=lead_item.tag if lead_item else package, description=package, category=category, vendor=b.bidder,
                                     planned_order_date=max(award or today, today), quoted_lead_time=b.lead_time.text, required_on_job=roj)
                sim = simulate(item, today, forecast=fc, state=_stamp_state(rep))
                sims[b.bidder] = (sim, item, fc, rep)
                opt.arrival_p10, opt.arrival_p50, opt.arrival_p90 = sim.arrival_p10, sim.arrival_p50, sim.arrival_p90
                opt.p_late = sim.p_late
                if sim.p_late is not None and sim.p_late >= LATE_BLOCKS:
                    opt.blocking.append(f"{sim.p_late:.0%} chance of arriving after the {roj.isoformat()} need date (P50 {sim.arrival_p50}).")
                    conflicts.append(f"{b.bidder}'s lead time ({b.lead_time.text}) cannot reliably meet the {roj.isoformat()} need date if ordered on {item.planned_order_date}: P(late) {sim.p_late:.0%}.")
                elif sim.p_late is not None and sim.p_late >= LATE_WARNS:
                    opt.notes.append(f"{sim.p_late:.0%} chance of arriving late.")
            elif roj is None:
                opt.notes.append("No need date known, so delivery risk was not assessed.")
            else:
                opt.notes.append("No verified quoted lead time, so delivery risk was not assessed.")
            if lapse:  # listed last: unlike the issues above, a letter from the bidder clears it
                opt.blocking.append(_s(lapse) + " The bidder must extend it first.")
            options.append(opt)

        rec, order_note = _recommend(leveling, options, reports, sims, roj, schedule_order_by, today, unassigned)
        if order_note:
            conflicts.append(order_note)
        trail.append(f"recommendation: {rec.choice or 'none'} (confidence {rec.confidence:.2f}).")
        outbox = _drafts(package, leveling, reports, rec, order_note, today)
        return PackageReview(package=package, need_by=roj, leveling=leveling, compliance=compliance, options=options,
                             conflicts=conflicts, recommendation=rec, outbox=outbox, trail=trail, meta=meter.to_meta(s))


def _s(text: str) -> str:
    """One sentence: no doubled full stop when joining rationale strings."""
    return text.rstrip(" .") + "."


def _recommend(leveling, options, reports, sims, roj, schedule_order_by, today, unassigned) -> tuple[Recommendation, str | None]:
    if not leveling.scope:
        return Recommendation(choice=None, reasons=["No scope items were identified for comparison."], confidence=0.0,
                              handoff=decide_handoff(0.0, verdict="NEEDS_REVIEW", reason="The bid scope is unknown.",
                                                     question="Which scope items should every bid cover?")), None
    by_name = {b.bidder: b for b in leveling.bids}
    ranked = sorted((o for o in options if o.leveled_total is not None), key=lambda o: o.leveled_total)
    choice = next((o for o in ranked if not o.blocking), None)
    reasons: list[str] = []
    if not ranked:
        return Recommendation(choice=None, reasons=["No bid has a usable total."], confidence=0.0,
                              handoff=decide_handoff(0.0, reason="No usable totals.", question="Please check the bid documents.")), None
    paper = min((o for o in options if o.paper_total is not None), key=lambda o: o.paper_total, default=None)
    if choice is None:
        return Recommendation(choice=None, reasons=["Every bid has a blocking issue."] + [f"{o.bidder}: {o.blocking[0]}" for o in ranked],
                              confidence=0.3, handoff=decide_handoff(0.3, reason="Every bid has a blocking issue.",
                                                                     question="Which blocking issues can be cleared by clarification or re-bid?")), None
    reasons.append(_s(f"{choice.bidder}: lowest leveled cost with no blocking issue, {money(choice.leveled_total)}"
                      + (f"; submittal {choice.compliance_action.replace('_', ' ').lower()}" if choice.compliance_action else "")
                      + (f"; {choice.p_late:.0%} chance of late delivery" if choice.p_late is not None else "")))
    if paper and paper.bidder != choice.bidder:
        reasons.append(_s(f"Lowest on paper was {paper.bidder} at {money(paper.paper_total)}: {money(choice.leveled_total - paper.paper_total)} cheaper on paper, "
                          f"{money(choice.leveled_total - (paper.leveled_total or paper.paper_total))} after leveling, and passed over because: "
                          + ("; ".join(b.rstrip(' .') for b in paper.blocking[:2]) if paper.blocking else "see notes")))
    for o in ranked:
        if o is choice:
            break
        if o is not paper:
            reasons.append(_s(f"{o.bidder} levels lower ({money(o.leveled_total)}) but: " + "; ".join(b.rstrip(' .') for b in o.blocking[:2])))
    bidder_reports = reports.get(choice.bidder, [])
    conf_parts = [by_name[choice.bidder].confidence, weakest((r.confidence for r in bidder_reports), default=0.6)]
    if choice.bidder in sims and (sims[choice.bidder][0].p_late or 0) >= 0.1:
        conf_parts.append(sims[choice.bidder][0].confidence)  # forecast doubt matters only when lateness is plausible
    conf = weakest(conf_parts)
    nxt = next((o for o in ranked if o is not choice and not o.blocking), None)
    if nxt:
        gap = nxt.leveled_total - choice.leveled_total
        extra = [n for n in nxt.notes if "not firm" in n or "validity" in n.lower() or "late" in n]
        reasons.append(_s(f"Next best without blocking issues: {nxt.bidder} at {money(nxt.leveled_total)} (+{money(gap)})" + (f"; also {extra[0][0].lower() + extra[0][1:]}" if extra else "")))
        if gap < 0.01 * choice.leveled_total and len(extra) == 0:
            conf = min(conf, 0.65)
            reasons.append("Close call on price: confirm scope with both bidders before deciding.")
    if not bidder_reports:
        reasons.append(f"No submittal from {choice.bidder} was reviewed: check technical compliance before award.")
        conf = min(conf, 0.6)
    if choice.p_late is None:
        reasons.append("Confirm the need date and quoted lead time to assess delivery before award.")
        conf = min(conf, 0.6)
    unsettled = _ranking_questions(choice, ranked, by_name)
    reasons += unsettled
    if unassigned:
        reasons.append(f"Assign each unmatched submittal before award: {', '.join(unassigned)}.")
        conf = min(conf, 0.6)

    order_note = None
    if choice.bidder in sims:
        sim, item, fc, crep = sims[choice.bidder]
        if schedule_order_by and sim.order_by_p80 and schedule_order_by > sim.order_by_p80:
            late_item = item.model_copy(update={"planned_order_date": schedule_order_by})
            later = simulate(late_item, today, forecast=fc, state=_stamp_state(crep))
            order_note = (f"The schedule's order-by date ({schedule_order_by.isoformat()}) is too late for {choice.bidder}: ordering then gives a "
                          f"{later.p_late:.0%} chance of missing {roj.isoformat()}. The 80% order-by date is {sim.order_by_p80.isoformat()}.")
            reasons.append(order_note)
        elif sim.order_by_p80:
            reasons.append(f"Order {choice.bidder}'s equipment by {sim.order_by_p80.isoformat()} to keep an 80% chance of meeting {roj.isoformat()}.")
    submittal_handoff = next((r.handoff for r in bidder_reports if r.handoff.needs_human), None)
    if unsettled:
        handoff = decide_handoff(conf, verdict="NEEDS_REVIEW", reason="The ranking depends on an arithmetic error a bidder has to settle.",
                                 question=unsettled[0])
    elif unassigned:
        handoff = decide_handoff(conf, verdict="NEEDS_REVIEW", reason="Some submittals could not be linked to a single bidder.",
                                 question=f"Which bidder submitted {unassigned[0]}?")
    elif submittal_handoff:
        handoff = submittal_handoff
    elif choice.p_late is None:
        handoff = decide_handoff(conf, verdict="NEEDS_REVIEW", reason="Delivery risk has not been assessed for the apparent low bidder.",
                                 question=f"What are the confirmed need date and quoted lead time for {choice.bidder}?")
    elif by_name[choice.bidder].handoff.needs_human:
        handoff = by_name[choice.bidder].handoff
    else:
        handoff = decide_handoff(conf, reason="The comparison is close or rests on weak evidence.",
                                 question=f"Confirm {choice.bidder} as the recommended award.")
    return Recommendation(choice=choice.bidder, reasons=reasons, confidence=round(conf, 3), handoff=handoff), order_note


def _ranking_questions(choice, ranked, by_name) -> list[str]:
    """Questions whose answers could change the winner: a bid whose line items and stated total disagree.

    Leveling carries the stated total, but a bidder may stand behind its line items instead. When the
    other figure would reorder the choice against an unblocked rival, the recommendation is not settled.
    """
    def alt(o):
        b = by_name[o.bidder]
        if not (b.arithmetic_flag and b.line_items_sum is not None and b.base_total is not None and o.leveled_total is not None):
            return None
        return o.leveled_total - b.base_total + b.line_items_sum

    out = []
    for o in ranked:
        a = alt(o)
        if o is choice or o.blocking or a is None or a >= choice.leveled_total:
            continue
        b = by_name[o.bidder]
        out.append(_s(f"Not settled: {o.bidder}'s line items add to {money(b.line_items_sum)} but its stated total is {money(b.base_total)}. "
                      f"If the line items are right, {o.bidder} levels at {money(a)}, below {choice.bidder}'s {money(choice.leveled_total)}. "
                      f"Ask {o.bidder} which total it stands behind before deciding"))
    a = alt(choice)
    if a is not None:
        rival = next((o for o in ranked if o is not choice and not o.blocking and o.leveled_total < a), None)
        if rival:
            b = by_name[choice.bidder]
            out.append(_s(f"Not settled: {choice.bidder}'s line items add to {money(b.line_items_sum)} but its stated total is {money(b.base_total)}. "
                          f"At its line items {choice.bidder} levels at {money(a)}, above {rival.bidder}'s {money(rival.leveled_total)}. "
                          f"Ask {choice.bidder} which total it stands behind before deciding"))
        for rival in ranked:
            other = alt(rival)
            if rival is choice or rival.blocking or other is None:
                continue
            # Both corrections can change the ranking even when neither could do so by itself.
            if choice.leveled_total <= other <= a <= rival.leveled_total:
                out.append(f"Ask {choice.bidder} and {rival.bidder} to reconcile their totals. At their line-item amounts, "
                           f"their leveled bids become {money(a)} and {money(other)}, respectively.")
    return out


def _drafts(package, leveling, reports, rec, order_note, today) -> list[OutboxDraft]:
    due = today + timedelta(days=7)
    out = []
    for b in leveling.bids:
        bidder_reports = reports.get(b.bidder, [])
        submittal_questions = [
            f"{report.submittal_doc}: {finding.reviewer_comment}" if len(bidder_reports) > 1 else finding.reviewer_comment
            for report in bidder_reports for finding in report.findings
            if finding.reviewer_comment and finding.verdict == "DEVIATES"
        ]
        qs = list(dict.fromkeys(b.clarifications + submittal_questions))
        if not qs:
            continue
        body = (f"Hello,\n\nThank you for your bid for {package}. To complete our evaluation, please answer the following by "
                f"{due.strftime('%d %B %Y')}:\n\n" + "\n".join(f"{i}. {q}" for i, q in enumerate(qs, start=1)) +
                "\n\nPlease reply in writing; answers will become part of the bid record.\n\nRegards,\nProcurement")
        out.append(make_draft(b.contact or f"{b.bidder} (no email address in the bid)", f"{package}: clarifications on your bid", body,
                              f"{len(qs)} open question(s) from leveling and submittal review"))
    if order_note and rec.choice:
        body = (f"Team,\n\n{order_note}\n\nRecommended award: {rec.choice}.\n" + "\n".join(f"- {r}" for r in rec.reasons) +
                "\n\nPlease confirm the award date or approve an early release.\n")
        out.append(make_draft("Project team (internal)", f"{package}: order-by date risk", body, "schedule conflict"))
    return out
