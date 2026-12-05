#!/usr/bin/env python3
"""Build the RFQs, vendor bids and bid-leveling truth files for the sample packages.

Everything numeric is taken from data/packages/manifest.yaml (the single source of truth);
this script only adds wording, layout and the commercial details the manifest leaves open
(bid dates, contact names, submittal turnaround, etc.). Output is deterministic: fixed seeds
and fixed document timestamps, so re-running reproduces the same files.

    uv run python scripts/make_bids.py

Writes
    data/packages/<pkg>/rfq/*.pdf
    data/packages/<pkg>/bids/*            (.pdf / .eml / .xlsx / image-only scanned .pdf)
    data/packages/<pkg>/truth/bids_truth.yaml
"""
from __future__ import annotations

import datetime as dt
import email
import email.policy
import io
import os
import re
import statistics
import tempfile
import textwrap
import zipfile
from email.message import EmailMessage
from pathlib import Path

import numpy as np
import openpyxl
import pdfplumber
import pypdfium2 as pdfium
import yaml
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from PIL import Image, ImageDraw, ImageFilter
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_RIGHT
from reportlab.lib.pagesizes import A4, letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.lib.utils import simpleSplit
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import (KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table,
                                TableStyle)

ROOT = Path(__file__).resolve().parents[1]
PKG_DIR = ROOT / "data" / "packages"
MANIFEST = yaml.safe_load((PKG_DIR / "manifest.yaml").read_text())
ALPHA = MANIFEST["packages"]["alpha"]
BETA = MANIFEST["packages"]["beta"]
TODAY = MANIFEST["today"]
REQUESTED_VALIDITY_DAYS = 90
SEED = 2611


# =============================================================================== helpers
def clean(name: str) -> str:
    return re.sub(r"\s*\(fictional\)\s*", "", name).strip()


def usd(n: float, cents: bool = False, sign: bool = True) -> str:
    s = f"{n:,.2f}" if cents else f"{n:,.0f}"
    return ("$" + s) if sign else s


def d_long(d: dt.date) -> str:
    return f"{d:%B} {d.day}, {d.year}"


def d_us(d: dt.date) -> str:
    return f"{d.month:02d}/{d.day:02d}/{d.year}"


def d_in(d: dt.date) -> str:
    return f"{d.day:02d}.{d.month:02d}.{d.year}"


def esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


ONES = ("Zero One Two Three Four Five Six Seven Eight Nine Ten Eleven Twelve Thirteen Fourteen "
        "Fifteen Sixteen Seventeen Eighteen Nineteen").split()
TENS = "_ _ Twenty Thirty Forty Fifty Sixty Seventy Eighty Ninety".split()


