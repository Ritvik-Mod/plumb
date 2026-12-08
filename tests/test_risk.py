from datetime import date
from pathlib import Path

from plumb.agents.leadtime import _as_lead_time, forecast_lead_time
from plumb.agents.risk import load_equipment, simulate, submittal_state
from plumb.schemas import EquipmentItem
from plumb.units import lead_time_basis, parse_weeks_all

AS_OF = date(2026, 12, 5)
PKG = Path(__file__).parents[1] / "data" / "packages"


def chiller(**kw) -> EquipmentItem:
    base = dict(tag="CH-1", description="Air-cooled chiller 500 ton", category="chiller", vendor="Polar Ridge",
                order_date=date(2026, 7, 1), quoted_lead_time="30-36 wks after approved submittals",
                submittal_status="Approved", submittal_date=date(2026, 8, 12), required_on_job=date(2027, 6, 1))
    return EquipmentItem(**(base | kw))


def test_an_approved_submittal_starts_the_factory_clock_on_its_approval_date():
    r = simulate(chiller(), AS_OF)
    assert r.p_late < 0.2 and r.arrival_p50 < date(2027, 5, 1)
    assert any("approved 2026-08-12" in d for d in r.drivers)


def test_a_missing_approval_date_is_read_cautiously_and_asked_for():
    dated, undated = simulate(chiller(), AS_OF), simulate(chiller(submittal_date=None), AS_OF)
    assert undated.p_late > dated.p_late
    assert any("approval date" in a for a in undated.actions)


def test_pending_approval_does_not_start_manufacturing():
    assert submittal_state("Not yet submitted") == "not_started"
    pending = simulate(chiller(submittal_status="Not yet approved"), AS_OF)
    assert pending.review_cycles_expected > 0
    assert pending.arrival_p50 > simulate(chiller(), AS_OF).arrival_p50


def test_zero_week_lead_time_requests_input_when_no_reference_exists():
    forecast = forecast_lead_time("Custom cabinet", quoted="0 weeks")
    assert forecast.p50_weeks is None
    assert forecast.handoff.needs_human


def test_an_item_past_every_forecast_asks_whether_it_shipped():
    r = simulate(chiller(order_date=date(2025, 1, 6), submittal_date=date(2025, 2, 10)), AS_OF)
    assert r.arrival_p10 > AS_OF
    assert r.handoff.needs_human and "shipped" in r.handoff.question


def test_several_quoted_lead_times_span_all_of_them_and_go_to_a_person():
    text = "Pending award - BP-26-01 bids: 30-32 to 52-56 wks after approved submittals; 42 wks ARO"
    assert parse_weeks_all(text) == [(30, 56), (42, 42)]
    lt = _as_lead_time(text)
    assert (lt.low_weeks, lt.high_weeks, lt.options, lt.basis) == (30, 56, 2, "after_approval")
    fc = forecast_lead_time("SWGR-1A", "lv_switchgear", text)
    assert fc.p10_weeks == 30 and fc.p90_weeks >= 56
    assert fc.handoff.needs_human and "Which" in fc.handoff.question


def test_lead_time_text_is_never_read_optimistically():
    assert parse_weeks_all("BP-26-01 bids: 30 to 32 wks") == [(30, 32)]  # an identifier is not a lead time
    assert lead_time_basis("around 36 weeks") == "unknown"  # 'aro' inside a word is not ARO
    assert lead_time_basis("42 wks ARO; 38 wks after approval") == "after_approval"


def test_published_ranges_stretch_only_the_slow_tail():
    fc = forecast_lead_time("DG set", "generator", "20-24 weeks after approved drawings")
    assert fc.p90_weeks > 40  # the market runs longer than this quote
    assert fc.p10_weeks > 17  # but the quote, not the market, bounds the fast end


def test_trackers_with_different_headers_give_the_same_fields():
    alpha = {i.tag: i for i in load_equipment(PKG / "alpha/schedule/Equipment_Schedule_Alpha.xlsx")}
    beta = {i.tag: i for i in load_equipment(PKG / "beta/schedule/Equipment_Schedule_Beta.xlsx")}
    ch, tr, swbd = alpha["CH-1..3"], beta["TR-1"], beta["SWBD-1"]
    assert (ch.submittal_status, ch.submittal_date, ch.required_on_job) == ("Approved", date(2026, 8, 12), date(2027, 6, 1))
    assert (tr.submittal_date, tr.required_on_job, tr.vendor) == (date(2026, 10, 28), date(2027, 7, 15), "Sinhagad Transformers Pvt. Ltd.")
    assert tr.quoted_lead_time == "16-18 weeks from drawing approval"
    assert swbd.order_date is None and swbd.planned_order_date == date(2027, 1, 8)


def test_two_column_schedule_uses_exact_header_aliases(tmp_path):
    path = tmp_path / "schedule.csv"
    path.write_text("Tag notes,Equipment ID,Need By\nIgnore this,CH-1,2027-06-01\n")
    item, = load_equipment(path)
    assert (item.tag, item.required_on_job) == ("CH-1", date(2027, 6, 1))
