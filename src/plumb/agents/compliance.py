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
from typing import Literal, Optional

from pydantic import BaseModel, Field

from ..confidence import Signals, confidence, decide_handoff, weakest
from ..config import settings
from ..ingest import as_prompt, load_documents
from ..llm import get_llm, metered, run_parallel, warn
from ..schemas import ComplianceFinding, ComplianceReport, Document, Evidence, Requirement
from ..trust import normalize, number_supported
from ..units import compare, parse_quantity, to_canonical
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
            if r.kind == "numeric" and r.value and ev.verified and not number_supported(_first_number(r.value), ev.quote):
                ev.verified, ev.note = False, "required value not in the quoted text"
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
    return tuple(int(p) if p.isdigit() else p for p in re.split(r"[.\s()]+", clause or "") if p)


# --------------------------------------------------------------------------- verdicts (code first)

_CONFLICTS = [  # (word the spec requires, word in the submittal that contradicts it)
    ("copper", "alumin"),
    ("drawout", "fixed"),
    ("draw-out", "fixed"),
    ("silver", "tin"),
    ("electrically operated", "manually operated"),
    ("power circuit breaker", "molded case"),
]


def _rule_verdict(req: Requirement, offered: str, quote: str) -> tuple[str | None, str, bool | None]:
    """Return (verdict or None, method, value_checked) when code can decide."""
    text = f"{offered or ''} {quote or ''}"
    if req.kind == "numeric" and req.value:
        need = to_canonical(req.value, req.unit)
        if need is not None:
            got = parse_quantity(offered, want_unit=need.unit) or parse_quantity(quote, want_unit=need.unit)
            ok = compare(need, got, req.operator if req.operator in (">=", "<=", "==") else ">=") if got else None
            if ok is not None:
                printed = _first_number(got.raw)  # the number as printed ("18" months), not the converted value
                return ("COMPLIES" if ok else "DEVIATES"), "rule:numeric", number_supported(printed, quote) or number_supported(printed, offered or "")
    low_req, low_off = normalize(f"{req.value or ''} {req.text}"), offered_part(text)
    for want, bad in _CONFLICTS:
        # whole words only: "tin" must not match "testing"; and if the submittal names both, code does not decide
        if re.search(rf"\b{want}", low_req) and re.search(rf"\b{bad}", low_off) and not re.search(rf"\b{want}", low_off):
            return "DEVIATES", "rule:text", None
    if req.kind == "standard" and req.value:
        std = normalize(req.value)
        if re.search(r"\d", std) and std in low_off:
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
        lr = normalize(f"{r.value or ''} {r.text}")
        if any(re.search(rf"\b{w}", lr) and re.search(rf"\b{b}", low) and not re.search(rf"\b{w}", low) for w, b in _CONFLICTS):
            hits.append(r)
    return hits[:limit]


_FROM_STATUS = {"meets": "COMPLIES", "deviates": "DEVIATES", "unclear": "NEEDS_REVIEW", "not_shown": "MISSING"}


def _judge(req: Requirement, xf: XFinding | None, sub: Document, second: XFinding | None) -> ComplianceFinding:
    if xf is None or xf.status == "not_shown" or xf.cite is None:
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
    crit_dev = [f for f in findings if f.verdict == "DEVIATES" and f.requirement.critical]
    other_dev = [f for f in findings if f.verdict == "DEVIATES" and not f.requirement.critical]
    crit_missing = [f for f in findings if f.verdict == "MISSING" and f.requirement.critical]
    crit_review = [f for f in findings if f.verdict == "NEEDS_REVIEW" and f.requirement.critical]

    def names(fs):
        return ", ".join(f"{f.requirement.clause} {f.requirement.attribute.replace('_', ' ')}" for f in fs[:6])

    if crit_dev:
        return "REVISE_AND_RESUBMIT", f"{len(crit_dev)} critical deviation(s): {names(crit_dev)}."
    if crit_review:
        return "NEEDS_REVIEW", f"A person must settle {len(crit_review)} critical item(s) before a stamp: {names(crit_review)}."
    if len(crit_missing) >= 3:
        return "REVISE_AND_RESUBMIT", f"Submittal does not show {len(crit_missing)} critical requirements: {names(crit_missing)}."
    if other_dev or crit_missing:
        notes = other_dev + crit_missing
        return "APPROVED_AS_NOTED", f"No critical deviations. Note: {names(notes)}."
    return "APPROVED", "Every checked requirement is shown and complies."


