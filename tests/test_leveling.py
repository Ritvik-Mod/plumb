"""Leveling math on Project Alpha, with the model's reading replaced by exact extractions.

This checks everything after the model: quote checks, coverage, plugs, arithmetic,
validity and ranking. Expected numbers are worked out by hand in DATA notes:
plug = median of the other bidders' explicit prices for the same scope item.
"""

from datetime import date
from pathlib import Path

import pytest
import yaml

from plumb.agents.bids import XBid, XLine, XStatement, XTerm, _apply_plugs, _build_bid, _finish, _recommend
from plumb.agents.common import Cite
from plumb.schemas import Document, Page, ScopeItem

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
    rows += [f"Total base bid: ${total:,}", f"Lead time: {b['lead_time']}", f"Prices valid for {VALIDITY[letter]} days", f"Escalation: {b['escalation']}"]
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


@pytest.fixture(scope="module")
def leveled():
    built = [_build_bid(*make_bid(k), SCOPE, {"S1"}, AWARD) for k in "ABCDEF"]
    bids = [b for b, _ in built]
    _apply_plugs(bids, SCOPE)
    for b, sigs in built:
        _finish(b, sigs, NAMES)
    return {b.bidder: b for b in bids}


def test_leveled_totals_match_hand_calculation(leveled):
    expected = {"A": 1_842_600, "B": 1_849_200, "C": 1_788_150, "D": 1_911_250, "E": 1_809_500, "F": 1_845_400}
    assert {k: leveled[k].leveled_total for k in expected} == expected


def test_plugs_use_median_of_other_bids(leveled):
    c = {p.scope_id: p.amount for p in leveled["C"].plugs}
    assert c == {"S2": 20_250, "S4": 46_000, "S8": 33_000}
    f = {p.scope_id: p.amount for p in leveled["F"].plugs}
    assert f == {"S5": 6_800, "S6": 14_850}
    assert all(not p.needs_estimator for b in leveled.values() for p in b.plugs)


def test_silence_is_not_inclusion(leveled):
    status = {c.scope_id: c.status for c in leveled["F"].coverage}
    assert status["S5"] == "SILENT" and status["S6"] == "SILENT"
    assert any("training" in q.lower() for q in leveled["F"].clarifications)


def test_arithmetic_error_is_flagged_not_fixed(leveled):
    d = leveled["D"]
    assert d.line_items_sum == 1_906_250 and "5,000" in d.arithmetic_flag
    assert d.leveled_total == 1_911_250  # the stated total is carried; the slip goes to clarification


def test_commercial_risks(leveled):
    b = leveled["B"]
    assert b.validity_expires == date(2026, 12, 18)
    assert any("before the planned award" in f for f in b.risk_flags)
    assert any("not firm" in f for f in b.risk_flags)
    assert any(f.startswith("Qualification") for f in leveled["E"].risk_flags)
    assert leveled["A"].lead_time.basis == "after_approval" and leveled["B"].lead_time.basis == "aro"
    assert any("3 days after the planned award" in f for f in leveled["A"].risk_flags)  # 2026-11-19 + 60 days


def test_alternates_do_not_change_the_base(leveled):
    d = leveled["D"]
    assert [s.amount for s in d.statements if s.kind == "alternate"] == [-24_000, 18_500]


def test_leveling_alone_picks_lowest_unblocked_and_says_what_it_did_not_check(leveled):
    rec = _recommend(list(leveled.values()), NAMES)
    assert rec.choice == "C"  # E levels lower than A but is qualified; compliance is not known to the leveler
    assert any("technical compliance" in r.lower() for r in rec.reasons)
