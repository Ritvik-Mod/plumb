"""The conductor's cross-checks on Project Alpha, with every model step replaced by exact readings.

Requirements are real clauses from the Alpha spec (their quotes are verified against the
PDF); the submittal findings go through the real verdict rules; leveling is the exact
leveling from alpha_fixtures. What is tested is the conductor's own logic: who is blocked
and why, the recommendation, the conflicts it reports and the drafts it queues.
"""

from pathlib import Path

import pytest

import plumb.agents.conductor as conductor
from alpha_fixtures import leveling_report
from plumb.agents.common import Cite, to_evidence
from plumb.agents.compliance import XFinding, _judge, action_code
from plumb.ingest import load_document
from plumb.schemas import ComplianceReport, Document, LeveledBid, Page, Requirement, RunMeta

ROOT = Path(__file__).parents[1]
SPEC = ROOT / "data/packages/alpha/spec/Section_26_23_00_Project_Alpha.pdf"


@pytest.fixture(scope="module")
def reqs():
    spec = load_document(SPEC)

    def req(rid, clause, page, text, attribute, kind, operator=None, value=None, unit=None):
        ev = to_evidence(Cite(page=page, quote=text), spec)
        assert ev.verified, f"not in the spec: {text}"
        return Requirement(req_id=rid, clause=clause, text=text, attribute=attribute, kind=kind, operator=operator,
                           value=value, unit=unit, critical=True, evidence=ev)

    return [
        req("R01", "2.2.1.c", 7, "Short-circuit current rating: 65,000 rms symmetrical amperes.", "short_circuit_rating", "numeric", ">=", "65,000", "rms symmetrical amperes"),
        req("R02", "2.2.3.a", 8, "Bus bars: copper with silver-plated contact surfaces.", "bus_material", "enum", "==", "copper with silver-plated contact surfaces"),
        req("R03", "2.2.2.g", 8, "Switchgear: Arc-resistant Type 2B, tested in accordance with IEEE C37.20.7.", "arc_resistance", "enum", "==", "Type 2B"),
        req("R04", "2.3.2", 9, "Provide the distribution sections consisting of drawout air power circuit breakers as indicated.", "feeder_breaker_type", "enum", "==", "drawout air power circuit breakers"),
        req("R05", "1.7", 7, "covering parts, labor, and travel for a period of 5 years", "warranty_period", "numeric", ">=", "5", "years"),
    ]


def report(name: str, vendor: str, rows: list[tuple[str, str, str, str]], reqs) -> ComplianceReport:
    """rows: (req_id, status the model gave, value offered, line printed in the submittal)"""
    sub = Document(doc_id=name, filename=f"{name}.pdf", path="/x", kind="pdf", sha256="0",
                   pages=[Page(number=1, text="\n".join(r[3] for r in rows))])
    by_id = {r[0]: XFinding(req_id=r[0], status=r[1], offered=r[2], cite=Cite(page=1, quote=r[3]), reason="test") for r in rows}
    findings = [_judge(q, by_id.get(q.req_id), sub, None) for q in reqs]
    code, why = action_code(findings)
    return ComplianceReport(spec_doc=SPEC.name, submittal_doc=sub.filename, vendor=vendor, findings=findings, counts={},
                            action_code=code, action_rationale=why, confidence=0.9, meta=RunMeta(tool="t", provider="t", model="t"))


@pytest.fixture(scope="module")
def review(reqs, tmp_path_factory):
    reports = {
        "A_Ridgeline_SWGR_Submittal.pdf": report("A_Ridgeline_SWGR_Submittal", "A", [
            ("R01", "meets", "65,000 A", "Short-circuit current rating 65,000 A rms symmetrical"),
            ("R02", "meets", "copper, silver-plated", "Bus: copper, silver-plated contact surfaces"),
            ("R03", "meets", "Type 2B", "Arc-resistant Type 2B per IEEE C37.20.7"),
            ("R04", "meets", "drawout", "Feeder breakers: drawout air power circuit breakers"),
            ("R05", "meets", "5 years", "Warranty: 5 years from substantial completion"),
        ], reqs),
        "C_Meridian_SWGR_Submittal.pdf": report("C_Meridian_SWGR_Submittal", "C", [
            ("R01", "deviates", "50 kA", "Short circuit rating: 50 kA RMS symmetrical"),
            ("R02", "deviates", "aluminum, tin-plated", "Main bus: aluminum, tin-plated joints"),
            ("R03", "deviates", "Type 2", "Arc resistant construction: Type 2 per IEEE C37.20.7"),
            ("R04", "meets", "drawout", "Feeder breakers: drawout air power circuit breakers"),
            ("R05", "deviates", "18 months", "Warranty: 18 months from shipment"),
        ], reqs),
    }
    sched = tmp_path_factory.mktemp("sched") / "Equipment_Schedule.csv"
    sched.write_text(
        "Tag,Description,Category,Planned PO,Quoted Lead Time,Submittal Status,Required On Job\n"
        "SWGR-1A,480 V switchgear Data Hall 1,lv_switchgear,2027-03-15,36-40 weeks,not started,2028-01-10\n"
        "SWGR-1B,480 V switchgear Data Hall 2,lv_switchgear,2027-03-15,36-40 weeks,not started,2028-02-07\n"
        "MVS-1,15 kV switchgear,mv_switchgear,,52-60,approved,2027-12-01\n"
    )
    mp = pytest.MonkeyPatch()
    mp.setattr(conductor, "level_bids", lambda bids, rfq=None, award_date=None, as_of=None: leveling_report())
    mp.setattr(conductor, "extract_requirements", lambda doc: reqs)
    mp.setattr(conductor, "check_submittal", lambda spec, subs, requirements=None: reports[Path(subs[0]).name])
    yield conductor.review_package(bids=["bids.pdf"], spec=[SPEC], submittals=[Path(n) for n in reports], schedule=[sched])
    mp.undo()


