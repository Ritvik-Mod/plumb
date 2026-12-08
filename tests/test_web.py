import io
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from time import monotonic, sleep

import openpyxl
import pytest
from fastapi import HTTPException, UploadFile

from plumb import outbox
from plumb.agents import conductor
from plumb.llm.core import _record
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
