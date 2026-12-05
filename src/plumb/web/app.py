"""Local web app: run a package review and click any answer to see the exact page and words it came from.

`plumb web` serves it on http://127.0.0.1:8000. It only reads files under data/ and
out/uploads/, and it never sends anything: approving a drafted message writes an .eml file.
"""

from __future__ import annotations

import io
import json
import re
import threading
import time
import uuid
from functools import lru_cache
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from pydantic import BaseModel

from .. import outbox as ob
from ..config import REPO_ROOT, settings
from ..ingest import load_document, slug
from ..schemas import OutboxDraft
from ..trust import normalize

ROOT = Path(REPO_ROOT)
DATA, OUT = ROOT / "data", ROOT / "out"
UPLOADS, REVIEWS = OUT / "uploads", OUT / "reviews"
STATIC = Path(__file__).parent / "static"
ALLOWED = (DATA.resolve(), UPLOADS.resolve())

app = FastAPI(title="Plumb", docs_url="/api/docs")
JOBS: dict[str, dict] = {}


def _safe(path: str) -> Path:
    p = (ROOT / path).resolve() if not Path(path).is_absolute() else Path(path).resolve()
    if not any(p.is_relative_to(a) for a in ALLOWED) or not p.is_file():
        raise HTTPException(404, "file not available")
    return p


def _rel(p: Path) -> str:
    return str(p.resolve().relative_to(ROOT))


# ----------------------------------------------------------------------------- packages and reviews


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/packages")
def packages():
    from ..agents.conductor import discover

    out = []
    for d in sorted(p for p in (DATA / "packages").iterdir() if p.is_dir()) if (DATA / "packages").is_dir() else []:
        found = discover(d)
        if found["bids"]:
            out.append({"id": d.name, "path": _rel(d), "files": {k: [f.name for f in v] for k, v in found.items()}})
    for d in sorted(UPLOADS.iterdir()) if UPLOADS.is_dir() else []:
        found = discover(d)
        if found["bids"]:
            out.append({"id": f"upload-{d.name}", "path": _rel(d), "files": {k: [f.name for f in v] for k, v in found.items()}})
    return out


def _sources(package_dir: Path) -> dict[str, str]:
    """doc_id -> file path, so the UI can open the document behind any citation."""
    from ..agents.conductor import discover

    m = {}
    for files in discover(package_dir).values():
        for f in files:
            m.setdefault(slug(f.stem), _rel(f))
    return m


class ReviewRequest(BaseModel):
    package: str  # a path relative to the repo, e.g. data/packages/alpha
    need_by: str | None = None
    award_date: str | None = None
    as_of: str | None = None


@app.post("/api/review")
def start_review(req: ReviewRequest):
    pkg = (ROOT / req.package).resolve()
    if not any(pkg.is_relative_to(a) for a in ALLOWED) or not pkg.is_dir():
        raise HTTPException(404, "package not found")
    job = uuid.uuid4().hex[:10]
    from ..llm import get_llm

    llm = get_llm()
    JOBS[job] = {"status": "running", "started": time.time(), "package": req.package, "base": dict(llm.stats), "error": None, "result": None}

    def run():
        from ..agents.conductor import review_package

        try:
            r = review_package(pkg, need_by=req.need_by, award_date=req.award_date, as_of=req.as_of)
            r.outbox = ob.queue(r.outbox)
            data = json.loads(r.model_dump_json())
            data["sources"] = _sources(pkg)
            data["package_path"] = req.package
            REVIEWS.mkdir(parents=True, exist_ok=True)
            (REVIEWS / f"{pkg.name}.json").write_text(json.dumps(data, indent=2))
            JOBS[job].update(status="done", result=data)
        except Exception as e:  # shown to the user as-is: missing key, quota, unreadable file
            JOBS[job].update(status="error", error=f"{type(e).__name__}: {e}")

    threading.Thread(target=run, daemon=True).start()
    return {"job": job}


