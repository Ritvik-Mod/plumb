from datetime import date
from pathlib import Path

import pytest

from plumb.agents.leadtime import _as_lead_time, forecast_lead_time
from plumb.agents.risk import assess_delivery_risk, load_equipment, simulate, submittal_state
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


def test_schedule_infers_date_order_and_skips_repeated_headers(tmp_path):
    path = tmp_path / "schedule.csv"
    path.write_text(
        "Tag,Need By,Lead Time\n"
        "0,17/03/2027,20 weeks ARO\n"
        "Tag,Need By,Lead Time\n"
        "CAB-2,04/05/2027,3 months ARO\n"
    )
    first, second = load_equipment(path)
    assert (first.tag, first.required_on_job) == ("0", date(2027, 3, 17))
    assert (second.tag, second.required_on_job, second.source.locator) == ("CAB-2", date(2027, 5, 4), "row 4")


def test_schedule_warns_and_hands_off_ambiguous_dates(tmp_path):
    path = tmp_path / "schedule.csv"
    path.write_text("Tag,Need By,Lead Time\nCAB-1,04/05/2027,20 weeks ARO\n")
    report = assess_delivery_risk(path, as_of=AS_OF)
    item, = report.items
    assert item.required_on_job is None and item.p_late is None
    assert item.handoff.needs_human
    assert report.meta.warnings and "YYYY-MM-DD" in report.meta.warnings[0]
    with pytest.raises(ValueError, match="review date"):
        assess_delivery_risk(path, as_of="2026-12-05-extra")


def test_future_actual_dates_do_not_start_the_factory_clock():
    dated = chiller(order_date=date(2027, 3, 1), submittal_date=date(2027, 4, 1))
    risk = simulate(dated, AS_OF)
    assert not risk.ordered and risk.order_date is None
    assert risk.review_cycles_expected >= 1
    assert risk.arrival_p50 > date(2027, 11, 1)
    assert risk.handoff.needs_human and "actual" in risk.handoff.reason
    assert any("simulated as ordered on 2027-03-01" in d for d in risk.drivers)
    assert submittal_state("Released for review") == "in_review"


def test_shipment_terms_are_neither_competing_lead_times_nor_double_counted():
    inclusive = chiller(quoted_lead_time="36 weeks after approval delivered to site")
    quoted_transit = chiller(quoted_lead_time="36 weeks after approval plus 3 weeks transit")
    labelled_transit = chiller(quoted_lead_time="36 weeks after approval; shipping time: 3 weeks")
    inclusive_risk, separate_risk = simulate(inclusive, AS_OF), simulate(quoted_transit, AS_OF)
    assert inclusive_risk.forecast.p50_weeks == separate_risk.forecast.p50_weeks == 36
    assert separate_risk.forecast.quoted.options == 1
    assert (separate_risk.arrival_p50 - inclusive_risk.arrival_p50).days == 21
    assert simulate(labelled_transit, AS_OF).arrival_p50 == separate_risk.arrival_p50


@pytest.mark.parametrize("quote", ["-4 weeks", "1,000 weeks", "9999999999 weeks", "at least 30 weeks", "48-36 weeks"])
def test_unusable_quote_routes_to_review_instead_of_becoming_a_number(quote):
    fc = forecast_lead_time("Custom cabinet", quoted=quote)
    assert fc.quoted is None and fc.p50_weeks is None and fc.handoff.needs_human
    assert any("quoted lead time is unreadable" in entry for entry in fc.basis)


def test_very_short_lead_time_percentiles_stay_positive_and_late_is_calendar_based():
    fast = EquipmentItem(tag="CAB-1", required_on_job=date(2026, 12, 6), submittal_status="approved",
                         quoted_lead_time="1 day ARO includes shipping")
    result = simulate(fast, AS_OF)
    assert result.forecast.p10_weeks > 0 and result.arrival_p50 == fast.required_on_job
    assert result.p_late == 0
    broad = forecast_lead_time("Custom cabinet", quoted="1 day to 36 weeks")
    assert 0 < broad.p10_weeks < broad.p50_weeks < broad.p90_weeks
    assert broad.handoff.needs_human and "wide" in broad.handoff.reason


def test_arrival_outside_the_calendar_leaves_a_handoff():
    item = chiller(order_date=None, planned_order_date=date.max, required_on_job=date.max, submittal_status=None)
    result = simulate(item, AS_OF)
    assert result.arrival_p50 is None and result.p_late is None
    assert result.handoff.needs_human and "calendar" in result.handoff.reason
