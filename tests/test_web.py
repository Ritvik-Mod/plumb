import hashlib
import io
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from time import monotonic, sleep

import openpyxl
import pytest
from fastapi import HTTPException, UploadFile

from alpha_fixtures import leveling_report
from plumb import outbox
from plumb.agents import conductor
from plumb.config import Settings
from plumb.llm.core import Cache, _record
from plumb.schemas import PackageReview, Recommendation, RunMeta
from plumb.web import app as web


@pytest.fixture
def local_web(tmp_path, monkeypatch):
    out = tmp_path / "out"
    for name, path in {
        "ROOT": tmp_path, "DATA": tmp_path / "data", "UPLOADS": out / "uploads", "REVIEWS": out / "reviews",
    }.items():
        monkeypatch.setattr(web, name, path)
    monkeypatch.setattr(outbox, "OUT", out)
    monkeypatch.setattr(outbox, "BOX", out / "outbox.json")
    return tmp_path


def upload_file(name: str) -> UploadFile:
    data = b"Sample file"
    return UploadFile(io.BytesIO(data), size=len(data), filename=name)


def test_upload_keeps_full_package_and_rejects_incomplete_uploads(local_web):
    with pytest.raises(HTTPException, match="distinct filename"):
        web.upload([upload_file("Acme.pdf"), upload_file("acme.PDF")])
    with pytest.raises(HTTPException, match="one bid"):
        web.upload([upload_file("request_for_quote.pdf")])
    assert web.packages() == []

    result = web.upload([upload_file("request_for_quote.pdf"), upload_file("Acme.pdf"), upload_file("EquipmentSchedule.xlsm")])
    package, = web.packages()
    assert package["path"] == result["package"]
    assert package["review_id"].startswith("upload-")
    assert package["files"]["rfq"] == ["request_for_quote.pdf"]
    assert package["files"]["bids"] == ["Acme.pdf"]
    assert package["files"]["schedule"] == ["EquipmentSchedule.xlsm"]


def test_saved_review_recovers_missing_sources_and_maps_duplicate_bid_stems(local_web):
    bids = local_web / "data" / "packages" / "sample" / "bids"
    bids.mkdir(parents=True)
    for filename in ("Acme.pdf", "Acme.txt"):
        (bids / filename).write_text("sample")
    web._save_review("sample", {"outbox": []})

    review = json.loads(web.review("sample").body)
    assert review["review_id"] == "sample"
    assert review["sources"]["acme"].endswith("/Acme.pdf")
    assert review["sources"]["acme_2"].endswith("/Acme.txt")


def test_pdf_preview_highlights_exact_quote_and_has_clear_missing_page():
    pdf = "data/packages/alpha/bids/A_Ridgeline_Proposal.pdf"
    response = web.page_png(pdf, 1, "RIDGELINE POWER SYSTEMS")
    assert response.media_type == "image/png"
    assert response.headers["X-Highlight-Top"]
    assert not web.page_png(pdf, 1, "RIDGELINE POWER EQUIPMENT").headers["X-Highlight-Top"]
    with pytest.raises(HTTPException, match="Page not found"):
        web.page_png(pdf, 90)


def test_workbook_keeps_zero_prices_and_source_text_as_text(local_web):
    web._save_review("sample", {"leveling": {"scope": [{"scope_id": "A", "name": "Freight"}], "bids": [{
        "bidder": "=quoted description", "coverage": [{"scope_id": "A", "status": "included", "price": 0}],
        "plugs": [], "base_total": 100, "leveled_total": 100,
    }]}, "options": [], "compliance": {}})
    response = web.export_xlsx("sample")

    with io.BytesIO(response.body) as buffer:
        workbook = openpyxl.load_workbook(buffer)
        sheet = workbook["Leveling"]
        assert sheet["B1"].value == "=quoted description"
        assert sheet["B1"].data_type == "s"
        assert sheet["B2"].value == 0
        workbook.close()