@app.get("/api/jobs/{job}")
def job_status(job: str):
    j = JOBS.get(job)
    if not j:
        raise HTTPException(404, "no such job")
    from ..llm import get_llm

    stats = get_llm().stats
    return {"status": j["status"], "seconds": round(time.time() - j["started"], 1), "error": j["error"],
            "model_calls": stats["calls"] - j["base"]["calls"], "cache_hits": stats["cache_hits"] - j["base"]["cache_hits"],
            "result": j["result"]}


@app.get("/api/reviews")
def reviews():
    return sorted(p.stem for p in REVIEWS.glob("*.json")) if REVIEWS.is_dir() else []


@app.get("/api/reviews/{name}")
def review(name: str):
    p = REVIEWS / f"{re.sub(r'[^A-Za-z0-9_.-]', '', name)}.json"
    if not p.is_file():
        raise HTTPException(404, "no saved review")
    data = json.loads(p.read_text())
    # Register the review's drafts (idempotent) and show each one's current status, so a draft
    # approved since the review ran is shown as sent, and the Approve button always finds its draft.
    drafts = ob.queue([OutboxDraft(**d) for d in data.get("outbox", [])])
    data["outbox"] = [d.model_dump(mode="json") for d in drafts]
    return JSONResponse(data)


@app.post("/api/upload")
async def upload(files: list[UploadFile] = File(...)):
    """Save uploaded files as a new package. Roles come from file names (rfq, spec, submittal, schedule; others are bids)."""
    d = UPLOADS / uuid.uuid4().hex[:8]
    d.mkdir(parents=True, exist_ok=True)
    for f in files:
        name = re.sub(r"[^A-Za-z0-9_.() -]", "_", Path(f.filename or "file").name)[:120]
        (d / name).write_bytes(await f.read())
    return {"package": _rel(d)}


# ----------------------------------------------------------------------------- evidence


@lru_cache(maxsize=64)
def _doc(path: str):
    return load_document(path)


@lru_cache(maxsize=128)
def _highlight_pdf(path: str, page: int, quote: str, scale: float = 2.0) -> tuple[bytes, float | None]:
    """The page as a PNG with the quoted words highlighted, and how far down the page the quote starts."""
    import pdfplumber
    import pypdfium2 as pdfium
    from PIL import Image, ImageDraw

    pdf = pdfium.PdfDocument(str(path))
    img = pdf[page - 1].render(scale=scale).to_pil().convert("RGBA")
    top_frac = None
    q = normalize(quote).split()
    if q:
        with pdfplumber.open(path) as doc:
            pg = doc.pages[page - 1]
            words = pg.extract_words(use_text_flow=True)
            norm = [normalize(w["text"]) for w in words]
            k = min(len(q), 8)
            best, best_i = 0.0, None
            for i in range(len(norm)):
                hits = sum(1 for j in range(k) if i + j < len(norm) and norm[i + j] == q[j])
                if hits / k > best:
                    best, best_i = hits / k, i
            if best_i is not None and best >= 0.5:
                overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
                draw = ImageDraw.Draw(overlay)
                for w in words[best_i : best_i + len(q)]:
                    draw.rounded_rectangle([w["x0"] * scale - 2, w["top"] * scale - 2, w["x1"] * scale + 2, w["bottom"] * scale + 2],
                                           radius=3, fill=(255, 196, 0, 95))
                img = Image.alpha_composite(img, overlay)
                top_frac = words[best_i]["top"] / pg.height
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG", compress_level=3)
    return buf.getvalue(), top_frac


@app.get("/api/page.png")
def page_png(path: str, page: int, quote: str = ""):
    p = _safe(path)
    if p.suffix.lower() != ".pdf":
        raise HTTPException(400, "not a PDF")
    png, top = _highlight_pdf(str(p), page, quote)
    return Response(png, media_type="image/png", headers={"X-Highlight-Top": "" if top is None else f"{top:.4f}"})