def words(n: int) -> str:
    if n < 20:
        return ONES[n]
    if n < 100:
        return TENS[n // 10] + (" " + ONES[n % 10] if n % 10 else "")
    if n < 1000:
        return ONES[n // 100] + " Hundred" + (" " + words(n % 100) if n % 100 else "")
    return words(n // 1000) + " Thousand" + (" " + words(n % 1000) if n % 1000 else "")


def squash(s: str) -> str:
    """Normalise text for literal matching (dash/quote variants, case, all whitespace)."""
    for a, b in (("–", "-"), ("—", "-"), ("‘", "'"), ("’", "'"),
                 ("“", '"'), ("”", '"'), (" ", " "), ("·", ".")):
        s = s.replace(a, b)
    return re.sub(r"\s+", "", s).lower()


def set_doc_time(when: dt.datetime) -> None:
    """reportlab honours SOURCE_DATE_EPOCH -> deterministic CreationDate and document ID."""
    os.environ["SOURCE_DATE_EPOCH"] = str(int(when.replace(tzinfo=dt.timezone.utc).timestamp()))


def save_xlsx(wb, path: Path, modified: dt.datetime) -> None:
    """Save, then pin the zip entry times (Excel uses 1980-01-01) and the core 'modified' stamp,
    which openpyxl otherwise sets to the wall clock, so repeated runs give identical bytes."""
    wb.save(str(path))
    stamp = modified.strftime("%Y-%m-%dT%H:%M:%SZ").encode()
    with zipfile.ZipFile(path) as z:
        entries = [(i.filename, z.read(i.filename)) for i in z.infolist()]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in entries:
            if name == "docProps/core.xml":
                data = re.sub(rb"(<dcterms:modified[^>]*>)[^<]*(</dcterms:modified>)", rb"\g<1>" + stamp + rb"\g<2>",
                              data)
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, data)
    path.write_bytes(buf.getvalue())


class Flags:
    """Registry of exclusion / qualification sentences inserted verbatim into a bid."""

    def __init__(self) -> None:
        self.items: list[dict] = []

    def add(self, text: str, kind: str, scope: str | None = None, note: str | None = None) -> str:
        self.items.append({"text": text, "type": kind, "scope_id": scope, "note": note})
        return text


def make_styles(font: str = "Helvetica", size: float = 9.5, accent=colors.black, lead: float = 1.28):
    bold = {"Helvetica": "Helvetica-Bold", "Times-Roman": "Times-Bold", "Courier": "Courier-Bold"}[font]
    ital = {"Helvetica": "Helvetica-Oblique", "Times-Roman": "Times-Italic", "Courier": "Courier-Oblique"}[font]
    s = {}
    s["body"] = ParagraphStyle("body", fontName=font, fontSize=size, leading=size * lead, spaceAfter=size * 0.65)
    s["bodyj"] = ParagraphStyle("bodyj", parent=s["body"], alignment=TA_JUSTIFY)
    s["tight"] = ParagraphStyle("tight", parent=s["body"], spaceAfter=0)
    s["small"] = ParagraphStyle("small", fontName=font, fontSize=size - 1.5, leading=(size - 1.5) * 1.25, spaceAfter=2)
    s["fine"] = ParagraphStyle("fine", fontName=font, fontSize=size - 1.6, leading=(size - 1.6) * 1.22, spaceAfter=1.5,
                               alignment=TA_JUSTIFY)
    s["ital"] = ParagraphStyle("ital", parent=s["body"], fontName=ital)
    s["h1"] = ParagraphStyle("h1", fontName=bold, fontSize=size + 5, leading=(size + 5) * 1.2, spaceAfter=6,
                             textColor=accent)
    s["h2"] = ParagraphStyle("h2", fontName=bold, fontSize=size + 1.2, leading=(size + 1.2) * 1.25, spaceBefore=7,
                             spaceAfter=4, textColor=accent)
    s["h3"] = ParagraphStyle("h3", fontName=bold, fontSize=size, leading=size * 1.25, spaceBefore=4, spaceAfter=2)
    s["cell"] = ParagraphStyle("cell", fontName=font, fontSize=size - 0.6, leading=(size - 0.6) * 1.2)
    s["cellb"] = ParagraphStyle("cellb", parent=s["cell"], fontName=bold)
    s["cellr"] = ParagraphStyle("cellr", parent=s["cell"], alignment=TA_RIGHT)
    s["cellrb"] = ParagraphStyle("cellrb", parent=s["cellr"], fontName=bold)
    s["cellc"] = ParagraphStyle("cellc", parent=s["cell"], alignment=TA_CENTER)
    s["cellw"] = ParagraphStyle("cellw", parent=s["cellb"], textColor=colors.white)
    s["cellwr"] = ParagraphStyle("cellwr", parent=s["cellw"], alignment=TA_RIGHT)
    s["bullet"] = ParagraphStyle("bullet", parent=s["body"], leftIndent=14, bulletIndent=3, spaceAfter=2.5,
                                 bulletFontName=font, bulletFontSize=size)
    s["num"] = ParagraphStyle("num", parent=s["body"], leftIndent=18, bulletIndent=0, spaceAfter=3.5,
                              bulletFontName=font, bulletFontSize=size)
    s["finenum"] = ParagraphStyle("finenum", parent=s["fine"], leftIndent=12, bulletIndent=0,
                                  bulletFontName=font, bulletFontSize=size - 1.6)
    s["right"] = ParagraphStyle("right", parent=s["body"], alignment=TA_RIGHT)
    s["center"] = ParagraphStyle("center", parent=s["body"], alignment=TA_CENTER)
    s["bold"] = bold
    s["font"] = font
    return s


def numbered_canvas(footer):
    """Canvas class that knows the total page count when drawing footers."""

    class _Canvas(rl_canvas.Canvas):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self._states = []

        def showPage(self):
            self._states.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            n = len(self._states)
            for state in self._states:
                self.__dict__.update(state)
                footer(self, self._pageNumber, n)
                super().showPage()
            super().save()

    return _Canvas


def build_pdf(path: Path, story, *, when: dt.datetime, title: str, author: str, subject: str,
              on_first, on_later=None, footer=None, pagesize=letter,
              margins=(0.85 * inch, 0.85 * inch, 1.35 * inch, 0.85 * inch)) -> None:
    set_doc_time(when)
    left, right, top, bottom = margins
    doc = SimpleDocTemplate(str(path), pagesize=pagesize, leftMargin=left, rightMargin=right, topMargin=top,
                            bottomMargin=bottom, title=title, author=author, subject=subject, creator=author)
    doc.build(story, onFirstPage=on_first, onLaterPages=on_later or on_first,
              canvasmaker=numbered_canvas(footer) if footer else rl_canvas.Canvas)


def grid_style(header_bg, font_bold, size=8.5, zebra=None, line=colors.HexColor("#9A9A9A")):
    cmds = [
        ("BACKGROUND", (0, 0), (-1, 0), header_bg),
        ("FONTNAME", (0, 0), (-1, 0), font_bold),
        ("FONTSIZE", (0, 0), (-1, -1), size),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.4, line),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]
    return cmds


def pdf_page_texts(path: Path) -> list[str]:
    with pdfplumber.open(str(path)) as pdf:
        return [p.extract_text() or "" for p in pdf.pages]


def locate_in_pdf(path: Path, flags: Flags, file_label: str) -> list[dict]:
    pages = [squash(t) for t in pdf_page_texts(path)]
    out = []
    for f in flags.items:
        key = squash(f["text"])
        hits = [i + 1 for i, pg in enumerate(pages) if key in pg]
        if not hits:
            raise RuntimeError(f"{path.name}: flagged sentence not found in text layer: {f['text']!r}")
        out.append({**f, "file": file_label, "location": {"page": hits[0]}})
    return out


# =============================================================================== drawing bits
def logo_bridge(c, x, y, col):
    c.setStrokeColor(col)
    c.setFillColor(col)
    c.setLineWidth(2)
    c.rect(x, y, 34, 3, stroke=0, fill=1)
    p = c.beginPath()
    p.moveTo(x + 2, y + 3)
    p.curveTo(x + 8, y + 22, x + 26, y + 22, x + 32, y + 3)
    c.drawPath(p, stroke=1, fill=0)
    c.setLineWidth(1.2)
    for dx, h in ((8, 9), (17, 13), (26, 9)):
        c.line(x + dx, y + 3, x + dx, y + h)


def logo_ridge(c, x, y, col):
    c.setStrokeColor(col)
    c.setLineWidth(2.4)
    c.setLineJoin(1)
    p = c.beginPath()
    p.moveTo(x, y)
    for px, py in ((10, 14), (17, 8), (28, 24), (38, 10), (44, 15), (52, 0)):
        p.lineTo(x + px, y + py)
    c.drawPath(p, stroke=1, fill=0)


def logo_hex(c, x, y, r, col, letter_="C"):
    import math
    c.setFillColor(col)
    p = c.beginPath()
    for i in range(6):
        a = math.radians(60 * i + 30)
        (p.moveTo if i == 0 else p.lineTo)(x + r * math.cos(a), y + r * math.sin(a))
    p.close()
    c.drawPath(p, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", r * 1.05)
    c.drawCentredString(x, y - r * 0.36, letter_)


def logo_globe(c, x, y, r, col):
    c.setStrokeColor(col)
    c.setLineWidth(1.6)
    c.circle(x, y, r, stroke=1, fill=0)
    c.ellipse(x - r * 0.42, y - r, x + r * 0.42, y + r, stroke=1, fill=0)
    c.line(x - r, y, x + r, y)


def logo_waves(c, x, y, col):
    c.setStrokeColor(col)
    c.setLineWidth(1.8)
    for k in range(3):
        p = c.beginPath()
        yy = y + k * 6
        p.moveTo(x, yy)
        p.curveTo(x + 7, yy + 6, x + 14, yy - 6, x + 21, yy)
        p.curveTo(x + 28, yy + 6, x + 35, yy - 6, x + 42, yy)
        c.drawPath(p, stroke=1, fill=0)


def logo_plateau(c, x, y, col):
    c.setFillColor(col)
    p = c.beginPath()
    p.moveTo(x, y)
    p.lineTo(x + 10, y + 18)
    p.lineTo(x + 30, y + 18)
    p.lineTo(x + 40, y)
    p.close()
    c.drawPath(p, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.rect(x + 12, y + 4, 16, 3, stroke=0, fill=1)


def logo_mountains(c, x, y, col):
    c.setFillColor(col)
    p = c.beginPath()
    p.moveTo(x, y)
    for px, py in ((9, 15), (15, 9), (24, 24), (33, 11), (38, 16), (46, 0)):
        p.lineTo(x + px, y + py)
    p.close()
    c.drawPath(p, stroke=0, fill=1)


def scribble(c, x, y, width, seed, col=colors.HexColor("#1B2A6B"), lw=1.1):
    """Hand-signature-like stroke."""
    rng = np.random.default_rng(seed)
    c.saveState()
    c.setStrokeColor(col)
    c.setLineWidth(lw)
    c.setLineCap(1)
    c.setLineJoin(1)
    n = 90
    t = np.linspace(0, 1, n)
    xs = x + t * width + 6 * np.sin(t * 9 * np.pi + rng.uniform(0, 3))
    ys = y + 7 * np.sin(t * 5.3 * np.pi + rng.uniform(0, 3)) * (1 - 0.5 * t) + rng.normal(0, 0.5, n)
    p = c.beginPath()
    p.moveTo(xs[0], ys[0])
    for a, b in zip(xs[1:], ys[1:]):
        p.lineTo(a, b)
    c.drawPath(p, stroke=1, fill=0)
    c.line(x - 4, y - 7, x + width * 0.85, y - 4)
    c.restoreState()


def stamp_received(c, x, y, lines, angle, col=colors.HexColor("#2A4AA8")):
    c.saveState()
    c.translate(x, y)
    c.rotate(angle)
    c.setStrokeColor(col)
    c.setFillColor(col)
    c.setLineWidth(1.6)
    c.roundRect(-82, -30, 164, 60, 5, stroke=1, fill=0)
    c.setLineWidth(0.6)
    c.roundRect(-78, -26, 156, 52, 4, stroke=1, fill=0)
    c.setFont("Helvetica-Bold", 13)
    c.drawCentredString(0, 10, lines[0])
    c.setFont("Helvetica-Bold", 11)
    c.drawCentredString(0, -4, lines[1])
    c.setFont("Helvetica", 6.5)
    c.drawCentredString(0, -18, lines[2])
    c.restoreState()


def stamp_seal(c, x, y, r, outer_text, inner_text, col=colors.HexColor("#4B2E83")):
    import math
    c.saveState()
    c.setStrokeColor(col)
    c.setFillColor(col)
    c.setLineWidth(1.4)
    c.circle(x, y, r, stroke=1, fill=0)
    c.setLineWidth(0.7)
    c.circle(x, y, r * 0.66, stroke=1, fill=0)
    c.setFont("Helvetica-Bold", 7)
    n = len(outer_text)
    for i, ch in enumerate(outer_text):
        a = 90 - i * (360.0 / n)
        rad = math.radians(a)
        c.saveState()
        c.translate(x + r * 0.82 * math.cos(rad), y + r * 0.82 * math.sin(rad))
        c.rotate(a - 90)
        c.drawCentredString(0, -2.5, ch)
        c.restoreState()
    c.setFont("Helvetica-Bold", 6)
    for k, ln in enumerate(inner_text):
        c.drawCentredString(x, y + 3 - k * 7, ln)
    c.restoreState()


def wrap_draw(c, x, y, text, font, size, width, leading=None, indent=0.0, first_prefix=""):
    """Draw wrapped text at (x, y) top line baseline; returns next baseline y."""
    leading = leading or size * 1.3
    c.setFont(font, size)
    lines = simpleSplit(text, font, size, width - indent)
    for i, ln in enumerate(lines):
        if i == 0 and first_prefix:
            c.drawString(x, y, first_prefix)
        c.drawString(x + indent, y, ln)
        y -= leading
    return y


# =============================================================================== scanning
def scan_to_image_pdf(src: Path, dst: Path, seed: int, angle: float, when: dt.datetime, title: str) -> None:
    """Rasterise a PDF at 150 dpi, make it look like an office scan and save as image-only PDF."""
    rng = np.random.default_rng(seed)
    pdf = pdfium.PdfDocument(str(src))
    pages = []
    for i in range(len(pdf)):
        page = pdf[i]
        bm = page.render(scale=150 / 72)
        im = bm.to_pil().convert("RGB")
        page.close()
        arr = np.asarray(im).astype(np.float32)
        h, w, _ = arr.shape
        # paper tone (slightly warm grey) and reduced contrast
        paper = np.array([232.0, 230.0, 222.0])
        ink_floor = 28.0
        arr = ink_floor + arr * ((paper - ink_floor) / 255.0)
        # uneven illumination
        yy, xx = np.mgrid[0:h, 0:w]
        shade = 1.0 - 0.045 * (xx / w) - 0.035 * (yy / h) - 0.02 * np.cos(yy / h * 3.1) ** 2
        arr *= shade[..., None]
        # scanner lid shadow on the left edge
        edge = np.clip(1.0 - (xx / 18.0), 0, 1) ** 2 * 70
        arr -= edge[..., None]
        # sensor noise
        arr += rng.normal(0, 6.5, (h, w, 1))
        # dust specks
        for _ in range(int(rng.integers(25, 45))):
            cy, cx = int(rng.integers(0, h)), int(rng.integers(0, w))
            rr = int(rng.integers(1, 3))
            arr[max(cy - rr, 0):cy + rr, max(cx - rr, 0):cx + rr] *= rng.uniform(0.35, 0.7)
        im = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")
        im = im.filter(ImageFilter.GaussianBlur(0.55))
        a = angle + (0.25 if i % 2 else 0.0)
        im = im.rotate(a, resample=Image.BICUBIC, expand=False, fillcolor=(214, 212, 205))
        # slight page offset so margins are uneven
        canvas_im = Image.new("RGB", im.size, (210, 208, 201))
        canvas_im.paste(im, (int(rng.integers(4, 12)), int(rng.integers(3, 10))))
        d = ImageDraw.Draw(canvas_im)
        d.rectangle([0, 0, canvas_im.width - 1, canvas_im.height - 1], outline=(190, 188, 182))
        pages.append(canvas_im)
    pdf.close()
    pages[0].save(str(dst), "PDF", resolution=150.0, save_all=True, append_images=pages[1:], quality=74,
                  title=title, creator="Scan to PDF", producer="Scan to PDF",
                  creationDate=when.timetuple(), modDate=when.timetuple())


# =============================================================================== RFQs
ALPHA_ITEM_NOTES = {
    "S1": "Complete lineups including breakers, trip units, metering, IR windows, remote racking devices and "
          "shipping splits.",
    "S2": "Delivery to 9100 Harrow Mill Road, Johnstown, OH. 72-hour delivery notice; deliveries Monday to "
          "Friday, 7:00 AM to 2:00 PM.",
    "S3": "Witnessed production tests per 2.5 for up to four Owner/Engineer representatives. Owner travel and "
          "lodging are paid by the Owner.",
    "S4": "Manufacturer's field service for start-up, NETA ATS acceptance testing per 3.5 and support of "
          "Level 3 to Level 5 commissioning.",
    "S5": "One 8-hour session for the Owner's operations staff, with training materials.",
    "S6": "As listed in paragraph 1.6.3 of the project edition of Section 26 23 00.",
    "S7": "Per 1.6.1 and 1.6.2; record drawings issued after start-up.",
    "S8": "Extend the 1.7 warranty to a total of five (5) years from Substantial Completion, parts and labor.",
    "S9": "Labels per 2.7 using the results of the Engineer of Record's arc flash study.",
}

BETA_ITEM_NOTES = {
    "S1": "SWBD-1: 480Y/277 V, 3000 A, 50 kA. SWBD-2: 480Y/277 V, 2000 A, 42 kA. Copper bus, NEMA 1, UL 891, "
          "drawout insulated case main breaker.",
    "S2": "Door delivery to Project Beta site, including transit insurance.",
    "S3": "Start-up, pre-commissioning checks and field testing per 3.5.",
    "S4": "On-site training for the Owner's O&M staff (one session of 4 hours).",
    "S5": "Extend the warranty to a total of 3 years from commissioning.",
}


def rfq_alpha(out: Path) -> None:
    pk = ALPHA
    acc = colors.HexColor("#1F3A5F")
    ss = make_styles("Helvetica", 9.3, accent=acc)
    W, H = letter
    eq = {e["tag"]: e for e in pk["equipment"]}

    def head(c, doc):
        c.saveState()
        logo_bridge(c, 54, 728, acc)
        c.setFillColor(acc)
        c.setFont("Helvetica-Bold", 16)
        c.drawString(96, 735, "STONEBRIDGE BUILDERS")
        c.setFont("Helvetica", 7.5)
        c.setFillColor(colors.HexColor("#4A4A4A"))
        c.drawString(96, 725, "General Contractors  ·  Construction Managers  ·  Mission Critical")
        c.drawRightString(W - 54, 744, "1450 Keystone Ridge Drive, Suite 200")
        c.drawRightString(W - 54, 735, "Columbus, Ohio 43219")
        c.drawRightString(W - 54, 726, "614-555-0110  ·  stonebridgebuilders.example")
        c.setStrokeColor(acc)
        c.setLineWidth(1.2)
        c.line(54, 717, W - 54, 717)
        c.restoreState()

    def foot(c, page, total):
        c.saveState()
        c.setFont("Helvetica", 7)
        c.setFillColor(colors.grey)
        c.drawString(54, 34, "RFQ BP-26-01  ·  480 V Low-Voltage Switchgear  ·  Project Alpha – Data Hall 1 & 2")
        c.drawRightString(W - 54, 34, f"Page {page} of {total}")
        c.drawCentredString(W / 2, 24, "Issued for bidding purposes only. Not for construction.")
        c.restoreState()

    P = lambda t, s="body": Paragraph(t, ss[s])  # noqa: E731
    st = [P("REQUEST FOR QUOTATION", "h1")]
    info = [
        ["RFQ No.", "BP-26-01"],
        ["Package", pk["package_name"]],
        ["Project", "Project Alpha – Data Hall 1 &amp; 2"],
        ["Owner", "Alpha Data Campus LLC"],
        ["Project location", "9100 Harrow Mill Road, Johnstown, Ohio 43031"],
        ["Specification", "Section 26 23 00, Low-Voltage Switchgear (project edition)"],
        ["Issue date", d_long(pk["rfq_issued"])],
        ["Quotations due", f"Friday, {d_long(pk['bids_due'])}, 2:00 PM Eastern"],
        ["Buyer", "Erin Castellano, Senior Buyer – Electrical  ·  ecastellano@stonebridgebuilders.example"
                  "  ·  614-555-0117"],
    ]
    t = Table([[P(f"<b>{a}</b>", "cell"), P(b, "cell")] for a, b in info], colWidths=[1.35 * inch, 5.45 * inch])
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#B8C2CC")),
                           ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#EEF2F6")),
                           ("VALIGN", (0, 0), (-1, -1), "TOP"),
                           ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5)]))
    st += [t, Spacer(1, 10), P("To: Prospective Bidders (see distribution list)", "tight"), Spacer(1, 6)]
    st.append(P(
        "Stonebridge Builders invites your firm to quote the furnishing of 480 V low-voltage switchgear for Project "
        "Alpha, a 36 MW data center campus under construction for Alpha Data Campus LLC in Licking County, Ohio. "
        "This package covers two main-tie-main switchgear lineups: SWGR-1A serving Data Hall 1 and SWGR-1B serving "
        "Data Hall 2.", "bodyj"))
    st.append(P(
        "Your quotation shall be based on this RFQ, Specification Section 26 23 00 (project edition) and drawings "
        "E-001, E-401, E-402, E-501 and E-601. The scope of supply is defined in Attachment A. Price your quotation "
        "on the Bid Form in Attachment B, itemized as Item 1 through Item 9. Quotations that are not itemized may be "
        "considered non-responsive.", "bodyj"))
    st.append(P(
        f"Quotations shall remain valid for ninety (90) days from the bid due date. The planned award date is "
        f"{d_long(pk['planned_award'])}, and the purchase order must be released no later than "
        f"{d_long(pk['order_by'])} to support the required-on-job dates below. Lead time is evaluated together with "
        f"price, technical compliance and commercial terms.", "bodyj"))
    st.append(P("Key dates", "h2"))
    kd = [
        ["RFQ issued", d_long(pk["rfq_issued"])],
        ["Bidder questions due (in writing)", d_long(dt.date(2026, 11, 11))],
        ["Responses to questions / addenda, if any", d_long(dt.date(2026, 11, 13))],
        ["Quotations due", f"{d_long(pk['bids_due'])}, 2:00 PM ET"],
        ["Planned award", d_long(pk["planned_award"])],
        ["Purchase order release, no later than", d_long(pk["order_by"])],
        ["SWGR-1A required on job (Data Hall 1)", d_long(eq["SWGR-1A"]["required_on_job"])],
        ["SWGR-1B required on job (Data Hall 2)", d_long(eq["SWGR-1B"]["required_on_job"])],
        ["Data Hall 1 energization", d_long(pk["energization_data_hall_1"])],
    ]
    t = Table([[P("<b>Milestone</b>", "cell"), P("<b>Date</b>", "cell")]] + [[P(a, "cell"), P(b, "cell")] for a, b in kd],
              colWidths=[3.4 * inch, 3.4 * inch])
    t.setStyle(TableStyle(grid_style(colors.HexColor("#DCE4EC"), "Helvetica-Bold", 8.6)))
    st += [t, Spacer(1, 8)]
    st.append(P(
        "Submit your quotation by email to the Buyer with the subject line “BP-26-01 Quotation – [Bidder "
        "Name]”. Questions shall be submitted in writing to the Buyer only; do not contact the Owner or the "
        "Engineer directly.", "bodyj"))
    st += [P("Sincerely,", "tight"), Spacer(1, 4), P("<b>Erin Castellano</b>", "tight"),
           P("Senior Buyer – Electrical, Stonebridge Builders", "tight"), Spacer(1, 6),
           P("Attachments: A – Scope of Work; B – Bid Form and Instructions; Section 26 23 00; drawings "
             "listed above.", "small"), PageBreak()]

    # Attachment A
    st.append(P("ATTACHMENT A – SCOPE OF WORK", "h1"))
    st.append(P("<b>A.1 General.</b> Furnish the equipment and services listed below for SWGR-1A and SWGR-1B in "
                "accordance with Section 26 23 00 and the drawings. Each item shall be priced separately on the Bid "
                "Form.", "bodyj"))
    rows = [[P("<b>Tag</b>", "cell"), P("<b>Description</b>", "cell"), P("<b>Location</b>", "cell"),
             P("<b>Required on job</b>", "cell")]]
    rows.append([P("SWGR-1A", "cell"), P(eq["SWGR-1A"]["desc"].replace(", Data Hall 1", ""), "cell"),
                 P("Data Hall 1 electrical room", "cell"), P(d_long(eq["SWGR-1A"]["required_on_job"]), "cell")])
    rows.append([P("SWGR-1B", "cell"), P("Same as SWGR-1A", "cell"), P("Data Hall 2 electrical room", "cell"),
                 P(d_long(eq["SWGR-1B"]["required_on_job"]), "cell")])
    t = Table(rows, colWidths=[0.8 * inch, 3.5 * inch, 1.35 * inch, 1.15 * inch])
    t.setStyle(TableStyle(grid_style(colors.HexColor("#DCE4EC"), "Helvetica-Bold", 8.6)))
    st += [t, Spacer(1, 6)]
    sv = pk["project_spec_values"]
    st.append(P("<b>A.2 Key project requirements</b> (see Section 26 23 00 for the complete requirements):", "body"))
    for b in [f"{sv['voltage']}; {sv['main_bus_continuous']} main bus; short-circuit rating "
              f"{sv['short_circuit_rating']}; bus withstand {sv['bus_withstand']}.",
              f"{sv['ul_listed']}; {sv['enclosure']} enclosure.",
              f"Main bus of {sv['bus_material']}; neutral bus rated {sv['neutral_bus']}.",
              f"Arc-resistant construction, {sv['arc_resistant']}.",
              f"Breakers: {sv['breakers']}.",
              f"{sv['ir_windows'].capitalize()}; {sv['ground_fault']}; {sv['metering']}.",
              f"Warranty: {sv['warranty']}."]:
        st.append(Paragraph(esc(b), ss["bullet"], bulletText="•"))
    st.append(Spacer(1, 4))
    st.append(P("<b>A.3 Scope items</b> (price each item separately on the Bid Form):", "body"))
    rows = [[P("<b>Item</b>", "cell"), P("<b>Scope</b>", "cell"), P("<b>Notes</b>", "cell")]]
    for i, s in enumerate(pk["rfq_scope_items"], 1):
        rows.append([P(f"Item {i}", "cell"), P(esc(s["name"]), "cell"), P(esc(ALPHA_ITEM_NOTES[s["id"]]), "cell")])
    t = Table(rows, colWidths=[0.6 * inch, 2.55 * inch, 3.65 * inch], repeatRows=1)
    t.setStyle(TableStyle(grid_style(colors.HexColor("#DCE4EC"), "Helvetica-Bold", 8.6)))
    st += [t, Spacer(1, 6)]
    st.append(P("<b>A.4 Work by others</b> (do not include in your price):", "body"))
    for b in ["Receiving, unloading, rigging and setting of the switchgear – by the Electrical Contractor.",
              "Installation, anchoring, splicing of shipping splits, cabling and terminations – by the Electrical "
              "Contractor (manufacturer's supervision is part of Item 4).",
              "Housekeeping pads and embedded sills – by the General Contractor.",
              "Short-circuit, coordination and arc flash study – by the Engineer of Record.",
              "Owner travel and lodging for factory witness testing – by the Owner.",
              "Sales and use tax – the Owner will furnish an exemption certificate; do not include tax."]:
        st.append(Paragraph(esc(b), ss["bullet"], bulletText="•"))
    st.append(P("<b>A.5 Submittals.</b> Allow ten (10) working days for the Engineer's review of each submittal. "
                "State your submittal turnaround after purchase order on the Bid Form.", "bodyj"))
    st.append(P("<b>A.6 Delivery and schedule requirements:</b>", "body"))
    for b in [f"SWGR-1A is required on job {d_long(eq['SWGR-1A']['required_on_job'])} and SWGR-1B "
              f"{d_long(eq['SWGR-1B']['required_on_job'])}. Data Hall 1 energization is scheduled for "
              f"{d_long(pk['energization_data_hall_1'])}, with limited float between switchgear setting and "
              f"energization.",
              "Deliveries more than four (4) weeks before the required-on-job date require Stonebridge approval; "
              "there is no laydown or storage space on site.",
              "Provide a submittal and manufacturing schedule with the quotation and monthly production status "
              "reports after release for manufacture.",
              "Shipping splits shall pass through the electrical room doors shown on E-501."]:
        st.append(Paragraph(esc(b), ss["bullet"], bulletText="•"))
    st.append(P("<b>A.7 Commercial requirements:</b>", "body"))
    for b in ["Firm pricing through delivery is preferred. Any escalation, surcharge or metals adjustment shall be "
              "identified with its index, base date and cap.",
              "Net 30 payment terms are preferred; deposits and payment before delivery will be evaluated as a cost.",
              "Stonebridge standard purchase order terms and conditions will apply to the order.",
              "Equipment warranty shall run five (5) years from Substantial Completion (see Item 8)."]:
        st.append(Paragraph(esc(b), ss["bullet"], bulletText="•"))
    st.append(P("<b>A.8 Evaluation.</b> Quotations will be leveled on a scope-complete basis: items that are excluded, "
                "qualified or not addressed will be valued by Stonebridge for comparison and may be the subject of "
                "clarification requests. Award will consider leveled price, technical compliance with Section 26 23 00, "
                "lead time against the required-on-job dates, bid validity and commercial terms.", "bodyj"))
    st.append(PageBreak())

    # Attachment B
    st.append(P("ATTACHMENT B – BID FORM AND INSTRUCTIONS", "h1"))
    for i, b in enumerate([
        "Quote each item separately. For each of Item 1 through Item 9 enter a price, or “Included” if "
        "provided at no additional cost, or “Excluded”. Do not leave any item blank.",
        "The Total Base Bid shall equal the sum of Items 1 through 9. If the itemized prices do not add to the "
        "Total Base Bid, Stonebridge will request written clarification before award.",
        "State lead times in weeks and the basis (after receipt of order, or after receipt of approved submittals). "
        "State the submittal turnaround after purchase order.",
        "Quotations shall be valid for ninety (90) days from the bid due date. Identify any escalation, surcharge "
        "or price-adjustment clause; firm pricing is preferred.",
        "Freight shall be FOB jobsite with freight included. Payment terms of Net 30 are preferred; identify any "
        "deposit or progress billing.",
        "List all exclusions, clarifications and deviations from Section 26 23 00 in your quotation. Deviations not "
        "listed will be deemed not taken.",
        "Voluntary alternates may be offered on separate lines and shall not be included in the Total Base Bid.",
    ], 1):
        st.append(Paragraph(esc(b), ss["num"], bulletText=f"B.{i}"))
    st.append(Spacer(1, 6))
    rows = [[P("<b>Item</b>", "cell"), P("<b>Description</b>", "cell"), P("<b>Price (USD)</b>", "cellr")]]
    for i, s in enumerate(pk["rfq_scope_items"], 1):
        rows.append([P(f"{i}", "cell"), P(esc(s["name"]), "cell"), P("$ ____________", "cellr")])
    rows.append(["", P("<b>TOTAL BASE BID (Items 1 through 9)</b>", "cell"), P("<b>$ ____________</b>", "cellr")])
    t = Table(rows, colWidths=[0.55 * inch, 4.55 * inch, 1.7 * inch])
    t.setStyle(TableStyle(grid_style(colors.HexColor("#DCE4EC"), "Helvetica-Bold", 8.6) +
                          [("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#EEF2F6"))]))
    st += [t, Spacer(1, 8), P("Commercial information (complete all lines)", "h3")]
    rows = [[P(a, "cell"), P("_______________________________________", "cell")] for a in [
        "Submittal drawings (weeks after PO)", "Shipment lead time (weeks) and basis",
        "Bid validity (days from bid due date)", "Escalation / price adjustment",
        "Payment terms", "Freight terms", "Warranty", "Exclusions / clarifications attached (Y/N)"]]
    t = Table(rows, colWidths=[2.6 * inch, 4.2 * inch])
    t.setStyle(TableStyle([("FONTSIZE", (0, 0), (-1, -1), 8.6), ("TOPPADDING", (0, 0), (-1, -1), 3.5),
                           ("LINEBELOW", (0, 0), (-1, -1), 0.3, colors.HexColor("#D0D0D0"))]))
    st += [t, Spacer(1, 10)]
    rows = [[P("Bidder: ______________________________", "cell"), P("Authorized signature: __________________", "cell")],
            [P("Name / title: _________________________", "cell"), P("Date: ______________", "cell")]]
    t = Table(rows, colWidths=[3.4 * inch, 3.4 * inch])
    t.setStyle(TableStyle([("TOPPADDING", (0, 0), (-1, -1), 8)]))
    st.append(t)

    build_pdf(out, st, when=dt.datetime(2026, 11, 2, 13, 5), title="RFQ BP-26-01 480 V Low-Voltage Switchgear",
              author="Stonebridge Builders", subject="Project Alpha - Request for Quotation", on_first=head,
              footer=foot)


