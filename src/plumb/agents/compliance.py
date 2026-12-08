"""Spec & Submittal Compliance: check a manufacturer's submittal against the specification, line by line.

The spec is read once into a list of requirements, each with its clause number and
verbatim text. The submittal is then read against that list. Code makes every call
it can (numbers and units, known material and type conflicts, listed standards); the
model's judgment is the fallback, and on critical items a second independent read
must agree with it. Nothing the submittal fails to show is ever marked as complying:
it is MISSING, and the reviewer comment says what to provide.
"""

from __future__ import annotations

import re
from math import isclose
from typing import Literal, Optional

from pydantic import BaseModel, Field

from ..confidence import Signals, confidence, decide_handoff, weakest
from ..config import settings
from ..ingest import as_prompt, load_documents
from ..llm import get_llm, metered, run_parallel, warn
from ..schemas import ComplianceFinding, ComplianceReport, Document, Requirement
from ..trust import normalize, number_supported
from ..units import Quantity, compare, parse_quantities, parse_quantity, to_canonical
from .common import CITE_RULES, Cite, as_paths, signals_for, to_evidence

# --------------------------------------------------------------------------- what the model fills in


class XReq(BaseModel):
    clause: str = Field(description="Paragraph number with list letter, e.g. '2.2.1.c' or '1.7'")
    text: str = Field(description="The requirement copied word for word from the page (cut from the end if very long; never reword)")
    page: int = Field(description='Page number from the <page number="..."> tag the text is on')
    attribute: str = Field(description="snake_case name of what is required, e.g. short_circuit_rating, bus_material, ir_windows")
    kind: Literal["numeric", "enum", "boolean", "standard", "document", "prose"]
    operator: Optional[Literal[">=", "<=", "==", "in", "present"]] = Field(description="'>=' for minimum ratings, '==' for exact values, 'present' for features and documents")
    value: Optional[str] = Field(description="Required value as printed, e.g. '65,000', 'copper', 'Type 2B', 'UL 1558'")
    unit: Optional[str] = Field(description="Unit as printed for numeric values, e.g. 'amperes', 'volts', 'percent', 'years'")
    critical: bool = Field(description="True for electrical ratings, current-carrying materials, listings, safety features, breaker type and warranty length")


class XReqs(BaseModel):
    requirements: list[XReq]


class XFinding(BaseModel):
    req_id: str
    status: Literal["meets", "deviates", "not_shown", "unclear"]
    offered: Optional[str] = Field(description="What the submittal states for this requirement, as printed (value and unit)")
    cite: Optional[Cite] = Field(description="Where the submittal states it; null when not_shown")
    reason: str = Field(description="One short sentence")


class XFindings(BaseModel):
    vendor: Optional[str] = Field(description="Manufacturer or supplier named on the submittal")
    findings: list[XFinding]


# --------------------------------------------------------------------------- prompts

SYSTEM_REQS = f"""You are an electrical engineer reviewing one section of a construction specification.
List every requirement that a manufacturer's submittal (product data, shop drawings, test reports, warranty,
operation and maintenance data) can show compliance with: ratings, materials, construction features, components and
accessories, listings and standards, factory tests, required submittal documents, spare parts and warranty.

- Skip installation, field work, site testing, coordination and administrative instructions, and references to other sections.
- One requirement per item: each lettered or numbered list item is its own requirement.
- text is the requirement copied word for word from the page.
- For numeric requirements give value and unit exactly as printed. Minimum ratings use '>='; exact values such as system voltage use '=='.

{CITE_RULES}"""

_STATUS_RULES = """status:
- meets: the submittal states a value or feature that satisfies the requirement as written.
- deviates: the submittal states a different or lesser value, a different material or type, takes an exception, omits
  the item, or says it will be provided later than the specification requires.
- not_shown: the submittal does not address this requirement at all.
- unclear: it addresses the requirement but you cannot tell whether it satisfies it.
Judge only by what the submittal says. A general statement such as "meets all specification requirements" does not
show compliance with any specific requirement."""

SYSTEM_CHECK = f"""You are an electrical engineer reviewing a manufacturer's submittal against the project specification.
For each numbered requirement, find what the submittal states about it.

{_STATUS_RULES}

{CITE_RULES}"""

