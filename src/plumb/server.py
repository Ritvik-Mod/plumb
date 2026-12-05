"""Plumb as an MCP server: `plumb serve` (stdio) or `plumb serve --http`.

Every tool returns JSON (a Pydantic model). Every fact in the output carries evidence
(document, page, verbatim quote, and whether code found that quote), a confidence
score, and a handoff flag with the question a person should answer when the agent is
not sure. Run metadata reports the model, tokens, cost and seconds of each call.
"""

from __future__ import annotations

from typing import Optional

import anyio
from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

from . import outbox as ob
from .schemas import (
    BidLevelingReport,
    ComplianceReport,
    DeliveryRiskReport,
    LeadTimeForecast,
    OutboxDraft,
    PackageReview,
)

INSTRUCTIONS = """Plumb reviews construction procurement packages for a general contractor's buyer.
Pass local file paths (PDF, scanned PDF, XLSX, EML, DOCX) or folders.
- review_package: the full review of one bid package (start here).
- level_bids, check_submittal, forecast_lead_time, assess_delivery_risk: the individual specialists.
- list_outbox / decide_draft: messages Plumb drafted. Nothing is sent unless a person approves it.
Read `handoff.needs_human` and `confidence` on every answer: when Plumb is not sure it says so and names
the question a person must answer. Quotes with verified=false could not be found in the source document."""

mcp = MCPServer(name="plumb", title="Plumb procurement agents", instructions=INSTRUCTIONS, version="0.1.0")
READ_ONLY = ToolAnnotations(readOnlyHint=True, openWorldHint=False)


async def _run(fn, *args, **kwargs):
    return await anyio.to_thread.run_sync(lambda: fn(*args, **kwargs))


@mcp.tool(annotations=READ_ONLY)
async def level_bids(bids: list[str], rfq: Optional[str] = None, award_date: Optional[str] = None) -> BidLevelingReport:
    """Level supplier bids for one package against the RFQ scope checklist.

    bids: bid files or a folder of them (PDF letters, scanned PDFs, Excel bid forms, .eml emails).
    rfq: the RFQ document (optional; without it the checklist is built from the bids).
    award_date: planned award date YYYY-MM-DD (optional; read from the RFQ if stated).
    Returns each bid's coverage of every scope item, exclusions, plugs priced from the other bids,
    the leveled total, commercial risks, clarification questions and a ranking.
    """
    from .agents.bids import level_bids as run

    return await _run(run, bids, rfq=rfq, award_date=award_date)


@mcp.tool(annotations=READ_ONLY)
async def check_submittal(spec: str, submittal: str) -> ComplianceReport:
    """Check a manufacturer's submittal against a specification section, requirement by requirement.

    Returns COMPLIES / DEVIATES / MISSING / NEEDS_REVIEW for each requirement with quotes from both
    documents, a reviewer comment for each problem, and the action code (Approved, Approved as Noted,
    Revise and Resubmit, or Needs Review).
    """
    from .agents.compliance import check_submittal as run

    return await _run(run, spec, submittal)


@mcp.tool(annotations=READ_ONLY)
async def forecast_lead_time(item: str, category: Optional[str] = None, quoted_lead_time: Optional[str] = None) -> LeadTimeForecast:
    """Forecast manufacturing lead time (P10 / P50 / P90 weeks) from a vendor quote and cited public ranges.

    item: what is being bought, e.g. "4000 A 480 V switchgear". category: e.g. lv_switchgear, generator, ups.
    quoted_lead_time: the vendor's wording, e.g. "36-40 weeks after approved submittals".
    """
    from .agents.leadtime import forecast_lead_time as run

    return run(item, category, quoted_lead_time)


@mcp.tool(annotations=READ_ONLY)
async def assess_delivery_risk(schedule: str, as_of: Optional[str] = None) -> DeliveryRiskReport:
    """Score each long-lead item on an equipment list (xlsx/csv) for late delivery.

    Returns, per item, the chance of arriving after its required-on-job date, P10/P50/P90 arrival
    dates, the latest order date for 80% on-time, what drives the risk, and actions.
    """
    from .agents.risk import assess_delivery_risk as run

    return await _run(run, schedule, as_of=as_of)


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False))
async def review_package(
    package_dir: Optional[str] = None,
    rfq: Optional[str] = None,
    bids: Optional[list[str]] = None,
    spec: Optional[str] = None,
    submittals: Optional[list[str]] = None,
    schedule: Optional[str] = None,
    need_by: Optional[str] = None,
    award_date: Optional[str] = None,
    as_of: Optional[str] = None,
) -> PackageReview:
    """Full review of one bid package: leveling, submittal compliance, lead-time and delivery risk, cross-checks.

    package_dir: a folder with rfq/, bids/, spec/, submittals/ and schedule/ subfolders (or loose files),
    or pass the documents individually. Returns the recommended award with reasons, every conflict
    found between documents, and drafted clarification messages queued for a person's approval.
    Dates are YYYY-MM-DD; as_of (the evaluation date) defaults to the package's package.yaml, else today.
    """
    from .agents.conductor import review_package as run

    review = await _run(run, package_dir, rfq=rfq, bids=bids, spec=spec, submittals=submittals, schedule=schedule,
                        need_by=need_by, award_date=award_date, as_of=as_of)
    review.outbox = ob.queue(review.outbox)
    return review


@mcp.tool(annotations=READ_ONLY)
async def list_outbox(status: Optional[str] = None) -> list[OutboxDraft]:
    """List drafted messages. status: awaiting_approval, sent or discarded (all when omitted)."""
    return ob.list_drafts(status)


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False))
async def decide_draft(draft_id: str, approve: bool) -> OutboxDraft:
    """Record a person's decision on a drafted message. Only call this when the user has explicitly said so.

    Approving writes the message as an .eml file to out/sent/ for the buyer's own mail client;
    Plumb never sends email itself. Deciding the same draft twice changes nothing.
    """
    return ob.decide(draft_id, approve)


def main(http: bool = False, port: int = 8765) -> None:
    if http:
        mcp.run("streamable-http", port=port)
    else:
        mcp.run("stdio")
