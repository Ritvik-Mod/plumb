"""The benchmark scorer, checked against the answer keys that ship in data/packages/*/truth/."""

import json

from alpha_fixtures import leveling_report
from plumb.bench import ece, fit_platt, match_requirement, score_compliance, score_leveling, truth_for


def test_leveling_engine_reproduces_the_answer_key_exactly():
    """The fixture readings are exact, so any miss here is a leveling-rule bug, not a reading error."""
    lev = json.loads(leveling_report().model_dump_json())
    res, _ = score_leveling(lev, truth_for("alpha")["bids"])
    for k in ("stated_total_exact", "leveled_total_exact", "scope_status_accuracy", "line_price_exact", "plug_exact"):
        assert res[k]["rate"] == 1.0, (k, res["errors"])
    for k in ("exclusions", "silent_items", "arithmetic_errors", "escalation_clauses", "validity_lapses_before_award"):
        assert res[k]["precision"] == 1.0 and res[k]["recall"] == 1.0, k
    assert not res["invented_prices"]


def test_requirements_match_by_text_when_clause_numbers_differ():
    gold = truth_for("alpha")["compliance"]["requirements"]
    g = match_requirement({"clause": "2.2.3.a", "text": "Bus bars: copper with silver-plated contact surfaces."}, gold)
    assert g["clause"] == "2.2.2.3.a"  # nested numbering misread; the verbatim text still finds it
    assert match_requirement({"clause": "9.9.9", "text": "Paint the enclosure purple."}, gold) is None


def test_calibration_measures():
    assert ece([(0.9, True)] * 9 + [(0.9, False)]) == 0.0
    fit = fit_platt([(0.9, True)] * 20 + [(0.9, False)] * 20)  # says 90%, right half the time
    import math
    p = 1 / (1 + math.exp(-(fit["a"] * math.log(9) + fit["b"])))
    assert p < 0.75


def test_compliance_benchmark_counts_missing_reports_and_requires_verified_pages():
    req = {"id": "R1", "text": "Use copper bus bars.", "clause": "2.2.3", "expected": {
        "A": {"verdict": "COMPLIES", "page": 2}, "B": {"verdict": "DEVIATES", "page": 4},
    }}
    key = {"requirements": [req], "submittals": {
        "A": {"file": "A.pdf", "expected_review_code": "approved"},
        "B": {"file": "B.pdf", "expected_review_code": "revise and resubmit"},
    }}
    good = {"requirement": req, "verdict": "COMPLIES", "submittal_evidence": {"page": 2, "verified": False}, "confidence": 0.7}
    repeated = {"submittal_doc": "A.pdf", "findings": [good], "action_code": "APPROVED"}
    metrics, confidence = score_compliance({"A": repeated, "repeat": repeated}, key)

    assert metrics["submittal_reports_found"] == {"rate": 0.5, "hits": 1, "n": 2}
    assert metrics["end_to_end_verdict_accuracy"] == {"rate": 0.5, "hits": 1, "n": 2}
    assert metrics["review_stamp_correct"]["n"] == 2
    assert metrics["stamps"]["B"]["ours"] is None
    assert metrics["deviations_caught_automatically"]["fn"] == 1
    assert metrics["evidence_page_exact"] == {"rate": 0.0, "hits": 0, "n": 2}
    assert confidence == [(0.7, True)]