SYSTEM_SECOND = f"""You are double-checking a submittal review. Read the submittal yourself, from scratch, and decide
for each listed requirement what the submittal shows. Be strict: a value must be stated to count.

{_STATUS_RULES}

{CITE_RULES}"""


# --------------------------------------------------------------------------- requirements


def _spec_pages(doc: Document) -> list[int]:
    """PART 1 and PART 2 of a three-part spec (PART 3 is installation). Table-of-contents pages are skipped."""
    last = {}
    for p in doc.pages:
        for part in ("1", "2", "3"):
            if re.search(rf"\bPART {part}\b", p.text):
                last[part] = p.number
    if "1" in last and "3" in last and last["1"] < last["3"]:
        return list(range(last["1"], last["3"] + 1))
    return [p.number for p in doc.pages]


def _batches(pages: list[int], size: int = 4) -> list[list[int]]:
    return [pages[i : i + size] for i in range(0, len(pages), size)]


def extract_requirements(spec: Document) -> list[Requirement]:
    def read(pages: list[int]) -> XReqs:
        prompt = f"{as_prompt(spec, pages=pages)}\n\nList the submittal-checkable requirements on these pages."
        return get_llm().json(system=SYSTEM_REQS, prompt=prompt, schema=XReqs, task=f"reqs:{spec.doc_id}:{pages[0]}")

    reqs: list[Requirement] = []
    seen: set[str] = set()
    for batch in run_parallel(read, _batches(_spec_pages(spec)), workers=3):
        for r in batch.requirements:
            key = normalize(r.text)[:160]
            if key in seen or len(key) < 8:
                continue
            seen.add(key)
            ev = to_evidence(Cite(page=r.page, quote=r.text), spec)
            if r.kind == "numeric" and r.value and ev.verified:
                specified = to_canonical(r.value, r.unit)
                quoted = parse_quantities(ev.quote)
                if quoted or specified is None:
                    supported = specified is not None and _quantity_supported(specified, quoted)
                else:
                    unit_text = normalize(r.unit or "")
                    supported = number_supported(_first_number(r.value), ev.quote, tolerance=0, allow_scaled=False) and (
                        not unit_text or re.search(rf"(?<!\w){re.escape(unit_text)}(?!\w)", normalize(ev.quote))
                    )
                if not supported:
                    ev.verified, ev.note = False, "required number or unit not in the quoted text"
            reqs.append(
                Requirement(
                    req_id="", clause=r.clause, text=r.text, attribute=r.attribute, kind=r.kind, operator=r.operator,
                    value=r.value, unit=r.unit, critical=r.critical, evidence=ev,
                )
            )
    reqs.sort(key=lambda q: (q.evidence.page, _clause_key(q.clause)))
    for i, q in enumerate(reqs, start=1):
        q.req_id = f"R{i:02d}"
    return reqs


