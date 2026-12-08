from plumb.confidence import Signals, confidence, decide_handoff
from plumb.schemas import Document, Evidence, Page
from plumb.trust import number_supported, verify

DOC = Document(
    doc_id="quote_c",
    filename="C_Meridian_Quote.pdf",
    path="/x/C_Meridian_Quote.pdf",
    kind="pdf",
    sha256="0",
    pages=[
        Page(number=1, text="MERIDIAN POWER SYSTEMS\nQuotation Q-4471 for 480 V switchgear."),
        Page(number=2, text="Switchgear assembly rated 50 kA RMS symmetrical, alu-\nminum bus, tin plated.\nFreight: FOB factory."),
        Page(number=3, text="T0TAL BID PRICE $1,688,9OO (scan)", source="ocr"),
    ],
)
DOCS = {DOC.doc_id: DOC}


def ev(quote, page, doc_id="quote_c"):
    return verify(Evidence(doc_id=doc_id, page=page, quote=quote), DOCS)


def test_exact_quote_on_cited_page_is_verified():
    e = ev("rated 50 kA RMS symmetrical", 2)
    assert e.verified and e.match_score == 100 and e.page == 2


def test_hyphenation_and_case_are_normalised():
    assert ev("Aluminum bus, tin plated", 2).verified


def test_wrong_page_is_corrected():
    e = ev("Freight: FOB factory", 1)
    assert e.verified and e.page == 2 and "corrected" in e.note


def test_invented_quote_is_rejected():
    assert not ev("Bus bars are silver-plated copper throughout", 2).verified


def test_real_sentence_with_changed_number_is_rejected():
    e = ev("Switchgear assembly rated 65 kA RMS symmetrical", 2)
    assert not e.verified
    assert "number" in e.note


def test_a_number_elsewhere_on_the_line_cannot_verify_a_modified_quote():
    doc = DOC.model_copy(update={"pages": [Page(number=1, text="Main interrupting rating is 50 kA RMS symmetric. Alternate is 65 kA.")]})
    quote = Evidence(doc_id=doc.doc_id, page=1, quote="Main interrupting rating is 65 kA RMS symmetric.")
    assert not verify(quote, {doc.doc_id: doc}).verified


def test_a_quote_that_truncates_a_printed_number_is_rejected():
    doc = DOC.model_copy(update={"pages": [Page(number=1, text="Total bid price $1,688,900.")]})
    quote = Evidence(doc_id=doc.doc_id, page=1, quote="Total bid price $1,688")
    assert not verify(quote, {doc.doc_id: doc}).verified


def test_unknown_document_is_not_trusted():
    e = verify(Evidence(doc_id="other", page=1, quote="anything at all"), {**DOCS, "b": DOC})
    assert not e.verified


def test_numbers_must_appear_in_quote():
    assert number_supported(65000, "rated 65 kA")
    assert not number_supported(50000, "rated 65 kA")
    assert number_supported(1688900, "Total bid price $1,688,900")


def test_unverified_evidence_caps_confidence_and_hands_off():
    good = confidence(Signals(method="rule", evidence_verified=True, match_score=100, value_checked=True))
    bad = confidence(Signals(method="llm", evidence_verified=False, match_score=40))
    assert good >= 0.9 and bad < 0.5
    assert decide_handoff(bad).needs_human and not decide_handoff(good).needs_human
    assert decide_handoff(0.99, verdict="NEEDS_REVIEW").needs_human


def test_dot_leaders_do_not_break_quotes():
    doc = Document(doc_id="b", filename="b.eml", path="/x", kind="email", sha256="0",
                   pages=[Page(number=1, text="  Freight to jobsite - FOB jobsite ............................ $21,500.00", source="email")])
    e = verify(Evidence(doc_id="b", page=1, quote="Freight to jobsite - FOB jobsite $21,500.00"), {"b": doc})
    assert e.verified and e.match_score == 100