# --------------------------------------------------------------------------- entry point


def _read_submittal(sub: Document, reqs: list[Requirement], system: str, task: str) -> XFindings:
    listing = "\n".join(
        f"{r.req_id} [{r.clause}]{' (critical)' if r.critical else ''}: {r.text.strip()}" for r in reqs
    )
    prompt = f"Specification requirements:\n{listing}\n\nSubmittal:\n{as_prompt(sub)}\n\nReturn one finding per requirement id, in order."
    return get_llm().json(system=system, prompt=prompt, schema=XFindings, task=task)


def check_submittal(spec, submittal, requirements: list[Requirement] | None = None, second_read: bool = True) -> ComplianceReport:
    """Check one submittal against a spec section. Pass `requirements` to reuse a spec already read."""
    with metered("check_submittal") as meter:
        llm = get_llm()
        spec_doc = load_documents(as_paths(spec)[:1], llm)[0]
        sub_doc = load_documents(as_paths(submittal)[:1], llm)[0]
        reqs = requirements if requirements is not None else extract_requirements(spec_doc)
        dropped = [r for r in reqs if not r.evidence.verified]
        if dropped and len(dropped) < len(reqs):  # a requirement must exist in the spec to be enforced
            warn(f"{len(dropped)} requirement(s) were left out because their text could not be found in the spec.")
            reqs = [r for r in reqs if r.evidence.verified]

        first = _read_submittal(sub_doc, reqs, SYSTEM_CHECK, f"check:{sub_doc.doc_id}")
        by_id = {f.req_id.strip().upper(): f for f in first.findings}
        second_by_id: dict[str, XFinding] = {}
        if second_read:
            # an independent second read of the items that decide the stamp
            pick = [r for r in reqs if r.critical or (by_id.get(r.req_id) and by_id[r.req_id].status in ("deviates", "unclear"))]
            if pick:
                second = _read_submittal(sub_doc, pick, SYSTEM_SECOND, f"second:{sub_doc.doc_id}")
                second_by_id = {f.req_id.strip().upper(): f for f in second.findings}

        findings = [_judge(r, by_id.get(r.req_id), sub_doc, second_by_id.get(r.req_id)) for r in reqs]
        code, why = action_code(findings)
        counts = {v: sum(f.verdict == v for f in findings) for v in ("COMPLIES", "DEVIATES", "MISSING", "NEEDS_REVIEW")}
        drivers = [f for f in findings if f.requirement.critical or f.verdict in ("DEVIATES", "NEEDS_REVIEW")]
        conf = weakest((f.confidence for f in drivers if f.verdict != "MISSING"), default=0.6)
        if code == "NEEDS_REVIEW":
            conf = min(conf, 0.5)
        return ComplianceReport(
            spec_doc=spec_doc.filename,
            submittal_doc=sub_doc.filename,
            vendor=first.vendor,
            findings=findings,
            counts=counts,
            action_code=code,
            action_rationale=why,
            confidence=conf,
            handoff=decide_handoff(conf, verdict="NEEDS_REVIEW" if code == "NEEDS_REVIEW" else None,
                                   reason=why if code == "NEEDS_REVIEW" else "Some findings rest on weak evidence.",
                                   question=f"Please confirm the {code.replace('_', ' ').lower()} stamp for {sub_doc.filename}."),
            meta=meter.to_meta(settings()),
        )
