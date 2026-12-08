from plumb.units import compare, lead_time_basis, parse_quantity, parse_weeks, to_canonical


def test_spec_amperes_vs_datasheet_kiloamperes():
    required = to_canonical("65,000", "rms symmetrical amperes")
    offered = parse_quantity("Short-circuit rating: 50 kA rms sym")
    assert required.value == 65_000 and required.unit == "A"
    assert offered.value == 50_000 and offered.unit == "A"
    assert compare(required, offered, ">=") is False
    assert compare(required, parse_quantity("rated 65 kAIC"), ">=") is True


def test_wye_voltage_reads_line_to_line_value():
    q = parse_quantity("480Y/277 volts AC, 3-phase, 4-wire")
    assert (q.value, q.unit) == (480, "V")


def test_different_units_are_not_compared():
    assert compare(to_canonical(4000, "A"), parse_quantity("480 V"), ">=") is None


def test_lead_time_parsing():
    assert parse_weeks("36-40 weeks after receipt of approved submittals") == (36, 40)
    assert parse_weeks("30 to 32 wks") == (30, 32)
    assert parse_weeks("42 weeks ARO") == (42, 42)
    assert parse_weeks("9–10 months") == (39.1, 43.4)
    assert parse_weeks("14 calendar days to 4 weeks") == (2, 4)
    assert parse_weeks("10 business days") == (2, 2)
    assert parse_weeks("to be confirmed") is None


def test_lead_time_basis():
    assert lead_time_basis("42 weeks ARO") == "aro"
    assert lead_time_basis("36-40 weeks after approved submittals") == "after_approval"
    assert lead_time_basis("44 weeks") == "unknown"