def test_workbook_preserves_decision_evidence_and_additive_price_adjustments(local_web):
    leveling = leveling_report().model_dump(mode="json")
    bid = leveling["bids"][0]
    first_scope = leveling["scope"][0]["scope_id"]
    bid["plugs"] = [{"scope_id": first_scope, "amount": 10.25, "basis": "Signed addendum"},
                    {"scope_id": first_scope, "amount": 20.50, "basis": "Quoted option"}]
    web._save_review("sample", {
        "package": "Switchgear", "leveling": leveling, "options": [], "compliance": {},
        "recommendation": {"choice": "A", "confidence": 0.6, "handoff": {"needs_human": True, "question": "Confirm stock"}},
        "sources": {bid["doc_id"]: "data/packages/sample/bids/A.pdf"}, "source_hashes": {bid["doc_id"]: "a" * 64},
    })
    with io.BytesIO(web.export_xlsx("sample").body) as buffer:
        workbook = openpyxl.load_workbook(buffer)
        assert workbook.sheetnames == ["Leveling", "Options", "Submittal findings", "Decision", "Evidence", "Adjustments"]
        assert workbook["Leveling"]["B2"].value.endswith("$30.75")
        assert workbook["Decision"]["B3"].value == "Provisional award"
        assert workbook["Decision"]["B10"].value == "Confirm stock"
        base_citation = next(row for row in workbook["Evidence"].values if row[0] == "Base total" and row[1] == bid["bidder"])
        assert base_citation[4:8] == ("data/packages/sample/bids/A.pdf", 1, bid["base_evidence"]["quote"], True)
        assert base_citation[-1] == "a" * 64
        assert [row[2] for row in list(workbook["Adjustments"].values)[1:3]] == [10.25, 20.50]
        workbook.close()


def test_both_source_previews_detect_replacement_with_same_size_and_mtime(local_web):
    pdf = "data/packages/demo/bids/A.pdf"
    source = local_web / pdf
    source.parent.mkdir(parents=True)
    original = (Path(__file__).parents[1] / "data/packages/alpha/bids/A_Ridgeline_Proposal.pdf").read_bytes()
    source.write_bytes(original)
    sha256 = hashlib.sha256(original).hexdigest()
    assert web.page_png(pdf, 1, sha256=sha256).status_code == 200
    assert "RIDGELINE" in web.page_text(pdf, 1, sha256=sha256)["text"]

    original_times = source.stat()
    replacement = source.with_name("replacement.pdf")
    replacement.write_bytes(original[:-1] + b"X")
    os.utime(replacement, ns=(original_times.st_atime_ns, original_times.st_mtime_ns))
    replacement.replace(source)
    for preview in (web.page_png, web.page_text):
        with pytest.raises(HTTPException, match="changed since this review") as error:
            preview(pdf, 1, sha256=sha256)
        assert error.value.status_code == 409


def test_evidence_reader_sees_cache_after_it_is_first_created(tmp_path, monkeypatch):
    settings = Settings(provider="gemini", model="test", cache_dir=tmp_path / "local", replay_dir=tmp_path / "replay")
    monkeypatch.setattr(web, "settings", lambda: settings)
    assert web._source_reader().cache is None
    assert not settings.cache_dir.exists()
    Cache(settings.cache_dir / "llm.sqlite").put("key", "offline evidence", "test")
    assert web._source_reader().cache.get("key") == "offline evidence"