def rfq_beta(out: Path) -> None:
    pk = BETA
    acc = colors.HexColor("#00695C")
    ss = make_styles("Helvetica", 9.2, accent=acc)
    W, H = A4
    eq = {e["tag"]: e for e in pk["equipment"]}

    def head(c, doc):
        c.saveState()
        logo_mountains(c, 50, H - 82, acc)
        c.setFillColor(acc)
        c.setFont("Helvetica-Bold", 15)
        c.drawString(104, H - 66, "SAHYADRI CONSTRUCTORS PVT. LTD.")
        c.setFont("Helvetica", 7.5)
        c.setFillColor(colors.HexColor("#444444"))
        c.drawString(104, H - 77, "Office 602, Ashvattha Business Square, Baner–Pashan Link Road, Pune 411 045")
        c.drawString(104, H - 86, "Tel +91 20 555 0120  ·  procurement@sahyadriconstructors.example")
        c.setStrokeColor(acc)
        c.setLineWidth(2)
        c.line(50, H - 95, W - 50, H - 95)
        c.restoreState()

    def foot(c, page, total):
        c.saveState()
        c.setFont("Helvetica", 7)
        c.setFillColor(colors.grey)
        c.drawString(50, 30, "SCPL / Project Beta / RFQ BP-26-07 – Distribution Switchboards")
        c.drawRightString(W - 50, 30, f"Page {page} of {total}")
        c.restoreState()

    P = lambda t, s="body": Paragraph(t, ss[s])  # noqa: E731
    st = [P("REQUEST FOR QUOTATION – DISTRIBUTION SWITCHBOARDS", "h1")]
    info = [["RFQ No.", "BP-26-07", "Date", "09 November 2026"],
            ["Project", "Project Beta – Edge Data Centre (4 MW)", "Owner", "Beta Edge Infra Pvt Ltd"],
            ["Site", "Project Beta site, Chakan–Talegaon Road, Pune District", "Spec.", "Section 26 24 13 Switchboards"],
            ["Contact", "Aditi Kulkarni, Manager – Procurement (MEP)", "Phone", "+91 20 555 0124"]]
    t = Table([[P(f"<b>{a}</b>", "cell"), P(b, "cell"), P(f"<b>{c_}</b>", "cell"), P(d, "cell")] for a, b, c_, d in info],
              colWidths=[0.75 * inch, 3.05 * inch, 0.6 * inch, 2.4 * inch])
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#A7C4BF")),
                           ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#E6F2F0")),
                           ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#E6F2F0")),
                           ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    st += [t, Spacer(1, 10)]
    clauses = [
        ("Introduction", "Sahyadri Constructors Pvt. Ltd. (“SCPL”), General Contractor for Project Beta, invites "
                         "your quotation for the supply of two LV distribution switchboards, SWBD-1 and SWBD-2, together "
                         "with the services listed in Annexure-A."),
        ("Basis of offer", "Section 26 24 13 (project edition), single-line diagram E-201 and switch room layout E-301. "
                           "Equipment shall be UL 891 listed as required by the tenant's design standard."),
        ("Prices", "Quote in US Dollars, exclusive of GST, and indicate the applicable GST rate separately. Prices "
                   "shall be item-wise as per the Price Schedule in Annexure-B. Lump-sum offers are not preferred."),
        ("Validity", "Offers shall remain valid for 90 days from the due date."),
        ("Delivery", f"State the delivery period in weeks and its basis (from PO or from drawing approval). Required at "
                     f"site: SWBD-1 by {eq['SWBD-1']['required_on_job']:%d %B %Y}; SWBD-2 by "
                     f"{eq['SWBD-2']['required_on_job']:%d %B %Y}."),
        ("Key dates", f"RFQ issued {pk['rfq_issued']:%d %b %Y}; pre-bid queries by 16 Nov 2026; offers due "
                      f"{pk['bids_due']:%d %b %Y}, 17:00 IST; planned award {pk['planned_award']:%d %b %Y}."),
        ("Scope by others", "Unloading at site, shifting and positioning on plinth, cabling, termination and earthing, "
                            "and civil plinths are by the Electrical Contractor / SCPL and shall not be included."),
        ("Deviations", "All technical and commercial deviations shall be listed in the offer. Deviations not listed "
                       "shall be deemed not taken."),
        ("Submission", "Offers shall be e-mailed to procurement@sahyadriconstructors.example quoting RFQ No. BP-26-07."),
    ]
    for i, (h_, txt) in enumerate(clauses, 1):
        st.append(Paragraph(f"<b>{h_}.</b> {esc(txt)}", ss["num"], bulletText=f"{i}."))
    st.append(Spacer(1, 4))
    st.append(P("ANNEXURE-A – SCOPE OF SUPPLY", "h2"))
    rows = [[P("<b>Item</b>", "cell"), P("<b>Scope</b>", "cell"), P("<b>Details</b>", "cell")]]
    for i, s in enumerate(pk["rfq_scope_items"], 1):
        rows.append([P(str(i), "cellc"), P(esc(s["name"]), "cell"), P(esc(BETA_ITEM_NOTES[s["id"]]), "cell")])
    t = Table(rows, colWidths=[0.5 * inch, 2.4 * inch, 3.9 * inch])
    t.setStyle(TableStyle(grid_style(colors.HexColor("#CFE6E2"), "Helvetica-Bold", 8.5)))
    st += [t, PageBreak()]
    st.append(P("ANNEXURE-B – PRICE SCHEDULE (to be filled by bidder)", "h2"))
    rows = [[P("<b>Item</b>", "cellc"), P("<b>Description</b>", "cell"), P("<b>Amount (USD)</b>", "cellr"),
             P("<b>Remarks</b>", "cell")]]
    for i, s in enumerate(pk["rfq_scope_items"], 1):
        rows.append([P(str(i), "cellc"), P(esc(s["name"]), "cell"), P("", "cellr"), P("", "cell")])
    rows.append(["", P("<b>Total (Items 1 to 5), excluding GST</b>", "cell"), P("", "cellr"), ""])
    t = Table(rows, colWidths=[0.5 * inch, 3.2 * inch, 1.3 * inch, 1.8 * inch])
    t.setStyle(TableStyle(grid_style(colors.HexColor("#CFE6E2"), "Helvetica-Bold", 8.5) +
                          [("TOPPADDING", (0, 1), (-1, -1), 6), ("BOTTOMPADDING", (0, 1), (-1, -1), 6)]))
    st += [t, Spacer(1, 10)]
    rows = [[P(a, "cell"), P("", "cell")] for a in [
        "GST rate", "Delivery period (weeks) and basis", "Offer validity (days)", "Price basis (firm / variable)",
        "Payment terms", "Warranty", "Deviations (attach list)"]]
    t = Table(rows, colWidths=[2.5 * inch, 4.3 * inch], rowHeights=[20] * 7)
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#A7C4BF")),
                           ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#E6F2F0"))]))
    st += [t, Spacer(1, 14), P("For Sahyadri Constructors Pvt. Ltd.", "tight"), Spacer(1, 16),
           P("<b>Aditi Kulkarni</b>", "tight"), P("Manager – Procurement (MEP)", "tight")]
    build_pdf(out, st, when=dt.datetime(2026, 11, 9, 6, 40), title="RFQ BP-26-07 Distribution Switchboards",
              author="Sahyadri Constructors Pvt. Ltd.", subject="Project Beta - RFQ", on_first=head, footer=foot,
              pagesize=A4, margins=(50, 50, 112, 50))


# =============================================================================== ALPHA bids
def bid_A(out: Path) -> list[dict]:
    """Ridgeline Power Systems - formal 3-page proposal letter."""
    b = ALPHA["bidders"]["A"]
    li = b["line_items"]
    fl = Flags()
    acc = colors.HexColor("#1E4D3A")
    ss = make_styles("Times-Roman", 10.4, accent=acc)
    W, H = letter

    def head(c, doc):
        c.saveState()
        logo_ridge(c, 54, 728, acc)
        c.setFillColor(acc)
        c.setFont("Times-Bold", 17)
        c.drawString(114, 735, "RIDGELINE POWER SYSTEMS")
        c.setFont("Times-Italic", 8.8)
        c.setFillColor(colors.HexColor("#555555"))
        c.drawString(114, 724, "Engineered Power Distribution  ·  Switchgear Assembly  ·  Field Services")
        c.setFont("Helvetica", 7.4)
        c.drawRightString(W - 54, 746, "2250 Tannery Point Drive, Suite 300")
        c.drawRightString(W - 54, 737, "Columbus, Ohio 43215")
        c.drawRightString(W - 54, 728, "614-555-0142  ·  ridgelinepower.example")
        c.setStrokeColor(acc)
        c.setLineWidth(0.9)
        c.line(54, 716, W - 54, 716)
        c.restoreState()

    def foot(c, page, total):
        c.saveState()
        c.setFont("Helvetica", 7.2)
        c.setFillColor(colors.grey)
        c.drawString(54, 36, "Proposal RPS-P26-1187 Rev. 0  ·  Project Alpha – BP-26-01 480 V Low-Voltage Switchgear")
        c.drawRightString(W - 54, 36, f"Page {page} of {total}")
        c.restoreState()

    P = lambda t, s="body": Paragraph(t, ss[s])  # noqa: E731
    st = [P("November 19, 2026", "tight"), Spacer(1, 10)]
    for ln in ["Stonebridge Builders", "1450 Keystone Ridge Drive, Suite 200", "Columbus, Ohio 43219"]:
        st.append(P(ln, "tight"))
    st += [Spacer(1, 6), P("Attention: Ms. Erin Castellano, Senior Buyer – Electrical", "tight"), Spacer(1, 8)]
    re_rows = [["Re:", "Project Alpha – Data Hall 1 &amp; 2"], ["", "RFQ BP-26-01, 480 V Low-Voltage Switchgear"],
               ["", "Ridgeline Proposal No. RPS-P26-1187, Rev. 0"]]
    t = Table([[P(f"<b>{a}</b>", "tight"), P(f"<b>{b_}</b>", "tight")] for a, b_ in re_rows],
              colWidths=[0.45 * inch, 6.0 * inch])
    t.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 1)]))
    st += [t, Spacer(1, 10), P("Dear Ms. Castellano:")]
    st.append(P(
        "Ridgeline Power Systems is pleased to submit this proposal to furnish two (2) 480 V low-voltage drawout "
        "switchgear lineups, SWGR-1A and SWGR-1B, for Project Alpha. Our proposal is based on Specification Section "
        "26 23 00 (project edition), drawings E-001, E-401, E-402, E-501 and E-601, and your Request for Quotation "
        "dated November 2, 2026. No addenda were received. The switchgear will be assembled and production tested at "
        "our Grove City, Ohio facility.", "bodyj"))
    st.append(P(fl.add("We take no exceptions to Section 26 23 00.", "clarification", None,
                       "statement of compliance") + " Our pricing is itemized below in the order of your Bid Form; "
                "schedule, commercial terms and clarifications follow on pages 2 and 3.", "bodyj"))
    desc = {
        "S1": "Low-voltage drawout switchgear SWGR-1A and SWGR-1B (two lineups), main-tie-main, 4000 A, 65 kA, "
              "arc-resistant Type 2B, per Section 26 23 00",
        "S2": "Freight to jobsite, FOB jobsite (Johnstown, Ohio)",
        "S3": "Factory witness testing, two (2) days, Owner/Engineer attendance",
        "S4": "Field start-up, NETA ATS acceptance testing and commissioning support",
        "S5": "Owner training, one (1) 8-hour session on site",
        "S6": "Spare parts per paragraph 1.6.3",
        "S7": "O&amp;M manuals and record drawings",
        "S8": "Extended warranty, total of five (5) years from Substantial Completion",
        "S9": "Arc flash labels per the Engineer of Record's study",
    }
    rows = [[P("<b>Item</b>", "cellw"), P("<b>Description</b>", "cellw"), P("<b>Price</b>", "cellwr")]]
    for i, s in enumerate(ALPHA["rfq_scope_items"], 1):
        v = li[s["id"]]
        rows.append([P(str(i), "cellc"), P(desc[s["id"]], "cell"), P(usd(v) if v else "Included", "cellr")])
    rows.append(["", P("<b>Total Base Bid (Items 1–9)</b>", "cell"), P(f"<b>{usd(b['base_total'])}</b>", "cellr")])
    t = Table(rows, colWidths=[0.5 * inch, 4.75 * inch, 1.3 * inch])
    cmds = [("BACKGROUND", (0, 0), (-1, 0), acc), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LINEBELOW", (0, 0), (-1, -1), 0.35, colors.HexColor("#B9C7BF")),
            ("LINEABOVE", (0, -1), (-1, -1), 1.0, acc), ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#EAF1EC")),
            ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
    for r in range(2, len(rows) - 1, 2):
        cmds.append(("BACKGROUND", (0, r), (-1, r), colors.HexColor("#F6F8F6")))
    t.setStyle(TableStyle(cmds))
    st += [t, Spacer(1, 8),
           P(fl.add("Prices are in U.S. dollars and do not include sales or use tax, per the RFQ.",
                    "commercial_qualification", None, "consistent with RFQ (Owner furnishes a tax exemption certificate)"),
             "small"),
           PageBreak()]

    # page 2
    st.append(P("EQUIPMENT SUMMARY", "h2"))
    st.append(P("Each lineup (SWGR-1A, Data Hall 1; SWGR-1B, Data Hall 2) includes:", "tight"))
    for x in ["480Y/277 V, 3-phase, 4-wire, 60 Hz; 4000 A copper main bus with silver-plated joints; 100% rated neutral.",
              "65 kA short-circuit rating and bus withstand; UL 1558 labeled and suitable for use as service entrance "
              "equipment; NEMA ICS 6 Type 1 enclosure.",
              "Arc-resistant construction, Type 2B, tested in accordance with IEEE C37.20.7.",
              "Two (2) 4000 A main and one (1) 4000 A tie low-voltage power circuit breakers, electrically operated, "
              "drawout, IEEE C37.13 / UL 1066, with LSIG electronic trip units.",
              "Feeder power circuit breakers, electrically operated and drawout, sized per one-line diagrams E-401 and "
              "E-402, with LSIG trip units (ground fault on mains and feeders).",
              "Infrared viewing windows on bus and cable compartments; digital multi-function meter on each main; one (1) "
              "remote racking device per lineup."]:
        st.append(Paragraph(x, ss["bullet"], bulletText="•"))
    st.append(P("SCHEDULE", "h2"))
    for x in ["Submittal drawings: three (3) weeks after receipt of purchase order.",
              "Shipment: 36–40 weeks after receipt of approved submittals.",
              "Based on a January 15, 2027 award and a two-week submittal review, we forecast shipment of SWGR-1A "
              "between late October and late November 2027, ahead of the January 10, 2028 required-on-job date. "
              "SWGR-1B will follow within four weeks."]:
        st.append(Paragraph(x, ss["bullet"], bulletText="•"))
    st.append(P("COMMERCIAL TERMS", "h2"))
    terms = [
        ("Pricing", fl.add("Prices are firm through final shipment and are not subject to escalation.",
                           "clarification", None, "firm price - no escalation clause")),
        ("Validity", fl.add("This proposal is valid for sixty (60) days from the date above.",
                            "commercial_qualification", None, "validity shorter than the 90 days requested")),
        ("Payment", fl.add("Ten percent (10%) of the order value is billable upon approval of submittals; the balance "
                           "is billable upon shipment, Net 30 days.", "commercial_qualification", None,
                           "progress billing on submittal approval")),
        ("Freight", "FOB jobsite, freight included (Item 2)."),
        ("Warranty", "Five (5) years from Substantial Completion, parts and labor, including the extension priced in "
                     "Item 8."),
        ("Taxes", fl.add("Not included; the Owner's exemption certificate will be required with the purchase order.",
                         "commercial_qualification", None,
                         "consistent with RFQ (Owner furnishes a tax exemption certificate)")),
    ]
    t = Table([[P(f"<b>{a}</b>", "cell"), P(esc(b_), "cell")] for a, b_ in terms], colWidths=[1.0 * inch, 5.55 * inch])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                           ("LINEBELOW", (0, 0), (-1, -1), 0.3, colors.HexColor("#C9D3CC")),
                           ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    st += [t, PageBreak()]

    # page 3
    st.append(P("CLARIFICATIONS AND EXCLUSIONS", "h2"))
    st.append(P("<b>Clarifications</b>", "tight"))
    for x in [fl.add("Final O&M manuals and record drawings will be furnished at time of shipment; preliminary O&M data "
                     "will be included with the submittal.", "clarification", "S7", "O&M manuals deferred to shipment"),
              fl.add("Owner travel and lodging for the factory witness test are by the Owner, per the RFQ.",
                     "clarification", "S3", "consistent with RFQ A.4"),
              fl.add("Field service in Item 4 includes manufacturer's supervision of shipping-split assembly and bus "
                     "splicing by the Electrical Contractor.", "clarification", "S4",
                     "splice and assembly labor by the EC under manufacturer supervision; installation is by others "
                     "per RFQ A.4, so not a scope gap")]:
        st.append(Paragraph(esc(x), ss["num"], bulletText="–"))
    st.append(Spacer(1, 4))
    st.append(P("<b>Exclusions</b>", "tight"))
    st.append(Paragraph(esc(fl.add("Unloading, rigging and setting of the switchgear are excluded and are by the "
                                   "Electrical Contractor per the RFQ.", "by_others", None,
                                   "by others per RFQ A.4 - not a scope gap")), ss["num"], bulletText="–"))
    st.append(P("TERMS AND CONDITIONS (EXCERPT)", "h2"))
    st.append(P(esc(fl.add("This proposal is subject to Ridgeline Power Systems Standard Terms and Conditions of Sale, "
                           "Form RPS-T&C-07 (rev. 2025), copy available on request.", "boilerplate")) +
                " The following provisions are highlighted:", "small"))
    for x in [fl.add("Seller's total liability shall not exceed the order value, and Seller shall not be liable for "
                     "consequential, incidental or indirect damages, including loss of use or revenue.", "boilerplate"),
              fl.add("Orders cancelled after release to manufacturing are subject to cancellation charges for work "
                     "performed and materials committed.", "boilerplate"),
              fl.add("Title and risk of loss pass to Buyer upon delivery at the jobsite.", "boilerplate", None,
                     "consistent with FOB jobsite"),
              fl.add("Delays caused by events beyond Seller's reasonable control shall extend the shipment schedule "
                     "by the period of the delay.", "boilerplate", None, "force majeure")]:
        st.append(Paragraph(esc(x), ss["finenum"], bulletText="•"))
    st.append(Spacer(1, 10))
    st.append(P("We appreciate the opportunity to support Stonebridge Builders on Project Alpha and look forward to a "
                "scope review at your convenience.", "bodyj"))
    sig = [P("Respectfully submitted,", "tight"), P("<b>RIDGELINE POWER SYSTEMS</b>", "tight"), Spacer(1, 26),
           P("Jonathan Pruitt", "tight"), P("Senior Project Sales Engineer", "tight"),
           P("jpruitt@ridgelinepower.example  ·  614-555-0146", "tight")]
    st.append(KeepTogether(sig))
    st.append(Spacer(1, 16))
    acc_rows = [[P("<b>ACCEPTANCE</b> – Stonebridge Builders", "cell"), ""],
                [P("Accepted by: ________________________", "cell"), P("Title: ______________________", "cell")],
                [P("Date: ______________", "cell"), P("Purchase Order No.: _____________", "cell")]]
    t = Table(acc_rows, colWidths=[3.3 * inch, 3.25 * inch])
    t.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.6, acc), ("SPAN", (0, 0), (1, 0)),
                           ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    st.append(t)

    def first(c, doc):
        head(c, doc)

    def later(c, doc):
        head(c, doc)
        c.saveState()
        c.setFont("Times-Italic", 9)
        c.drawString(54, 700, "Stonebridge Builders – Project Alpha, BP-26-01")
        c.restoreState()

    build_pdf(out, st, when=dt.datetime(2026, 11, 19, 20, 14), title="Proposal RPS-P26-1187 - Project Alpha LV Switchgear",
              author="Ridgeline Power Systems", subject="BP-26-01 480 V Low-Voltage Switchgear", on_first=first,
              on_later=later, footer=foot)
    return locate_in_pdf(out, fl, "bids/" + out.name)


