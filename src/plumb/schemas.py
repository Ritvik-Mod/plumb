"""Shared data contract for every Plumb specialist.

Each specialist takes and returns these models, so the output of one can be passed
directly into another (bid leveling -> submittal compliance -> delivery risk).
Every fact that came from a document carries an Evidence object: a verbatim quote,
the document and page it came from, and whether code verified the quote is really there.
"""

from __future__ import annotations

from datetime import date
from typing import Literal, Optional

from pydantic import BaseModel, Field

# --------------------------------------------------------------------------- common


class Evidence(BaseModel):
    doc_id: str
    page: int = Field(description="1-based page number (sheet number for spreadsheets)")
    quote: str = Field(description="Verbatim text copied from the document")
    verified: bool = Field(False, description="True when code found the quote on that page")
    match_score: float = Field(0.0, description="0-100 alignment score of the quote against the page text")
    locator: Optional[str] = Field(None, description="Clause, cell or line reference when known")
    note: Optional[str] = None


class Handoff(BaseModel):
    needs_human: bool = False
    reason: Optional[str] = None
    question: Optional[str] = Field(None, description="The exact question a person should answer")


class RunMeta(BaseModel):
    tool: str
    provider: str
    model: str
    llm_calls: int = 0
    cache_hits: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = Field(0.0, description="Cost of this run at the model's list price")
    seconds: float = 0.0
    warnings: list[str] = Field(default_factory=list)


class Page(BaseModel):
    number: int
    text: str
    source: Literal["text", "ocr", "sheet", "email"] = "text"


class Document(BaseModel):
    doc_id: str
    filename: str
    path: str
    kind: Literal["pdf", "xlsx", "docx", "email", "text", "image"]
    sha256: str
    pages: list[Page]

    @property
    def n_pages(self) -> int:
        return len(self.pages)


# --------------------------------------------------------------------------- compliance

Verdict = Literal["COMPLIES", "DEVIATES", "MISSING", "NEEDS_REVIEW"]
ReqKind = Literal["numeric", "enum", "boolean", "standard", "document", "prose"]
ActionCode = Literal["APPROVED", "APPROVED_AS_NOTED", "REVISE_AND_RESUBMIT", "REJECTED", "NEEDS_REVIEW"]


class Requirement(BaseModel):
    req_id: str
    clause: str = Field(description="Spec paragraph reference, e.g. 2.2.1.c")
    text: str = Field(description="The requirement sentence, verbatim")
    attribute: str = Field(description="snake_case attribute, e.g. short_circuit_rating")
    kind: ReqKind
    operator: Optional[Literal[">=", "<=", "==", "in", "present"]] = None
    value: Optional[str] = None
    unit: Optional[str] = None
    critical: bool = Field(False, description="Ratings, materials, listings and safety features")
    evidence: Evidence


class ComplianceFinding(BaseModel):
    requirement: Requirement
    verdict: Verdict
    submittal_value: Optional[str] = None
    submittal_evidence: Optional[Evidence] = None
    method: Literal["rule:numeric", "rule:text", "llm:judgment", "no_evidence"]
    rationale: str
    confidence: float
    handoff: Handoff = Field(default_factory=Handoff)
    reviewer_comment: Optional[str] = None


class ComplianceReport(BaseModel):
    spec_doc: str
    submittal_doc: str
    vendor: Optional[str] = None
    findings: list[ComplianceFinding]
    counts: dict[str, int]
    action_code: ActionCode
    action_rationale: str
    confidence: float
    handoff: Handoff = Field(default_factory=Handoff)
    meta: RunMeta


# --------------------------------------------------------------------------- bids

ScopeStatus = Literal["INCLUDED", "EXCLUDED", "SILENT", "QUALIFIED", "BY_OTHERS"]


class ScopeItem(BaseModel):
    scope_id: str
    name: str
    evidence: Optional[Evidence] = None


class Statement(BaseModel):
    """An exclusion, qualification, alternate or inclusion sentence found in a bid."""

    kind: Literal["exclusion", "qualification", "alternate", "inclusion", "clarification"]
    text: str
    scope_ids: list[str] = Field(default_factory=list)
    amount: Optional[float] = Field(None, description="Positive for an add, negative for a deduct")
    brings_to_spec: bool = Field(False, description="A priced add the bid itself offers to supply what the RFQ/spec requires")
    evidence: Evidence


class BidLine(BaseModel):
    description: str
    scope_id: Optional[str] = None
    amount: Optional[float] = None
    included_no_charge: bool = False
    evidence: Evidence


class ScopeCoverage(BaseModel):
    scope_id: str
    status: ScopeStatus
    price: Optional[float] = None
    evidence: Optional[Evidence] = None
    note: Optional[str] = None


class Term(BaseModel):
    name: Literal["validity", "escalation", "payment", "freight", "warranty", "lead_time", "taxes", "other"]
    text: str
    evidence: Evidence


class LeadTime(BaseModel):
    low_weeks: float
    high_weeks: float
    basis: Literal["after_approval", "aro", "unknown"] = "unknown"
    text: str = ""
    options: int = Field(1, description="How many different lead times the text names (e.g. several bids before award); above 1, low-high spans them all")
    evidence: Optional[Evidence] = None


