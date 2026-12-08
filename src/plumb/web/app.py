"""Local web app: run a package review and click any answer to see the exact page and words it came from.

`plumb web` serves it on http://127.0.0.1:8000. Source documents come from data/packages/
and out/uploads/. Approving a draft saves an .eml file for the buyer's email client.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import shutil
import sqlite3
import threading
import time
import uuid
from contextlib import closing
from dataclasses import replace
from datetime import date
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated

from fastapi import Depends, FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .. import outbox as ob
from ..agents.common import SUPPORTED
from ..config import REPO_ROOT, settings
from ..ingest import PDF_MIN_TEXT, document_ids, load_document, pdf_page_image, transcribe_pdf_page
from ..llm import LLM, LLMError, OfflineCacheMiss, metered
from ..schemas import OutboxDraft, PackageReview
from ..trust import normalize, numbers_in

ROOT = Path(REPO_ROOT)
DATA, OUT = ROOT / "data", ROOT / "out"
UPLOADS, REVIEWS = OUT / "uploads", OUT / "reviews"
STATIC = Path(__file__).parent / "static"
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff"}
UPLOAD_FILE_LIMIT = 50 * 1024 * 1024
UPLOAD_PACKAGE_LIMIT = 250 * 1024 * 1024
UPLOAD_COUNT_LIMIT = 50
REVIEW_JOB_HISTORY = 32

app = FastAPI(title="Plumb", docs_url="/api/docs")
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
JOBS: dict[str, dict] = {}
JOBS_LOCK = threading.Lock()


async def check_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    if origin and origin != f"{request.url.scheme}://{request.headers.get('host')}":
        raise HTTPException(403, "Open Plumb directly to update a package or draft.")


def _safe(path: str) -> Path:
    try:
        p = (ROOT / path).resolve()
        if p.suffix.lower() in SUPPORTED and p.is_file() and any(
            p.is_relative_to(root.resolve()) for root in (DATA / "packages", UPLOADS)
        ):
            return p
    except (OSError, RuntimeError, ValueError):
        pass
    raise HTTPException(404, "Source document is unavailable.")


def _rel(p: Path) -> str:
    return p.resolve().relative_to(ROOT).as_posix()


def _package_inputs(pkg: Path) -> dict[str, list[Path]]:
    from ..agents.conductor import discover

    found = discover(pkg)
    inputs = [f for group in found.values() for f in group] + [pkg / "package.yaml"]
    if any(not f.resolve().is_relative_to(pkg) for f in inputs):
        raise HTTPException(400, "Package files must stay inside the package folder.")
    return found


def _review_id(pkg: Path) -> str:
    return f"upload-{pkg.name}" if pkg.parent == UPLOADS.resolve() else pkg.name


def _legacy_review_id(pkg: Path) -> str:
    current = _review_id(pkg)
    if current == pkg.name or (REVIEWS / f"{current}.json").is_file():
        return current
    old = REVIEWS / f"{pkg.name}.json"
    if old.is_file():
        try:
            if json.loads(old.read_text(encoding="utf-8")).get("package_path") == _rel(pkg):
                return pkg.name
        except (AttributeError, OSError, ValueError):
            pass
    return current


# ----------------------------------------------------------------------------- packages and reviews


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/assets/switchgear.webp", include_in_schema=False)
def switchgear_image():
    return FileResponse(STATIC / "switchgear.webp", media_type="image/webp", headers={"Cache-Control": "public, max-age=86400"})


@app.get("/api/packages")
def packages():
    out = []
    for root in (DATA / "packages", UPLOADS):
        if not root.is_dir():
            continue
        for pkg in sorted(root.iterdir()):
            if pkg.name.startswith(".") or pkg.is_symlink() or not pkg.is_dir():
                continue
            try:
                found = _package_inputs(pkg)
            except (HTTPException, OSError, RuntimeError):
                continue
            if found["bids"]:
                out.append({"id": _review_id(pkg), "review_id": _legacy_review_id(pkg), "path": _rel(pkg),
                            "files": {key: [file.name for file in files] for key, files in found.items()}})
    return out


def _sources(package_dir: Path, found: dict[str, list[Path]] | None = None) -> dict[str, str]:
    """doc_id -> file path, so the UI can open the document behind any citation."""
    if found is None:
        found = _package_inputs(package_dir.resolve())
    groups = [found["bids"], found["rfq"][:1], found["spec"][:1]]
    groups.extend([file] for file in found["submittals"])
    candidates: dict[str, set[str]] = {}
    for files in groups:
        for file, doc_id in zip(files, document_ids(files), strict=True):
            candidates.setdefault(doc_id, set()).add(_rel(file))
    return {doc_id: paths.pop() for doc_id, paths in candidates.items() if len(paths) == 1}


@lru_cache(maxsize=512)
def _source_digest(path: Path, version: tuple[int, ...]) -> str:
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if _file_version(path) != version:
        raise ValueError("A source file changed while Plumb was reading it. Try again once the files are ready.")
    return digest


def _file_version(path: Path) -> tuple[int, ...]:
    stat = path.stat()
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


def _package_snapshot(pkg: Path, found: dict[str, list[Path]]) -> dict[str, str]:
    paths = {path.resolve() for files in found.values() for path in files}
    config = pkg / "package.yaml"
    if config.is_file():
        paths.add(config.resolve())
    return {_rel(path): _source_digest(path, _file_version(path)) for path in paths}


def _saved_report(pkg: Path, report: PackageReview, expected_inputs: dict[str, str]) -> dict:
    try:
        found = _package_inputs(pkg)
        current_inputs = _package_snapshot(pkg, found)
    except (HTTPException, OSError) as exc:
        raise ValueError("Package documents became unavailable during the review. Check the files and try again.") from exc
    if current_inputs != expected_inputs:
        raise ValueError("Package documents changed during the review. Run it again with the updated files.")
    sources = _sources(pkg, found)
    return {**report.model_dump(mode="json"), "sources": sources, "package_path": _rel(pkg), "review_id": _review_id(pkg),
            "source_hashes": {doc_id: current_inputs[path] for doc_id, path in sources.items()}}


class ReviewRequest(BaseModel):
    package: str  # a path relative to the repo, e.g. data/packages/alpha
    need_by: date | None = None
    award_date: date | None = None
    as_of: date | None = None


@app.post("/api/review", dependencies=[Depends(check_origin)])
def start_review(req: ReviewRequest):
    try:
        pkg = (ROOT / req.package).resolve()
        allowed = {root.resolve() for root in (DATA / "packages", UPLOADS)}
        if pkg.parent not in allowed or pkg.name.startswith(".") or not pkg.is_dir():
            raise HTTPException(404, "Package not found.")
        if not _package_inputs(pkg)["bids"]:
            raise HTTPException(422, "Add at least one bid document to the package.")
    except (OSError, RuntimeError, ValueError) as e:
        raise HTTPException(404, "Package not found.") from e

    review_id = _review_id(pkg)
    job = uuid.uuid4().hex
    record = {"status": "running", "started": time.monotonic(), "finished": None, "review_id": review_id,
              "meter": None, "error": None, "result": None}
    with JOBS_LOCK:
        if any(j["review_id"] == review_id and j["status"] == "running" for j in JOBS.values()):
            raise HTTPException(409, "A review is already running for this package.")
        finished = [key for key, j in JOBS.items() if j["status"] != "running"]
        for key in finished[:-(REVIEW_JOB_HISTORY - 1)]:
            del JOBS[key]
        JOBS[job] = record

    def run():
        from ..agents.conductor import review_package

        try:
            inputs = _package_snapshot(pkg, _package_inputs(pkg))
            with metered("web_review") as meter:
                with JOBS_LOCK:
                    record["meter"] = meter
                r = review_package(pkg, need_by=req.need_by, award_date=req.award_date, as_of=req.as_of)
            data = _saved_report(pkg, r, inputs)
            _save_review(review_id, data)
            data["outbox"] = [draft.model_dump(mode="json") for draft in ob.queue(r.outbox)]
        except (LLMError, ValueError) as e:
            error = str(e)
            try:
                if key := settings().api_key():
                    error = error.replace(key, "[redacted]")
            except (ValueError, TypeError):
                error = "The model configuration is invalid. Check the provider, rate limit, and date settings."
            outcome = {"status": "error", "error": error}
        except Exception:
            outcome = {"status": "error", "error": "Could not complete the review. Check that the documents are readable and the output folder is writable."}
        else:
            outcome = {"status": "done", "result": data}
        with JOBS_LOCK:
            record.update(outcome, finished=time.monotonic())

    threading.Thread(target=run, daemon=True).start()
    return {"job": job}


@app.get("/api/jobs/{job}")
def job_status(job: str, include_result: bool = True):
    with JOBS_LOCK:
        record = JOBS.get(job)
        if record is None:
            raise HTTPException(404, "Review job not found.")
        meter = record["meter"]
        elapsed = (record["finished"] or time.monotonic()) - record["started"]
        return {"status": record["status"], "seconds": round(elapsed, 1), "error": record["error"],
                "model_calls": meter.calls if meter else 0, "cache_hits": meter.cache_hits if meter else 0,
                "result": record["result"] if include_result else None}


def _save_review(name: str, data: dict) -> None:
    REVIEWS.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".review-", dir=REVIEWS) as tmp:
        staged = Path(tmp) / f"{name}.json"
        staged.write_text(json.dumps(data, indent=2), encoding="utf-8")
        staged.replace(REVIEWS / staged.name)


@app.get("/api/reviews")
def reviews():
    return sorted(p.stem for p in REVIEWS.glob("*.json")) if REVIEWS.is_dir() else []


@app.get("/api/reviews/{name}")
def review(name: str):
    data = _load_review(name)
    # Register the review's drafts (idempotent) and show each one's current status, so a draft
    # approved since the review ran is shown as sent, and the Approve button always finds its draft.
    drafts = ob.queue([OutboxDraft(**d) for d in data.get("outbox", [])])
    data["outbox"] = [d.model_dump(mode="json") for d in drafts]
    return JSONResponse(data)


def _restore_source_paths(data: dict, name: str) -> None:
    if data.get("sources"):
        return
    package_path = data.get("package_path")
    if isinstance(package_path, str):
        candidate = ROOT / package_path
    elif name.startswith("upload-"):
        candidate = UPLOADS / name.removeprefix("upload-")
    else:
        candidate = DATA / "packages" / name
    try:
        if candidate.is_dir() and not candidate.is_symlink() and candidate.resolve().parent in {
            (DATA / "packages").resolve(), UPLOADS.resolve(),
        }:
            data["sources"] = _sources(candidate)
            data["package_path"] = _rel(candidate)
    except (HTTPException, OSError, RuntimeError, ValueError):
        pass  # The saved review is still available if its source folder has changed.


def _load_review(name: str) -> dict:
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", name):
        raise HTTPException(404, "No saved review.")
    p = REVIEWS / f"{name}.json"
    if p.is_symlink() or not p.is_file():
        raise HTTPException(404, "No saved review.")
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("Invalid review format")
    except (OSError, ValueError) as e:
        raise HTTPException(422, "Could not read the saved review. Run the review again to replace it.") from e
    data["review_id"] = name
    _restore_source_paths(data, name)
    return data


@app.post("/api/upload", dependencies=[Depends(check_origin)], max_body_size=UPLOAD_PACKAGE_LIMIT + 1024 * 1024)
def upload(files: list[UploadFile] = File(...)):
    """Save uploaded files as a new package. Roles come from file names (rfq, spec, submittal, schedule; others are bids)."""
    if not 0 < len(files) <= UPLOAD_COUNT_LIMIT:
        raise HTTPException(422, f"Choose between 1 and {UPLOAD_COUNT_LIMIT} files for one package.")
    if sum(file.size or 0 for file in files) > UPLOAD_PACKAGE_LIMIT:
        raise HTTPException(413, "The package exceeds the 250 MiB upload limit.")
    names = {}
    for file in files:
        name = _upload_name(file.filename or "")
        if not file.size:
            raise HTTPException(422, f"{name} is empty.")
        if file.size > UPLOAD_FILE_LIMIT:
            raise HTTPException(413, f"{name} exceeds the 50 MiB per-file limit.")
        if name.casefold() in names:
            raise HTTPException(422, f"Rename {name} so each document has a distinct filename.")
        names[name.casefold()] = (name, file)

    UPLOADS.mkdir(parents=True, exist_ok=True)
    pkg = UPLOADS / uuid.uuid4().hex[:12]
    with TemporaryDirectory(prefix=".incoming-", dir=UPLOADS) as temp_dir:
        staged = Path(temp_dir) / "package"
        staged.mkdir()
        for name, file in names.values():
            with (staged / name).open("wb") as outfile:
                shutil.copyfileobj(file.file, outfile, length=1024 * 1024)
        found = _package_inputs(staged)
        if not found["bids"]:
            raise HTTPException(422, "Add at least one bid document alongside the RFQ, specification, submittals, or schedule.")
        recognized = {f.name for group in found.values() for f in group}
        skipped = set(f.name for f in staged.iterdir()) - recognized - {"package.yaml"}
        if skipped:
            raise HTTPException(422, f"Unsupported file format for the detected role: {', '.join(sorted(skipped))}.")
        staged.rename(pkg)
    return {"package": _rel(pkg)}


def _upload_name(filename: str) -> str:
    file = Path(filename.replace("\\", "/").rsplit("/", 1)[-1])
    suffix = file.suffix.lower()
    if file.name.casefold() == "package.yaml":
        return "package.yaml"
    if suffix not in SUPPORTED:
        raise HTTPException(422, f"Unsupported file type: {file.name or 'unnamed file'}.")
    stem = re.sub(r"[^\w.() -]", "_", file.stem).strip(" ._") or "document"
    return stem.encode("utf-8")[:200].decode("utf-8", errors="ignore") + suffix


# ----------------------------------------------------------------------------- evidence


@lru_cache(maxsize=2)
def _read_only_model(provider: str, model: str, cache_dir: Path, replay_dir: Path,
                     identities: tuple) -> LLM:
    return LLM(replace(settings(), provider=provider, model=model, cache_dir=cache_dir, replay_dir=replay_dir, offline=True))


def _source_reader() -> LLM:
    s = settings()
    identities = []
    for directory in (s.cache_dir, s.replay_dir):
        try:
            info = (directory / "llm.sqlite").stat()
        except FileNotFoundError:
            identities.append(None)
        else:
            identities.append((info.st_dev, info.st_ino))
    return _read_only_model(s.provider, s.model, s.cache_dir, s.replay_dir, tuple(identities))


def _check_source(path: Path, sha256: str | None) -> tuple[int, ...]:
    try:
        version = _file_version(path)
        if sha256 is None or _source_digest(path, version) == sha256.lower():
            return version
    except (OSError, ValueError) as exc:
        if sha256 is None:
            raise HTTPException(404, "Source document is unavailable.") from exc
    raise HTTPException(409, "The source file has changed since this review. Run a new review to verify its current contents.")


@lru_cache(maxsize=32)
def _doc(path: Path, version: tuple[int, ...]):
    return load_document(path)


def _source_page(path: Path, page: int, version: tuple[int, ...]):
    if path.suffix.lower() in IMAGE_SUFFIXES:
        if page != 1:
            raise HTTPException(404, "Page not found in this document.")
        doc = load_document(path, _source_reader())
    else:
        doc = _doc(path, version)
    pg = next((pg for pg in doc.pages if pg.number == page), None)
    if pg is None:
        raise HTTPException(404, "Page not found in this document.")
    if doc.kind == "pdf" and len(pg.text.strip()) < PDF_MIN_TEXT:
        try:
            pg = transcribe_pdf_page(path, page, _source_reader(), doc.sha256)
        except OfflineCacheMiss:
            pass  # A short PDF can still contain readable text.
    return doc, pg


@lru_cache(maxsize=32)
def _highlight_pdf(path: Path, version: tuple[int, ...], page: int, quote: str) -> tuple[bytes, float | None]:
    """The page as a PNG with the quoted words highlighted, and how far down the page the quote starts."""
    import pdfplumber
    from PIL import Image, ImageDraw

    try:
        image, scale = pdf_page_image(path, page, max_dimension=2200)
    except IndexError as e:
        raise HTTPException(404, "Page not found in this document.") from e
    img = image.convert("RGBA")
    top_frac = None
    q = normalize(quote).split()
    if q:
        with pdfplumber.open(path) as doc:
            pg = doc.pages[page - 1]
            words = pg.extract_words(use_text_flow=True)
            tokens = [(token, word_index) for word_index, word in enumerate(words)
                      for token in normalize(word["text"]).split()]
            norm = [token for token, _ in tokens]
            i = next((i for i in range(len(norm) - len(q) + 1) if norm[i:i + len(q)] == q), None)
            if i is not None:
                first, last = tokens[i][1], tokens[i + len(q) - 1][1]
                overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
                draw = ImageDraw.Draw(overlay)
                for w in words[first:last + 1]:
                    draw.rounded_rectangle([w["x0"] * scale - 2, w["top"] * scale - 2, w["x1"] * scale + 2, w["bottom"] * scale + 2],
                                           radius=3, fill=(255, 196, 0, 95))
                img = Image.alpha_composite(img, overlay)
                top_frac = words[first]["top"] / pg.height
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG", compress_level=3)
    return buf.getvalue(), top_frac


@lru_cache(maxsize=16)
def _preview_image(path: Path, version: tuple[int, ...]) -> bytes:
    from PIL import Image, ImageOps

    with Image.open(path) as original:
        image = ImageOps.exif_transpose(original)
        image.thumbnail((2200, 2200))
        buf = io.BytesIO()
        image.convert("RGB").save(buf, format="PNG", compress_level=3)
    return buf.getvalue()


@app.get("/api/page.png")
def page_png(path: str, page: Annotated[int, Query(ge=1)], quote: Annotated[str, Query(max_length=4000)] = "",
             sha256: Annotated[str | None, Query(pattern=r"^[a-fA-F0-9]{64}$")] = None):
    p = _safe(path)
    try:
        version = _check_source(p, sha256)
        if p.suffix.lower() == ".pdf":
            png, top = _highlight_pdf(p, version, page, quote)
        elif p.suffix.lower() in IMAGE_SUFFIXES:
            if page != 1:
                raise HTTPException(404, "Page not found in this document.")
            png, top = _preview_image(p, version), None
        else:
            raise HTTPException(400, "Only PDFs and images have a page preview.")
        _check_source(p, sha256)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(422, "Could not render the source. Check that the document opens locally.") from e
    return Response(png, media_type="image/png", headers={"X-Highlight-Top": "" if top is None else f"{top:.4f}"})


@app.get("/api/page.json")
def page_text(path: str, page: Annotated[int, Query(ge=1)], quote: Annotated[str, Query(max_length=4000)] = "",
              sha256: Annotated[str | None, Query(pattern=r"^[a-fA-F0-9]{64}$")] = None):
    """The page text Plumb read (OCR text for scans), with where the quote sits in it."""
    from rapidfuzz import fuzz

    p = _safe(path)
    try:
        version = _check_source(p, sha256)
        d, pg = _source_page(p, page, version)
        _check_source(p, sha256)
    except HTTPException:
        raise
    except OfflineCacheMiss as e:
        raise HTTPException(404, "No saved transcription is available for this image.") from e
    except Exception as e:
        raise HTTPException(422, "Could not read text from this source document.") from e
    start = end = None
    quote = quote.strip()
    if quote:
        match = re.search(re.escape(quote), pg.text, re.IGNORECASE)
        if match:
            start, end = match.span()
        elif len(quote) >= 3 and pg.text:
            al = fuzz.partial_ratio_alignment(quote, pg.text)
            if al.score >= 90 and set(numbers_in(quote)) <= set(numbers_in(pg.text[al.dest_start:al.dest_end])):
                start, end = al.dest_start, al.dest_end
    if start is not None and end is not None:
        # JavaScript slices strings using UTF-16 indices, which differ for characters such as emoji.
        start, end = (len(pg.text[:i].encode("utf-16-le")) // 2 for i in (start, end))
    return {"filename": d.filename, "kind": d.kind, "page": page, "pages": d.n_pages, "source": pg.source, "text": pg.text, "start": start, "end": end}


# ----------------------------------------------------------------------------- outbox and export


@app.get("/api/outbox")
def outbox_list():
    return [d.model_dump() for d in ob.list_drafts()]


@app.post("/api/outbox/{draft_id}/{decision}", dependencies=[Depends(check_origin)])
def outbox_decide(draft_id: str, decision: str):
    if decision not in ("approve", "discard"):
        raise HTTPException(400, "approve or discard")
    try:
        return ob.decide(draft_id, decision == "approve").model_dump()
    except KeyError:
        raise HTTPException(404, "no such draft")
    except ValueError as e:
        raise HTTPException(422, "The draft contains an invalid email header. Check the recipient and subject before saving it.") from e


@app.get("/api/export/{name}.xlsx")
def export_xlsx(name: str):
    """Download the review decision, evidence, adjustment basis and calculations."""
    from .workbook import review_workbook

    try:
        workbook = review_workbook(_load_review(name))
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(422, "The saved review is incomplete. Run the review again to export it.") from exc
    return Response(workbook, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="plumb-{name}.xlsx"'})


@app.get("/api/settings")
def show_settings():
    s = settings()
    replay_available = _has_recorded_calls(s.replay_dir / "llm.sqlite", s.model)
    cache_available = _has_recorded_calls(s.cache_dir / "llm.sqlite", s.model)
    return {"provider": s.provider, "model": s.model, "key_found": bool(s.api_key()), "offline": s.offline,
            "live_available": s.live_available, "replay_available": replay_available, "cache_available": cache_available,
            "review_available": s.live_available or replay_available or cache_available, "today": s.today.isoformat()}


def _has_recorded_calls(db: Path, model: str) -> bool:
    if not db.is_file():
        return False
    try:
        with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
            return conn.execute("SELECT 1 FROM calls WHERE model = ? LIMIT 1", (model,)).fetchone() is not None
    except (OSError, sqlite3.Error):
        return False


def main(port: int = 8000) -> None:
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