def test_compliance_stamps(review):
    assert review.compliance["A"].action_code == "APPROVED"
    c = review.compliance["C"]
    assert c.action_code == "REVISE_AND_RESUBMIT"
    method = {f.requirement.req_id: f.method for f in c.findings}
    assert method["R01"] == "rule:numeric" and method["R02"] == "rule:text" and method["R05"] == "rule:numeric"


def test_need_date_comes_from_the_schedule(review):
    assert str(review.need_by) == "2028-01-10"


def test_overriding_need_date_keeps_the_schedules_planned_order_date(monkeypatch, review):
    from datetime import date

    from plumb.schemas import EquipmentItem

    monkeypatch.setattr(conductor, "extract_requirements", lambda doc: [])
    monkeypatch.setattr(conductor, "check_submittal", lambda *a, **kw: review.compliance["A"])
    monkeypatch.setattr(conductor, "load_equipment", lambda path: [
        EquipmentItem(tag="SWGR-1A", description="Switchgear", category="lv_switchgear",
                      planned_order_date=date(2027, 3, 15), required_on_job=date(2028, 1, 10)),
    ])

    result = conductor.review_package(bids=["bids.pdf"], spec=[SPEC], submittals=["A_submittal.pdf"],
                                      schedule=["schedule.xlsx"], need_by="2028-01-11")

    assert result.need_by == date(2028, 1, 11)
    assert any("schedule's order-by date (2027-03-15)" in conflict for conflict in result.conflicts)


def test_recommends_lowest_leveled_bid_without_blocking_issues(review):
    assert review.recommendation.choice == "A"
    blocked = {o.bidder: o.blocking for o in review.options}
    assert blocked["C"] and "revise and resubmit" in blocked["C"][0].lower()
    assert any("2.3.2" in b for b in blocked["E"])  # fixed-mount MCCB feeders vs drawout power breakers
    assert any("chance of arriving after" in b for b in blocked["E"])
    assert any("before the planned award" in b for b in blocked["B"])  # B's price lapses on 2026-12-18
    assert not blocked["A"] and not blocked["D"]


def test_explains_the_bids_it_passed_over(review):
    text = " ".join(review.recommendation.reasons)
    assert "Lowest on paper was C" in text
    assert "E levels lower" in text


def test_reports_cross_document_conflicts(review):
    text = " ".join(review.conflicts)
    assert "C's price is for equipment its own submittal shows does not meet" in text
    assert "E's qualification" in text and "2.3.2" in text
    assert "schedule's order-by date (2027-03-15) is too late" in text


def test_drafts_are_idempotent_and_never_invent_addresses(review):
    ids = [d.draft_id for d in review.outbox]
    assert len(ids) == len(set(ids)) and len(ids) >= 5
    assert all(d.status == "awaiting_approval" for d in review.outbox)
    assert all("no email address in the bid" in d.to or d.to.startswith("Project team") for d in review.outbox)
    reports = {bidder: [report] for bidder, report in review.compliance.items()}
    again = conductor._drafts(review.package, review.leveling, reports, review.recommendation, review.conflicts[-1], conductor.settings().today)
    assert {d.draft_id for d in again} <= set(ids)


def test_write_ui_fixture(review):
    """Saved for building the web UI without a model key (out/ is git-ignored)."""
    out = ROOT / "out" / "fixtures"
    out.mkdir(parents=True, exist_ok=True)
    meta = review.meta.model_copy(update={"provider": "fixture", "model": "Synthetic test fixture"})
    (out / "alpha_review_stub.json").write_text(review.model_copy(update={"meta": meta}).model_dump_json(indent=2))


def test_a_slip_that_could_change_the_winner_goes_to_a_person():
    """Beta's case: P is lowest at its stated total, but R's line items, if right, would put R ahead."""
    from plumb.schemas import LeveledBid, OptionAssessment

    p = OptionAssessment(bidder="P", leveled_total=412500, paper_total=412500)
    r = OptionAssessment(bidder="R", leveled_total=412750, paper_total=410000)
    bids = {"P": LeveledBid(bidder="P", doc_id="p", base_total=412500, leveled_total=412500),
            "R": LeveledBid(bidder="R", doc_id="r", base_total=410000, line_items_sum=405000, leveled_total=412750,
                            arithmetic_flag="Line items add up to $405,000 but the stated total is $410,000.")}
    qs = conductor._ranking_questions(p, [p, r], bids)
    assert len(qs) == 1 and "$407,750" in qs[0] and "Ask R" in qs[0]
    assert conductor._ranking_questions(r, [r, p], bids) == []  # a slip that only makes the chosen bid cheaper changes nothing


