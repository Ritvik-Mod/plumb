from plumb.confidence import decide_handoff


def test_critical_requirements_need_more_confidence_to_skip_a_person():
    assert not decide_handoff(0.75, verdict="MISSING").needs_human
    critical = decide_handoff(0.75, verdict="MISSING", critical=True)
    assert critical.needs_human and "critical" in critical.reason
    assert not decide_handoff(0.91, verdict="DEVIATES", critical=True).needs_human
    assert decide_handoff(0.99, verdict="NEEDS_REVIEW").needs_human