class Plug(BaseModel):
    scope_id: str
    amount: Optional[float]
    basis: str
    needs_estimator: bool = False


class LeveledBid(BaseModel):
    bidder: str
    doc_id: str
    contact: Optional[str] = Field(None, description="Contact email, only if printed in the bid")
    bid_date: Optional[date] = None
    base_total: Optional[float] = None
    base_evidence: Optional[Evidence] = None
    line_items: list[BidLine] = Field(default_factory=list)
    line_items_sum: Optional[float] = None
    arithmetic_flag: Optional[str] = None
    coverage: list[ScopeCoverage] = Field(default_factory=list)
    statements: list[Statement] = Field(default_factory=list)
    terms: list[Term] = Field(default_factory=list)
    lead_time: Optional[LeadTime] = None
    validity_expires: Optional[date] = None
    plugs: list[Plug] = Field(default_factory=list)
    leveled_total: Optional[float] = None
    risk_flags: list[str] = Field(default_factory=list)
    clarifications: list[str] = Field(default_factory=list)
    confidence: float = 0.0
    handoff: Handoff = Field(default_factory=Handoff)


class Recommendation(BaseModel):
    choice: Optional[str]
    reasons: list[str]
    confidence: float
    handoff: Handoff = Field(default_factory=Handoff)


class BidLevelingReport(BaseModel):
    package: Optional[str] = None
    award_date: Optional[date] = Field(None, description="Planned award date (from the RFQ or given)")
    scope: list[ScopeItem]
    by_others: list[str] = Field(default_factory=list)
    bids: list[LeveledBid]
    ranking: list[str]
    recommendation: Recommendation
    meta: RunMeta


# --------------------------------------------------------------------------- lead time & delivery risk


class RefRange(BaseModel):
    low_weeks: float
    high_weeks: float
    as_of: Optional[str] = None
    publisher: Optional[str] = None
    title: Optional[str] = None
    url: Optional[str] = None
    quote: Optional[str] = None
    verified: bool = False


class LeadTimeForecast(BaseModel):
    item: str
    category: str
    quoted: Optional[LeadTime] = None
    p10_weeks: Optional[float] = Field(None, description="None when there is nothing to forecast from")
    p50_weeks: Optional[float] = None
    p90_weeks: Optional[float] = None
    method: str
    basis: list[str]
    references: list[RefRange]
    confidence: float
    handoff: Handoff = Field(default_factory=Handoff)


class EquipmentItem(BaseModel):
    tag: str
    description: str = ""
    category: Optional[str] = None
    vendor: Optional[str] = None
    order_date: Optional[date] = Field(None, description="Actual PO date, if ordered")
    planned_order_date: Optional[date] = None
    quoted_lead_time: Optional[str] = None
    submittal_status: Optional[str] = None
    submittal_date: Optional[date] = Field(None, description="Date of the latest submittal action: approved, returned or submitted")
    required_on_job: Optional[date] = None
    activity: Optional[str] = None
    source: Optional[Evidence] = None


class RiskItem(BaseModel):
    tag: str
    description: str
    category: str
    vendor: Optional[str] = None
    ordered: bool
    order_date: Optional[date]
    required_on_job: Optional[date]
    submittal_status: Optional[str]
    review_cycles_expected: float
    arrival_p10: Optional[date]
    arrival_p50: Optional[date]
    arrival_p90: Optional[date]
    p_late: Optional[float]
    float_days_p50: Optional[int]
    order_by_p80: Optional[date] = Field(None, description="Latest order date that still gives 80% on-time")
    forecast: LeadTimeForecast
    drivers: list[str]
    actions: list[str]
    risk_score: float
    confidence: float
    handoff: Handoff = Field(default_factory=Handoff)


class DeliveryRiskReport(BaseModel):
    as_of: date
    items: list[RiskItem]
    summary: list[str]
    meta: RunMeta


# --------------------------------------------------------------------------- conductor


class OutboxDraft(BaseModel):
    draft_id: str = Field(description="Idempotency key: the same draft is never queued twice")
    to: str
    subject: str
    body: str
    reason: str
    status: Literal["awaiting_approval", "approved", "sent", "discarded"] = "awaiting_approval"


class OptionAssessment(BaseModel):
    bidder: str
    leveled_total: Optional[float]
    paper_total: Optional[float]
    compliance_action: Optional[ActionCode] = None
    compliance_issues: list[str] = Field(default_factory=list)
    lead_time: Optional[LeadTime] = None
    arrival_p10: Optional[date] = None
    arrival_p50: Optional[date] = None
    arrival_p90: Optional[date] = None
    p_late: Optional[float] = None
    blocking: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class PackageReview(BaseModel):
    package: Optional[str]
    need_by: Optional[date]
    leveling: BidLevelingReport
    compliance: dict[str, ComplianceReport]
    options: list[OptionAssessment]
    conflicts: list[str]
    recommendation: Recommendation
    outbox: list[OutboxDraft]
    trail: list[str] = Field(default_factory=list, description="Every specialist call, in order")
    meta: RunMeta