def test_review_fingerprints_inputs_and_keeps_previous_report_if_they_change(local_web, monkeypatch):
    monkeypatch.setattr(web, "JOBS", {})
    pkg = local_web / "data" / "packages" / "sample"
    pkg.mkdir(parents=True)
    source = pkg / "Bid.txt"
    source.write_text("Original bid", encoding="utf-8")
    draft = outbox.make_draft("buyer@example.org", "Review question", "Confirm the bid.", "Human review")
    result = PackageReview(package="Test", need_by=None, leveling=leveling_report(), compliance={}, options=[],
                           conflicts=[], recommendation=Recommendation(choice=None, reasons=[], confidence=0),
                           outbox=[draft], meta=RunMeta(tool="review", provider="fixture", model="fixture"))
    request = web.ReviewRequest(package=pkg.relative_to(local_web).as_posix())

    def finish_review():
        job = web.start_review(request)["job"]
        deadline = monotonic() + 5
        status = web.job_status(job)
        while status["status"] == "running" and monotonic() < deadline:
            sleep(0.01)
            status = web.job_status(job)
        return status

    monkeypatch.setattr(conductor, "review_package", lambda *args, **kwargs: result)
    assert finish_review()["status"] == "done"
    saved = web._load_review("sample")
    assert saved["source_hashes"] == {"bid": hashlib.sha256(b"Original bid").hexdigest()}

    def change_input(*args, **kwargs):
        source.write_text("Changed bid", encoding="utf-8")
        return result.model_copy(update={"outbox": [outbox.make_draft("buyer@example.org", "Updated", "Review", "Human review")]})

    monkeypatch.setattr(conductor, "review_package", change_input)
    status = finish_review()
    assert status["status"] == "error"
    assert "changed during the review" in status["error"]
    assert web._load_review("sample") == saved
    assert [entry.draft_id for entry in outbox.list_drafts()] == [draft.draft_id]


def test_concurrent_outbox_updates_preserve_every_draft(local_web):
    drafts = [outbox.make_draft("buyer@example.org", f"Draft {i}", "Check the quote.", "Review") for i in range(12)]
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda draft: outbox.queue([draft]), drafts))
    assert {d.draft_id for d in outbox.list_drafts()} == {d.draft_id for d in drafts}

    chosen = drafts[0].draft_id
    assert outbox.decide(chosen, True).status == "sent"
    assert outbox.queue([drafts[0]])[0].status == "sent"
    assert (local_web / "out" / "sent" / f"{chosen}.eml").is_file()


def test_running_reviews_count_only_their_own_model_usage_and_finish_on_error(local_web, monkeypatch):
    monkeypatch.setattr(web, "JOBS", {})
    first_waiting = Event()
    first_release = Event()
    second_waiting = Event()
    second_release = Event()

    def fails_settings():
        raise ValueError("Invalid model configuration")

    def stalled_review(pkg, **_dates):
        if pkg.name == "first":
            _record(None, "fake", cached=True)
            first_waiting.set()
            first_release.wait(2)
        else:
            _record(None, "fake", cached=False)
            second_waiting.set()
            second_release.wait(2)
        fails_settings()

    monkeypatch.setattr(web, "settings", fails_settings)
    monkeypatch.setattr(conductor, "review_package", stalled_review)
    reqs = []
    for name in ("first", "second"):
        pkg = local_web / "data" / "packages" / name
        pkg.mkdir(parents=True)
        (pkg / "Acme.txt").write_text("sample")
        reqs.append(web.ReviewRequest(package=pkg.relative_to(local_web).as_posix()))

    jobs = [web.start_review(req)["job"] for req in reqs]
    try:
        assert first_waiting.wait(1) and second_waiting.wait(1)
        first, second = (web.job_status(job) for job in jobs)
        assert (first["model_calls"], first["cache_hits"]) == (0, 1)
        assert (second["model_calls"], second["cache_hits"]) == (1, 0)
        with pytest.raises(HTTPException, match="already running"):
            web.start_review(reqs[0])
    finally:
        first_release.set()
        second_release.set()

    deadline = monotonic() + 1
    while any(web.job_status(job)["status"] == "running" for job in jobs) and monotonic() < deadline:
        sleep(0.01)
    for job in jobs:
        status = web.job_status(job)
        assert status["status"] == "error"
        assert "model configuration" in status["error"]