def bid_B(out: Path) -> list[dict]:
    """Halverson Electric Supply - quote in a plain-text email body."""
    b = ALPHA["bidders"]["B"]
    li = b["line_items"]
    fl = Flags()

    def lead(label: str, value: str, width: int = 74) -> str:
        dots = width - len(label) - len(value) - 2
        return f"{label} {'.' * dots} {value}"

    price_lines = [
        "  SWGR-1A & SWGR-1B - (2) 480Y/277V 4000A main-tie-main LV drawout",
        lead("  switchgear lineups, 65kA, arc-resistant, per 26 23 00", usd(li["S1"], True)),
        lead("  Freight to jobsite - FOB jobsite", usd(li["S2"], True)),
        lead("  Factory witness test (2 days at the plant)", usd(li["S3"], True)),
        lead("  Spare parts per spec 1.6.3", usd(li["S6"], True)),
        lead("  O&M manuals / record drawings", "Included"),
        lead("  Warranty - extended to 5 years total", "Included"),
        lead("  Arc flash labels per engineer's study", "Included"),
        " " * 60 + "-" * 14,
        lead("  TOTAL", usd(b["base_total"], True)),
    ]
    n1 = fl.add("Start-up, field testing and commissioning are not included.", "scope_exclusion", "S4")
    n2 = fl.add("Owner training is not included.", "scope_exclusion", "S5")
    n3 = fl.add("Copper and steel surcharge will be applied at time of release per the manufacturer's metals index.",
                "commercial_qualification", None, "escalation clause")
    n4 = fl.add("Pricing is valid for 30 days.", "commercial_qualification", None,
                "validity shorter than 90 days requested; expires before planned award")
    n5 = fl.add("Terms: 25% deposit with order, balance Net 30.", "commercial_qualification", None, "deposit required")
    n6 = fl.add("Halverson standard terms and conditions of sale apply.", "boilerplate")
    n7 = fl.add("Engineered equipment is non-cancellable and non-returnable once released to the factory.",
                "boilerplate")

    def bullet(text: str, extra: str = "") -> list[str]:
        full = text + (" " + extra if extra else "")
        return textwrap.wrap(full, 74, initial_indent="- ", subsequent_indent="  ")

    body: list[str] = ["Erin,", ""]
    body += textwrap.wrap(
        "Thanks for including Halverson on Project Alpha. Our quote for BP-26-01 (Halverson quote HQ-118842) is "
        "below. Pricing is based on spec section 26 23 00, drawings E-001, E-401, E-402, E-501, E-601 and your RFQ "
        "dated 11/2/26. Equipment is Varden Electric LVX arc-resistant drawout switchgear.", 74)
    body += [""] + price_lines + [""]
    body += ["Lead time: 42 weeks ARO. Approval drawings approx. 4 weeks ARO.", ""]
    body += ["Notes / clarifications:"]
    body += bullet(n1, "We can get you a number from the factory field service group if you need it.")
    body += bullet(n2)
    body += bullet(n3)
    body += bullet(n4)
    body += bullet(n5)
    body += bullet("Freight is FOB jobsite and is included in the price above.")
    body += bullet(n6, n7)
    body += [""]
    body += textwrap.wrap("Let me know if you have any questions or want to set up a scope review call before the "
                          "leveling.", 74)
    body += ["", "Thanks,", "Dale", "", "Dale Kowalczyk", "Project Sales - Power Distribution & Gear",
             "Halverson Electric Supply", "410 Ironwood Commerce Blvd | Dayton, OH 45414",
             "o 937-555-0163 | m 937-555-0188", "", "",
             "-----Original Message-----",
             "From: Erin Castellano <ecastellano@stonebridgebuilders.example>",
             "Sent: Monday, November 2, 2026 9:12 AM",
             "To: Dale Kowalczyk <dkowalczyk@halversonsupply.example>",
             "Subject: BP-26-01 Project Alpha - 480V LV Switchgear - RFQ", "", "Dale,", ""]
    body += textwrap.wrap(
        "Stonebridge Builders is requesting quotations for BP-26-01, 480 V low-voltage switchgear (SWGR-1A and "
        "SWGR-1B) for Project Alpha. The RFQ, bid form, spec section 26 23 00 and drawings are attached. Quotations "
        "are due Friday, November 20 at 2:00 PM ET. Please itemize per the bid form.", 74)
    body += ["", "Thanks,", "Erin Castellano", "Senior Buyer - Electrical | Stonebridge Builders", "614-555-0117", ""]
    assert all(len(x) <= 78 for x in body), [x for x in body if len(x) > 78]
    text = "\n".join(body)

    msg = EmailMessage()
    msg["From"] = "Dale Kowalczyk <dkowalczyk@halversonsupply.example>"
    msg["To"] = "Erin Castellano <ecastellano@stonebridgebuilders.example>"
    msg["Cc"] = "Gear Quotes <gearquotes@halversonsupply.example>"
    msg["Subject"] = "RE: BP-26-01 Project Alpha - 480V LV Switchgear - RFQ"
    msg["Date"] = "Wed, 18 Nov 2026 16:47:22 -0500"
    msg["Message-ID"] = "<HE118842.20261118164722.dk@mail.halversonsupply.example>"
    msg["In-Reply-To"] = "<20261102091204.88213.ec@stonebridgebuilders.example>"
    msg["References"] = "<20261102091204.88213.ec@stonebridgebuilders.example>"
    msg["Thread-Topic"] = "BP-26-01 Project Alpha - 480V LV Switchgear - RFQ"
    msg["Importance"] = "normal"
    msg.set_content(text)
    out.write_bytes(msg.as_bytes(policy=email.policy.default))

    # locate sentences (line numbers within the decoded message body)
    parsed = email.message_from_bytes(out.read_bytes(), policy=email.policy.default)
    lines = parsed.get_body(("plain",)).get_content().splitlines()
    joined, starts = "", []
    for ln in lines:
        starts.append(len(joined))
        joined += squash(ln)
    res = []
    for f in fl.items:
        k = squash(f["text"])
        pos = joined.find(k)
        if pos < 0:
            raise RuntimeError(f"{out.name}: sentence not found: {f['text']!r}")
        first = max(i for i, s0 in enumerate(starts) if s0 <= pos) + 1
        last = max(i for i, s0 in enumerate(starts) if s0 <= pos + len(k) - 1) + 1
        res.append({**f, "file": "bids/" + out.name,
                    "location": {"body_line": first} if first == last else {"body_lines": [first, last]}})
    return res


def bid_C(out: Path) -> list[dict]:
    """Meridian Switchgear Co. - ERP-style dense tabular quotation, 2 pages."""
    b = ALPHA["bidders"]["C"]
    li = b["line_items"]
    fl = Flags()
    navy = colors.HexColor("#14213D")
    ss = make_styles("Helvetica", 7.6, accent=navy)
    W, H = letter
    s1_each = li["S1"] / 2
    assert s1_each == int(s1_each)

    def head(c, doc):
        c.saveState()
        logo_globe(c, 66, 742, 12, navy)
        c.setFillColor(navy)
        c.setFont("Helvetica-Bold", 15)
        c.drawString(86, 742, "MERIDIAN SWITCHGEAR CO.")
        c.setFont("Helvetica", 7)
        c.drawString(86, 732, "77 Coldwater Industrial Pkwy  ·  Fort Wayne, IN 46808  ·  260-555-0137")
        c.setFont("Helvetica-Bold", 18)
        c.drawRightString(W - 40, 738, "QUOTATION")
        c.setFont("Helvetica", 7)
        c.drawRightString(W - 40, 728, "MSC-Q-26-03315")
        c.setLineWidth(1.4)
        c.setStrokeColor(navy)
        c.line(40, 722, W - 40, 722)
        c.restoreState()

    def foot(c, page, total):
        c.saveState()
        c.setFont("Helvetica", 6.5)
        c.setFillColor(colors.HexColor("#555555"))
        c.drawString(40, 28, "MSC QUOTE MSC-Q-26-03315  REV 0  ·  PRINTED 11/20/2026 10:42  ·  USER ROKAFOR")
        c.drawRightString(W - 40, 28, f"PAGE {page} OF {total}")
        c.restoreState()

    P = lambda t, s="cell": Paragraph(t, ss[s])  # noqa: E731
    hdr = [
        ["QUOTE NO.", "MSC-Q-26-03315", "DATE", "11/20/2026"],
        ["CUSTOMER", "STONEBRIDGE BUILDERS", "EXPIRES", "01/04/2027"],
        ["ATTN", "ERIN CASTELLANO, SR BUYER", "SALESPERSON", "R. OKAFOR  260-555-0139"],
        ["PROJECT", "PROJECT ALPHA - DATA HALL 1 &amp; 2", "CUST REF", "RFQ BP-26-01  LV SWGR"],
        ["SHIP TO", "9100 HARROW MILL RD, JOHNSTOWN OH 43031", "TERMS", "NET 30"],
        ["FOB", "FACTORY - FORT WAYNE, IN", "FREIGHT", "PREPAID &amp; ADD"],
        ["SHIP VIA", "BEST WAY - AIR RIDE FLATBED", "LEAD TIME", "40-44 WKS AFTER APPROVAL"],
    ]
    t = Table([[P(f"<b>{a}</b>"), P(b_), P(f"<b>{c_}</b>"), P(d)] for a, b_, c_, d in hdr],
              colWidths=[0.85 * inch, 2.85 * inch, 0.95 * inch, 2.45 * inch])
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#7D8597")),
                           ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#E5E8EE")),
                           ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#E5E8EE")),
                           ("TOPPADDING", (0, 0), (-1, -1), 1.6), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.6)]))
    fl.add("FOB FACTORY - FORT WAYNE, IN FREIGHT PREPAID & ADD", "scope_exclusion", "S2",
           "quote header fields FOB and FREIGHT; detailed in note 6 on page 2")
    st = [t, Spacer(1, 8)]
    cols = ["LN", "QTY", "UM", "CATALOG / DESCRIPTION", "UNIT PRICE", "EXT PRICE"]
    rows = [[P(f"<b>{x}</b>", "cellw" if i < 4 else "cellwr") for i, x in enumerate(cols)]]
    sub = lambda txt: ["", "", "", P(txt), "", ""]  # noqa: E731

    def line(ln, qty, um, desc, unit, ext):
        return [P(ln), P(qty, "cellc"), P(um), P(f"<b>{desc}</b>"), P(unit, "cellr"), P(ext, "cellr")]

    rows.append(line("10", "1", "EA", "LV METAL-ENCLOSED DRAWOUT SWITCHGEAR - SWGR-1A (DATA HALL 1)",
                     usd(s1_each, True, False), usd(s1_each, True, False)))
    for x in ["480Y/277V 3PH 4W 60HZ, 4000A MAIN BUS, MAIN-TIE-MAIN",
              "(2) 4000AF MAIN + (1) 4000AF TIE LVPCB, ELEC OPERATED, DRAWOUT, LSIG ETU",
              "FEEDER LVPCB EO/DO PER ONE-LINE E-401 / ELEVATION E-501",
              "MULTI-FUNCTION POWER METER EACH MAIN; (1) REMOTE RACKING DEVICE",
              "PER SPEC SECTION 26 23 00 AND RFQ BP-26-01 - SEE NOTES PAGE 2",
              "SHIPPING SPLITS: 4"]:
        rows.append(sub(x))
    rows.append(line("20", "1", "EA", "LV METAL-ENCLOSED DRAWOUT SWITCHGEAR - SWGR-1B (DATA HALL 2)",
                     usd(s1_each, True, False), usd(s1_each, True, False)))
    for x in ["SAME AS LN 10 EXCEPT FEEDERS PER ONE-LINE E-402 / ELEVATION E-501", "SHIPPING SPLITS: 4"]:
        rows.append(sub(x))
    rows.append(line("30", "1", "LOT", "FACTORY WITNESS TEST - 2 DAYS, UP TO 4 WITNESSES",
                     usd(li["S3"], True, False), usd(li["S3"], True, False)))
    rows.append(sub(esc(fl.add("CUSTOMER TRAVEL & LIVING BY OTHERS", "clarification", "S3",
                               "consistent with RFQ A.4 (Owner travel by the Owner)"))))
    rows.append(line("40", "1", "LOT", "OWNER TRAINING - ON SITE, 8 HRS (1 SESSION)",
                     usd(li["S5"], True, False), usd(li["S5"], True, False)))
    rows.append(line("50", "1", "LOT", "SPARE PARTS PER SPEC 1.6.3", usd(li["S6"], True, False),
                     usd(li["S6"], True, False)))
    rows.append(line("60", "1", "LOT", "O&amp;M MANUALS + RECORD DRAWINGS (PDF + 3 HARD COPIES)", "INCL", "INCL"))
    rows.append(line("70", "1", "LOT", "ARC FLASH LABELS PER ENGINEER'S STUDY", "INCL", "INCL"))
    t = Table(rows, colWidths=[0.4 * inch, 0.4 * inch, 0.4 * inch, 4.1 * inch, 0.9 * inch, 0.9 * inch], repeatRows=1)
    cmds = [("BACKGROUND", (0, 0), (-1, 0), navy), ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 0.6), ("BOTTOMPADDING", (0, 0), (-1, -1), 0.6),
            ("BOX", (0, 0), (-1, -1), 0.6, navy)]
    for r, row in enumerate(rows):
        if r > 1 and row[0] != "":
            cmds.append(("LINEABOVE", (0, r), (-1, r), 0.35, colors.HexColor("#9AA1AE")))
    t.setStyle(TableStyle(cmds))
    st += [t, Spacer(1, 6)]
    tot = [["MERCHANDISE SUBTOTAL", usd(b["base_total"], True, False)], ["FREIGHT", "PREPAID & ADD"],
           ["SALES TAX", "EXEMPT - CERT REQ'D"], ["QUOTE TOTAL (USD)", usd(b["base_total"], True, False)]]
    t = Table([[P(f"<b>{esc(a)}</b>", "cellr"), P(esc(v), "cellr")] for a, v in tot], colWidths=[1.6 * inch, 1.3 * inch],
              hAlign="RIGHT")
    t.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.6, navy), ("LINEABOVE", (0, -1), (-1, -1), 0.8, navy),
                           ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#E5E8EE")),
                           ("TOPPADDING", (0, 0), (-1, -1), 1.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5)]))
    st += [t, Spacer(1, 8)]
    st.append(P("PRICES IN USD. " + fl.add("QUOTATION SUBJECT TO THE TERMS, CONDITIONS AND NOTES ON PAGE 2, WHICH FORM "
                                           "PART OF THIS QUOTATION.", "boilerplate", None,
                                           "incorporates the page 2 notes, where the freight, start-up and warranty "
                                           "exclusions sit"), "small"))
    st.append(PageBreak())

    st.append(P("TERMS, CONDITIONS AND NOTES", "h3"))
    notes = [
        "Quotation is based on Specification Section 26 23 00 and drawings E-001, E-401, E-402, E-501 and E-601 as "
        "issued with RFQ BP-26-01. No addenda were received.",
        "Approval drawings: 3-4 weeks after receipt of order. Shipment: 40-44 weeks after receipt of approved drawings. "
        + fl.add("Lead times are current as of quotation date and are confirmed at order entry.",
                 "commercial_qualification", None, "lead time is not firm until order entry"),
        fl.add("Prices are firm for orders released within the quotation validity.", "clarification", None,
               "firm only within the 45-day validity, which ends before the planned award"),
        fl.add("Quotation is valid for 45 days from the date above.", "commercial_qualification", None,
               "validity shorter than 90 days requested; expires before planned award"),
        fl.add("Payment terms are Net 30 days from date of invoice, subject to credit approval.",
               "commercial_qualification", None, "Net 30, subject to credit approval"),
        fl.add("Shipment is FOB factory, Fort Wayne, Indiana; freight is prepaid and added to the invoice.",
               "scope_exclusion", "S2", "freight not in price (FOB factory, prepaid & add)"),
        "Equipment ships on air-ride flatbed, tarped. Shipping split dimensions and weights per approval drawings.",
        fl.add("Field start-up and testing are not included; Meridian field service is available at prevailing rates.",
               "scope_exclusion", "S4"),
        fl.add("Factory witness test (LN 30) is two (2) consecutive days; customer travel and living expenses are by "
               "others.", "clarification", "S3", "consistent with RFQ A.4 (Owner travel by the Owner)"),
        fl.add("Training (LN 40) is one 8-hour session on site during normal working hours, Monday through Friday.",
               "clarification", "S5", "weekday working hours only"),
        fl.add("Warranty is Meridian's standard eighteen (18) months from date of shipment; extended warranty is not "
               "included.", "scope_exclusion", "S8", "standard 18-month warranty only"),
        fl.add("If shipment is delayed at Buyer's request more than 30 days beyond the scheduled ship date, storage "
               "charges of 1.5% of the order value per month apply.", "boilerplate"),
        fl.add("Meridian's standard terms and conditions of sale apply and take precedence over any conflicting "
               "purchase order terms.", "boilerplate"),
        fl.add("Seller shall not be liable for liquidated, consequential or delay damages.", "boilerplate"),
        fl.add("Cancellation after release to manufacturing is subject to charges based on the stage of completion, "
               "up to 100% of the order value.", "boilerplate"),
        fl.add("Sales tax is not included; a tax exemption certificate is required prior to invoicing.",
               "commercial_qualification", None, "consistent with RFQ (Owner exemption)"),
        fl.add("Quantities and ratings of feeder breakers are per the one-line diagrams listed above; changes after "
               "order entry are subject to price and schedule adjustment.", "boilerplate", None, "change clause"),
        fl.add("Seismic certification, special paint colors and witness of design tests are not offered unless listed "
               "above.", "boilerplate", None,
               "not a scope gap: the project edition of 26 23 00 deletes seismic qualification, standard light gray "
               "meets the paint requirement, and witnessing of design tests is not required"),
    ]
    for i, x in enumerate(notes, 1):
        st.append(Paragraph(esc(x), ss["finenum"], bulletText=f"{i}."))
    st.append(Spacer(1, 6))
    st.append(P("STANDARD TERMS OF SALE (EXCERPT - FORM MSC-TC-2024)", "h3"))
    std = [
        ("ACCEPTANCE", fl.add("This quotation becomes a contract only upon Meridian's written acknowledgment of "
                              "Buyer's order.", "boilerplate") + " " +
         fl.add("Buyer's order constitutes acceptance of these terms.", "boilerplate", None,
                "seller's terms govern over the purchase order")),
        ("TITLE AND RISK", fl.add("Title and risk of loss pass to Buyer upon delivery to the carrier at Seller's plant.",
                                  "commercial_qualification", "S2", "consequence of FOB factory terms")),
        ("CHANGES", fl.add("Changes requested by Buyer after drawing approval may result in price and schedule "
                           "adjustment.", "boilerplate")),
        ("RETURNS", fl.add("Engineered-to-order equipment is not returnable.", "boilerplate")),
        ("FORCE MAJEURE", fl.add("Seller is not responsible for delays caused by events beyond its reasonable control, "
                                 "including supplier allocation of breakers, trip units and copper.",
                                 "commercial_qualification", None,
                                 "force majeure widened to cover supplier allocation of breakers, trip units and "
                                 "copper; shifts delivery risk to the buyer")),
        ("GOVERNING LAW", fl.add("The laws of the State of Indiana govern this quotation and any resulting order.",
                                 "boilerplate", None, "Indiana law; the project is in Ohio")),
    ]
    for a, x in std:
        st.append(Paragraph(f"<b>{a}.</b> {esc(x)}", ss["fine"]))
    st.append(Spacer(1, 12))
    acc_rows = [[P("<b>MERIDIAN SWITCHGEAR CO.</b>"), P("<b>ACCEPTED BY BUYER</b>")],
                [P("BY: R. OKAFOR, INSIDE SALES ENGINEER"), P("SIGNATURE: ______________________________")],
                [P("ROKAFOR@MERIDIANSWGR.EXAMPLE"), P("NAME / DATE / PO NO.: ____________________")]]
    t = Table(acc_rows, colWidths=[3.55 * inch, 3.55 * inch])
    t.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.6, navy), ("INNERGRID", (0, 0), (-1, -1), 0.3, colors.grey),
                           ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    st.append(t)
    build_pdf(out, st, when=dt.datetime(2026, 11, 20, 15, 42), title="Quotation MSC-Q-26-03315",
              author="Meridian Switchgear Co.", subject="RFQ BP-26-01", on_first=head, footer=foot,
              margins=(40, 40, 82, 44))
    return locate_in_pdf(out, fl, "bids/" + out.name)