def _first_number(value: str) -> float:
    m = re.search(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?", value or "")
    return float(m.group().replace(",", "")) if m else -1.0


def _clause_key(clause: str) -> tuple:
    return tuple((0, int(p)) if p.isdecimal() else (1, p.casefold()) for p in re.split(r"[.\s()]+", clause) if p)


def _quantity_supported(quantity: Quantity, quoted: list[Quantity]) -> bool:
    return any(
        q.unit == quantity.unit and isclose(q.value, quantity.value, rel_tol=1e-9)
        for q in quoted
    )


# --------------------------------------------------------------------------- verdicts (code first)

_CONFLICTS = [  # (word the spec requires, word in the submittal that contradicts it)
    ("copper", "alumin(?:um|ium)"),
    ("drawout", "fixed"),
    ("draw-out", "fixed"),
    ("silver", "tin"),
    ("electrically operated", "manually operated"),
    ("power circuit breakers?", "molded[ -]case"),
]


def _rule_verdict(req: Requirement, offered: str, quote: str) -> tuple[str | None, str, bool | None]:
    """Return (verdict or None, method, value_checked) when code can decide."""
    if req.kind == "numeric" and req.value:
        need = to_canonical(req.value, req.unit)
        if need is not None:
            got = parse_quantity(offered, want_unit=need.unit)
            quoted = [q for q in parse_quantities(quote) if q.unit == need.unit]
            if got is not None and not _quantity_supported(got, quoted):
                return "NEEDS_REVIEW", "rule:numeric", False
            if got is None and len({q.value for q in quoted}) > 1:
                return "NEEDS_REVIEW", "rule:numeric", False
            if got is None and quoted:
                got = quoted[0]
            ok = compare(need, got, req.operator if req.operator in (">=", "<=", "==") else ">=") if got else None
            if ok is not None:
                return ("COMPLIES" if ok else "DEVIATES"), "rule:numeric", True
    low_req, low_off = normalize(req.text), offered_part(quote)
    for want, bad in _CONFLICTS:
        # whole words only: "tin" must not match "testing"; and if the submittal names both, code does not decide
        if re.search(rf"\b{want}\b", low_req) and re.search(rf"\b{bad}\b", low_off) and not re.search(rf"\b{want}\b", low_off):
            return "DEVIATES", "rule:text", None
    if req.kind == "standard" and req.value:
        std = normalize(req.value)
        if re.search(r"\d", std) and re.search(rf"(?<!\w){re.escape(std)}(?!\w)", low_off):
            if re.search(r"\b(?:not|no|without|pending|except|non[ -])\b", low_off):
                return "NEEDS_REVIEW", "rule:text", None
            return "COMPLIES", "rule:text", None
    return None, "llm:judgment", None


def offered_part(text: str) -> str:
    """What is actually offered: drop the words after 'in lieu of' / 'instead of', which name what is NOT offered."""
    return re.split(r"\b(?:in lieu of|instead of|in place of|rather than)\b", normalize(text))[0]


def spec_conflicts(offer_text: str, reqs: list[Requirement], limit: int = 3) -> list[Requirement]:
    """Requirements that an offer (e.g. a bid qualification) contradicts, by the same word rules as the submittal check."""
    low = offered_part(offer_text)
    hits = []
    for r in reqs:
        lr = normalize(r.text)
        if any(re.search(rf"\b{w}\b", lr) and re.search(rf"\b{b}\b", low) and not re.search(rf"\b{w}\b", low) for w, b in _CONFLICTS):
            hits.append(r)
    return hits[:limit]


_FROM_STATUS = {"meets": "COMPLIES", "deviates": "DEVIATES", "unclear": "NEEDS_REVIEW", "not_shown": "MISSING"}


def _judge(req: Requirement, xf: XFinding | None, sub: Document, second: XFinding | None,
           conflicting: bool = False) -> ComplianceFinding:
    if not req.evidence.verified:
        return _finding(req, "NEEDS_REVIEW", None, None, "no_evidence",
                        "The extracted requirement could not be verified against the specification.",
                        Signals(method="rule", evidence_verified=False), sub)
    if conflicting or xf is None or (xf.status != "not_shown" and xf.cite is None):
        if conflicting:
            rationale = "The model returned conflicting readings for this requirement."
        elif xf is None:
            rationale = "The model returned no finding for this requirement."
        else:
            rationale = "The model's finding has no cited submittal text."
        return _finding(req, "NEEDS_REVIEW", None, None, "no_evidence", rationale, Signals(method="none"), sub)
    if xf.status == "not_shown":
        agree = None if second is None else second.status == "not_shown"
        if second is not None and not agree and second.cite is not None:
            # the second read found something the first missed: a person decides
            ev = to_evidence(second.cite, sub)
            return _finding(req, "NEEDS_REVIEW", second.offered, ev, "llm:judgment", "The two reads disagree on whether the submittal shows this.",
                            Signals(method="llm", evidence_verified=ev.verified, match_score=ev.match_score, passes_agree=False), sub)
        return _finding(req, "MISSING", None, None, "no_evidence", "The submittal does not show this requirement.", Signals(method="none", passes_agree=agree), sub)

    ev = to_evidence(xf.cite, sub)
    if not ev.verified:
        return _finding(req, "NEEDS_REVIEW", xf.offered, ev, "llm:judgment",
                        f"The quoted submittal text could not be found in the document ({ev.note}).",
                        Signals(method="llm", evidence_verified=False, match_score=ev.match_score), sub)

    verdict, method, value_checked = _rule_verdict(req, xf.offered or "", ev.quote)
    if value_checked is False:
        return _finding(req, "NEEDS_REVIEW", xf.offered, ev, method,
                        "The offered number and unit could not be verified in the quoted submittal text.",
                        signals_for(ev, sub, method="rule", value_checked=False), sub)
    model_verdict = _FROM_STATUS[xf.status]
    if verdict is None:
        verdict = model_verdict
    agree = None
    if second is not None:
        agree = _FROM_STATUS[second.status] == verdict
    elif method.startswith("rule") and model_verdict in ("COMPLIES", "DEVIATES"):
        agree = model_verdict == verdict  # code and model reached the same answer independently
    sig = signals_for(ev, sub, method="rule" if method.startswith("rule") else "llm", value_checked=value_checked, passes_agree=agree)
    if agree is False and not method.startswith("rule"):
        verdict = "NEEDS_REVIEW"
    return _finding(req, verdict, xf.offered, ev, method, xf.reason, sig, sub)


def _finding(req, verdict, offered, ev, method, rationale, sig: Signals, sub: Document) -> ComplianceFinding:
    conf = confidence(sig)
    f = ComplianceFinding(requirement=req, verdict=verdict, submittal_value=offered, submittal_evidence=ev, method=method,
                          rationale=rationale, confidence=conf)
    f.handoff = decide_handoff(
        conf, verdict=verdict, critical=req.critical,
        reason=rationale if verdict == "NEEDS_REVIEW" else None,
        question=f"Does the submittal comply with {req.clause} ({req.attribute.replace('_', ' ')})?",
    )
    f.reviewer_comment = _comment(f)
    return f


def _comment(f: ComplianceFinding) -> str | None:
    r = f.requirement
    where = f" (submittal page {f.submittal_evidence.page})" if f.submittal_evidence else ""
    if f.verdict == "DEVIATES":
        shown = f.submittal_value or (f.submittal_evidence.quote if f.submittal_evidence else "a different value")
        return f"{r.clause}: specification requires \"{r.text.strip()[:140]}\"; submittal shows \"{shown}\"{where}. Revise to comply or submit a formal substitution request."
    if f.verdict == "MISSING":
        return f"{r.clause}: submittal does not show {r.attribute.replace('_', ' ')}. Provide data demonstrating compliance."
    if f.verdict == "NEEDS_REVIEW":
        return f"{r.clause}: reviewer to confirm {r.attribute.replace('_', ' ')}{where}."
    return None


# --------------------------------------------------------------------------- action code


def action_code(findings: list[ComplianceFinding]) -> tuple[str, str]:
    """The reviewer's stamp, decided from the findings by a fixed rule."""
    if not findings:
        return "NEEDS_REVIEW", "No checkable requirements were found in the specification."
    crit_dev = [f for f in findings if f.verdict == "DEVIATES" and f.requirement.critical]
    other_dev = [f for f in findings if f.verdict == "DEVIATES" and not f.requirement.critical]
    crit_missing = [f for f in findings if f.verdict == "MISSING" and f.requirement.critical]
    other_missing = [f for f in findings if f.verdict == "MISSING" and not f.requirement.critical]
    unresolved = [f for f in findings if f.verdict == "NEEDS_REVIEW"]

    def names(fs):
        return ", ".join(f"{f.requirement.clause} {f.requirement.attribute.replace('_', ' ')}" for f in fs[:6])

    if crit_dev:
        return "REVISE_AND_RESUBMIT", f"{len(crit_dev)} critical deviation(s): {names(crit_dev)}."
    if unresolved:
        return "NEEDS_REVIEW", f"A person must settle {len(unresolved)} item(s) before a stamp: {names(unresolved)}."
    if len(crit_missing) >= 3:
        return "REVISE_AND_RESUBMIT", f"Submittal does not show {len(crit_missing)} critical requirements: {names(crit_missing)}."
    if other_dev or crit_missing or other_missing:
        notes = other_dev + crit_missing + other_missing
        return "APPROVED_AS_NOTED", f"No critical deviations. Note: {names(notes)}."
    return "APPROVED", "Every checked requirement is shown and complies."


# --------------------------------------------------------------------------- entry point


def _read_submittal(sub: Document, reqs: list[Requirement], system: str, task: str) -> XFindings:
    listing = "\n".join(
        f"{r.req_id} [{r.clause}]{' (critical)' if r.critical else ''}: {r.text.strip()}" for r in reqs
    )
    prompt = f"Specification requirements:\n{listing}\n\nSubmittal:\n{as_prompt(sub)}\n\nReturn one finding per requirement id, in order."
    return get_llm().json(system=system, prompt=prompt, schema=XFindings, task=task)


def _index_findings(findings: list[XFinding]) -> tuple[dict[str, XFinding], set[str]]:
    """Keep the first result for a requirement and flag incompatible duplicate readings."""
    indexed: dict[str, XFinding] = {}
    conflicts: set[str] = set()
    for finding in findings:
        key = finding.req_id.strip().upper()
        first = indexed.setdefault(key, finding)
        if (first.status, first.offered, first.cite) != (finding.status, finding.offered, finding.cite):
            conflicts.add(key)
    return indexed, conflicts


def check_submittal(spec, submittal, requirements: list[Requirement] | None = None, second_read: bool = True) -> ComplianceReport:
    """Check one submittal against a spec section. Pass `requirements` to reuse a spec already read."""
    with metered("check_submittal") as meter:
        spec_paths, sub_paths = as_paths(spec), as_paths(submittal)
        if not spec_paths or not sub_paths:
            raise ValueError("A specification and a submittal file are required.")
        llm = get_llm()
        spec_doc = load_documents(spec_paths[:1], llm)[0]
        sub_doc = load_documents(sub_paths[:1], llm)[0]
        reqs = requirements if requirements is not None else extract_requirements(spec_doc)
        verified = [r for r in reqs if r.evidence.verified]
        if len(verified) < len(reqs):
            warn(f"{len(reqs) - len(verified)} requirement(s) could not be verified against the specification.")

        first = _read_submittal(sub_doc, verified, SYSTEM_CHECK, f"check:{sub_doc.doc_id}") if verified else XFindings(vendor=None, findings=[])
        by_id, conflicts = _index_findings(first.findings)
        second_by_id: dict[str, XFinding] = {}
        if second_read:
            # an independent second read of the items that decide the stamp
            pick = [r for r in verified if r.critical or (by_id.get(r.req_id) and by_id[r.req_id].status in ("deviates", "unclear"))]
            if pick:
                second = _read_submittal(sub_doc, pick, SYSTEM_SECOND, f"second:{sub_doc.doc_id}")
                second_by_id, second_conflicts = _index_findings(second.findings)
                conflicts.update(second_conflicts)

        findings = [_judge(r, by_id.get(r.req_id), sub_doc, second_by_id.get(r.req_id), conflicting=r.req_id in conflicts) for r in reqs]
        code, why = action_code(findings)
        counts = {v: sum(f.verdict == v for f in findings) for v in ("COMPLIES", "DEVIATES", "MISSING", "NEEDS_REVIEW")}
        drivers = [f for f in findings if f.requirement.critical or f.verdict in ("DEVIATES", "NEEDS_REVIEW")]
        conf = weakest((f.confidence for f in drivers if f.verdict != "MISSING"), default=0.6)
        if code == "NEEDS_REVIEW":
            conf = min(conf, 0.5)
        flagged = next((f.handoff for f in findings if f.handoff.needs_human), None)
        handoff = flagged or decide_handoff(conf, verdict=code,
                                            reason=why if code == "NEEDS_REVIEW" else "Some findings rest on weak evidence.",
                                            question=f"Please confirm the {code.replace('_', ' ').lower()} stamp for {sub_doc.filename}.")
        return ComplianceReport(
            spec_doc=spec_doc.filename,
            submittal_doc=sub_doc.filename,
            vendor=first.vendor,
            findings=findings,
            counts=counts,
            action_code=code,
            action_rationale=why,
            confidence=conf,
            handoff=handoff,
            meta=meter.to_meta(settings()),
        )
