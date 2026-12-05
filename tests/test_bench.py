"""The benchmark scorer, checked against the answer keys that ship in data/packages/*/truth/."""

import json

from alpha_fixtures import leveling_report
from plumb.bench import ece, fit_platt, match_requirement, score_leveling, truth_for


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