def bid_D(out: Path) -> list[dict]:
    """Cobalt Electrical Distributors - proposal with base bid + alternates; total does not tie to items."""
    b = ALPHA["bidders"]["D"]
    li = b["line_items"]
    stated = b["base_total_stated"]
    fl = Flags()
    cob = colors.HexColor("#0047AB")
    ss = make_styles("Helvetica", 9.4, accent=cob)
    W, H = letter

    def head(c, doc):
        c.saveState()
        c.setFillColor(cob)
        c.rect(0, H - 18, W, 18, stroke=0, fill=1)
        logo_hex(c, 70, 738, 15, cob)
        c.setFillColor(colors.HexColor("#0B1F44"))
        c.setFont("Helvetica-Bold", 15.5)
        c.drawString(94, 742, "COBALT ELECTRICAL DISTRIBUTORS")
        c.setFont("Helvetica", 8)
        c.setFillColor(cob)
        c.drawString(94, 731, "ENGINEERED GEAR GROUP")
        c.setFillColor(colors.HexColor("#444444"))
        c.setFont("Helvetica", 7.4)
        c.drawRightString(W - 54, 744, "1600 Bellmont Yard Road")
        c.drawRightString(W - 54, 735, "Cincinnati, Ohio 45216")
        c.drawRightString(W - 54, 726, "513-555-0151  ·  cobaltelectric.example")
        c.restoreState()

    def foot(c, page, total):
        c.saveState()
        c.setStrokeColor(cob)
        c.line(54, 46, W - 54, 46)
        c.setFont("Helvetica", 7)
        c.setFillColor(colors.HexColor("#444444"))
        c.drawString(54, 35, "Proposal CED-2611-0457 Rev. 1  ·  Project Alpha – BP-26-01  ·  Confidential")
        c.drawRightString(W - 54, 35, f"{page} / {total}")
        c.restoreState()

    P = lambda t, s="body": Paragraph(t, ss[s])  # noqa: E731
    st = [P("PROPOSAL", "h1")]
    meta = [["Proposal No.", "CED-2611-0457, Rev. 1", "Date", "November 20, 2026"],
            ["Project", "Project Alpha – Data Hall 1 &amp; 2", "Bid due", "Nov 20, 2026, 2:00 PM ET"],
            ["Package", "BP-26-01 480 V Low-Voltage Switchgear", "To", "Stonebridge Builders"],
            ["Attention", "Erin Castellano, Senior Buyer", "From", "Sarah Whitcomb"]]
    t = Table([[P(f"<b>{a}</b>", "cell"), P(b_, "cell"), P(f"<b>{c_}</b>", "cell"), P(d, "cell")] for a, b_, c_, d in meta],
              colWidths=[0.95 * inch, 2.75 * inch, 0.75 * inch, 2.3 * inch])
    t.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.3, colors.HexColor("#B7C7E3")),
                           ("TEXTCOLOR", (0, 0), (0, -1), cob), ("TEXTCOLOR", (2, 0), (2, -1), cob),
                           ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5)]))
    st += [t, Spacer(1, 12)]
    st.append(P(
        "Cobalt Electrical Distributors is pleased to offer Corvane Power Products CPS-series arc-resistant "
        "low-voltage drawout switchgear for SWGR-1A and SWGR-1B, built and tested to Section 26 23 00 and the RFQ "
        "drawings. A summary of our bid is below. The base bid breakdown is on page 2; alternates, exclusions and "
        "commercial terms are on page 3.", "bodyj"))
    summ = [[P("<b>BID SUMMARY</b>", "cellw"), ""],
            [P("<b>BASE BID – Items 1 through 9</b>", "cell"), P(f"<b>{usd(stated)}</b>", "cellr")],
            [P("Alternate No. 1 (Deduct) – delete infrared viewing windows", "cell"), P("($24,000)", "cellr")],
            [P("Alternate No. 2 (Add) – arc flash study by Cobalt", "cell"), P("$18,500", "cellr")],
            [P("Shipment", "cell"), P("30–32 weeks after approved submittals", "cellr")],
            [P("Bid validity", "cell"), P("90 days", "cellr")]]
    t = Table(summ, colWidths=[4.2 * inch, 2.4 * inch])
    t.setStyle(TableStyle([("SPAN", (0, 0), (1, 0)), ("BACKGROUND", (0, 0), (-1, 0), cob),
                           ("BOX", (0, 0), (-1, -1), 1, cob), ("LINEBELOW", (0, 1), (-1, -1), 0.3, colors.HexColor("#B7C7E3")),
                           ("BACKGROUND", (0, 1), (-1, 1), colors.HexColor("#E8EEF8")),
                           ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    st += [t, Spacer(1, 6),
           P("<i>" + esc(fl.add("Alternates are listed for the Owner's consideration and are not included in the Base "
                                "Bid.", "clarification", None, "alternates sit outside the base bid")) + "</i>", "small"),
           Spacer(1, 8)]
    st.append(P(
        "Our 30–32 week shipment supports a January 2027 award with substantial margin to the January 10, 2028 "
        "required-on-job date for SWGR-1A. Corvane has shipped eleven arc-resistant lineups of this rating to data "
        "center projects in Ohio and Indiana since 2024; references are available on request.", "bodyj"))
    st.append(P("Thank you for the opportunity. Please contact me with any questions.", "body"))
    st += [P("Sincerely,", "tight"), Spacer(1, 18), P("<b>Sarah Whitcomb</b>", "tight"),
           P("Project Manager – Engineered Gear", "tight"),
           P("swhitcomb@cobaltelectric.example  ·  513-555-0153", "tight"), PageBreak()]

    st.append(P("BASE BID BREAKDOWN", "h2"))
    desc = {
        "S1": "Corvane CPS arc-resistant LV drawout switchgear, two (2) lineups: SWGR-1A (Data Hall 1) and SWGR-1B "
              "(Data Hall 2), 480Y/277 V, 4000 A main-tie-main, 65 kA, per Section 26 23 00",
        "S2": "Delivery to jobsite – FOB jobsite, freight included",
        "S3": "Witnessed factory acceptance test (2 days)",
        "S4": "Field services – start-up, NETA ATS acceptance testing and commissioning support",
        "S5": "Owner training – 8 hours on site",
        "S6": "Spare parts per Section 26 23 00, paragraph 1.6.3",
        "S7": "O&amp;M manuals and record drawings",
        "S8": "Warranty extension to five (5) years total",
        "S9": "Arc flash labels (per Engineer of Record's study)",
    }
    rows = [[P("<b>Item</b>", "cellw"), P("<b>Description</b>", "cellw"), P("<b>Amount</b>", "cellwr")]]
    for i, s in enumerate(ALPHA["rfq_scope_items"], 1):
        v = li[s["id"]]
        rows.append([P(str(i), "cellc"), P(desc[s["id"]], "cell"), P(usd(v) if v else "Included", "cellr")])
    rows.append(["", P("<b>TOTAL BASE BID (ITEMS 1–9)</b>", "cell"), P(f"<b>{usd(stated)}</b>", "cellr")])
    t = Table(rows, colWidths=[0.5 * inch, 4.9 * inch, 1.2 * inch])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), cob), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                           ("LINEBELOW", (0, 0), (-1, -1), 0.3, colors.HexColor("#B7C7E3")),
                           ("LINEABOVE", (0, -1), (-1, -1), 1.2, cob),
                           ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#E8EEF8")),
                           ("TOPPADDING", (0, 0), (-1, -1), 3.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5)]))
    st += [t, Spacer(1, 5)]
    st.append(P(fl.add("Rev. 1 (11/20/2026): Item 6 revised to suit the spare parts list in spec paragraph 1.6.3.",
                       "clarification", "S6",
                       "revision note; the stated total (1,911,250) does not equal the line-item sum (1,906,250), "
                       "consistent with the total not being updated after this revision"), "small"))
    st.append(Spacer(1, 6))
    st.append(P("EQUIPMENT HIGHLIGHTS", "h2"))
    for x in ["480Y/277 V, 3-phase, 4-wire; 4000 A copper main bus, silver-plated; 100% neutral; 65 kA SCCR and bus "
              "withstand; UL listed and labeled as service entrance equipment; NEMA ICS 6 Type 1.",
              "Arc-resistant Type 2B per IEEE C37.20.7, with plenum and arc exhaust duct to the exterior wall per E-501.",
              "Electrically operated drawout LV power circuit breakers (IEEE C37.13 / UL 1066) for mains, tie and "
              "feeders; LSIG trip units with ground fault on mains and feeders; zone-selective interlocking.",
              "Infrared viewing windows; digital multi-function meter on each main; remote racking device (1 per lineup).",
              "Shipping splits sized for the Data Hall 1 and Data Hall 2 electrical room doors shown on E-501."]:
        st.append(Paragraph(esc(x), ss["bullet"], bulletText="•"))
    st.append(PageBreak())

    st.append(P("ALTERNATES (NOT INCLUDED IN BASE BID)", "h2"))
    alt1 = fl.add("Alternate No. 1 – DEDUCT $24,000: Delete infrared viewing windows from all switchgear sections.",
                  "alternate", None, "ALT-1 deduct; not in base bid")
    alt2 = fl.add("Alternate No. 2 – ADD $18,500: Short-circuit, coordination and arc flash study performed by "
                  "Cobalt's engineering services group.", "alternate", None,
                  "ALT-2 add; not in base bid; not the same as Item 9 labels")
    for x in (alt1, alt2):
        st.append(Paragraph(esc(x), ss["num"], bulletText="»"))
    st.append(P("EXCLUSIONS", "h2"))
    st.append(Paragraph(esc(fl.add("Unloading, rigging and setting of equipment at the jobsite.", "by_others", None,
                                   "by others per RFQ A.4 - not a scope gap")), ss["num"], bulletText="1."))
    st.append(P("CLARIFICATIONS", "h2"))
    for i, x in enumerate([
        "Submittals will be issued two (2) weeks after receipt of purchase order.",
        fl.add("Arc flash labels (Item 9) will be printed from the Engineer of Record's final study; label data is "
               "required eight (8) weeks before shipment.", "clarification", "S9"),
        fl.add("The factory acceptance test will be held at the Corvane assembly plant in Lebanon, Tennessee; Owner "
               "travel is by the Owner.", "clarification", "S3", "consistent with RFQ A.4"),
    ], 1):
        st.append(Paragraph(esc(x), ss["num"], bulletText=f"{i}."))
    st.append(P("COMMERCIAL TERMS", "h2"))
    terms = [("Pricing", fl.add("Firm; no escalation.", "clarification", None, "firm price")),
             ("Validity", "90 days from bid date."), ("Payment", "Net 30 days."),
             ("Freight", "FOB jobsite, freight included (Item 2)."),
             ("Warranty", "Five (5) years from Substantial Completion (Item 8)."),
             ("Lead time", "Shipment 30–32 weeks after approved submittals."),
             ("Terms of sale", fl.add("Cobalt Electrical Distributors Terms and Conditions of Sale, rev. 03/2025.",
                                      "boilerplate"))]
    t = Table([[P(f"<b>{a}</b>", "cell"), P(esc(v), "cell")] for a, v in terms], colWidths=[1.2 * inch, 5.4 * inch])
    t.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.3, colors.HexColor("#B7C7E3")),
                           ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
    st += [t, Spacer(1, 16)]
    st.append(KeepTogether([P("Submitted by:", "tight"), Spacer(1, 16), P("<b>Sarah Whitcomb</b>", "tight"),
                            P("Project Manager – Engineered Gear, Cobalt Electrical Distributors", "tight")]))
    build_pdf(out, st, when=dt.datetime(2026, 11, 20, 18, 26), title="Proposal CED-2611-0457 Rev 1",
              author="Cobalt Electrical Distributors", subject="Project Alpha BP-26-01", on_first=head, footer=foot)
    return locate_in_pdf(out, fl, "bids/" + out.name)


def bid_E(out: Path) -> list[dict]:
    """Trident Power Solutions - typed quote, printed, signed, stamped and scanned (image-only PDF)."""
    b = ALPHA["bidders"]["E"]
    fl = Flags()
    W, H = letter
    with tempfile.TemporaryDirectory() as td:
        src = Path(td) / "src.pdf"
        set_doc_time(dt.datetime(2026, 11, 19, 15, 0))
        c = rl_canvas.Canvas(str(src), pagesize=letter)
        # ---- page 1
        c.setStrokeColor(colors.black)
        c.setLineWidth(2)
        for dx in (0, 7, 14):
            c.line(56 + dx, 730, 56 + dx, 752)
        c.line(56, 736, 70, 736)
        c.line(63, 712, 63, 736)
        c.setFont("Helvetica-Bold", 18)
        c.drawString(84, 738, "TRIDENT POWER SOLUTIONS, INC.")
        c.setFont("Helvetica", 8.5)
        c.drawString(84, 725, "5 Gatehouse Lane  ·  Pittsburgh, PA 15220  ·  Tel 412-555-0176  ·  Fax 412-555-0177")
        c.setLineWidth(1)
        c.line(54, 706, W - 54, 706)
        c.setFont("Helvetica-Bold", 15)
        c.drawRightString(W - 54, 684, "QUOTATION")
        c.setFont("Courier", 10)
        for k, s in enumerate(["No. TPS-26-4471", "Date: 11/19/2026", "Page 1 of 2"]):
            c.drawRightString(W - 54, 668 - 13 * k, s)
        y = 684
        for s in ["TO:   Stonebridge Builders", "      1450 Keystone Ridge Drive, Suite 200", "      Columbus, OH 43219",
                  "ATTN: Erin Castellano, Senior Buyer"]:
            c.drawString(54, y, s)
            y -= 13
        y -= 8
        c.drawString(54, y, "PROJECT: Project Alpha - Data Hall 1 & 2")
        y -= 13
        c.drawString(54, y, "RE:      RFQ BP-26-01, 480V Low Voltage Switchgear")
        y -= 26
        y = wrap_draw(c, 54, y, "We are pleased to offer the following for your consideration:", "Courier", 10, 504)
        y -= 6
        y = wrap_draw(c, 54, y, "Furnish two (2) 480Y/277V, 3PH 4W, 4000A main-tie-main low voltage switchgear lineups, "
                      "SWGR-1A (Data Hall 1) and SWGR-1B (Data Hall 2), per plans and specification section 26 23 00, "
                      "subject to the clarifications listed on page 2.", "Courier", 10, 504)
        y -= 8
        c.drawString(54, y, "Our lump sum price includes:")
        y -= 14
        for s in ["Freight to jobsite, FOB jobsite", "Field start-up and NETA acceptance testing",
                  "Owner training, 8 hours on site", "Spare parts per 1.6.3", "O&M manuals and record drawings",
                  "Extended warranty, five (5) years total", "Arc flash labels per engineer's study"]:
            c.drawString(72, y, "- " + s)
            y -= 13
        y -= 12
        c.setFont("Courier-Bold", 11)
        c.drawString(54, y, "LUMP SUM PRICE (SWGR-1A AND SWGR-1B) ........ " + usd(b["base_total"], True))
        y -= 24
        c.setFont("Courier", 10)
        for s in [fl.add("Factory witness testing is excluded.", "scope_exclusion", "S3"),
                  "Lead time: 52-56 weeks after approval.",
                  fl.add("Quotation valid 30 days.", "commercial_qualification", None,
                         "validity shorter than 90 days requested; expires before planned award"),
                  fl.add("Terms: Net 45 days.", "commercial_qualification", None, "Net 45 vs Net 30 preferred")]:
            c.drawString(54, y, s)
            y -= 14
        y -= 16
        c.drawString(54, y, "Sincerely,")
        y -= 14
        c.drawString(54, y, "TRIDENT POWER SOLUTIONS, INC.")
        scribble(c, 62, y - 26, 105, SEED + 5)
        y -= 50
        c.drawString(54, y, "Frank DeLuca, Sales Manager")
        c.drawString(54, y - 13, "fdeluca@tridentpower.example")
        stamp_received(c, 430, 175, ["RECEIVED", "NOV 19 2026", "STONEBRIDGE BUILDERS - PROCUREMENT"], 7)
        c.showPage()
        # ---- page 2
        c.setFont("Helvetica-Bold", 10)
        c.drawString(54, 744, "TRIDENT POWER SOLUTIONS, INC.")
        c.setFont("Courier", 9)
        c.drawRightString(W - 54, 744, "Quotation TPS-26-4471   Page 2 of 2")
        c.line(54, 736, W - 54, 736)
        c.setFont("Helvetica-Bold", 11)
        c.drawString(54, 712, "CLARIFICATIONS AND CONDITIONS OF SALE")
        y = 690
        items = [
            fl.add("Feeder breakers are offered as fixed-mount molded case circuit breakers in lieu of drawout power "
                   "circuit breakers.", "technical_qualification", "S1",
                   "deviates from spec (drawout power circuit breakers required)") +
            " Main and tie breakers are drawout power circuit breakers as specified.",
            fl.add("Pricing is subject to the manufacturer's price in effect at the time of release.",
                   "commercial_qualification", None, "escalation clause"),
            "Submittal drawings will be issued 4-6 weeks after receipt of purchase order.",
            "Shipment 52-56 weeks after approval of submittal drawings.",
            "Freight: FOB jobsite, freight included.",
            "Warranty: five (5) years, parts and labor, included.",
            fl.add("Trident standard terms and conditions of sale apply; Buyer's purchase order terms and conditions "
                   "do not apply unless accepted in writing by Trident.", "boilerplate"),
            fl.add("Quotation valid thirty (30) days from date of quotation.", "commercial_qualification", None,
                   "repeats the 30-day validity on page 1"),
            fl.add("Payment terms Net 45 days from date of invoice, subject to credit approval.",
                   "commercial_qualification", None, "repeats Net 45 on page 1"),
        ]
        for i, s in enumerate(items, 1):
            y = wrap_draw(c, 54, y, s, "Courier", 9.5, 504, leading=12.5, indent=24, first_prefix=f"{i}.")
            y -= 6
        y -= 20
        c.setFont("Courier", 9.5)
        c.drawString(54, y, "ACCEPTED BY: ____________________  DATE: __________  P.O. NO.: __________")
        c.showPage()
        c.setTitle("TPS-26-4471")
        c.save()
        located = locate_in_pdf(src, fl, "bids/" + out.name)
        scan_to_image_pdf(src, out, SEED + 11, 0.7, dt.datetime(2026, 11, 19, 16, 3), "TPS-26-4471")
    for r in located:
        r["location"]["note"] = "scanned image; no text layer"
    return located