def test_package_review_excludes_unverified_totals_from_award(monkeypatch):
    leveling = leveling_report()
    bid = next(b for b in leveling.bids if b.bidder == "A")
    bid.base_evidence.verified = False
    monkeypatch.setattr(conductor, "level_bids", lambda *args, **kwargs: leveling)
    result = conductor.review_package(bids=["bids.pdf"])
    option = next(o for o in result.options if o.bidder == "A")
    assert any("base bid total could not be verified" in issue for issue in option.blocking)
    assert result.recommendation.choice != "A"
    assert result.recommendation.handoff.needs_human


def test_shared_company_prefix_cannot_assign_a_submittal_to_the_wrong_bidder():
    one = LeveledBid(bidder="Acme Power", doc_id="a")
    two = LeveledBid(bidder="Acme Controls", doc_id="b")
    assert conductor._match_bidder("Acme Controls", "Acme_submittal.pdf", [one, two]) is two
    assert conductor._match_bidder(None, "Acme_submittal.pdf", [one, two]) is None
    assert conductor._match_bidder("Acme Controls", "Acme Power submittal.pdf", [one, two]) is None


@pytest.mark.parametrize("reverse", [False, True])
def test_later_submittal_cannot_erase_a_blocking_review(review, reqs, monkeypatch, reverse):
    leveling = leveling_report()
    bad = review.compliance["C"].model_copy(update={"vendor": "A", "submittal_doc": "A_first_submittal.pdf"})
    good = review.compliance["A"].model_copy(update={"submittal_doc": "A_second_submittal.pdf"})
    reports = {item.submittal_doc: item for item in (bad, good)}
    monkeypatch.setattr(conductor, "level_bids", lambda *a, **kw: leveling)
    monkeypatch.setattr(conductor, "extract_requirements", lambda doc: reqs)
    monkeypatch.setattr(conductor, "check_submittal", lambda spec, subs, requirements: reports[subs[0].name])

    names = sorted(reports, reverse=reverse)
    result = conductor.review_package(bids=["bids.pdf"], spec=[SPEC], submittals=names)

    assert set(report.submittal_doc for report in result.compliance.values()) == set(names)
    assert result.compliance["A"].action_code == "REVISE_AND_RESUBMIT"
    a = next(o for o in result.options if o.bidder == "A")
    assert any("A_first_submittal.pdf" in blocker for blocker in a.blocking)
    assert result.recommendation.choice != "A"
    assert any("A_first_submittal.pdf" in draft.body for draft in result.outbox)


def test_unmatched_submittal_is_retained_without_attributing_it(monkeypatch, review, reqs):
    result_file = "C_Meridian_submittal.pdf"
    mismatched = review.compliance["A"].model_copy(update={"vendor": "A", "submittal_doc": result_file})
    monkeypatch.setattr(conductor, "level_bids", lambda *a, **kw: leveling_report())
    monkeypatch.setattr(conductor, "extract_requirements", lambda doc: reqs)
    monkeypatch.setattr(conductor, "check_submittal", lambda *a, **kw: mismatched)

    result = conductor.review_package(bids=["bids.pdf"], spec=[SPEC], submittals=[result_file])

    assert list(result.compliance) == [f"Unassigned · {result_file}"]
    assert result.recommendation.handoff.needs_human
    assert result_file in result.recommendation.handoff.question
    assert all(o.compliance_action is None for o in result.options)


def test_discover_mixes_missing_role_folders_with_loose_documents(tmp_path):
    (tmp_path / "bids").mkdir()
    for filename in ("bids/offer.pdf", "project_rfq.pdf", "equipment_schedule.xlsx", "README.md", "notes.txt"):
        (tmp_path / filename).touch()
    result = conductor.discover(tmp_path)
    assert [file.name for file in result["bids"]] == ["offer.pdf"]
    assert [file.name for file in result["rfq"]] == ["project_rfq.pdf"]
    assert [file.name for file in result["schedule"]] == ["equipment_schedule.xlsx"]


def test_arithmetic_corrections_can_jointly_change_award_order():
    from plumb.schemas import OptionAssessment

    p = OptionAssessment(bidder="P", leveled_total=100, paper_total=100)
    r = OptionAssessment(bidder="R", leveled_total=110, paper_total=110)
    bids = {"P": LeveledBid(bidder="P", doc_id="p", base_total=100, line_items_sum=106, arithmetic_flag="Mismatch"),
            "R": LeveledBid(bidder="R", doc_id="r", base_total=110, line_items_sum=104, arithmetic_flag="Mismatch")}

    questions = conductor._ranking_questions(p, [p, r], bids)

    assert questions == ["Ask P and R to reconcile their totals. At their line-item amounts, their leveled bids become $106 and $104, respectively."]
