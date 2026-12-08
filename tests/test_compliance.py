import plumb.agents.compliance as compliance
from plumb.agents.common import Cite
from plumb.schemas import Document, Evidence, Page, Requirement


def rating_requirement(verified=True):
    text = "Short-circuit current rating: minimum 65 kA."
    return Requirement(req_id="R01", clause="2.1.a", text=text, attribute="short_circuit_rating", kind="numeric",
                       operator=">=", value="65", unit="kA", critical=True,
                       evidence=Evidence(doc_id="spec", page=1, quote=text, verified=verified))


def test_extracted_numeric_value_must_be_present_in_the_cited_submittal():
    text = "Switchgear short-circuit current rating: 50 kA."
    doc = Document(doc_id="sub", filename="sub.txt", path="sub.txt", kind="text", sha256="0", pages=[Page(number=1, text=text)])
    extraction = compliance.XFinding(req_id="R01", status="meets", offered="65 kA", cite=Cite(page=1, quote=text), reason="Meets the spec.")
    finding = compliance._judge(rating_requirement(), extraction, doc, None)
    assert finding.verdict == "NEEDS_REVIEW"
    assert finding.handoff.needs_human


def test_no_verified_spec_requirements_cannot_produce_an_approval(tmp_path, monkeypatch):
    spec, submittal = tmp_path / "spec.txt", tmp_path / "submittal.txt"
    spec.write_text("Technical specification.\n")
    submittal.write_text("Manufacturer datasheet.\n")

    def unexpected_read(*args, **kwargs):
        raise AssertionError("The submittal should not be read without a verified requirement.")

    monkeypatch.setattr(compliance, "_read_submittal", unexpected_read)
    empty = compliance.check_submittal(spec, submittal, requirements=[])
    unverified = compliance.check_submittal(spec, submittal, requirements=[rating_requirement(verified=False)])
    assert empty.action_code == unverified.action_code == "NEEDS_REVIEW"
    assert empty.handoff.needs_human and unverified.handoff.needs_human
    assert unverified.findings[0].verdict == "NEEDS_REVIEW"


def test_mixed_clause_labels_sort_without_comparing_strings_and_integers():
    labels = ["A.1", "2.10", "2.a", "2.2"]
    assert sorted(labels, key=compliance._clause_key) == ["2.2", "2.10", "2.a", "A.1"]


def test_a_negated_standard_is_never_confirmed_by_the_text_rule():
    req = rating_requirement().model_copy(update={"kind": "standard", "value": "UL 1558", "text": "Equipment shall be listed to UL 1558."})
    result, _, _ = compliance._rule_verdict(req, "UL 1558", "Model X is not listed to UL 1558.")
    assert result == "NEEDS_REVIEW"


def test_missing_model_output_cannot_be_treated_as_a_reviewed_submittal():
    doc = Document(doc_id="sub", filename="sub.txt", path="sub.txt", kind="text", sha256="0", pages=[])
    finding = compliance._judge(rating_requirement(), None, doc, None)
    assert finding.verdict == "NEEDS_REVIEW"
    assert finding.handoff.needs_human


def test_conflicting_findings_for_one_requirement_force_review(tmp_path, monkeypatch):
    spec, submittal = tmp_path / "spec.txt", tmp_path / "submittal.txt"
    spec.write_text(rating_requirement().text)
    deficient, compliant = "Rating of standard breaker: 50 kA.", "Rating of optional breaker: 65 kA."
    submittal.write_text(f"{deficient}\n{compliant}")
    readings = [
        compliance.XFinding(req_id="R01", status="deviates", offered="50 kA", cite=Cite(page=1, quote=deficient), reason="Standard."),
        compliance.XFinding(req_id=" r01 ", status="meets", offered="65 kA", cite=Cite(page=1, quote=compliant), reason="Optional."),
    ]
    monkeypatch.setattr(compliance, "_read_submittal", lambda *a, **kw: compliance.XFindings(vendor="Acme", findings=readings))

    result = compliance.check_submittal(spec, submittal, requirements=[rating_requirement()], second_read=False)

    assert result.findings[0].verdict == "NEEDS_REVIEW"
    assert result.action_code == "NEEDS_REVIEW"
    assert result.handoff.needs_human