def bid_F(out: Path) -> list[dict]:
    """Bluegrass Electrical Supply - the RFQ bid form (Attachment B) filled in as .xlsx."""
    b = ALPHA["bidders"]["F"]
    li = b["line_items"]
    fl = Flags()
    res: list[dict] = []
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Bid Form"
    thin = Side(style="thin", color="8C8C8C")
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    hdr_fill = PatternFill("solid", fgColor="DCE4EC")
    ws.column_dimensions["A"].width = 9
    ws.column_dimensions["B"].width = 62
    ws.column_dimensions["C"].width = 18
    ws.column_dimensions["D"].width = 44
    ws["A1"] = "STONEBRIDGE BUILDERS"
    ws["A1"].font = Font(bold=True, size=14, color="1F3A5F")
    ws["A2"] = "ATTACHMENT B – BID FORM"
    ws["A2"].font = Font(bold=True, size=11)
    ws["A3"] = "RFQ BP-26-01 – 480 V Low-Voltage Switchgear – Project Alpha, Data Hall 1 & 2"
    info = [("Bidder:", "Bluegrass Electrical Supply"), ("Address:", "3300 Paddock Run Road, Lexington, KY 40511"),
            ("Contact:", "Corey Ashworth, Switchgear Specialist  |  859-555-0129"),
            ("Email:", "cashworth@bluegrasselectric.example"), ("Bid date:", dt.date(2026, 11, 20))]
    for r, (k, v) in enumerate(info, 5):
        ws.cell(r, 1, k).font = Font(bold=True)
        cell = ws.cell(r, 2, v)
        if isinstance(v, dt.date):
            cell.number_format = "mm/dd/yyyy"
            cell.alignment = Alignment(horizontal="left")
    hr = 11
    for col, h in enumerate(["Item", "Description", "Price (USD)", "Bidder remarks"], 1):
        cl = ws.cell(hr, col, h)
        cl.font = Font(bold=True)
        cl.fill = hdr_fill
        cl.border = box
        cl.alignment = Alignment(horizontal="center", vertical="center")
    remarks = {"S1": "Two (2) lineups per 26 23 00 and E-401, E-402, E-501", "S2": "FOB jobsite", "S3": "2 days",
               "S4": "Start-up, NETA ATS testing, commissioning support", "S7": "",
               "S8": "Total 5 years from substantial completion", "S9": "Per EOR arc flash study"}
    shown = {"S7": "Included", "S9": "Incl."}
    for i, s in enumerate(ALPHA["rfq_scope_items"], 1):
        r = hr + i
        ws.cell(r, 1, i).alignment = Alignment(horizontal="center")
        ws.cell(r, 2, s["name"])
        sid = s["id"]
        if sid in li:
            v = shown.get(sid, li[sid]) if li[sid] == 0 else li[sid]
            cl = ws.cell(r, 3, v)
            if isinstance(v, (int, float)):
                cl.number_format = '"$"#,##0'
            else:
                cl.alignment = Alignment(horizontal="right")
            ws.cell(r, 4, remarks.get(sid, "") or None)
        for col in range(1, 5):
            ws.cell(r, col).border = box
    tr = hr + len(ALPHA["rfq_scope_items"]) + 1
    ws.cell(tr, 2, "TOTAL BASE BID (Items 1 through 9)").font = Font(bold=True)
    tc = ws.cell(tr, 3, b["base_total"])
    tc.number_format = '"$"#,##0'
    tc.font = Font(bold=True)
    for col in range(1, 5):
        ws.cell(tr, col).border = box
        ws.cell(tr, col).fill = PatternFill("solid", fgColor="EEF2F6")
    r0 = tr + 2
    ws.cell(r0, 1, "COMMERCIAL INFORMATION").font = Font(bold=True)
    comm = [("Submittal drawings (weeks after PO)", "4 weeks"),
            ("Shipment lead time (weeks) and basis", "44 weeks after approved submittals"),
            ("Bid validity (days from bid due date)", 90), ("Escalation / price adjustment", "Firm"),
            ("Payment terms", "Net 30"), ("Freight terms", "FOB jobsite"), ("Warranty", "5 years (Item 8)")]
    for k, (a, v) in enumerate(comm, 1):
        ws.cell(r0 + k, 2, a)
        cl = ws.cell(r0 + k, 3, v)
        cl.alignment = Alignment(horizontal="left")
        for col in (2, 3):
            ws.cell(r0 + k, col).border = box
    rn = r0 + len(comm) + 2
    ws.cell(rn, 2, "Exclusions / clarifications / deviations:").font = Font(bold=True)
    note = ("None. " + fl.add("No exceptions taken to Section 26 23 00.", "clarification", None,
                              "statement of compliance") +
            " Freight included in Item 2 (FOB jobsite). " +
            fl.add("Pricing is firm.", "clarification", None, "firm price"))
    nc = ws.cell(rn, 3, note)
    ws.merge_cells(start_row=rn, start_column=3, end_row=rn + 2, end_column=4)
    nc.alignment = Alignment(wrap_text=True, vertical="top")
    notes_cell = f"'Bid Form'!C{rn}"
    ws.cell(rn + 4, 2, "Voluntary alternates (not included in base bid):").font = Font(bold=True)
    ws.cell(rn + 4, 3, "None offered")
    ws.cell(rn + 6, 2, "Authorized signature:")
    ws.cell(rn + 6, 3, "/s/ Corey Ashworth")
    ws.cell(rn + 7, 2, "Name / title:")
    ws.cell(rn + 7, 3, "Corey Ashworth, Switchgear Specialist")
    ws.cell(rn + 8, 2, "Date:")
    dc = ws.cell(rn + 8, 3, dt.date(2026, 11, 20))
    dc.number_format = "mm/dd/yyyy"
    dc.alignment = Alignment(horizontal="left")
    ws.freeze_panes = "A12"
    ws.page_setup.orientation = "portrait"
    ws.page_setup.fitToWidth = 1

    wi = wb.create_sheet("Instructions")
    wi.column_dimensions["A"].width = 8
    wi.column_dimensions["B"].width = 110
    wi["A1"] = "Bid Form Instructions (from RFQ BP-26-01, Attachment B)"
    wi["A1"].font = Font(bold=True, size=12)
    instr = [
        "Quote each item separately. For each of Item 1 through Item 9 enter a price, or \"Included\" if provided at no "
        "additional cost, or \"Excluded\". Do not leave any item blank.",
        "The Total Base Bid shall equal the sum of Items 1 through 9. If the itemized prices do not add to the Total "
        "Base Bid, Stonebridge will request written clarification before award.",
        "State lead times in weeks and the basis (after receipt of order, or after receipt of approved submittals). "
        "State the submittal turnaround after purchase order.",
        "Quotations shall be valid for ninety (90) days from the bid due date. Identify any escalation, surcharge or "
        "price-adjustment clause; firm pricing is preferred.",
        "Freight shall be FOB jobsite with freight included. Payment terms of Net 30 are preferred; identify any "
        "deposit or progress billing.",
        "List all exclusions, clarifications and deviations from Section 26 23 00 in your quotation. Deviations not "
        "listed will be deemed not taken.",
        "Voluntary alternates may be offered on separate lines and shall not be included in the Total Base Bid.",
    ]
    for i, x in enumerate(instr, 1):
        wi.cell(i + 2, 1, f"B.{i}")
        wi.cell(i + 2, 2, x).alignment = Alignment(wrap_text=True, vertical="top")
    wb.properties.creator = "Corey Ashworth"
    wb.properties.lastModifiedBy = "Corey Ashworth"
    wb.properties.title = "BP-26-01 Bid Form - Bluegrass Electrical Supply"
    wb.properties.created = dt.datetime(2026, 11, 2, 14, 10)
    wb.properties.modified = dt.datetime(2026, 11, 20, 11, 37)
    save_xlsx(wb, out, wb.properties.modified)
    for f in fl.items:
        res.append({**f, "file": "bids/" + out.name, "location": {"cell": notes_cell}})
    return res


# =============================================================================== BETA bids
def bid_P(out: Path) -> list[dict]:
    """Konkan Electricals - two-page offer letter (Indian business style), A4."""
    b = BETA["bidders"]["P"]
    li = b["line_items"]
    fl = Flags()
    mar = colors.HexColor("#7A1F2B")
    ss = make_styles("Times-Roman", 10.4, accent=mar)
    W, H = A4

    def head(c, doc):
        c.saveState()
        logo_waves(c, 50, H - 82, mar)
        c.setFillColor(mar)
        c.setFont("Times-Bold", 20)
        c.drawString(102, H - 70, "KONKAN ELECTRICALS")
        c.setFont("Times-Italic", 8.8)
        c.setFillColor(colors.HexColor("#444444"))
        c.drawString(102, H - 82, "Manufacturers of LV Switchboards, Control Panels & Bus Ducts")
        c.setFont("Helvetica", 7.3)
        c.drawRightString(W - 50, H - 62, "Plot B-14, Kalyani Industrial Estate, Chakan")
        c.drawRightString(W - 50, H - 71, "Pune – 410 501, Maharashtra")
        c.drawRightString(W - 50, H - 80, "+91 20 555 0141  ·  sales@konkanelectricals.example")
        c.setStrokeColor(mar)
        c.setLineWidth(1.5)
        c.line(50, H - 92, W - 50, H - 92)
        c.setLineWidth(0.5)
        c.line(50, H - 95, W - 50, H - 95)
        c.restoreState()

    def foot(c, page, total):
        c.saveState()
        c.setFont("Helvetica", 7)
        c.setFillColor(colors.grey)
        c.drawCentredString(W / 2, 30, f"Konkan Electricals  ·  Offer Ref. KE/SB/2611/0418  ·  Page {page} of {total}")
        c.restoreState()

    P = lambda t, s="body": Paragraph(t, ss[s])  # noqa: E731
    t = Table([[P("Ref.: KE/SB/2611/0418", "tight"), P("Date: 26.11.2026", "right")]], colWidths=[3.6 * inch, 3.0 * inch])
    t.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    st = [t, Spacer(1, 8), P("To,", "tight")]
    for ln in ["Ms. Aditi Kulkarni", "Manager – Procurement (MEP)", "Sahyadri Constructors Pvt. Ltd.",
               "Office 602, Ashvattha Business Square, Baner, Pune – 411 045"]:
        st.append(P(ln, "tight"))
    st += [Spacer(1, 8),
           P("<b>Sub.: Offer for Distribution Switchboards SWBD-1 &amp; SWBD-2 – Project Beta Edge Data Centre</b>",
             "tight"),
           P("<b>Ref.: Your RFQ No. BP-26-07 dated 09.11.2026</b>", "tight"), Spacer(1, 8), P("Dear Madam,")]
    st.append(P("We thank you for the above enquiry and are pleased to submit our techno-commercial offer for the subject "
                "switchboards, designed, manufactured and tested in accordance with Section 26 24 13 and UL 891. The "
                "item-wise prices as per your Annexure-B are as under:", "bodyj"))
    desc = {"S1": "Supply of LV distribution switchboards SWBD-1 (480Y/277 V, 3000 A, 50 kA) and SWBD-2 (480Y/277 V, "
                  "2000 A, 42 kA) with copper bus bars, NEMA 1 enclosure, UL 891 listed, drawout insulated case main "
                  "breakers, as per Section 26 24 13",
            "S2": "Freight and transit insurance up to Project Beta site (door delivery)",
            "S3": "Start-up, testing and field commissioning at site",
            "S4": "Training to client's O&amp;M staff – 4 hours at site",
            "S5": "Extension of warranty up to 3 years"}
    rows = [[P("<b>Sr. No.</b>", "cellc"), P("<b>Description</b>", "cell"), P("<b>Amount (USD)</b>", "cellr")]]
    for i, s in enumerate(BETA["rfq_scope_items"], 1):
        rows.append([P(str(i), "cellc"), P(desc[s["id"]], "cell"), P(usd(li[s["id"]], False, False), "cellr")])
    rows.append(["", P("<b>Total (excluding GST)</b>", "cellr"), P(f"<b>{usd(b['base_total'], False, False)}</b>", "cellr")])
    t = Table(rows, colWidths=[0.6 * inch, 4.8 * inch, 1.2 * inch])
    t.setStyle(TableStyle(grid_style(colors.HexColor("#F1E3E5"), "Times-Bold", 9.5)))
    st += [t, Spacer(1, 4),
           P(f"<i>(US Dollars {words(b['base_total'])} Only)</i>", "body"), Spacer(1, 4)]
    st.append(P("Our commercial terms and conditions are enclosed overleaf. We trust our offer is in line with your "
                "requirement and look forward to your valued order.", "bodyj"))
    st += [P("Thanking you,", "tight"), P("Yours faithfully,", "tight"), P("<b>For KONKAN ELECTRICALS</b>", "tight"),
           Spacer(1, 22), P("<b>(Sandeep Gokhale)</b>", "tight"), P("Sr. Manager – Sales &amp; Projects", "tight"),
           P("Mob.: +91 98 555 0144", "tight"), PageBreak()]
    st.append(P("COMMERCIAL TERMS &amp; CONDITIONS", "h2"))
    terms = [
        ("Prices", fl.add("Prices are firm and shall not be subject to any price variation till completion of supply.",
                          "clarification", None, "firm price")),
        ("Taxes", fl.add("GST @ 18% extra as applicable at the time of supply.", "commercial_qualification", None,
                         "consistent with RFQ (prices exclusive of GST)")),
        ("Delivery", "22–26 weeks from the date of approval of GA drawings."),
        ("Drawings", "GA drawings and BOM for approval within 2 weeks of receipt of PO."),
        ("Payment", fl.add("20% advance along with PO; balance 80% within 30 days from the date of delivery.",
                           "commercial_qualification", None, "advance payment")),
        ("Warranty", "36 months from the date of commissioning, inclusive of the extended warranty at Sr. No. 5."),
        ("Validity", fl.add("This offer is valid for 60 days from the date hereof.", "commercial_qualification", None,
                            "validity shorter than 90 days requested")),
        ("Inspection", "Routine tests at our works as per UL 891; client inspection with 7 days' notice."),
        ("Liability", fl.add("Our liability shall be limited to the value of the order and we shall not be liable for any "
                             "consequential loss.", "boilerplate")),
        ("Force majeure", fl.add("Delivery is subject to force majeure conditions.", "boilerplate", None,
                                 "force majeure")),
    ]
    t = Table([[P(f"<b>{a}</b>", "cell"), P(esc(v), "cell")] for a, v in terms], colWidths=[1.1 * inch, 5.5 * inch])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#C9A9AE")),
                           ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    st += [t, Spacer(1, 12), P("<b>For KONKAN ELECTRICALS</b>", "tight"), Spacer(1, 18), P("Authorised Signatory", "tight")]
    build_pdf(out, st, when=dt.datetime(2026, 11, 26, 9, 15), title="Offer KE/SB/2611/0418", author="Konkan Electricals",
              subject="RFQ BP-26-07 Distribution Switchboards", on_first=head, footer=foot, pagesize=A4,
              margins=(50, 50, 112, 50))
    return locate_in_pdf(out, fl, "bids/" + out.name)


def bid_Q(out: Path) -> list[dict]:
    """Vector Switchgear Works - vendor's own quotation workbook (.xlsx)."""
    b = BETA["bidders"]["Q"]
    li = b["line_items"]
    fl = Flags()
    res: list[dict] = []
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Quotation"
    thin = Side(style="thin", color="7F7F7F")
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    widths = {"A": 7, "B": 58, "C": 6, "D": 7, "E": 16, "F": 16, "G": 46}
    for k, v in widths.items():
        ws.column_dimensions[k].width = v
    ws["A1"] = "VECTOR SWITCHGEAR WORKS"
    ws["A1"].font = Font(bold=True, size=15, color="203864")
    ws["A2"] = ("Gat No. 212, Ambad–Satpur Link Road, Nashik – 422 010, Maharashtra  |  +91 253 555 0152  |  "
                "quotes@vectorswitchgear.example")
    ws["A2"].font = Font(size=8, italic=True)
    ws["A4"] = "QUOTATION"
    ws["A4"].font = Font(bold=True, size=13)
    ws["F4"], ws["G4"] = "Quotation No.:", "VSW/Q/26-27/1092"
    ws["F5"], ws["G5"] = "Date:", dt.date(2026, 11, 27)
    ws["G5"].number_format = "dd-mmm-yyyy"
    ws["G5"].alignment = Alignment(horizontal="left")
    ws["A6"] = "To: Sahyadri Constructors Pvt. Ltd., Baner, Pune"
    ws["A7"] = "Kind Attn.: Ms. Aditi Kulkarni, Manager – Procurement (MEP)"
    ws["A8"] = "Project: Project Beta – Edge Data Centre"
    ws["A9"] = "Your Ref.: RFQ No. BP-26-07 dated 09.11.2026"
    hr = 11
    for col, h in enumerate(["Sr. No.", "Description", "Qty", "Unit", "Unit Rate (USD)", "Amount (USD)", "Remarks"], 1):
        cl = ws.cell(hr, col, h)
        cl.font = Font(bold=True, color="FFFFFF")
        cl.fill = PatternFill("solid", fgColor="203864")
        cl.border = box
        cl.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    swbd1 = 219600
    swbd2 = li["S1"] - swbd1
    ex_frt = fl.add("Ex-works Nashik. Freight to site to be arranged by buyer.", "scope_exclusion", "S2")
    ex_su = fl.add("Not in our scope. Can be offered on per-diem basis if required.", "scope_exclusion", "S3",
                   "start-up and field testing excluded")
    rows = [
        (1, "LV Switchboard SWBD-1, 480Y/277 V, 3000 A, as per Section 26 24 13 and SLD E-201", 1, "No.", swbd1, swbd1, ""),
        (2, "LV Switchboard SWBD-2, 480Y/277 V, 2000 A, as per Section 26 24 13 and SLD E-201", 1, "No.", swbd2, swbd2, ""),
        (3, "Freight up to site", None, None, None, "Excluded", ex_frt),
        (4, "Start-up and field testing at site", None, None, None, "Excluded", ex_su),
        (5, "Training of O&M staff (4 hours, at site)", 1, "Lot", li["S4"], li["S4"], ""),
        (6, "Extended warranty up to 3 years", 1, "Lot", li["S5"], li["S5"], ""),
    ]
    cell_of = {}
    excluded_scope = {3: "S2", 4: "S3"}
    for i, row in enumerate(rows, 1):
        r = hr + i
        for col, v in enumerate(row, 1):
            cl = ws.cell(r, col, v if v != "" else None)
            cl.border = box
            cl.alignment = Alignment(vertical="top", wrap_text=col in (2, 7),
                                     horizontal="right" if col in (5, 6) else None)
            if isinstance(v, (int, float)) and col in (5, 6):
                cl.number_format = "#,##0"
        if row[6]:
            cell_of[row[6]] = f"'Quotation'!G{r}"
        if row[5] == "Excluded":
            fl.add("Excluded", "scope_exclusion", excluded_scope[i], "amount cell")
            fl.items[-1]["cell"] = f"'Quotation'!F{r}"
    tr = hr + len(rows) + 1
    ws.cell(tr, 2, "Total (USD), excluding GST").font = Font(bold=True)
    tc = ws.cell(tr, 6, b["base_total"])
    tc.number_format = "#,##0"
    tc.font = Font(bold=True)
    for col in range(1, 8):
        ws.cell(tr, col).border = box
        ws.cell(tr, col).fill = PatternFill("solid", fgColor="D9E1F2")
    ws.cell(tr + 2, 1, "Notes:").font = Font(bold=True)
    ws.cell(tr + 3, 1, "1. " + fl.add("GST @ 18% extra.", "commercial_qualification", None,
                                      "consistent with RFQ (prices exclusive of GST)"))
    fl.items[-1]["cell"] = f"'Quotation'!A{tr + 3}"
    ws.cell(tr + 4, 1, "2. Refer sheet 'Terms' for commercial terms and conditions.")
    ws.cell(tr + 6, 1, "For VECTOR SWITCHGEAR WORKS")
    ws.cell(tr + 8, 1, "Rahul Bhandari, Manager – Marketing  |  +91 98 555 0157")

    wt = wb.create_sheet("Terms")
    wt.column_dimensions["A"].width = 6
    wt.column_dimensions["B"].width = 24
    wt.column_dimensions["C"].width = 96
    wt["A1"] = "COMMERCIAL TERMS & CONDITIONS – Quotation VSW/Q/26-27/1092"
    wt["A1"].font = Font(bold=True, size=12)
    tval = fl.add("Prices subject to IEEMA price variation clause for copper and steel; base date is the date of this "
                  "quotation.", "commercial_qualification", None, "escalation clause (IEEMA PVC)")
    tvalid = fl.add("30 days from date of quotation.", "commercial_qualification", None,
                    "offer validity shorter than 90 days requested")
    tpay = fl.add("30% advance with PO; 70% against proforma invoice prior to dispatch.", "commercial_qualification",
                  None, "advance payment / payment before dispatch")
    texcl = fl.add("Freight to site; start-up and field testing at site.", "scope_exclusion", None,
                   "summary of exclusions (S2, S3)")
    terms = [("Price basis", fl.add("Ex-works Nashik, packed for road transport.", "scope_exclusion", "S2",
                                    "ex-works price basis (freight not included)")),
             ("Taxes", fl.add("GST @ 18% extra as applicable.", "commercial_qualification", None,
                              "consistent with RFQ (prices exclusive of GST)")),
             ("Delivery", "30 weeks."),
             ("Drawings for approval", "3 weeks from PO."),
             ("Payment", tpay),
             ("Price variation", tval),
             ("Warranty", "12 months from commissioning or 18 months from dispatch, whichever is earlier; extended to "
                          "3 years under Sr. No. 6."),
             ("Offer validity", tvalid),
             ("Exclusions", texcl),
             ("Inspection", "Stage and final inspection at our works with 7 days' notice.")]
    for i, (a, v) in enumerate(terms, 1):
        r = i + 2
        wt.cell(r, 1, i)
        wt.cell(r, 2, a).font = Font(bold=True)
        cl = wt.cell(r, 3, v)
        cl.alignment = Alignment(wrap_text=True, vertical="top")
        for col in (1, 2, 3):
            wt.cell(r, col).border = box
        if any(f["text"] == v for f in fl.items):
            cell_of[v] = f"'Terms'!C{r}"
    wb.properties.creator = "Rahul Bhandari"
    wb.properties.title = "VSW-Q-26-27-1092"
    wb.properties.created = dt.datetime(2026, 11, 27, 5, 30)
    wb.properties.modified = dt.datetime(2026, 11, 27, 11, 2)
    save_xlsx(wb, out, wb.properties.modified)
    for f in fl.items:
        f = dict(f)
        cell = f.pop("cell", None) or cell_of[f["text"]]
        res.append({**f, "file": "bids/" + out.name, "location": {"cell": cell}})
    return res