@app.get("/api/page.json")
def page_text(path: str, page: int, quote: str = ""):
    """The page text Plumb read (OCR text for scans), with where the quote sits in it."""
    from rapidfuzz import fuzz

    p = _safe(path)
    d = _doc(str(p))
    pg = next((x for x in d.pages if x.number == page), None)
    if pg is None:
        raise HTTPException(404, "no such page")
    start = end = None
    if quote.strip():
        low = pg.text.lower()
        i = low.find(quote.lower().strip())
        if i >= 0:
            start, end = i, i + len(quote.strip())
        else:
            al = fuzz.partial_ratio_alignment(quote.lower(), low)
            if al.score >= 80:
                start, end = al.dest_start, al.dest_end
    return {"filename": d.filename, "kind": d.kind, "page": page, "pages": d.n_pages, "source": pg.source, "text": pg.text, "start": start, "end": end}


# ----------------------------------------------------------------------------- outbox and export


@app.get("/api/outbox")
def outbox_list():
    return [d.model_dump() for d in ob.list_drafts()]


@app.post("/api/outbox/{draft_id}/{decision}")
def outbox_decide(draft_id: str, decision: str):
    if decision not in ("approve", "discard"):
        raise HTTPException(400, "approve or discard")
    try:
        return ob.decide(draft_id, decision == "approve").model_dump()
    except KeyError:
        raise HTTPException(404, "no such draft")


@app.get("/api/export/{name}.xlsx")
def export_xlsx(name: str):
    """The leveling sheet, options and submittal findings as an Excel workbook."""
    import openpyxl
    from openpyxl.styles import Font, PatternFill

    data = review(name).body
    r = json.loads(data)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Leveling"
    bids = r["leveling"]["bids"]
    bold = Font(bold=True)
    ws.append(["Scope item"] + [b["bidder"] for b in bids])
    for sc in r["leveling"]["scope"]:
        row = [f'{sc["scope_id"]} {sc["name"]}']
        for b in bids:
            cov = next((c for c in b["coverage"] if c["scope_id"] == sc["scope_id"]), None)
            plug = next((pl for pl in b["plugs"] if pl["scope_id"] == sc["scope_id"]), None)
            cell = cov["status"] if cov else ""
            if cov and cov.get("price"):
                cell = cov["price"]
            if plug:
                cell = f'{cov["status"] if cov else ""}: plug {plug["amount"]:,.0f}' if plug["amount"] is not None else "ESTIMATOR INPUT"
            row.append(cell)
        ws.append(row)
    ws.append([])
    ws.append(["Stated total"] + [b["base_total"] for b in bids])
    ws.append(["Plugs"] + [sum(p["amount"] or 0 for p in b["plugs"]) for b in bids])
    ws.append(["Leveled total"] + [b["leveled_total"] for b in bids])
    for c in ws[1]:
        c.font = bold
    ws.column_dimensions["A"].width = 60
    o = wb.create_sheet("Options")
    o.append(["Bidder", "Paper total", "Leveled total", "Submittal", "Lead time", "P50 arrival", "P(late)", "Blocking", "Notes"])
    for x in r["options"]:
        o.append([x["bidder"], x["paper_total"], x["leveled_total"], x["compliance_action"], (x.get("lead_time") or {}).get("text"),
                  x["arrival_p50"], x["p_late"], "; ".join(x["blocking"]), "; ".join(x["notes"])])
    f = wb.create_sheet("Submittal findings")
    f.append(["Bidder", "Clause", "Requirement", "Verdict", "Submittal shows", "Submittal page", "Method", "Confidence", "Reviewer comment"])
    red = PatternFill("solid", fgColor="FDE2E2")
    for who, rep in r["compliance"].items():
        for x in rep["findings"]:
            ev = x.get("submittal_evidence") or {}
            f.append([who, x["requirement"]["clause"], x["requirement"]["text"], x["verdict"], x.get("submittal_value"), ev.get("page"),
                      x["method"], x["confidence"], x.get("reviewer_comment")])
            if x["verdict"] == "DEVIATES":
                for c in f[f.max_row]:
                    c.fill = red
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f'attachment; filename="plumb-{name}.xlsx"'})


@app.get("/api/settings")
def show_settings():
    s = settings()
    return {"provider": s.provider, "model": s.model, "key_found": bool(s.api_key()), "offline": s.offline, "today": s.today.isoformat()}


def main(port: int = 8000) -> None:
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
