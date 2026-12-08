"""Project Alpha as the model should read it: exact extractions built from data/packages/manifest.yaml.

Used to test everything downstream of the model (leveling math, conductor cross-checks)
without an API key.
"""

from pathlib import Path

import yaml

from plumb.agents.bids import XBid, XLine, XStatement, XTerm, _apply_plugs, _build_bid, _finish
from plumb.agents.common import Cite
from plumb.schemas import BidLevelingReport, Document, Page, RunMeta, ScopeItem

MANIFEST = yaml.safe_load((Path(__file__).parents[1] / "data/packages/manifest.yaml").read_text())
ALPHA = MANIFEST["packages"]["alpha"]
SCOPE = [ScopeItem(scope_id=s["id"], name=s["name"]) for s in ALPHA["rfq_scope_items"]]
NAMES = {s.scope_id: s.name for s in SCOPE}
AWARD = ALPHA["planned_award"]

# scope ids each bidder's exclusion sentences refer to (what a correct reading maps them onto)
EXCLUDES = {"B": ["S4", "S5"], "C": ["S2", "S4", "S8"], "E": ["S3"]}
INCLUDES_BY_SENTENCE = {"E": ["S2", "S4", "S5", "S6", "S7", "S8", "S9"]}
BID_DATES = {"A": "2026-11-19", "B": "2026-11-18", "C": "2026-11-20", "D": "2026-11-20", "E": "2026-11-19", "F": "2026-11-20"}
VALIDITY = {"A": 60, "B": 30, "C": 45, "D": 90, "E": 30, "F": 90}


def make_bid(letter: str):
    b = ALPHA["bidders"][letter]
    total = b.get("base_total", b.get("base_total_stated"))
    rows, lines, statements = [], [], []
    for sid, amt in b.get("line_items", {}).items():
        text = f"{sid} {NAMES[sid]}: " + (f"${amt:,}" if amt else "Included")
        rows.append(text)
        lines.append(XLine(description=NAMES[sid], scope_id=sid, amount=amt or None, included_no_charge=amt == 0, cite=Cite(page=1, quote=text)))
    for i, exc in enumerate(b.get("exclusions", [])):
        text = f"Exclusion: {exc}"
        rows.append(text)
        ids = [EXCLUDES[letter][i]] if letter in EXCLUDES else []  # A and D only exclude work that is by others
        statements.append(XStatement(kind="exclusion", text=exc, scope_ids=ids, amount=None, direction=None, restores_rfq_requirement=False, cite=Cite(page=1, quote=text)))
    for q in b.get("qualifications", []):
        text = f"Qualification: {q}"
        rows.append(text)
        statements.append(XStatement(kind="qualification", text=q, scope_ids=["S1"], amount=None, direction=None, restores_rfq_requirement=False, cite=Cite(page=1, quote=text)))
    for alt in b.get("alternates", []):
        rows.append(alt)
        amount = float(alt.split("$")[1].split(":")[0].replace(",", ""))
        statements.append(XStatement(kind="alternate", text=alt, scope_ids=[], amount=amount, direction="deduct" if "deduct" in alt else "add", restores_rfq_requirement=False, cite=Cite(page=1, quote=alt)))
    if letter in INCLUDES_BY_SENTENCE:
        text = "Price includes freight, startup, training, spare parts, O&M manuals, 5 year warranty and arc flash labels"
        rows.append(text)
        statements.append(XStatement(kind="inclusion", text=text, scope_ids=INCLUDES_BY_SENTENCE[letter], amount=None, direction=None, restores_rfq_requirement=False, cite=Cite(page=1, quote=text)))
    rows += [f"Proposal date: {BID_DATES[letter]}", f"Total base bid: ${total:,}", f"Lead time: {b['lead_time']}",
             f"Prices valid for {VALIDITY[letter]} days", f"Escalation: {b['escalation']}"]
    doc = Document(doc_id=f"bid_{letter.lower()}", filename=f"{letter}.pdf", path="/x", kind="pdf", sha256="0", pages=[Page(number=1, text="\n".join(rows))])
    x = XBid(
        bidder=letter, bid_date=BID_DATES[letter], base_total=total, base_total_cite=Cite(page=1, quote=f"Total base bid: ${total:,}"),
        lines=lines, statements=statements,
        terms=[XTerm(name="escalation", text=b["escalation"], cite=Cite(page=1, quote=f"Escalation: {b['escalation']}"))],
        lead_time=b["lead_time"], lead_time_cite=Cite(page=1, quote=f"Lead time: {b['lead_time']}"),
        validity_days=VALIDITY[letter], validity_until=None, validity_cite=Cite(page=1, quote=f"Prices valid for {VALIDITY[letter]} days"),
        contact_email=None,
    )
    return doc, x


def leveled_alpha() -> dict:
    built = [_build_bid(*make_bid(k), SCOPE, {"S1"}, AWARD) for k in "ABCDEF"]
    bids = [b for b, _ in built]
    _apply_plugs(bids, SCOPE)
    for b, sigs in built:
        _finish(b, sigs, NAMES)
    return {b.bidder: b for b in bids}


def leveling_report() -> BidLevelingReport:
    from plumb.agents.bids import _recommend

    bids = list(leveled_alpha().values())
    ranking = [b.bidder for b in sorted(bids, key=lambda b: b.leveled_total)]
    return BidLevelingReport(package="BP-26-01 480 V Low-Voltage Switchgear", award_date=AWARD, scope=SCOPE,
                             by_others=["Unloading, rigging and setting"], bids=bids, ranking=ranking,
                             recommendation=_recommend(bids, NAMES), meta=RunMeta(tool="level_bids", provider="test", model="none"))