def bid_R(out: Path) -> list[dict]:
    """Deccan Power Products - tabular quotation; stated total does not tie to the line items."""
    b = BETA["bidders"]["R"]
    li = b["line_items"]
    stated = R_STATED_TOTAL
    fl = Flags()
    org = colors.HexColor("#B35C00")
    ss = make_styles("Helvetica", 9.0, accent=org)
    W, H = A4
    s1a = 214000
    s1b = li["S1"] - s1a

    def head(c, doc):
        c.saveState()
        logo_plateau(c, 50, H - 80, org)
        c.setFillColor(colors.HexColor("#3B2A1A"))
        c.setFont("Helvetica-Bold", 17)
        c.drawString(100, H - 64, "DECCAN POWER PRODUCTS")
        c.setFont("Helvetica", 7.5)
        c.drawString(100, H - 75, "LV Switchboards  ·  PCC / MCC Panels  ·  Bus Trunking  ·  An ISO 9001:2015 company")
        c.drawString(100, H - 85, "Survey No. 41/2, Hadapsar Industrial Estate, Pune – 411 013  ·  +91 20 555 0158  "
                                  "·  sales@deccanpower.example")
        c.setFillColor(org)
        c.rect(50, H - 96, W - 100, 3, stroke=0, fill=1)
        c.restoreState()

    def foot(c, page, total):
        c.saveState()
        c.setFont("Helvetica", 6.8)
        c.setFillColor(colors.grey)
        c.drawString(50, 30, "DPP/QTN/2026/877")
        c.drawRightString(W - 50, 30, f"Page {page} of {total}")
        c.restoreState()

    P = lambda t, s="body": Paragraph(t, ss[s])  # noqa: E731
    st = [P("QUOTATION", "h1")]
    meta = [["Quotation No.", "DPP/QTN/2026/877", "Date", "25-11-2026"],
            ["Your Ref.", "RFQ BP-26-07 dt. 09-11-2026", "Project", "Project Beta – Edge Data Centre"]]
    t = Table([[P(f"<b>{a}</b>", "cell"), P(b_, "cell"), P(f"<b>{c_}</b>", "cell"), P(d, "cell")] for a, b_, c_, d in meta],
              colWidths=[1.0 * inch, 2.3 * inch, 0.7 * inch, 2.8 * inch])
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#D9B48F")),
                           ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#FBEFE3")),
                           ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#FBEFE3"))]))
    st += [t, Spacer(1, 8), P("To,", "tight"), P("Sahyadri Constructors Pvt. Ltd., Baner, Pune – 411 045", "tight"),
           P("Kind Attn.: Ms. Aditi Kulkarni, Manager – Procurement (MEP)", "tight"), Spacer(1, 6),
           P("Dear Madam,", "tight"), Spacer(1, 4)]
    st.append(P("We thank you for your enquiry and are pleased to quote our best prices for the following:", "body"))
    rows = [[P("<b>Sr. No.</b>", "cellc"), P("<b>Description</b>", "cell"), P("<b>Qty</b>", "cellc"),
             P("<b>Unit Price (USD)</b>", "cellr"), P("<b>Total (USD)</b>", "cellr")]]
    items = [("SWBD-1: LV distribution switchboard, 480Y/277 V, 3000 A, as per Section 26 24 13 &amp; SLD E-201",
              "1 No.", s1a),
             ("SWBD-2: LV distribution switchboard, 480Y/277 V, 2000 A, as per Section 26 24 13 &amp; SLD E-201",
              "1 No.", s1b),
             ("Packing, forwarding, freight &amp; transit insurance up to site", "1 Lot", li["S2"]),
             ("Site testing &amp; commissioning (start-up and field tests)", "1 Lot", li["S3"]),
             ("Extended warranty – total 36 months from commissioning", "1 Lot", li["S5"])]
    for i, (d, q, v) in enumerate(items, 1):
        rows.append([P(str(i), "cellc"), P(d, "cell"), P(q, "cellc"), P(usd(v, False, False), "cellr"),
                     P(usd(v, False, False), "cellr")])
    rows.append(["", P("<b>TOTAL (excluding GST)</b>", "cellr"), "", "", P(f"<b>{usd(stated, False, False)}</b>", "cellr")])
    t = Table(rows, colWidths=[0.55 * inch, 3.6 * inch, 0.6 * inch, 1.05 * inch, 1.0 * inch])
    t.setStyle(TableStyle(grid_style(colors.HexColor("#F6DEC4"), "Helvetica-Bold", 8.6) +
                          [("SPAN", (1, -1), (3, -1)), ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#FBEFE3"))]))
    st += [t, Spacer(1, 4), P(f"<b>Amount in words:</b> US Dollars {words(stated)} Only.", "body"), Spacer(1, 6)]
    st.append(P("Kindly refer to the terms and conditions on the next page. We hope you will find our offer competitive "
                "and look forward to receiving your valued order.", "bodyj"))
    st += [P("Thanking you,", "tight"), P("<b>For DECCAN POWER PRODUCTS</b>", "tight"), Spacer(1, 22),
           P("<b>Meenakshi Iyer</b>", "tight"), P("Asst. General Manager – Sales", "tight"), PageBreak()]
    st.append(P("TERMS &amp; CONDITIONS", "h2"))
    terms = [
        fl.add("Price basis: Firm, F.O.R. site (freight as per Sr. No. 3).", "clarification", None,
               "firm price, delivered to site"),
        fl.add("Taxes: GST @ 18% extra.", "commercial_qualification", None, "consistent with RFQ (exclusive of GST)"),
        fl.add("Delivery: 26 weeks from the date of receipt of techno-commercially clear purchase order.",
               "commercial_qualification", None,
               "lead-time clock starts only once the purchase order is techno-commercially clear"),
        "Drawings: GA drawings for approval within 2 weeks from the date of purchase order.",
        "Payment: 100% within 45 days from the date of delivery, against invoice.",
        "Warranty: 36 months from the date of commissioning, inclusive of the extended warranty at Sr. No. 5.",
        fl.add("Validity: 45 days from the date of quotation.", "commercial_qualification", None,
               "validity shorter than 90 days requested"),
        "Testing: Routine tests at our works as per UL 891; test certificates will be submitted with the dispatch "
        "documents.",
        fl.add("All other terms as per our standard terms and conditions of sale.", "boilerplate"),
    ]
    for i, x in enumerate(terms, 1):
        st.append(Paragraph(esc(x), ss["num"], bulletText=f"{i}."))
    st += [Spacer(1, 16), P("<b>For DECCAN POWER PRODUCTS</b>", "tight"), Spacer(1, 18), P("Authorised Signatory", "tight")]
    build_pdf(out, st, when=dt.datetime(2026, 11, 25, 7, 50), title="Quotation DPP/QTN/2026/877",
              author="Deccan Power Products", subject="RFQ BP-26-07", on_first=head, footer=foot, pagesize=A4,
              margins=(50, 50, 112, 50))
    return locate_in_pdf(out, fl, "bids/" + out.name)


def bid_S(out: Path) -> list[dict]:
    """Ironbridge Electric - signed, sealed and scanned quotation (image-only PDF), A4."""
    b = BETA["bidders"]["S"]
    fl = Flags()
    W, H = A4
    with tempfile.TemporaryDirectory() as td:
        src = Path(td) / "src.pdf"
        set_doc_time(dt.datetime(2026, 11, 27, 6, 0))
        c = rl_canvas.Canvas(str(src), pagesize=A4)
        # I-beam mark
        c.setFillColor(colors.black)
        c.rect(50, H - 60, 30, 5, stroke=0, fill=1)
        c.rect(62, H - 78, 6, 20, stroke=0, fill=1)
        c.rect(50, H - 82, 30, 5, stroke=0, fill=1)
        c.setFont("Helvetica-Bold", 19)
        c.drawString(92, H - 70, "IRONBRIDGE ELECTRIC")
        c.setFont("Helvetica", 8)
        c.drawString(92, H - 82, "Switchboards  ·  Panels  ·  Bus Ducts   |   Unit 7, Sanaswadi Industrial Lane, "
                                 "Pune – 412 208   |   +91 20 555 0161")
        c.setLineWidth(1.2)
        c.line(50, H - 92, W - 50, H - 92)
        c.setFont("Helvetica-Bold", 13)
        c.drawString(50, H - 120, "QUOTATION")
        c.setFont("Courier", 10)
        c.drawRightString(W - 50, H - 112, "Ref: IBE/Q/2611/031")
        c.drawRightString(W - 50, H - 125, "Date: 27/11/2026")
        y = H - 150
        for s in ["To,", "Sahyadri Constructors Pvt. Ltd.", "Baner, Pune - 411 045",
                  "Kind Attn: Ms. Aditi Kulkarni, Manager - Procurement (MEP)"]:
            c.drawString(50, y, s)
            y -= 13
        y -= 8
        y = wrap_draw(c, 50, y, "Sub: Quotation for Distribution Switchboards SWBD-1 & SWBD-2 - Project Beta - "
                      "Your RFQ No. BP-26-07", "Courier-Bold", 10, W - 100)
        y -= 8
        c.setFont("Courier", 10)
        c.drawString(50, y, "Dear Madam,")
        y -= 18
        y = wrap_draw(c, 50, y, "In response to your above RFQ, we are pleased to quote as under:", "Courier", 10, W - 100)
        y -= 6
        y = wrap_draw(c, 50, y, "Supply of distribution switchboards SWBD-1 (480Y/277 V, 3000 A) and SWBD-2 (480Y/277 V, "
                      "2000 A) as per Section 26 24 13, inclusive of freight up to site, start-up and field testing at "
                      "site, and 4 hours training for O&M staff.", "Courier", 10, W - 100)
        y -= 14
        c.setFont("Courier-Bold", 11)
        c.drawString(50, y, f"LUMP SUM PRICE: USD {usd(b['base_total'], True, False)} (excluding GST)")
        y -= 26
        for s in ["Delivery : 34-38 weeks from approval of drawings.",
                  "Validity : " + fl.add("Offer valid for 30 days.", "commercial_qualification", None,
                                         "validity shorter than 90 days requested"),
                  "Payment  : Net 30 days from date of invoice.",
                  "Price    : " + fl.add("Firm, delivered to site.", "clarification", None, "firm price")]:
            c.setFont("Courier", 10)
            c.drawString(50, y, s)
            y -= 14
        y -= 8
        y = wrap_draw(c, 50, y, fl.add("Please refer to page 2 for exclusions and technical clarifications.",
                                       "clarification", None, "points to the page 2 exclusions"), "Courier", 10,
                      W - 100)
        y -= 20
        c.drawString(50, y, "Thanking you,")
        y -= 14
        c.drawString(50, y, "For IRONBRIDGE ELECTRIC")
        scribble(c, 58, y - 28, 92, SEED + 21, col=colors.HexColor("#1A237E"))
        stamp_seal(c, 205, y - 6, 30, "IRONBRIDGE ELECTRIC * PUNE * ", ["AUTHORISED", "SIGNATORY"])
        y -= 58
        c.setFont("Courier", 10)
        c.drawString(50, y, "Vikram Shetty, Manager - Projects")
        c.drawString(50, y - 13, "vshetty@ironbridgeelectric.example")
        c.showPage()
        c.setFont("Helvetica-Bold", 10)
        c.drawString(50, H - 60, "IRONBRIDGE ELECTRIC")
        c.setFont("Courier", 9)
        c.drawRightString(W - 50, H - 60, "Ref: IBE/Q/2611/031   Page 2 of 2")
        c.line(50, H - 67, W - 50, H - 67)
        c.setFont("Helvetica-Bold", 11)
        c.drawString(50, H - 92, "EXCLUSIONS & TECHNICAL CLARIFICATIONS")
        y = H - 115
        items = [
            fl.add("Extended warranty is excluded; standard warranty is 12 months from commissioning.",
                   "scope_exclusion", "S5"),
            fl.add("Bus bars are offered in aluminium as our standard; copper bus bars can be offered at an extra cost "
                   "of USD 9,800.", "technical_qualification", "S1",
                   "deviates from spec (copper bus required); compliance adder USD 9,800"),
            fl.add("GST @ 18% extra as applicable.", "commercial_qualification", None,
                   "consistent with RFQ (prices exclusive of GST)"),
            "Drawings for approval will be submitted within 3 weeks from receipt of PO.",
            "Routine tests at our works as per UL 891; type test certificates available on request.",
        ]
        for i, s in enumerate(items, 1):
            y = wrap_draw(c, 50, y, s, "Courier", 9.5, W - 100, leading=12.5, indent=22, first_prefix=f"{i}.")
            y -= 6
        y -= 20
        c.setFont("Courier", 10)
        c.drawString(50, y, "For IRONBRIDGE ELECTRIC")
        stamp_seal(c, 120, y - 42, 30, "IRONBRIDGE ELECTRIC * PUNE * ", ["AUTHORISED", "SIGNATORY"])
        c.showPage()
        c.save()
        located = locate_in_pdf(src, fl, "bids/" + out.name)
        scan_to_image_pdf(src, out, SEED + 31, -0.6, dt.datetime(2026, 11, 27, 7, 12), "IBE-Q-2611-031")
    for r in located:
        r["location"]["note"] = "scanned image; no text layer"
    return located


# =============================================================================== bid metadata
R_STATED_TOTAL = 410000

# Commercial details per bidder. Numbers that also appear in the manifest are asserted against it in check_manifest().
META = {
    "alpha": {
        "A": dict(file="A_Ridgeline_Proposal.pdf", fmt="pdf_letter", bid_date=dt.date(2026, 11, 19),
                  lead=(36, 40, "after_approved_submittals"), lead_text="36-40 weeks after receipt of approved submittals",
                  submittal_weeks=3, validity_days=60, escalation=None,
                  payment="Net 30; 10% billable on approval of submittals, balance on shipment",
                  freight="FOB jobsite, freight included (Item 2)", warranty="5 years from Substantial Completion"),
        "B": dict(file="B_Halverson_Quote.eml", fmt="eml", bid_date=dt.date(2026, 11, 18),
                  lead=(42, 42, "ARO"), lead_text="42 weeks ARO", submittal_weeks=4, validity_days=30,
                  escalation="Copper and steel surcharge will be applied at time of release per the manufacturer's "
                             "metals index.",
                  payment="25% deposit with order, balance Net 30", freight="FOB jobsite, freight included",
                  warranty="5 years total, included at no charge"),
        "C": dict(file="C_Meridian_Quote.pdf", fmt="pdf_table", bid_date=dt.date(2026, 11, 20),
                  lead=(40, 44, "after_approved_submittals"), lead_text="40-44 weeks after receipt of approved drawings",
                  submittal_weeks=4, validity_days=45, escalation=None, payment="Net 30",
                  freight="FOB factory (Fort Wayne, IN), freight prepaid and add",
                  warranty="18 months from date of shipment (standard); extended warranty not included"),
        "D": dict(file="D_Cobalt_Proposal.pdf", fmt="pdf_proposal_with_alternates", bid_date=dt.date(2026, 11, 20),
                  lead=(30, 32, "after_approved_submittals"), lead_text="30-32 weeks after approved submittals",
                  submittal_weeks=2, validity_days=90, escalation=None, payment="Net 30",
                  freight="FOB jobsite, freight included (Item 2)", warranty="5 years from Substantial Completion"),
        "E": dict(file="E_Trident_Quote_SCANNED.pdf", fmt="pdf_scanned_image_only", bid_date=dt.date(2026, 11, 19),
                  lead=(52, 56, "after_approved_submittals"), lead_text="52-56 weeks after approval",
                  submittal_weeks=6, validity_days=30,
                  escalation="Pricing is subject to the manufacturer's price in effect at the time of release.",
                  payment="Net 45", freight="FOB jobsite, freight included", warranty="5 years, parts and labor"),
        "F": dict(file="F_Bluegrass_Bid_Form.xlsx", fmt="xlsx_bid_form", bid_date=dt.date(2026, 11, 20),
                  lead=(44, 44, "after_approved_submittals"), lead_text="44 weeks after approved submittals",
                  submittal_weeks=4, validity_days=90, escalation=None, payment="Net 30", freight="FOB jobsite",
                  warranty="5 years (Item 8)"),
    },
    "beta": {
        "P": dict(file="P_Konkan_Proposal.pdf", fmt="pdf_letter", bid_date=dt.date(2026, 11, 26),
                  lead=(22, 26, "after_approved_submittals"), lead_text="22-26 weeks from the date of approval of GA drawings",
                  submittal_weeks=2, validity_days=60, escalation=None,
                  payment="20% advance with PO; 80% within 30 days of delivery",
                  freight="Door delivery to site, freight and transit insurance included (Sr. No. 2)",
                  warranty="36 months from commissioning (includes extended warranty, Sr. No. 5)"),
        "Q": dict(file="Q_Vector_Bid_Form.xlsx", fmt="xlsx_vendor_quote", bid_date=dt.date(2026, 11, 27),
                  lead=(30, 30, "unspecified"), lead_text="30 weeks", submittal_weeks=3, validity_days=30,
                  escalation="Prices subject to IEEMA price variation clause for copper and steel; base date is the "
                             "date of this quotation.",
                  payment="30% advance with PO; 70% against proforma invoice prior to dispatch",
                  freight="Ex-works Nashik; freight excluded",
                  warranty="12 months from commissioning / 18 months from dispatch, extended to 3 years (Sr. No. 6)"),
        "R": dict(file="R_Deccan_Quote.pdf", fmt="pdf_table", bid_date=dt.date(2026, 11, 25),
                  lead=(26, 26, "ARO"), lead_text="26 weeks from receipt of techno-commercially clear purchase order",
                  submittal_weeks=2, validity_days=45, escalation=None,
                  payment="100% within 45 days of delivery", freight="F.O.R. site; freight and insurance priced (Sr. No. 3)",
                  warranty="36 months from commissioning (includes extended warranty, Sr. No. 5)"),
        "S": dict(file="S_Ironbridge_Quote_SCANNED.pdf", fmt="pdf_scanned_image_only", bid_date=dt.date(2026, 11, 27),
                  lead=(34, 38, "after_approved_submittals"), lead_text="34-38 weeks from approval of drawings",
                  submittal_weeks=3, validity_days=30, escalation=None, payment="Net 30",
                  freight="Delivered to site, freight included in lump sum",
                  warranty="12 months from commissioning (standard); extended warranty excluded"),
    },
}

# Manifest exclusion text -> RFQ scope id (None = work the RFQ already assigns to others)
EXCLUSION_SCOPE = {
    "Unloading, rigging and setting (by others per RFQ)": None,
    "Unloading, rigging and setting": None,
    "Field startup, testing and commissioning": "S4",
    "Owner training": "S5",
    "Freight (FOB factory, freight prepaid and add)": "S2",
    "Field startup and testing": "S4",
    "Extended warranty (standard 18 months only)": "S8",
    "Factory witness testing": "S3",
    "Freight": "S2",
    "Startup and field testing": "S3",
    "Extended warranty": "S5",
}

LUMP_SUM = {"E", "S"}
QUAL_ADDERS = {"S": {"text": "Copper bus add USD 9,800 (aluminium bus offered as standard; spec requires copper)",
                     "amount": 9800}}

BUILDERS = {"A": bid_A, "B": bid_B, "C": bid_C, "D": bid_D, "E": bid_E, "F": bid_F,
            "P": bid_P, "Q": bid_Q, "R": bid_R, "S": bid_S}


# =============================================================================== truth
def weeks_from_text(s: str) -> tuple[int, int]:
    m = re.search(r"(\d+)\s*-\s*(\d+)\s*weeks", s) or re.search(r"(\d+)\s*weeks", s)
    lo = int(m.group(1))
    hi = int(m.group(2)) if m.lastindex and m.lastindex >= 2 else lo
    return lo, hi


def check_manifest() -> None:
    """Fail loudly if the wording/metadata above drifts away from the manifest."""
    for pkey, pk in (("alpha", ALPHA), ("beta", BETA)):
        for bk, bd in pk["bidders"].items():
            m = META[pkey][bk]
            lo, hi, _ = m["lead"]
            assert weeks_from_text(bd["lead_time"]) == (lo, hi), (bk, bd["lead_time"])
            assert int(re.match(r"(\d+)", str(bd["validity"])).group(1)) == m["validity_days"], bk
            for ex in bd.get("exclusions", []):
                assert ex in EXCLUSION_SCOPE, ex
            li = bd.get("line_items", {}) or {}
            if bk in LUMP_SUM:
                assert not li
            else:
                total = bd.get("base_total_stated", bd.get("base_total"))
                s = sum(li.values())
                if bk == "D":
                    assert (total, s) == (1911250, 1906250)
                elif bk == "R":
                    assert s == bd["base_total"] == 405000 and R_STATED_TOTAL == 410000
                else:
                    assert s == total, (bk, s, total)
            if "escalation" in bd:
                firm = bd["escalation"].lower().startswith("firm")
                assert firm == (m["escalation"] is None), bk
    assert META["alpha"]["A"]["bid_date"] == dt.date(2026, 11, 19)
    assert META["alpha"]["B"]["bid_date"] + dt.timedelta(days=30) == dt.date(2026, 12, 18)


def scope_status_for(pkey: str, bk: str) -> dict:
    pk = MANIFEST["packages"][pkey]
    bd = pk["bidders"][bk]
    ids = [s["id"] for s in pk["rfq_scope_items"]]
    li = bd.get("line_items", {}) or {}
    excluded = {EXCLUSION_SCOPE[e] for e in bd.get("exclusions", []) if EXCLUSION_SCOPE[e]}
    silent = {x.split()[0] for x in bd.get("silent_on", [])}
    st = {}
    for sid in ids:
        if sid in excluded:
            st[sid] = "excluded"
        elif sid in silent:
            st[sid] = "silent"
        elif bk in LUMP_SUM:
            st[sid] = "included_in_lump_sum"
        elif sid in li:
            st[sid] = "priced" if li[sid] > 0 else "included_no_separate_charge"
        else:
            raise AssertionError(f"{pkey}/{bk}: scope {sid} neither priced, excluded nor silent")
    for sid in ids:
        assert not (sid in li and st[sid] in ("excluded", "silent")), (bk, sid)
    return st


def add_weeks(d: dt.date, w: float) -> dt.date:
    return d + dt.timedelta(days=round(w * 7))


def compute_truth(pkey: str, sentences: dict[str, list[dict]]) -> dict:
    pk = MANIFEST["packages"][pkey]
    ids = [s["id"] for s in pk["rfq_scope_items"]]
    bidders = pk["bidders"]
    status = {bk: scope_status_for(pkey, bk) for bk in bidders}
    explicit = {sid: {bk: bidders[bk]["line_items"][sid] for bk in bidders
                      if status[bk][sid] == "priced"} for sid in ids}

    def plug(bk: str, sid: str):
        others = [v for ob, v in explicit[sid].items() if ob != bk and v > 0]
        return statistics.median(others) if others else None

    out_b = {}
    for bk, bd in bidders.items():
        m = META[pkey][bk]
        li = bd.get("line_items", {}) or {}
        stated = bd.get("base_total_stated", bd.get("base_total"))
        if pkey == "beta" and bk == "R":
            stated = R_STATED_TOTAL
        line_sum = sum(li.values()) if li else None
        disc = None
        if line_sum is not None and line_sum != stated:
            disc = {"stated_total": stated, "line_items_sum": line_sum, "difference": stated - line_sum}
        excluded = [s for s in ids if status[bk][s] == "excluded"]
        silent = [s for s in ids if status[bk][s] == "silent"]
        plugs = {s: plug(bk, s) for s in excluded + silent}
        plug_sum = sum(v for v in plugs.values() if v is not None)
        missing_basis = [s for s, v in plugs.items() if v is None]
        exp = add_weeks(m["bid_date"], 0) + dt.timedelta(days=m["validity_days"])
        lo, hi, basis = m["lead"]
        entry = {
            "name": clean(bd["name"]),
            "file": f"bids/{m['file']}",
            "format": m["fmt"],
            "bid_date": m["bid_date"],
            "pricing_structure": "lump_sum" if bk in LUMP_SUM else "itemized",
            "base_total_stated": stated,
            "line_items_by_scope_id": {s: li[s] for s in ids if s in li},
            "scope_status": status[bk],
            "line_items_sum": line_sum,
            "arithmetic_discrepancy": disc,
            "excluded_scope_ids": excluded,
            "silent_scope_ids": silent,
            "exclusions_manifest": list(bd.get("exclusions", [])),
            "qualifications": list(bd.get("qualifications", [])),
            "alternates": [],
            "lead_time": {"text": m["lead_text"], "weeks_low": lo, "weeks_high": hi, "basis": basis,
                          "submittal_turnaround_weeks": m["submittal_weeks"]},
            "validity": {"days": m["validity_days"], "expiry_date": exp,
                         "shorter_than_requested": m["validity_days"] < REQUESTED_VALIDITY_DAYS,
                         "expires_before_planned_award": exp < pk["planned_award"]},
            "escalation_clause": {"present": m["escalation"] is not None,
                                  "text": m["escalation"] or "Firm price (no escalation)"},
            "payment_terms": m["payment"],
            "freight_terms": m["freight"],
            "warranty": m["warranty"],
            "plugs": plugs,
            "leveled_total": stated + plug_sum,
        }
        if disc:
            entry["leveled_total_on_line_item_sum"] = line_sum + plug_sum
        if missing_basis:
            entry["plugs_without_basis"] = missing_basis
        if bk in QUAL_ADDERS:
            entry["qualification_adders"] = [QUAL_ADDERS[bk]]
            entry["leveled_total_incl_qualification_adders"] = entry["leveled_total"] + QUAL_ADDERS[bk]["amount"]
        for a in bd.get("alternates", []):
            mm = re.match(r"(ALT-\d+)\s+(add|deduct)\s+\$([\d,]+):\s*(.*)", a)
            amt = int(mm.group(3).replace(",", ""))
            entry["alternates"].append({"id": mm.group(1), "type": mm.group(2),
                                        "amount": -amt if mm.group(2) == "deduct" else amt,
                                        "description": mm.group(4), "included_in_base": False})
        if bk in META[pkey] and "notes" in bd:
            entry["manifest_notes"] = bd["notes"]
        out_b[bk] = entry

    # schedule check vs. required-on-job of the first lineup (only for the evaluation context)
    first_eq = pk["equipment"][0]
    award = pk["planned_award"]
    review_weeks = 2
    for bk, e in out_b.items():
        lt = e["lead_time"]
        if lt["basis"] == "ARO":
            pre = 0
        else:
            pre = lt["submittal_turnaround_weeks"] + review_weeks
        early = add_weeks(award, pre + lt["weeks_low"])
        late = add_weeks(award, pre + lt["weeks_high"])
        roj = first_eq["required_on_job"]
        e["schedule_check"] = {
            "equipment_tag": first_eq["tag"], "required_on_job": roj,
            "assumptions": (f"PO at planned award {award}; submittal turnaround as stated by bidder; "
                            f"{review_weeks}-week Engineer review; ARO lead times include submittals; "
                            f"'unspecified' basis treated as after approval; transit ignored"),
            "forecast_ship_early": early, "forecast_ship_late": late,
            "margin_days_at_late": (roj - late).days,
            "status": "late" if early > roj else ("on_time" if late <= roj else "at_risk"),
        }

    ranking = sorted(out_b, key=lambda k: out_b[k]["leveled_total"])
    scope_items = []
    for i, s in enumerate(pk["rfq_scope_items"], 1):
        ex = explicit[s["id"]]
        nz = [v for v in ex.values() if v > 0]
        scope_items.append({
            "id": s["id"], "rfq_item": i, "name": s["name"],
            "explicit_prices": ex,
            "median_explicit_nonzero": statistics.median(nz) if nz else None,
            "plugs_applied": {bk: out_b[bk]["plugs"][s["id"]] for bk in out_b if s["id"] in out_b[bk]["plugs"]},
        })
    rank_list = []
    for r, bk in enumerate(ranking, 1):
        e = out_b[bk]
        rank_list.append({"rank": r, "bidder": bk, "name": e["name"], "leveled_total": e["leveled_total"],
                          "base_total_stated": e["base_total_stated"],
                          "plugs_total": e["leveled_total"] - e["base_total_stated"]})
    truth = {
        "package": pkey,
        "package_id": pk["package_id"],
        "package_name": pk["package_name"],
        "project": pk["title"].split(" (")[0],
        "as_of": TODAY,
        "rfq_file": "rfq/" + ("BP-26-01_RFQ_LV_Switchgear.pdf" if pkey == "alpha" else "BP-26-07_RFQ_Switchboards.pdf"),
        "bids_due": pk["bids_due"],
        "planned_award": pk["planned_award"],
        "requested_validity_days": REQUESTED_VALIDITY_DAYS,
        "leveling_policy": {
            "plug_basis": "median of OTHER bidders' explicit nonzero prices for the same scope item; lump-sum bidders "
                          "contribute no explicit prices; null when no basis exists (estimator input required)",
            "leveled_total": "base_total_stated + plugs for excluded and silent scope items",
            "leveled_total_on_line_item_sum": "shown only where the itemized prices do not add to the stated total",
            "not_leveled": "alternates; work the RFQ assigns to others; qualification adders (shown separately)",
        },
        "scope_items": scope_items,
        "bidders": out_b,
        "ranking": rank_list,
    }
    if pkey == "alpha":
        truth["manifest_ranking_hint"] = pk["expected_leveling"]["ranking_hint"]
        truth["recommended_award"] = {"bidder": "A", "reason": "lowest compliant bid that holds the required-on-job "
                                                               "date and is valid at award (C, E deviate or lapse; "
                                                               "F carries silent items; B lapses before award)"}
    else:
        alt_rank = sorted(out_b, key=lambda k: out_b[k].get("leveled_total_on_line_item_sum", out_b[k]["leveled_total"]))
        truth["ranking_if_line_item_sums_govern"] = alt_rank
        alt2 = sorted(out_b, key=lambda k: out_b[k].get("leveled_total_incl_qualification_adders",
                                                         out_b[k]["leveled_total"]))
        truth["ranking_incl_qualification_adders"] = alt2
    flat = []
    for bk in bidders:
        for srec in sentences[bk]:
            flat.append({"bidder": bk, **{k: v for k, v in srec.items() if v is not None or k == "scope_id"}})
    truth["exclusion_qualification_sentences"] = flat
    truth["sentence_types"] = {
        "scope_exclusion": "removes an RFQ scope item from the price (scope_id set)",
        "technical_qualification": "deviation from the specification",
        "commercial_qualification": "escalation, short validity, deposit/advance, tax, payment, lead-time basis or "
                                    "widened force-majeure conditions",
        "by_others": "excludes work the RFQ already assigns to others (no plug)",
        "clarification": "clarifies or conditions scope without removing it (firm-price statements, revision notes, "
                         "pointers to fine print)",
        "alternate": "voluntary alternate, not in the base bid",
        "boilerplate": "standard terms of sale (liability, cancellation, returns, storage, precedence, force majeure, "
                       "governing law); not a scope gap",
    }
    truth["sentence_scoring_note"] = (
        "scope_exclusion, technical_qualification, commercial_qualification, by_others and alternate entries are the "
        "ones an extractor should find; clarification and boilerplate entries are listed so that extracting them is "
        "not counted as a false positive.")
    return truth


# =============================================================================== verification
def verify(pkey: str, truth: dict) -> list[str]:
    base = PKG_DIR / pkey
    report = []
    rfq = base / truth["rfq_file"]
    txt = "\n".join(pdf_page_texts(rfq))
    assert len(txt) > 2000, rfq
    report.append(f"{rfq.relative_to(ROOT)}: {len(pdf_page_texts(rfq))} pages, {len(txt)} chars")
    for bk, e in truth["bidders"].items():
        f = base / e["file"]
        assert f.exists(), f
        if f.suffix == ".pdf":
            pdf = pdfium.PdfDocument(str(f))
            n = len(pdf)
            chars = sum(len(pdf[i].get_textpage().get_text_range().strip()) for i in range(n))
            pdf.close()
            with pdfplumber.open(str(f)) as pp:
                plumb_chars = sum(len(p.chars) for p in pp.pages)
            if "SCANNED" in f.name:
                assert chars == 0 and plumb_chars == 0, (f, chars, plumb_chars)
                report.append(f"{f.relative_to(ROOT)}: {n} pages, image-only (text chars: {chars})")
            else:
                assert chars > 1500, (f, chars)
                body = squash("\n".join(pdf_page_texts(f)))
                assert squash(usd(e["base_total_stated"], False, False)) in body or \
                       squash(usd(e["base_total_stated"], True, False)) in body, f
                for sid, v in e["line_items_by_scope_id"].items():
                    if v > 0 and not (pkey == "alpha" and bk == "C" and sid == "S1") and \
                            not (pkey == "beta" and bk == "R" and sid == "S1"):
                        assert squash(usd(v, False, False)) in body or squash(usd(v, True, False)) in body, (f, sid, v)
                report.append(f"{f.relative_to(ROOT)}: {n} pages, {chars} text chars")
        elif f.suffix == ".xlsx":
            wb = openpyxl.load_workbook(str(f), data_only=True)
            vals = [c.value for ws in wb.worksheets for row in ws.iter_rows() for c in row if c.value is not None]
            assert e["base_total_stated"] in vals, f
            report.append(f"{f.relative_to(ROOT)}: sheets {wb.sheetnames}, {len(vals)} non-empty cells")
        elif f.suffix == ".eml":
            msg = email.message_from_bytes(f.read_bytes(), policy=email.policy.default)
            body = msg.get_body(("plain",)).get_content()
            assert usd(e["base_total_stated"], True) in body and msg["Subject"], f
            report.append(f"{f.relative_to(ROOT)}: parsed, subject={msg['Subject']!r}, {len(body)} body chars")
    # literal sentence presence (text-bearing files)
    for s in truth["exclusion_qualification_sentences"]:
        assert s["text"] and s["location"], s
    return report


def yaml_dump(obj, path: Path) -> None:
    class Dumper(yaml.SafeDumper):
        pass

    def float_rep(d, v):
        return d.represent_int(int(v)) if float(v).is_integer() else d.represent_float(v)

    Dumper.add_representer(float, float_rep)
    Dumper.ignore_aliases = lambda self, data: True
    header = ("# Ground truth for bid leveling - computed by scripts/make_bids.py from data/packages/manifest.yaml.\n"
              "# Do not edit by hand; re-run the script instead.\n")
    path.write_text(header + yaml.dump(obj, Dumper=Dumper, sort_keys=False, allow_unicode=True, width=118))


# =============================================================================== main
def main() -> None:
    check_manifest()
    for pkey in ("alpha", "beta"):
        for sub in ("rfq", "bids", "truth"):
            (PKG_DIR / pkey / sub).mkdir(parents=True, exist_ok=True)
    rfq_alpha(PKG_DIR / "alpha" / "rfq" / "BP-26-01_RFQ_LV_Switchgear.pdf")
    rfq_beta(PKG_DIR / "beta" / "rfq" / "BP-26-07_RFQ_Switchboards.pdf")
    for pkey in ("alpha", "beta"):
        sentences = {}
        for bk in MANIFEST["packages"][pkey]["bidders"]:
            out = PKG_DIR / pkey / "bids" / META[pkey][bk]["file"]
            sentences[bk] = BUILDERS[bk](out)
        truth = compute_truth(pkey, sentences)
        yaml_dump(truth, PKG_DIR / pkey / "truth" / "bids_truth.yaml")
        for line in verify(pkey, truth):
            print("  ok", line)
        print(f"[{pkey}] leveled ranking:")
        for r in truth["ranking"]:
            print(f"    {r['rank']}. {r['bidder']} {r['name']:<34} base {r['base_total_stated']:>12,.0f}  "
                  f"leveled {r['leveled_total']:>12,.0f}")
    os.environ.pop("SOURCE_DATE_EPOCH", None)


if __name__ == "__main__":
    main()
