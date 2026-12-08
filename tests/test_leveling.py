"""Leveling math on Project Alpha, with the model's reading replaced by exact extractions.

This checks everything after the model: quote checks, coverage, plugs, arithmetic,
validity and ranking. Plug = median of the other bidders' explicit prices for the same item.
"""

from datetime import date

import pytest

from alpha_fixtures import AWARD, NAMES, SCOPE, leveled_alpha, make_bid
from plumb.agents.bids import _apply_plugs, _build_bid, _recommend
from plumb.agents.common import Cite
from plumb.schemas import LeveledBid, ScopeCoverage


@pytest.fixture(scope="module")
def leveled():
    return leveled_alpha()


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
    assert rec.choice == "A"
    assert any("C levels lower" in reason and "before the planned award" in reason for reason in rec.reasons)
    assert any("technical compliance" in r.lower() for r in rec.reasons)


def test_partially_unverified_scope_price_is_not_used_to_price_another_bid():
    doc, quote = make_bid("A")
    freight = next(line for line in quote.lines if line.scope_id == "S2")
    quote.lines.append(freight.model_copy(update={"amount": freight.amount + 1, "cite": Cite(page=1, quote=freight.cite.quote)}))
    supplier, _ = _build_bid(doc, quote, SCOPE, {"S1"}, AWARD)
    comparison = LeveledBid(bidder="Other", doc_id="other", coverage=[ScopeCoverage(scope_id="S2", status="SILENT")])
    _apply_plugs([supplier, comparison], SCOPE)
    assert comparison.plugs[0].needs_estimator
    assert comparison.plugs[0].amount is None
    assert supplier.line_items_sum is None
