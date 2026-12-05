#!/usr/bin/env python3
"""Build the vendor submittal PDFs and the compliance ground truth for the two sample packages.

    uv run python scripts/make_project_specs.py     # project editions of the specs (run first)
    uv run python scripts/make_submittals.py

Outputs
  data/packages/alpha/submittals/A_Ridgeline_SWGR_Submittal.pdf
  data/packages/alpha/submittals/C_Meridian_SWGR_Submittal.pdf
  data/packages/beta/submittals/P_Konkan_SWBD_Submittal.pdf
  data/packages/beta/submittals/Q_Vector_SWBD_Submittal.pdf
  data/packages/alpha/truth/compliance_gold.yaml
  data/packages/alpha/truth/labeling_sheet.csv
  data/packages/beta/truth/compliance_gold.yaml

Each submittal is composed as a list of ReportLab flowables. Every phrase that serves as evidence
for a gold verdict is registered under a key at the moment it is written into the document, so the
ground truth and the PDF cannot drift apart. After rendering:
  * every evidence phrase is located in the text extracted with pypdfium2 (the submittal page in
    the gold file comes from that search);
  * every requirement text is checked verbatim against the project edition of the spec
    (make_project_specs.build_edition) and located in the spec PDF;
  * the expected review code of each submittal is recomputed from its verdicts and compared with
    the manifest.
The run stops with an error if any of these checks fails.

Companies, people, addresses and product/series names are fictional. Telephone numbers use the
555-01xx range and web/e-mail addresses use the reserved .example domain.
"""

from __future__ import annotations

import csv
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable
from xml.sax.saxutils import escape

import pypdfium2 as pdfium
import yaml
from reportlab import rl_config
from reportlab.lib import colors
from reportlab.lib.pagesizes import landscape, letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import (BaseDocTemplate, Flowable, Frame, NextPageTemplate, PageBreak, PageTemplate,
                                Paragraph, Spacer, Table, TableStyle)
from reportlab.platypus.flowables import HRFlowable

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_project_specs as mps  # noqa: E402

rl_config.invariant = 1  # fixed timestamps and document IDs -> byte-identical PDFs on every run

ROOT = Path(__file__).resolve().parents[1]
PKG_DIR = ROOT / "data" / "packages"
MANIFEST = yaml.safe_load((PKG_DIR / "manifest.yaml").read_text())


def norm(s: str) -> str:
    return " ".join(s.replace(" ", " ").split())


def squash(s: str) -> str:
    return re.sub(r"\s+", "", s)


def pdf_page_texts(path: Path) -> list[str]:
    pdf = pdfium.PdfDocument(str(path))
    out = []
    for i in range(len(pdf)):
        page = pdf[i]
        tp = page.get_textpage()
        out.append(norm(tp.get_text_range()))
        tp.close()
        page.close()
    pdf.close()
    return out


# --------------------------------------------------------------------------------------------
# 1. Document framework (themes, numbered canvas, table helpers, elevation drawing)
# --------------------------------------------------------------------------------------------

PORTRAIT_MARGINS = dict(leftMargin=0.75 * inch, rightMargin=0.75 * inch, topMargin=0.95 * inch,
                        bottomMargin=0.8 * inch)
FRAME_W = letter[0] - 1.5 * inch
LANDSCAPE_FRAME_W = landscape(letter)[0] - 1.0 * inch


@dataclass
class Theme:
    font: str
    bold: str
    italic: str
    size: float
    accent: colors.Color
    light: colors.Color
    grid: colors.Color
    heading: str                                  # bar | rule | box
    deco: Callable = None                         # (canvas, page_w, page_h) static header/footer
    pageno: Callable = None                       # (canvas, page_w, page_h, page, total)


def make_styles(t: Theme) -> dict[str, ParagraphStyle]:
    s: dict[str, ParagraphStyle] = {}
    s["body"] = ParagraphStyle("body", fontName=t.font, fontSize=t.size, leading=t.size * 1.32, spaceAfter=4)
    s["small"] = ParagraphStyle("small", parent=s["body"], fontSize=t.size - 1.3, leading=(t.size - 1.3) * 1.28,
                                spaceAfter=2)
    s["cell"] = ParagraphStyle("cell", fontName=t.font, fontSize=t.size - 1, leading=(t.size - 1) * 1.22)
    s["cellb"] = ParagraphStyle("cellb", parent=s["cell"], fontName=t.bold)
    s["cellh"] = ParagraphStyle("cellh", parent=s["cellb"], textColor=colors.white)
    s["cells"] = ParagraphStyle("cells", parent=s["cell"], fontSize=t.size - 1.8, leading=(t.size - 1.8) * 1.2)
    s["cellsb"] = ParagraphStyle("cellsb", parent=s["cells"], fontName=t.bold)
    s["cellsh"] = ParagraphStyle("cellsh", parent=s["cellsb"], textColor=colors.white)
    s["h"] = ParagraphStyle("h", fontName=t.bold, fontSize=t.size + 1.5, leading=(t.size + 1.5) * 1.25,
                            textColor=t.accent, spaceBefore=4, spaceAfter=4)
    s["hwhite"] = ParagraphStyle("hwhite", parent=s["h"], textColor=colors.white, spaceBefore=0, spaceAfter=0)
    s["h2"] = ParagraphStyle("h2", fontName=t.bold, fontSize=t.size + 0.3, leading=(t.size + 0.3) * 1.3,
                             spaceBefore=6, spaceAfter=3)
    s["title"] = ParagraphStyle("title", fontName=t.bold, fontSize=t.size + 8, leading=(t.size + 8) * 1.2,
                                textColor=t.accent, spaceAfter=2)
    s["subtitle"] = ParagraphStyle("subtitle", fontName=t.bold, fontSize=t.size + 3, leading=(t.size + 3) * 1.25,
                                   spaceAfter=6)
    s["bullet"] = ParagraphStyle("bullet", parent=s["body"], leftIndent=13, bulletIndent=2, spaceAfter=3.5)
    s["num"] = ParagraphStyle("num", parent=s["body"], leftIndent=18, bulletIndent=0, spaceAfter=3.5)
    s["italic"] = ParagraphStyle("italic", parent=s["small"], fontName=t.italic)
    return s


def numbered_canvas(theme: Theme):
    class NumberedCanvas(rl_canvas.Canvas):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._states: list[dict] = []

        def showPage(self):
            self._states.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total = len(self._states)
            for state in self._states:
                self.__dict__.update(state)
                w, h = self._pagesize
                theme.pageno(self, w, h, self._pageNumber, total)
                super().showPage()
            super().save()

    return NumberedCanvas


@dataclass
class Evidence:
    text: str
    anchor: str | None = None


class Doc:
    """Story under construction plus the evidence registry for one submittal."""

    def __init__(self, theme: Theme, pages: dict[str, int] | None):
        self.t = theme
        self.s = make_styles(theme)
        self.pages = pages or {}
        self.story: list = []
        self.ev: dict[str, Evidence] = {}
        self.headings: list[str] = []

    # evidence ------------------------------------------------------------------------------
    def E(self, key: str, text: str, anchor: str | None = None) -> str:
        if key in self.ev:
            raise SystemExit(f"duplicate evidence key {key}")
        self.ev[key] = Evidence(text, anchor)
        return text

    def R(self, key: str, cells: list[str], anchor: str | None = None, start: int = 0) -> list[str]:
        """Register a table row (cells from `start` on, joined by single spaces) as evidence."""
        self.E(key, " ".join(str(c) for c in cells[start:] if str(c)), anchor)
        return cells

    def L(self, text: str) -> Paragraph:
        """Bold label cell."""
        return self.P(text, "cellb")

    # flowables -----------------------------------------------------------------------------
    def add(self, *flowables) -> None:
        self.story.extend(flowables)

    def P(self, text: str, style: str = "body", markup: bool = False, **kw) -> Paragraph:
        return Paragraph(text if markup else escape(text), self.s[style], **kw)

    def para(self, text: str, style: str = "body", markup: bool = False) -> None:
        self.add(self.P(text, style, markup))

    def bullets(self, items: list[str], style: str = "bullet", markup: bool = False) -> None:
        for it in items:
            self.add(self.P(it, style, markup, bulletText="•"))

    def numbered(self, items: list[str], style: str = "num") -> None:
        for i, it in enumerate(items, 1):
            self.add(self.P(it, style, bulletText=f"{i}."))

    def heading(self, text: str, page_break: bool = True, width: float = FRAME_W) -> None:
        if page_break and self.story:
            self.add(PageBreak())
        self.headings.append(text)
        t = self.t
        if t.heading == "bar":
            tb = Table([[Paragraph(escape(text), self.s["hwhite"])]], colWidths=[width], hAlign="LEFT")
            tb.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), t.accent),
                                    ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                                    ("LEFTPADDING", (0, 0), (-1, -1), 6)]))
            self.add(tb, Spacer(1, 7))
        elif t.heading == "rule":
            self.add(Paragraph(escape(text), self.s["h"]),
                     HRFlowable(width="100%", thickness=1.4, color=t.accent, spaceBefore=0, spaceAfter=1),
                     HRFlowable(width="100%", thickness=0.4, color=t.accent, spaceBefore=0, spaceAfter=7))
        else:
            tb = Table([[Paragraph(escape(text), ParagraphStyle("hb", parent=self.s["h"], textColor=colors.black,
                                                                spaceBefore=0, spaceAfter=0))]],
                       colWidths=[width], hAlign="LEFT")
            tb.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.9, t.accent),
                                    ("BACKGROUND", (0, 0), (-1, -1), t.light),
                                    ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                                    ("LEFTPADDING", (0, 0), (-1, -1), 5)]))
            self.add(tb, Spacer(1, 7))

    def page_of(self, heading: str) -> str:
        p = self.pages.get(heading)
        return str(p) if p else "-"

    def table(self, rows: list[list], widths: list[float], header: bool = True, small: bool = False,
              groups: tuple[int, ...] = (), bold_col0: bool = False, zebra: bool = False,
              align_right: tuple[int, ...] = (), center: tuple[int, ...] = ()) -> Table:
        base, bold, head = ("cells", "cellsb", "cellsh") if small else ("cell", "cellb", "cellh")
        data = []
        for i, row in enumerate(rows):
            out = []
            for j, c in enumerate(row):
                if isinstance(c, Flowable):
                    out.append(c)
                    continue
                if header and i == 0:
                    st = head
                elif i in groups or (bold_col0 and j == 0):
                    st = bold
                else:
                    st = base
                style = self.s[st]
                if j in center and not (i in groups):
                    style = ParagraphStyle(f"{st}c", parent=style, alignment=1)
                out.append(Paragraph(escape(str(c)), style))
            data.append(out)
        tb = Table(data, colWidths=widths, repeatRows=1 if header else 0, hAlign="LEFT")
        cmds = [("GRID", (0, 0), (-1, -1), 0.4, self.t.grid), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 3.5), ("RIGHTPADDING", (0, 0), (-1, -1), 3.5),
                ("TOPPADDING", (0, 0), (-1, -1), 2.2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.8)]
        if header:
            cmds.append(("BACKGROUND", (0, 0), (-1, 0), self.t.accent))
        for g in groups:
            cmds += [("SPAN", (0, g), (-1, g)), ("BACKGROUND", (0, g), (-1, g), self.t.light)]
        if zebra:
            for i in range(1 if header else 0, len(rows)):
                if i % 2 == 0 and i not in groups:
                    cmds.append(("BACKGROUND", (0, i), (-1, i), colors.Color(0.965, 0.965, 0.965)))
        tb.setStyle(TableStyle(cmds))
        return tb


class Elevation(Flowable):
    """Front elevation sketch (not to scale) with notes and a title block."""

    def __init__(self, t: Theme, w: float, h: float, groups: list[tuple[str, list[tuple[str, float, list]]]],
                 height: float, plenum: float, unit: str, notes: list[str], title_rows: list[tuple[str, str]],
                 plenum_label: str = ""):
        super().__init__()
        self.t, self.w, self.h = t, w, h
        self.groups, self.height, self.plenum, self.unit = groups, height, plenum, unit
        self.notes, self.title_rows, self.plenum_label = notes, title_rows, plenum_label

    def wrap(self, aw, ah):
        return self.w, self.h

    def fmt(self, v: float) -> str:
        return f'{v:g}"' if self.unit == "in" else f"{v:g}"

    def draw(self):
        c, t = self.canv, self.t
        c.saveState()
        c.setStrokeColor(colors.black)
        c.setLineWidth(0.9)
        c.rect(0, 0, self.w, self.h)
        # title block (bottom right)
        tbw, rowh = 3.5 * inch, 0.235 * inch
        tbh = rowh * len(self.title_rows)
        x0 = self.w - tbw
        c.rect(x0, 0, tbw, tbh)
        for i, (lab, val) in enumerate(self.title_rows):
            y = tbh - (i + 1) * rowh
            if i:
                c.setLineWidth(0.4)
                c.line(x0, y + rowh, self.w, y + rowh)
            c.setFont(t.font, 4.8)
            c.drawString(x0 + 3, y + rowh - 6, lab.upper())
            c.setFont(t.bold, 8.2 if i == 0 else 6.8)
            c.drawString(x0 + 3, y + 2.6, val)
        # notes (bottom left)
        c.setFont(t.bold, 6.8)
        c.drawString(8, tbh - 9, "NOTES:")
        c.setFont(t.font, 6.2)
        y = tbh - 18
        for i, n in enumerate(self.notes, 1):
            c.drawString(8, y, f"{i}. {n}")
            y -= 8.2
        # elevation area
        gap = 0.45 * inch
        area_x0, area_y0 = 0.55 * inch, tbh + 0.62 * inch
        area_w = self.w - 1.1 * inch
        area_h = self.h - area_y0 - 0.32 * inch
        total_w = sum(sum(s[1] for s in secs) for _, secs in self.groups)
        total_h = self.height + self.plenum
        sc = min((area_w - gap * (len(self.groups) - 1)) / total_w, area_h / (total_h * 1.04))
        x = area_x0 + (area_w - total_w * sc - gap * (len(self.groups) - 1)) / 2
        gy = area_y0
        for gi, (glabel, secs) in enumerate(self.groups):
            gx0 = x
            for no, width, cells in secs:
                sw, sh = width * sc, self.height * sc
                c.setLineWidth(1.0)
                c.rect(x, gy, sw, sh)
                yt = gy + sh
                for frac, label in cells:
                    ch = sh * frac
                    c.setLineWidth(0.45)
                    c.rect(x + 2.2, yt - ch + 2.2, sw - 4.4, ch - 4.4)
                    lines = label.split("\n")
                    fs = 5.3 if sw > 60 else 4.6
                    c.setFont(t.font, fs)
                    cy = yt - ch / 2 + (len(lines) - 1) * fs * 0.6 - fs * 0.3
                    for ln in lines:
                        c.drawCentredString(x + sw / 2, cy, ln)
                        cy -= fs * 1.2
                    yt -= ch
                c.setFont(t.bold, 6.2)
                c.drawCentredString(x + sw / 2, gy - 9, no)
                c.setFont(t.font, 5.8)
                c.drawCentredString(x + sw / 2, gy - 17, self.fmt(width))
                x += sw
            gw = x - gx0
            if self.plenum:
                ph = self.plenum * sc
                c.setLineWidth(0.7)
                c.setDash(3, 2)
                c.rect(gx0, gy + self.height * sc, gw, ph)
                c.setDash()
                c.setFont(t.font, 5.6)
                c.drawCentredString(gx0 + gw / 2, gy + self.height * sc + ph / 2 - 2, self.plenum_label)
            yd = gy - 27
            c.setLineWidth(0.5)
            c.line(gx0, yd, gx0 + gw, yd)
            c.line(gx0, yd - 3, gx0, yd + 3)
            c.line(gx0 + gw, yd - 3, gx0 + gw, yd + 3)
            c.setFont(t.font, 6.2)
            wsum = sum(s[1] for s in secs)
            c.drawCentredString(gx0 + gw / 2, yd - 8, f"{self.fmt(wsum)} OVERALL")
            c.setFont(t.bold, 7.2)
            c.drawCentredString(gx0 + gw / 2, gy + (self.height + self.plenum) * sc + 6, glabel)
            if gi == 0:
                xh = gx0 - 12
                c.line(xh, gy, xh, gy + self.height * sc)
                c.line(xh - 3, gy, xh + 3, gy)
                c.line(xh - 3, gy + self.height * sc, xh + 3, gy + self.height * sc)
                c.saveState()
                c.translate(xh - 4, gy + self.height * sc / 2)
                c.rotate(90)
                c.setFont(t.font, 6.2)
                c.drawCentredString(0, 0, self.fmt(self.height))
                c.restoreState()
            x += gap
        c.restoreState()


def build_pdf(path: Path, theme: Theme, story: list, meta: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = BaseDocTemplate(str(path), pagesize=letter, title=meta["title"], author=meta["author"],
                          subject=meta["subject"], creator=meta["author"], **PORTRAIT_MARGINS)

    def on_page(canv, d):
        w, h = canv._pagesize
        canv.saveState()
        theme.deco(canv, w, h)
        canv.restoreState()

    lw, lh = landscape(letter)
    frames_p = [Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="fp")]
    frames_l = [Frame(0.5 * inch, 0.7 * inch, lw - 1.0 * inch, lh - 1.6 * inch, id="fl")]
    doc.addPageTemplates([PageTemplate(id="portrait", frames=frames_p, onPage=on_page, pagesize=letter),
                          PageTemplate(id="landscape", frames=frames_l, onPage=on_page, pagesize=(lw, lh))])
    doc.build(story, canvasmaker=numbered_canvas(theme))


def header_footer(left_top: str, right_top: str, left_bottom: str, page_fmt: str, t: Theme,
                  center_top: str = "", double_rule: bool = False, boxed: bool = False):
    """Return (deco, pageno) callables for a vendor's running header and footer."""

    def deco(c, w, h):
        m = 0.75 * inch if w < h else 0.5 * inch
        ytxt = h - 0.55 * inch
        if boxed:
            c.setStrokeColor(t.accent)
            c.setLineWidth(0.8)
            c.rect(m, h - 0.72 * inch, w - 2 * m, 0.36 * inch)
            ytxt = h - 0.58 * inch
        c.setFillColor(t.accent)
        c.setFont(t.bold, 9)
        c.drawString(m + (4 if boxed else 0), ytxt, left_top)
        c.setFillColor(colors.black)
        c.setFont(t.font, 7.5)
        c.drawRightString(w - m - (4 if boxed else 0), ytxt, right_top)
        if center_top:
            c.setFont(t.bold, 7.5)
            c.drawCentredString(w / 2, ytxt, center_top)
        if not boxed:
            c.setStrokeColor(t.accent)
            c.setLineWidth(1.2)
            c.line(m, h - 0.63 * inch, w - m, h - 0.63 * inch)
            if double_rule:
                c.setLineWidth(0.4)
                c.line(m, h - 0.67 * inch, w - m, h - 0.67 * inch)
        c.setStrokeColor(colors.grey)
        c.setLineWidth(0.4)
        c.line(m, 0.6 * inch, w - m, 0.6 * inch)
        c.setFillColor(colors.Color(0.25, 0.25, 0.25))
        c.setFont(t.font, 6.8)
        c.drawString(m, 0.45 * inch, left_bottom)

    def pageno(c, w, h, page, total):
        m = 0.75 * inch if w < h else 0.5 * inch
        c.saveState()
        c.setFillColor(colors.Color(0.25, 0.25, 0.25))
        c.setFont(t.font, 6.8)
        c.drawRightString(w - m, 0.45 * inch, page_fmt.format(page=page, total=total))
        c.restoreState()

    return deco, pageno


def stamp_boxes(d: Doc, left_title: str, right_title: str, codes: list[str]) -> Table:
    s = d.s
    left = [Paragraph(escape(left_title), s["cellb"]), Spacer(1, 4),
            Paragraph("Reviewed for general conformance with the contract documents and forwarded.", s["cells"]),
            Spacer(1, 26), Paragraph("By: ______________________&nbsp;&nbsp;&nbsp;Date: ____________", s["cells"])]
    right = [Paragraph(escape(right_title), s["cellb"]), Spacer(1, 4)]
    right += [Paragraph(f"[&nbsp;&nbsp;&nbsp;]&nbsp;&nbsp;{escape(cd)}", s["cells"]) for cd in codes]
    right += [Spacer(1, 6), Paragraph("By: ______________________&nbsp;&nbsp;&nbsp;Date: ____________", s["cells"])]
    tb = Table([[left, right]], colWidths=[FRAME_W / 2, FRAME_W / 2], rowHeights=[1.45 * inch], hAlign="LEFT")
    tb.setStyle(TableStyle([("BOX", (0, 0), (0, 0), 0.8, colors.black), ("BOX", (1, 0), (1, 0), 0.8, colors.black),
                            ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 6),
                            ("TOPPADDING", (0, 0), (-1, -1), 5)]))
    return tb


REVIEW_CODES = ["Approved", "Approved as Noted", "Revise and Resubmit", "Rejected"]


# --------------------------------------------------------------------------------------------
# 2. Shared project data (one-line content both bidders priced)
# --------------------------------------------------------------------------------------------

ALPHA = MANIFEST["packages"]["alpha"]
BETA = MANIFEST["packages"]["beta"]


def plain(name: str) -> str:
    return name.replace(" (fictional)", "")


# Alpha lineup (SWGR-1A and SWGR-1B are identical): (designation, section/cell, frame A, sensor/plug A,
# load SWGR-1A, load SWGR-1B); "" designation = fully equipped space.
ALPHA_BREAKERS = [
    ("M1", "101", 4000, 4000, "Main 1 - Source 1", "Main 1 - Source 1"),
    ("F1", "102A", 1600, 1600, "DH1 UPS Input 1", "DH2 UPS Input 1"),
    ("F2", "102B", 1600, 1600, "DH1 Mechanical Panel 1", "DH2 Mechanical Panel 1"),
    ("F3", "102C", 800, 800, "DH1 CRAH Panel 1", "DH2 CRAH Panel 1"),
    ("F4", "102D", 800, 600, "DH1 House Panel 1", "DH2 House Panel 1"),
    ("F5", "103A", 800, 800, "Load Bank Cabinet 1", "Load Bank Cabinet 1"),
    ("F6", "103B", 800, 400, "DH1 Lighting Panel", "DH2 Lighting Panel"),
    ("", "103C", 800, 0, "Space", "Space"),
    ("", "103D", 800, 0, "Space", "Space"),
    ("T", "104", 4000, 4000, "Tie", "Tie"),
    ("F7", "105A", 1600, 1600, "DH1 UPS Input 2", "DH2 UPS Input 2"),
    ("F8", "105B", 1600, 1600, "DH1 Mechanical Panel 2", "DH2 Mechanical Panel 2"),
    ("F9", "105C", 800, 800, "DH1 CRAH Panel 2", "DH2 CRAH Panel 2"),
    ("F10", "105D", 800, 600, "DH1 House Panel 2", "DH2 House Panel 2"),
    ("F11", "106A", 800, 800, "Load Bank Cabinet 2", "Load Bank Cabinet 2"),
    ("F12", "106B", 800, 400, "Spare", "Spare"),
    ("", "106C", 800, 0, "Space", "Space"),
    ("", "106D", 800, 0, "Space", "Space"),
    ("M2", "107", 4000, 4000, "Main 2 - Source 2", "Main 2 - Source 2"),
]


def alpha_sections(prefix: str, aux: str) -> list[tuple[str, float, list]]:
    """Seven-section main-tie-main lineup for the elevation drawing."""
    by_cell = {b[1]: b for b in ALPHA_BREAKERS}

    def cell(code: str) -> str:
        des, _, frame, plug, _, _ = by_cell[code]
        if not des:
            return f"SPACE\n{frame}AF\n(EQUIPPED)"
        return f"{des}\n{prefix}-{frame // 100:02d}\n{frame}AF / {plug}A"

    def big(code: str, title: str) -> list:
        des, _, frame, plug, _, _ = by_cell[code]
        return [(0.3, aux), (0.7, f"{des}\n{title}\n{prefix}-{frame // 100:02d}\n{frame}AF / {plug}A\nDRAWOUT EO")]

    return [("101", 44, big("101", "MAIN 1")),
            ("102", 30, [(0.25, cell(c)) for c in ("102A", "102B", "102C", "102D")]),
            ("103", 30, [(0.25, cell(c)) for c in ("103A", "103B", "103C", "103D")]),
            ("104", 44, [(0.3, "AUXILIARY\nRELAY / CONTROL"), (0.7, f"T\nTIE\n{prefix}-40\n4000AF / 4000A\nDRAWOUT EO")]),
            ("105", 30, [(0.25, cell(c)) for c in ("105A", "105B", "105C", "105D")]),
            ("106", 30, [(0.25, cell(c)) for c in ("106A", "106B", "106C", "106D")]),
            ("107", 44, big("107", "MAIN 2"))]


# Beta feeders: (switchboard, designation, frame A, trip A, load); "" designation = space.
BETA_FEEDERS = {
    "SWBD-1": [("Q1", 800, 800, "UPS-1 Input"), ("Q2", 800, 800, "UPS-2 Input"), ("Q3", 800, 600, "Mech Panel MP-1"),
               ("Q4", 400, 400, "CRAH Panel CP-1"), ("Q5", 400, 400, "CRAH Panel CP-2"),
               ("Q6", 250, 225, "Lighting Panel LP-1"), ("Q7", 250, 225, "House Panel HP-1"),
               ("Q8", 250, 150, "BMS / Security Panel"), ("Q9", 250, 150, "Office Panel OP-1"),
               ("Q10", 250, 100, "Spare"), ("", 250, 0, "Space"), ("", 250, 0, "Space")],
    "SWBD-2": [("Q1", 800, 800, "UPS-3 Input"), ("Q2", 800, 600, "Mech Panel MP-2"),
               ("Q3", 400, 400, "CRAH Panel CP-3"), ("Q4", 400, 400, "CRAH Panel CP-4"),
               ("Q5", 250, 225, "House Panel HP-2"), ("Q6", 250, 125, "Load Bank Connection"),
               ("Q7", 250, 125, "Spare"), ("Q8", 250, 100, "Spare"), ("", 250, 0, "Space"), ("", 250, 0, "Space")],
}
BETA_MAINS = {"SWBD-1": 3000, "SWBD-2": 2000}


def beta_sections(swbd: str, widths: tuple[float, float, float], main_label: str, mccb: str) -> list:
    feeders = BETA_FEEDERS[swbd]
    big = [f for f in feeders if f[1] >= 800]
    small = [f for f in feeders if f[1] < 800]

    def lab(f):
        des, frame, trip, load = f
        return f"SPACE {frame}AF" if not des else f"{des} {mccb}-{frame}\n{frame}AF/{trip}AT\n{load.upper()}"

    sec2 = [(1 / len(big), lab(f)) for f in big]
    sec3 = [(1 / len(small), lab(f)) for f in small]
    main = BETA_MAINS[swbd]
    return [("1", widths[0], [(0.28, "MULTIFUNCTION METER\nCONTROL / CT COMPARTMENT"),
                              (0.72, f"MAIN\n{main_label}\n{main}AF / {main}AT\nDRAWOUT EO")]),
            ("2", widths[1], sec2), ("3", widths[2], sec3)]


# --------------------------------------------------------------------------------------------
# 3. Submittal A - Ridgeline Power Systems (compliant except O&M deferred)
# --------------------------------------------------------------------------------------------

def theme_A() -> Theme:
    t = Theme("Helvetica", "Helvetica-Bold", "Helvetica-Oblique", 9.0, colors.HexColor("#1F4E79"),
              colors.HexColor("#DCE6F1"), colors.HexColor("#7F8FA6"), "bar")
    t.deco, t.pageno = header_footer("RIDGELINE POWER SYSTEMS", "Submittal 26 23 00-001 Rev 0  |  SWGR-1A / SWGR-1B",
                                     "Project Alpha - Data Hall 1 & 2  |  Bid Package BP-26-01  |  Ridgeline Job RPS-26-1187",
                                     "Page {page} of {total}", t)
    return t


def compose_A(d: Doc) -> None:
    toc = [("Submittal transmittal", "1. SUBMITTAL TRANSMITTAL"),
           ("Equipment summary and ratings", "2. EQUIPMENT SUMMARY AND RATINGS"),
           ("Lineup arrangement and bill of material", "3. LINEUP ARRANGEMENT AND BILL OF MATERIAL"),
           ("Circuit breaker and trip unit schedule", "4. CIRCUIT BREAKER AND TRIP UNIT SCHEDULE"),
           ("Construction features", "5. CONSTRUCTION FEATURES"),
           ("Protection, metering and accessories", "6. PROTECTION, METERING AND ACCESSORIES"),
           ("Quality, certifications and testing", "7. QUALITY, CERTIFICATIONS AND TESTING"),
           ("Spare parts, warranty and documentation", "8. SPARE PARTS, WARRANTY AND DOCUMENTATION"),
           ("General notes", "9. GENERAL NOTES"),
           ("Drawing RPS-26-1187-E01, front elevation", "10. DRAWING RPS-26-1187-E01 - FRONT ELEVATION")]

    # ---- page 1: transmittal
    d.add(d.P("RIDGELINE POWER SYSTEMS", "title"),
          d.P("Low-Voltage Switchgear and Power Distribution Equipment", "small"),
          d.P("2750 Quarry Bend Road, Grove City, Ohio 43123  |  (614) 555-0148  |  www.ridgelinepower.example", "small"),
          HRFlowable(width="100%", thickness=2, color=d.t.accent, spaceBefore=4, spaceAfter=8))
    d.heading(toc[0][1], page_break=False)
    L = d.L
    rows = [[L("Submittal No."), "26 23 00-001 Rev 0", L("Date"), "December 1, 2026"],
            [L("Project"), "Project Alpha - Data Hall 1 & 2", L("Ridgeline Job No."), "RPS-26-1187"],
            [L("Owner"), plain(ALPHA["owner"]), L("Bid Package"), "BP-26-01 - 480 V Low-Voltage Switchgear"],
            [L("Submitted To"), f"{plain(ALPHA['general_contractor'])} (General Contractor)", L("Specification"),
             "Section 26 23 00 - Low-Voltage Switchgear (issued for bid 2026-11-02)"],
            [L("Equipment Tags"), "SWGR-1A (Data Hall 1), SWGR-1B (Data Hall 2)", L("Submittal Type"),
             "SD-02 Shop Drawings; SD-03 Product Data"],
            [L("Product"), "Ridgeline RLV-4000 Series low-voltage metal-enclosed drawout switchgear", L("Purpose"),
             "Pre-award technical review and approval"]]
    tb = d.table(rows, [1.05 * inch, 2.45 * inch, 1.05 * inch, 2.45 * inch], header=False)
    tb.setStyle(TableStyle([("BACKGROUND", (0, 0), (0, -1), d.t.light), ("BACKGROUND", (2, 0), (2, -1), d.t.light)]))
    d.add(tb, Spacer(1, 8))
    d.add(d.P("Contents", "h2"))
    d.add(d.table([["No.", "Description", "Page"]] +
                  [[str(i), lab, d.page_of(head)] for i, (lab, head) in enumerate(toc, 1)],
                  [0.45 * inch, 5.75 * inch, 0.8 * inch], center=(0, 2)), Spacer(1, 8))
    d.para("Ridgeline Power Systems submits the following product data and shop drawings for the referenced "
           "equipment for review. Separate files transmitted under this submittal number: time-current curves "
           "(RPS-26-1187-TCC), design test reports and UL certification (RPS-26-1187-DT01 to DT03) and the floor plan "
           "and conduit entry drawing (RPS-26-1187-E02).", "small")
    d.add(Spacer(1, 4), stamp_boxes(d, "CONTRACTOR'S REVIEW - STONEBRIDGE BUILDERS", "ENGINEER'S REVIEW",
                                    REVIEW_CODES), Spacer(1, 8))
    d.para("Submitted by: Dana Whitfield, P.E., Application Engineering Manager, Ridgeline Power Systems  |  "
           "dwhitfield@ridgelinepower.example  |  (614) 555-0148", "small")

    # ---- page 2: ratings
    d.heading(toc[1][1])
    d.para("This submittal covers two (2) identical double-ended (main-tie-main) Ridgeline RLV-4000 Series "
           "low-voltage metal-enclosed drawout switchgear lineups: SWGR-1A serving Data Hall 1 and SWGR-1B serving "
           "Data Hall 2. The ratings below apply to both lineups.")
    rr = [["Parameter", "Rating / Description"],
          ["Equipment", "Low-voltage metal-enclosed power circuit breaker switchgear, double-ended (main-tie-main), "
                        "seven (7) vertical sections per lineup"],
          ["Applicable standards", d.E("standards", "IEEE C37.20.1, IEEE C37.13, IEEE C37.20.7, UL 1558, UL 1066, "
                                                    "CSA C22.2 No. 31, NFPA 70")],
          ["System voltage", d.E("voltage", "480Y/277 VAC, 3-phase, 4-wire, 60 Hz")],
          ["Maximum rated voltage", "635 VAC"],
          d.R("main_bus", ["Main bus continuous rating", "4000 A"]),
          ["Main bus material", d.E("bus_material", "Copper, silver-plated at all bolted joints and contact surfaces")],
          ["Phase bus", "Uninsulated"],
          ["Neutral bus", d.E("neutral", "4000 A copper neutral, 100 percent rated")],
          ["Ground bus", d.E("ground_bus", "Copper, 1/4 in. x 2 in., full length of lineup, bolted to each "
                                           "vertical section")],
          ["Short-circuit current rating", d.E("sccr", "65,000 A rms symmetrical at 480 VAC")],
          ["Bus bracing", d.E("bracing", "Braced for 65,000 A rms symmetrical")],
          ["Bus short-time withstand", d.E("withstand", "65,000 A rms symmetrical, 30 cycles, tested per "
                                                        "IEEE C37.20.1, CSA C22.2 No. 31 and UL 1558")],
          ["Listing and labels", d.E("ul_se", "UL 1558 listed and labeled; suitable for use as service entrance "
                                              "equipment, service entrance label furnished")],
          ["Enclosure", d.E("enclosure", "Indoor, NEMA ICS 6 Type 1")],
          ["Arc resistance", d.E("arc_type", "Arc-resistant Type 2B, tested in accordance with IEEE C37.20.7 "
                                             "(65 kA, 0.5 s)")],
          ["Circuit breakers", "Ridgeline RPB drawout low-voltage power circuit breakers, 120 VAC electrically "
                               "operated"],
          ["Control power", "120 VAC from two internal 5 kVA control power transformers with automatic throwover"],
          ["Finish", d.E("paint", "ANSI 61 light gray (ASTM D1535 Munsell 8.3G 6.10/0.54) polyester powder over "
                                  "zinc-phosphate rust-inhibiting pretreatment")],
          ["Approximate dimensions (each lineup)", "252 in. W x 96 in. H (108 in. including arc plenum) x 90 in. D"],
          ["Approximate weight (each lineup)", "24,800 lb"],
          ["Shipping splits (each lineup)", "Four (4)"]]
    d.add(d.table(rr, [2.2 * inch, 4.8 * inch], bold_col0=True, zebra=True))

    # ---- page 3: arrangement and BOM
    d.heading(toc[2][1])
    d.para("SWGR-1A and SWGR-1B are identical. Each lineup consists of seven (7) vertical sections arranged as shown "
           "on drawing RPS-26-1187-E01, listed left to right as viewed from the front.")
    arr = [["Section", "Width", "Compartments (top to bottom)"],
           ["101", "44 in.", "Auxiliary compartment (RMQ-700 meter, RPR-410 relay, VTs, CPT-1); M1 main breaker, "
                             "RPB-40 4000AF"],
           ["102", "30 in.", "F1, F2 (RPB-16 1600AF); F3, F4 (RPB-08 800AF)"],
           ["103", "30 in.", "F5, F6 (RPB-08 800AF); two spaces, fully equipped for RPB-08"],
           ["104", "44 in.", "Auxiliary compartment (RPR-410 relay); T tie breaker, RPB-40 4000AF"],
           ["105", "30 in.", "F7, F8 (RPB-16 1600AF); F9, F10 (RPB-08 800AF)"],
           ["106", "30 in.", "F11, F12 (RPB-08 800AF); two spaces, fully equipped for RPB-08"],
           ["107", "44 in.", "Auxiliary compartment (RMQ-700 meter, RPR-410 relay, VTs, CPT-2); M2 main breaker, "
                             "RPB-40 4000AF"]]
    d.add(d.table(arr, [0.7 * inch, 0.7 * inch, 5.6 * inch], center=(0, 1)), Spacer(1, 10))
    d.add(d.P("Bill of material", "h2"))
    bom = [["Item", "Description", "Qty per lineup", "Total"],
           ["1", "RLV-4000 vertical section, 44 in. wide (main and tie)", "3", "6"],
           ["2", "RLV-4000 vertical section, 30 in. wide (distribution)", "4", "8"],
           ["3", "RPB-40 power circuit breaker, 4000AF, drawout, electrically operated", "3", "6"],
           ["4", "RPB-16 power circuit breaker, 1600AF, drawout, electrically operated", "4", "8"],
           ["5", "RPB-08 power circuit breaker, 800AF, drawout, electrically operated", "8", "16"],
           ["6", "Space, fully equipped for future RPB-08 breaker", "4", "8"],
           ["7", "RidgeGuard 9 electronic trip unit (LSIG, ZSI, ERMS, Modbus)", "15", "30"],
           ["8", "RMQ-700 digital multi-function meter", "2", "4"],
           ["9", "RPR-410 multifunction protective relay (mains and tie)", "3", "6"],
           ["10", "IRW-4 infrared viewing window, 4 in.", "14", "28"],
           ["11", "Arc plenum with arc exhaust duct connection flange", "1", "2"],
           ["12", "Space heater, 250 W, 120 V, with thermostat and humidistat", "7", "14"],
           ["13", "Control power transformer, 5 kVA, 480-120 V, fused", "2", "4"],
           ["14", "RRD-2 portable remote racking device", "1", "2"],
           ["15", "Overhead breaker lifting device, rail-mounted", "1", "2"],
           ["16", "Mimic bus, front of lineup", "1", "2"],
           ["17", "Service entrance available fault current label", "1", "2"]]
    d.add(d.table(bom, [0.45 * inch, 4.75 * inch, 1.0 * inch, 0.8 * inch], center=(0, 2, 3), zebra=True))

    # ---- page 4: breaker schedule
    d.heading(toc[3][1])
    hdr = ["Desig.", "Cell", "Frame", "Sensor / Plug", "Trip", "Interrupting @ 480 V", "SWGR-1A Load",
           "SWGR-1B Load"]
    rows = [hdr]
    for des, cellno, frame, plug, l1, l2 in ALPHA_BREAKERS:
        if des:
            rows.append([des, cellno, f"{frame}AF", f"{frame} / {plug} A", "LSIG", "65 kA", l1, l2])
        else:
            rows.append(["-", cellno, f"{frame}AF", "-", "-", "-", "Space (fully equipped)", "Space (fully equipped)"])
    d.add(d.table(rows, [0.5 * inch, 0.45 * inch, 0.6 * inch, 0.85 * inch, 0.4 * inch, 0.8 * inch, 1.7 * inch,
                         1.7 * inch], small=True, center=(0, 1, 2, 3, 4, 5), zebra=True), Spacer(1, 8))
    d.add(d.P("Schedule notes", "h2"))
    d.numbered([
        "All breakers: Ridgeline RPB low-voltage power circuit breakers per IEEE C37.13, "
        + d.E("ul1066", "listed to UL 1066") + "; drawout, unfused, 120 VAC electrically operated with motor-charged "
        "two-step stored-energy closing mechanism, shunt trip, 4a/4b auxiliary switches and bell alarm contact.",
        "Interrupting rating of all frames: " + d.E("aic", "65 kA rms symmetrical at 480 V") + ".",
        "Trip units: " + d.E("trip_units", "RidgeGuard 9 true-rms microprocessor-based trip units with three phase "
                                           "current sensors rated equal to the breaker frame") + ", plus neutral sensor; "
        + d.E("lsig", "adjustable long-time, short-time, instantaneous and ground fault (LSIG) settings on mains, "
                      "tie and all feeders") + "; " + d.E("residual", "residual ground fault sensing")
        + "; digital display of phase and ground current; cause-of-trip indication.",
        "Trip unit communication: " + d.E("trip_comm", "Modbus RTU over a twisted-pair network for remote "
                                                       "monitoring and control") + ".",
        "Settings shown are sensor and rating plug sizes only. Final pickup and delay settings per the Engineer's "
        "coordination study (Required Settings submittal).",
        "Spaces include cell, racking mechanism, primary and secondary disconnects and shutters for a future RPB-08 "
        "breaker."])

    # ---- page 5: construction
    d.heading(toc[4][1])
    d.bullets([
        d.E("aligned", "Vertical sections bolted together to form a rigid, free-standing assembly, front and rear "
                       "aligned") + ". All circuit breakers are front accessible with rear load (cable) connections.",
        "Compartmentalized construction: " + d.E("compartments", "vertical insulating barriers between the breaker "
                                                                 "compartment, the main bus compartment and the rear "
                                                                 "cable compartment, with full front-to-rear vertical "
                                                                 "insulating barriers between adjacent sections") + ".",
        "Insulating barriers: " + d.E("barriers", "NEMA LI 1 Type GPO-3 glass polyester, 0.25 in. (6.35 mm) minimum "
                                                  "thickness") + ", with moisture-resistant coating applied to all "
        "rough-cut edges.",
        "Bus: copper with silver-plated contact surfaces, uninsulated phase bus. Bus joints are made with hardened "
        "steel (SAE Grade 5) bolts and conical spring washers. " + d.E("through_bus", "Main (through) bus rated at "
                                                                                      "the full 4000 A ampacity of the "
                                                                                      "main throughout the lineup")
        + "; no tapered bus.",
        d.E("main_device", "Main sections (101, 107): one 4000AF drawout air power circuit breaker each") + ", with "
        "an auxiliary compartment above for metering, relaying and control power. Tie section (104): one 4000AF "
        "drawout air power circuit breaker.",
        d.E("feeder_device", "Distribution sections (102, 103, 105, 106): 1600AF and 800AF drawout air power circuit "
                             "breakers") + ", four high, as scheduled in Section 4.",
        "Enclosure: bolted construction with removable bolt-on side covers and hinged rear covers; front and rear "
        "doors with padlockable vault handles and three-point catch. Base channels provided; no part of the "
        "enclosure within 3 in. of the pad is unpainted.",
        "Arc resistance: Type 2B construction per IEEE C37.20.7, including the low-voltage instrument compartments. "
        + d.E("arc_plenum", "Arc plenum manufactured by Ridgeline and tested with the RLV-4000 lineup per IEEE "
                            "C37.20.7") + "; top-mounted, with arc exhaust duct connection at the end of the lineup. "
        "Duct route and exhaust termination to be coordinated by the contractor.",
        "Infrared viewing windows: " + d.E("ir", "Ridgeline IRW-4 windows with solid infrared-transmitting viewports "
                                                 "and permanently attached hinged metallic covers, located to allow "
                                                 "viewing of all cable and bus termination locations without opening "
                                                 "doors or covers") + ". " + d.E("ir_ul", "IRW-4 windows are UL "
                                                                                          "recognized components")
        + " and maintain the NEMA 250 Type 1 rating of the enclosure.",
        d.E("mimic", "Mimic bus on the front of the equipment showing the main bus, tie and breaker positions of the "
                     "lineup") + ".",
        "Space heaters: " + d.E("heaters", "one 250 W, 120 V heater in each vertical section, controlled by a "
                                           "thermostat and humidistat located in the section") + "; supplied from the "
        "internal control power transformer, with terminals for an external temporary source during storage.",
        "Control wiring: type SIS, 14 AWG minimum, marked at each end with origin zone / wire name / destination "
        "zone by a cured-ink process; plug-in terminal blocks at shipping splits; short-circuiting terminal blocks "
        "for all current transformer circuits.",
        "Indicating lights: LED, 22.5 mm, heavy duty, metal bezel, 120 VAC, push-to-test.",
        "Nameplates: engraved melamine, white with black core, 0.125 in. thick, attached with two screws."])

    # ---- page 6: protection, metering, accessories
    d.heading(toc[5][1])
    d.add(d.P("Drawout breakers", "h2"))
    d.bullets([
        d.E("positions", "Four-position drawout operation (Connected, Test, Disconnected, Withdrawn) with each "
                         "position identified by an indicator on the breaker front panel") + ": Connected - red, "
        "Test - yellow, Disconnected - blue; no indicator in the Withdrawn position.",
        d.E("shutters", "Automatic, padlockable safety shutters cover the primary stabs when the breaker is withdrawn "
                        "from its cubicle") + ".",
        "Racking: " + d.E("remote_racking", "Ridgeline RRD-2 portable remote racking device with 30 ft (9.1 m) "
                                            "pendant cable") + ", one per lineup."])
    d.add(d.P("Arc mitigation", "h2"))
    d.bullets([
        d.E("zsi", "Zone selective interlocking (short-time and ground fault), wired between feeder, tie and main "
                   "breaker trip units") + ".",
        "Energy-reducing maintenance switch (ERMS): " + d.E("erms", "OFF-ON selector switch on each main, tie and "
                                                                    "feeder breaker compartment door") + ", lockable "
        "in the ON position, with blue indicating light; ERMS curve operates at 25 to 30 ms and ERMS status is "
        "reported over the communication network."])
    d.add(d.P("Protective relays and metering", "h2"))
    d.bullets([
        "Protective relays: " + d.E("relay", "Ridgeline RPR-410 multifunction relay on each main and the tie with "
                                             "Modbus TCP communication") + "; 51P/51N/51G, 27/59 and 81U/81O "
        "elements; self-checking diagnostics; test switch for each function.",
        "Metering: " + d.E("meter", "Ridgeline RMQ-700 digital multi-function meter on each main circuit breaker (M1 "
                                    "and M2) of each lineup") + "; true rms, 0.2 percent accuracy class, sealed case, "
        "surge withstand per IEEE C37.90.1; 5 A CT inputs and direct voltage inputs to 600 V.",
        "Meter communication: " + d.E("meter_comm", "Modbus RTU via RS-485 serial port and Modbus TCP via "
                                                    "Ethernet") + ".",
        "Meter functions: voltage, current, power, energy, demand and power factor; " + d.E(
            "thd", "THD measurement and display to the 63rd harmonic") + "; two Form C alarm relays and a Form C KYZ "
        "pulse output; 8 GB trend log; event waveform capture on all six channels."])
    d.add(d.P("Accessories (each lineup)", "h2"))
    d.bullets(["Overhead rail-mounted breaker lifting device and racking crank.",
               "Test jumper for electrically operated breakers in the Test position.",
               "Arc flash warning labels and service entrance available fault current label per the Engineer's "
               "studies."])

    # ---- page 7: quality and testing
    d.heading(toc[6][1])
    d.bullets([
        "Quality system: Ridgeline's " + d.E("iso", "Grove City, Ohio switchgear plant is ISO 9001:2015 certified")
        + " (certificate QMS-44817, valid through 2028-06-30).",
        "Experience: Ridgeline has designed and manufactured low-voltage metal-enclosed switchgear since 1994; "
        "the RLV-4000 Series has been in commercial production since 2017. Installation list available on request.",
        "Service: field service and technical support are available 24 hours a day, 7 days a week at "
        "(614) 555-0199.",
        "Design tests: design test reports for the RLV-4000 Series at the ratings offered (short-circuit current, "
        "short-time withstand, enclosure, dielectric, temperature rise and mechanical endurance per IEEE C37.20.1 "
        "and UL 1558) and the internal arcing test report per IEEE C37.20.7 (Type 2B, 65 kA, 0.5 s) are "
        "transmitted as files RPS-26-1187-DT01 to DT03.",
        "Production tests: 60 Hz dielectric, mechanical operation, electrical operation and control wiring, and "
        "ground fault sensing continuity and polarity tests per IEEE C37.20.1 and UL 1558 on each lineup; "
        + d.E("production_tests", "certified production test reports furnished for the actual equipment before "
                                  "shipment") + ".",
        "Factory witness testing: two (2) days for Owner representatives; test schedule and location submitted 30 "
        "calendar days before the test date, changes notified 15 calendar days in advance.",
        "Test instruments are calibrated at intervals not exceeding 12 months against standards traceable to NIST; "
        "dated calibration labels are applied to all test equipment."])

    # ---- page 8: spares, warranty, documentation
    d.heading(toc[7][1])
    d.add(d.P("Spare parts (Section 26 23 00, 1.6.3)", "h2"))
    d.add(d.table([["Item", "Quantity", "Description"],
                   ["1", "2 each", "Fuses of each type and size used (CPT, VT and control circuits)"],
                   ["2", "1 each", d.E("spares", "RidgeGuard 9 trip unit of each type and rating furnished")],
                   ["3", "1 per lineup", "Breaker lifting device and racking crank (2 sets total)"],
                   ["4", "10 each", "Indicating lamps of each type"]],
                  [0.45 * inch, 1.1 * inch, 5.45 * inch], center=(0, 1)), Spacer(1, 6))
    d.add(d.P("Warranty", "h2"))
    d.para("Ridgeline Power Systems warrants the switchgear assemblies, including all components and accessories "
           "furnished, against defects in materials and workmanship for "
           + d.E("warranty", "five (5) years from the date of substantial completion")
           + ". The warranty covers parts, labor and travel. Warranty service is provided from the Columbus, Ohio "
             "service center.")
    d.add(d.P("Documentation", "h2"))
    d.add(d.table([["Document", "Status"],
                   ["Shop drawings and product data (SD-02, SD-03)", "Included in this submittal"],
                   ["Time-current curves, main and largest feeder breaker (electronic)",
                    "Separate file RPS-26-1187-TCC"],
                   ["Design test reports and UL certification", "Separate files RPS-26-1187-DT01 to DT03"],
                   ["Production test reports", "Prior to shipment"],
                   ["Operation and maintenance data (SD-10)", d.E("om", "O&M manuals to be provided at time of "
                                                                        "shipment.")],
                   ["Record drawings", "At shipment"]],
                  [3.6 * inch, 3.4 * inch]))

    # ---- page 9: notes
    d.heading(toc[8][1])
    d.numbered([
        "Unloading, rigging and setting are by others (electrical contractor) per the RFQ.",
        "Breaker trip settings will be applied per the Engineer's coordination study (Required Settings submittal).",
        "Arc flash warning labels are furnished using the Engineer's study data.",
        "Bottom cable entry. Conduit stub-up area per drawing RPS-26-1187-E02.",
        "Field startup and NETA ATS acceptance testing support by Ridgeline field service as included in the bid.",
        "Shipping splits: four (4) per lineup; splits are bolted and re-wired in the field using plug-in terminal "
        "blocks.",
        "Lead time: 36 to 40 weeks after receipt of approved submittals.",
        "Equipment is suitable for installation at elevations up to 3,300 ft (1,000 m) and ambient temperatures up "
        "to 40 degrees C."])

    # ---- page 10: drawing
    d.add(NextPageTemplate("landscape"))
    d.heading(toc[9][1], width=LANDSCAPE_FRAME_W)
    d.add(Elevation(d.t, 9.95 * inch, 6.15 * inch,
                    [("SWGR-1A / SWGR-1B (IDENTICAL) - FRONT VIEW", alpha_sections("RPB", "METER RMQ-700\nRELAY RPR-410\nCPT"))],
                    height=96, plenum=12, unit="in",
                    notes=["Dimensions in inches. Not to scale.", "Arc plenum shown dashed; exhaust duct by contractor.",
                           "IR viewing windows on rear covers at each cable termination area.",
                           "Front and rear aligned; minimum rear working clearance per NFPA 70.",
                           "Breakers shown in connected position."],
                    title_rows=[("Company", "RIDGELINE POWER SYSTEMS"), ("Project", "Project Alpha - Data Hall 1 & 2"),
                                ("Title", "SWGR-1A / SWGR-1B FRONT ELEVATION"),
                                ("Drawing no.", "RPS-26-1187-E01    Rev 0"), ("Date", "2026-12-01    Scale: NTS"),
                                ("Drawn / checked", "K. Moreau / D. Whitfield")],
                    plenum_label="ARC PLENUM (12 in.)"))


# --------------------------------------------------------------------------------------------
# 4. Submittal C - Meridian Switchgear Co. (buried deviations)
# --------------------------------------------------------------------------------------------

def theme_C() -> Theme:
    t = Theme("Times-Roman", "Times-Bold", "Times-Italic", 9.3, colors.HexColor("#7A1F1F"),
              colors.HexColor("#F2E4E4"), colors.HexColor("#8C6D6D"), "rule")
    t.deco, t.pageno = header_footer("MERIDIAN SWITCHGEAR CO.", "Quote MSC-Q-264471  |  Sub. 26 23 00-001 Rev 0",
                                     "MLV-2 Series  |  Project Alpha - Data Hall 1 & 2  |  Issued 12/02/2026",
                                     "Page {page} of {total}", t, center_top="PRODUCT DATA SUBMITTAL",
                                     double_rule=True)
    return t


def compose_C(d: Doc) -> None:
    toc = [("Cover and contents", "SUBMITTAL COVER"),
           ("Technical data sheet", "TECHNICAL DATA SHEET - MLV-2 SERIES"),
           ("Breaker schedule", "BREAKER SCHEDULE - SWGR-1A / SWGR-1B"),
           ("Construction and features", "CONSTRUCTION AND FEATURES"),
           ("Quality, testing and documentation", "QUALITY, TESTING AND DOCUMENTATION"),
           ("Spare parts, warranty and clarifications", "SPARE PARTS, WARRANTY AND CLARIFICATIONS"),
           ("Front elevation MSC-264471-01", "DWG MSC-264471-01 FRONT ELEVATION")]
    d.add(d.P("MERIDIAN SWITCHGEAR CO.", "title"),
          d.P("Engineered Low Voltage Power Distribution", "small"),
          d.P("1400 Foundry Street, Fort Wayne, Indiana 46802  -  Tel (260) 555-0173  -  meridianswitchgear.example",
              "small"), Spacer(1, 6))
    d.heading(toc[0][1], page_break=False)
    d.add(d.P("MLV-2 SERIES LOW VOLTAGE DRAWOUT SWITCHGEAR", "subtitle"))
    L = d.L
    info = [[L("Customer"), plain(ALPHA["general_contractor"]), L("Meridian Quote"), "MSC-Q-264471"],
            [L("Project"), "Project Alpha - Data Hall 1 & 2", L("Submittal No."), "26 23 00-001 Rev 0"],
            [L("End User"), plain(ALPHA["owner"]), L("Date"), "12/02/2026"],
            [L("Bid Package"), "BP-26-01", L("Spec Section"), "26 23 00"],
            [L("Equipment"), "SWGR-1A, SWGR-1B", L("Quantity"), "2 lineups"],
            [L("Prepared By"), "G. Pratt, Sales Engineer", L("Checked By"), "R. Lindqvist, Engineering Mgr."]]
    tb = d.table(info, [1.0 * inch, 2.5 * inch, 1.1 * inch, 2.4 * inch], header=False)
    tb.setStyle(TableStyle([("BACKGROUND", (0, 0), (0, -1), d.t.light), ("BACKGROUND", (2, 0), (2, -1), d.t.light)]))
    d.add(tb, Spacer(1, 10), d.P("Submittal contents", "h2"))
    d.add(d.table([["Item", "Description", "Page"]] +
                  [[str(i), lab, d.page_of(h)] for i, (lab, h) in enumerate(toc, 1)],
                  [0.5 * inch, 5.7 * inch, 0.8 * inch], center=(0, 2)), Spacer(1, 10))
    d.add(d.P("Revision history", "h2"))
    d.add(d.table([["Rev", "Date", "Description", "By"], ["0", "12/02/2026", "Issued for approval", "GP"]],
                  [0.5 * inch, 1.0 * inch, 4.7 * inch, 0.8 * inch], center=(0, 1, 3)), Spacer(1, 10))
    d.para("This submittal is based on Meridian quotation MSC-Q-264471 and the bid documents for BP-26-01. Equipment "
           "is furnished per Meridian standard design and construction unless otherwise noted. Time-current curves "
           "and the O&M manual are transmitted as separate electronic files under this submittal number.")
    d.add(Spacer(1, 8), stamp_boxes(d, "CONTRACTOR REVIEW", "ENGINEER REVIEW", REVIEW_CODES))

    # ---- technical data sheet
    d.heading(toc[1][1])
    rows = [["Parameter", "Data"],
            ["GENERAL", ""],
            ["Product", "MLV-2 Series low voltage metal-enclosed drawout switchgear"],
            ["Configuration", "Double-ended, main-tie-main, 7 vertical sections per lineup"],
            ["Construction standards", d.E("standards", "IEEE C37.20.1 / UL 1558 / CSA C22.2 No. 31")],
            ["Listing", d.E("ul_se", "UL 1558 labeled; service entrance labeled")],
            ["ELECTRICAL RATINGS", ""],
            ["System", d.E("voltage", "480Y/277V, 3PH, 4W, 60HZ")],
            ["Maximum design voltage", "635V"],
            d.R("main_bus", ["Main bus ampacity", "4000A"]),
            ["Bus material", d.E("bus_material", "Aluminum, tin-plated at joints and connections")],
            ["Phase bus", "Bare (uninsulated)"],
            ["Neutral bus", d.E("neutral", "100% rated, full length")],
            ["Ground bus", d.E("ground_bus", "Copper, 1/4 in. x 2 in., full length, bolted to each section")],
            ["Short circuit current rating", d.E("sccr", "50,000A RMS SYM @ 480V")],
            d.R("bracing", ["Bus bracing", "50kA"]),
            ["Short-time withstand (30 cycle)", d.E("withstand", "50kA, tested per IEEE C37.20.1 / CSA C22.2 No. 31 / "
                                                                 "UL 1558")],
            ["Control power", "120VAC, internal CPT per source, automatic transfer"],
            ["ENCLOSURE", ""],
            ["Enclosure type", d.E("enclosure", "NEMA 1 indoor (NEMA ICS 6 Type 1)")],
            ["Arc resistance", d.E("arc_type", "Type 2 accessibility per IEEE C37.20.7")],
            ["Arc plenum", d.E("arc_plenum", "Meridian top-mounted arc plenum, tested with MLV-2 per IEEE C37.20.7")
             + "; exhaust duct flange at lineup end"],
            ["Arrangement", d.E("aligned", "Front and rear aligned; front accessible breakers; rear cable "
                                           "connections")],
            ["Doors", "Padlockable vault handles, three-point latch"],
            ["Finish", d.E("paint", "ANSI 61 light gray, ASTM D1535, polyester powder over phosphate pretreatment")],
            ["CIRCUIT BREAKERS", ""],
            ["Type", d.E("breaker_type", "MPX power circuit breakers, IEEE C37.13, UL 1066 listed")],
            ["Mounting / operation", "Drawout, unfused, 120VAC electrically operated, motor-charged stored energy"],
            d.R("aic", ["Interrupting rating", "50kA @ 480V"]),
            ["Trip units", "MTU-5 true RMS electronic, see breaker schedule"],
            ["Positions", d.E("positions", "Connected / Test / Disconnected / Withdrawn, with position indicator on "
                                           "breaker front")],
            ["Shutters", d.E("shutters", "Automatic shutters over primary stabs when breaker is withdrawn")],
            ["PROTECTION, METERING AND ACCESSORIES", ""],
            ["Zone selective interlocking", d.E("zsi", "Short-time ZSI between mains, tie and feeders, wired")],
            ["Maintenance switch", d.E("erms", "ERMS selector switch with blue indicating light on each main, tie and "
                                               "feeder breaker door")],
            ["Remote racking", d.E("remote_racking", "MRR-1 portable remote racking device, 25 ft control cable")],
            ["Protective relays", d.E("relay", "MPR-200 multifunction relay on mains and tie, Modbus TCP")],
            ["Metering", d.E("meter", "MM-40 digital multi-function meter on each main breaker")],
            ["Meter communications", d.E("meter_comm", "Modbus RTU via RS485 serial port; Modbus TCP")],
            ["Harmonics", d.E("thd", "THD measurement to the 31st harmonic")],
            ["Space heaters", d.E("heaters", "250W, 120V in each section, thermostat and humidistat controlled")],
            ["Mimic bus", d.E("mimic", "Mimic bus on front of lineup")],
            ["Breaker lifter", "Overhead rail-mounted lifter and racking crank, one per lineup"]]
    groups = tuple(i for i, r in enumerate(rows) if r[1] == "")
    d.add(d.table(rows, [2.0 * inch, 5.0 * inch], small=True, groups=groups, bold_col0=False))

    # ---- breaker schedule
    d.heading(toc[2][1])
    hdr = ["Pos", "Breaker", "Frame", "Sensor", "Trip", "AIC", "Op", "Load (SWGR-1A)", "Load (SWGR-1B)"]
    rows = [hdr]
    for des, cellno, frame, plug, l1, l2 in ALPHA_BREAKERS:
        if not des:
            rows.append([cellno, "SPACE", str(frame), "-", "-", "-", "-", "SPACE - EQUIPPED", "SPACE - EQUIPPED"])
            continue
        trip = "LSIG" if des.startswith("M") else "LSI"
        rows.append([cellno, f"{des} MPX-{frame // 100:02d}", str(frame), str(plug), trip, "50kA", "EO", l1.upper(),
                     l2.upper()])
    d.add(d.table(rows, [0.45 * inch, 0.85 * inch, 0.5 * inch, 0.55 * inch, 0.45 * inch, 0.5 * inch, 0.35 * inch,
                         1.68 * inch, 1.67 * inch], small=True, center=(0, 2, 3, 4, 5, 6)), Spacer(1, 6))
    d.add(d.P("NOTES:", "h2"))
    d.numbered([
        d.E("gf_note", "Ground fault (G) function furnished on main breakers per NEC 230.95."),
        "All trip units: " + d.E("trip_units", "MTU-5 true RMS microprocessor trip unit with three phase current "
                                               "sensors rated at breaker frame") + "; adjustable long time, short time "
        "and instantaneous; " + d.E("residual", "residual ground fault sensing where G is furnished") + "; digital "
        "ammeter display; LED cause of trip indication; " + d.E("trip_comm", "Modbus RTU communication over twisted "
                                                                             "pair") + ".",
        "Arc energy reduction per NEC 240.87 provided by the ERMS function of the MTU-5 trip unit; local blue status "
        "light; ERMS status available over communications.",
        "Spaces fully equipped for future MPX-08 breaker (cell, racking, primary and secondary disconnects).",
        "Breaker settings by others per coordination study."], style="num")

    # ---- construction
    d.heading(toc[3][1])
    paras = [
        ("Structure. ", "MLV-2 vertical sections are bolted together to form a rigid, free-standing assembly, front "
                        "and rear aligned. All breakers are front accessible; load cable connections are made in the "
                        "rear cable compartment. Rear covers are hinged; side covers are bolt-on and removable."),
        ("Compartmentalization. ", d.E("compartments", "Each section has vertical insulating barriers between the "
                                                       "breaker, bus and cable compartments, and full-depth barriers "
                                                       "between adjacent sections") + ". Barriers are "
         + d.E("barriers", "NEMA LI 1 Type GPO-3, 1/4 in. thick") + ", with sealed cut edges."),
        ("Bus. ", "Main and section bus are aluminum with tin-plated joints and connection surfaces. Bus joints use "
                  "SAE Grade 5 steel hardware with conical spring washers. " + d.E("through_bus", "The main (through) "
                                                                                                  "bus is rated 4000A "
                                                                                                  "full length of the "
                                                                                                  "lineup.")
         + " The neutral bus is rated 100 percent; the copper ground bus runs the full length of the lineup."),
        ("Main and distribution sections. ", d.E("main_device", "Main and tie sections each contain one 4000A frame "
                                                                "MPX drawout air power circuit breaker") + ". "
         + d.E("feeder_device", "Distribution sections contain MPX drawout air power circuit breakers, 1600A and 800A "
                                "frames, stacked four high") + "."),
        ("Enclosure and arc resistance. ", "NEMA 1 indoor enclosure, arc-resistant construction with Type 2 "
                                           "accessibility (front, back and sides) per IEEE C37.20.7. The top-mounted "
                                           "arc plenum is designed and built by Meridian and is part of the tested "
                                           "assembly; the arc exhaust duct beyond the lineup is by others."),
        ("Breaker compartments. ", "Each breaker cell has a racking mechanism with four positions (connected, test, "
                                   "disconnected, withdrawn), automatic shutters, padlock provisions in the "
                                   "disconnected position, and silver-plated multi-finger primary disconnects."),
        ("Heaters. ", "One 250W space heater per section, 120V from the internal CPT, controlled by thermostat and "
                      "humidistat; field terminals for temporary power during storage."),
        ("Wiring. ", "Control wiring type SIS, #14 AWG minimum, wire markers at each end; plug-in terminal blocks at "
                     "shipping splits; shorting type terminal blocks on CT circuits."),
        ("Indication. ", "LED indicating lights, 22.5mm, 120VAC, push-to-test. Mimic bus on the front of each lineup."),
        ("Nameplates. ", "Engraved laminated plastic, white with black core, screw attached.")]
    for lead, body in paras:
        d.add(d.P(f"<b>{escape(lead)}</b>{escape(body)}", "body", markup=True))

    # ---- quality, testing, documentation
    d.heading(toc[4][1])
    d.bullets([
        "Meridian's " + d.E("iso", "Fort Wayne plant is ISO 9001:2015 registered") + ".",
        "Meridian has manufactured low voltage switchgear since 1987. Technical support line (260) 555-0190, "
        "available 24/7.",
        "Design tests: MLV-2 Series is design tested per IEEE C37.20.1 and UL 1558 (short-circuit, short-time, "
        "dielectric, temperature rise, mechanical endurance) and arc tested per IEEE C37.20.7.",
        "Production tests per IEEE C37.20.1 and UL 1558 on each lineup: 60 Hz dielectric, mechanical operation, "
        "electrical operation and control wiring, ground fault sensing continuity and polarity. "
        + d.E("production_tests", "Certified production test reports for the actual equipment are furnished with "
                                  "shipment") + ".",
        "Witness testing: available at the Fort Wayne plant with 30 days notice; two days, customer travel by "
        "others.",
        "Test instruments calibrated annually, traceable to NIST."])
    d.add(Spacer(1, 6), d.P("Documentation", "h2"))
    d.add(d.table([["Item", "Status"],
                   ["Shop drawings and product data", "This submittal"],
                   ["Time-current curves (electronic)", "Separate file MSC-264471-TCC"],
                   ["O&M manual", d.E("om", "Submitted in accordance with Section 01 78 23 as electronic file "
                                            "MLV-2-OM-26") + "; three bound copies ship with equipment"],
                   ["Production test reports", "With shipment"],
                   ["Record drawings", "Within 30 days after shipment"]],
                  [2.6 * inch, 4.4 * inch], small=True))

    # ---- spares, warranty, clarifications
    d.heading(toc[5][1])
    d.add(d.P("Spare parts", "h2"))
    d.add(d.table([["Qty", "Description"],
                   ["2 ea", "Fuses, each type and size used (CPT, VT and control)"],
                   ["1 ea", d.E("spares", "MTU-5 trip unit, each type and rating furnished")],
                   ["1 per lineup", "Breaker lifting device and racking crank"],
                   ["10 ea", "Indicating lamps, each type"]],
                  [1.0 * inch, 6.0 * inch], small=True, center=(0,)), Spacer(1, 6))
    d.add(d.P("Warranty", "h2"))
    d.para("Equipment is covered by Meridian's standard warranty against defects in material and workmanship for a "
           "period of " + d.E("warranty", "eighteen (18) months from date of shipment") + ". Warranty is parts only, "
           "FOB factory.")
    d.add(d.P("Clarifications", "h2"))
    d.numbered([
        "Equipment furnished per Meridian standard design and construction unless otherwise noted.",
        "Freight: FOB factory, freight prepaid and add.",
        "Unloading, rigging and setting by others.",
        "Field startup and field testing are not included.",
        "Arc flash labels furnished based on study data provided by others.",
        "Shipping splits: three (3) per lineup.",
        "Bottom cable entry.",
        "Lead time: 40 to 44 weeks after approval."])

    # ---- drawing
    d.add(NextPageTemplate("landscape"))
    d.heading(toc[6][1], width=LANDSCAPE_FRAME_W)
    d.add(Elevation(d.t, 9.95 * inch, 6.1 * inch,
                    [("SWGR-1A AND SWGR-1B - FRONT VIEW (TYPICAL)", alpha_sections("MPX", "MM-40 METER\nMPR-200 RELAY\nCPT"))],
                    height=96, plenum=12, unit="in",
                    notes=["All dimensions in inches. Not to scale.", "Arc plenum shown dashed.",
                           "Bottom cable entry.", "Front and rear access required."],
                    title_rows=[("Manufacturer", "MERIDIAN SWITCHGEAR CO."), ("Job", "Project Alpha - Data Hall 1 & 2"),
                                ("Drawing", "FRONT ELEVATION - MLV-2"), ("Dwg no.", "MSC-264471-01   Rev 0"),
                                ("Date", "12/02/2026   NTS"), ("Drawn", "T. Ostrowski")],
                    plenum_label="ARC PLENUM"))


# --------------------------------------------------------------------------------------------
# 5. Submittal P - Konkan Electricals (compliant)
# --------------------------------------------------------------------------------------------

def theme_P() -> Theme:
    t = Theme("Helvetica", "Helvetica-Bold", "Helvetica-Oblique", 8.8, colors.HexColor("#1E5631"),
              colors.HexColor("#E3EFE5"), colors.HexColor("#6E8B74"), "box")
    t.deco, t.pageno = header_footer("KONKAN ELECTRICALS", "Doc. No. KE/BEI/2611/SUB-01  |  Rev. R0",
                                     "Project Beta - Edge Data Center  |  Client: Sahyadri Constructors  |  "
                                     "Submittal 26 24 13-001, Revision R0", "Sheet {page} of {total}", t,
                                     center_top="TECHNICAL SUBMITTAL - SWBD-1 & SWBD-2", boxed=True)
    return t


def compose_P(d: Doc) -> None:
    toc = [("Document control", "DOCUMENT CONTROL"),
           ("Scope of supply", "1.0 SCOPE OF SUPPLY"),
           ("Guaranteed technical particulars", "2.0 GUARANTEED TECHNICAL PARTICULARS"),
           ("Bill of material", "3.0 BILL OF MATERIAL"),
           ("Construction details", "4.0 CONSTRUCTION DETAILS"),
           ("Tests and quality assurance", "5.0 TESTS AND QUALITY ASSURANCE"),
           ("Spares, warranty and notes", "6.0 SPARES, WARRANTY AND NOTES"),
           ("General arrangement drawing", "7.0 GENERAL ARRANGEMENT DRAWING KE-2611-GA-01")]
    d.add(d.P("KONKAN ELECTRICALS", "title"),
          d.P("Switchboards  |  Power Distribution Panels  |  Bus Duct", "small"),
          d.P("Plot B-27, Chakan Industrial Area Phase II, Pune 410501, Maharashtra, India  |  "
              "projects@konkanelectricals.example", "small"), Spacer(1, 8))
    d.heading(toc[0][1], page_break=False)
    d.add(d.P("TECHNICAL SUBMITTAL - DISTRIBUTION SWITCHBOARDS SWBD-1 AND SWBD-2", "subtitle"))
    d.add(d.table([["Client", plain(BETA["general_contractor"])],
                   ["Owner", plain(BETA["owner"])],
                   ["Project", "Project Beta - Edge Data Center, Pune"],
                   ["Package", "BP-26-07 - Distribution Switchboards"],
                   ["Specification", "Section 26 24 13 - Switchboards"],
                   ["Submittal No.", "26 24 13-001, Revision R0"],
                   ["Konkan Doc. No.", "KE/BEI/2611/SUB-01"],
                   ["Date", "03.12.2026"],
                   ["Product", "Konkan KSB-UL Series switchboards, UL 891"]],
                  [1.5 * inch, 5.5 * inch], header=False, bold_col0=True), Spacer(1, 8))
    d.add(d.P("Revision record", "h2"))
    d.add(d.table([["Rev.", "Date", "Description", "Prepared", "Checked", "Approved"],
                   ["R0", "03.12.2026", "First issue for approval", "S. Kulkarni", "A. Deshpande", "V. Gokhale"]],
                  [0.5 * inch, 0.9 * inch, 2.5 * inch, 1.05 * inch, 1.05 * inch, 1.0 * inch], center=(0, 1)),
          Spacer(1, 8))
    d.add(d.P("Index", "h2"))
    d.add(d.table([["Sl. No.", "Description", "Sheet"]] +
                  [[str(i), lab, d.page_of(h)] for i, (lab, h) in enumerate(toc, 1)],
                  [0.6 * inch, 5.6 * inch, 0.8 * inch], center=(0, 2)), Spacer(1, 8))
    d.add(stamp_boxes(d, "CONTRACTOR'S REVIEW (SAHYADRI CONSTRUCTORS)", "ENGINEER'S REVIEW", REVIEW_CODES))

    d.heading(toc[1][1])
    d.para("Design, manufacture, testing at works and supply of two (2) UL 891 distribution switchboards for Project "
           "Beta - Edge Data Center, as per Section 26 24 13 and the tender drawings:")
    d.bullets(["SWBD-1: 480Y/277 V, 3000 A main bus, incomer ICCB 3000 A drawout, ten (10) outgoing MCCB feeders and "
               "two (2) spaces.",
               "SWBD-2: 480Y/277 V, 2000 A main bus, incomer ICCB 2000 A drawout, eight (8) outgoing MCCB feeders and "
               "two (2) spaces.",
               "Startup and field testing, 4 hours of training and the extended warranty are included as per our "
               "offer."])
    d.heading(toc[2][1], page_break=False)
    W = [0.45 * inch, 2.55 * inch, 0.75 * inch, 1.62 * inch, 1.63 * inch]
    g = [["Sl. No.", "Description", "Unit", "SWBD-1", "SWBD-2"],
         ["1", "Applicable standards", "-", d.E("std", "UL 891, NEMA PB 2"), "UL 891, NEMA PB 2"],
         ["2", "Listing", "-", d.E("ul", "UL 891 listed and labelled"), "UL 891 listed and labelled"],
         ["3", "Rated operational voltage", "V", d.E("voltage", "480Y/277, 3 phase, 4 wire"),
          "480Y/277, 3 phase, 4 wire"],
         ["4", "Rated frequency", "Hz", "50/60", "50/60"],
         d.R("main_bus", start=1, cells=["5", "Main busbar continuous current rating", "A", "3000", "2000"]),
         d.R("sccr", start=1, cells=["6", "Short circuit current rating at 480 V", "kA rms sym", "65", "42"]),
         ["7", "Busbar bracing", "kA rms sym", "65", "42"],
         ["8", "Busbar material", "-", d.E("bus_material", "Copper, silver plated contact surfaces"),
          "Copper, silver plated contact surfaces"],
         ["9", "Phase busbar insulation", "-", "Bare", "Bare"],
         d.R("neutral", start=1, cells=["10", "Neutral busbar rating", "% of main bus", "100", "100"]),
         ["11", "Ground busbar", "-", d.E("ground_bus", "Copper, 1/4 x 2 in. (6.35 x 50.8 mm), full length"),
          "Copper, 1/4 x 2 in. (6.35 x 50.8 mm), full length"],
         ["12", "Enclosure", "-", d.E("enclosure", "NEMA ICS 6 Type 1, indoor"), "NEMA ICS 6 Type 1, indoor"],
         ["13", "Section alignment", "-", d.E("aligned", "Front and rear aligned"), "Front and rear aligned"],
         ["14", "Load connections", "-", d.E("rear_access", "Rear accessible"), "Rear accessible"],
         ["15", "Paint shade", "-", d.E("paint", "ANSI 61 light gray (ASTM D1535) over rust inhibiting primer"),
          "ANSI 61 light gray (ASTM D1535) over rust inhibiting primer"],
         ["16", "Incomer type", "-", "ICCB, drawout, electrically operated, 100% rated, UL 489",
          "ICCB, drawout, electrically operated, 100% rated, UL 489"],
         ["17", "Incomer frame / rating", "A", "3000 / 3000", "2000 / 2000"],
         d.R("main_aic", start=1, cells=["18", "Incomer short circuit rating at 480 V", "kA rms sym", "65", "50"]),
         ["19", "Outgoing feeders", "-", "MCCB, fixed, manually operated, standard rated, UL 489",
          "MCCB, fixed, manually operated, standard rated, UL 489"],
         d.R("mccb_aic", start=1, cells=["20", "Outgoing short circuit rating at 480 V", "kA rms sym", "65", "50"]),
         ["21", "Series rated combinations", "-", d.E("series", "None - all devices fully rated"),
          "None - all devices fully rated"],
         ["22", "Trip units", "-", "Microprocessor, true RMS", "Microprocessor, true RMS"],
         d.R("main_lsig", start=1, cells=["23", "Incomer protection functions", "-", "LSIG", "LSIG"]),
         ["24", "Incomer communication", "-", d.E("trip_comm", "Modbus RTU, twisted pair"),
          "Modbus RTU, twisted pair"],
         ["25", "Arc energy reduction (1200 A and above)", "-", d.E("erms", "ERMS switch with blue status LED"),
          "ERMS switch with blue status LED"],
         ["26", "Multifunction meter", "-", "KEM-31 on incomer", "KEM-31 on incomer"],
         ["27", "Meter communication", "-", d.E("meter_comm", "Modbus RTU, RS-485 port"), "Modbus RTU, RS-485 port"],
         ["28", "Harmonic measurement", "-", d.E("thd", "THD up to 31st harmonic"), "THD up to 31st harmonic"],
         ["29", "Space heater", "-", "250 W, 120 V, thermostat + humidistat", "250 W, 120 V, thermostat + humidistat"],
         ["30", "Overall dimensions (W x D x H)", "mm", "3200 x 1525 x 2286", "2540 x 1525 x 2286"],
         ["31", "Approximate weight", "kg", "4100", "3200"]]
    d.add(d.table(g, W, small=True, center=(0, 2), zebra=True))

    d.heading(toc[3][1])
    for swbd, main_af in BETA_MAINS.items():
        aic = "65" if swbd == "SWBD-1" else "50"
        rows = [["Sl.", "Description", "Rating", "Qty"],
                ["1", f"Incomer: KIC-{main_af // 100} ICCB, 3 pole, drawout, electrically operated, 100% rated, LSIG, "
                      f"{aic} kA at 480 V", f"{main_af} AF / {main_af} AT", "1"]]
        feeders = BETA_FEEDERS[swbd]
        groups: dict[tuple[int, int], list[str]] = {}
        for des, frame, trip, load in feeders:
            if des:
                groups.setdefault((frame, trip), []).append(f"{des} {load}")
        n = 2
        for (frame, trip), items in sorted(groups.items(), key=lambda kv: (-kv[0][0], -kv[0][1])):
            fn = "LSI" if frame >= 400 else "LI"
            rows.append([str(n), f"Outgoing: KMC-{frame} MCCB, 3 pole, fixed, electronic trip ({fn}), {aic} kA at "
                                 f"480 V - " + "; ".join(items), f"{frame} AF / {trip} AT", str(len(items))])
            n += 1
        spaces = sum(1 for f in feeders if not f[0])
        rows.append([str(n), "Space with bus and mounting provision for future 250 AF MCCB", "-", str(spaces)])
        rows.append([str(n + 1), "KEM-31 multifunction meter with CTs and protection fuses", "-", "1"])
        d.add(d.P(f"{swbd} - {main_af} A, 480Y/277 V, 3 phase, 4 wire", "h2"))
        d.add(d.table(rows, [0.4 * inch, 4.6 * inch, 1.35 * inch, 0.65 * inch], small=True, center=(0, 2, 3)),
              Spacer(1, 6))

    d.heading(toc[4][1])
    d.bullets([
        "Switchboard consists of vertical sections bolted together to form a rigid, free-standing assembly, front "
        "and rear aligned, with rear accessible load connections.",
        d.E("main_device", "Main section: individually mounted drawout insulated case circuit breaker (ICCB)")
        + " with " + d.E("drawout", "four-position drawout mechanism (connected, test, disconnected, withdrawn)")
        + " and position indication on the breaker front.",
        d.E("feeder_device", "Distribution sections: group-mounted molded case circuit breakers (MCCB)") + " as per "
        "the bill of material.",
        d.E("through_bus", "Main horizontal (through) bus rated for the full ampacity of the main breaker over the "
                           "entire length of the switchboard") + "; no tapering.",
        "Busbar joints with high tensile steel bolts and Belleville washers; all joints silver plated.",
        d.E("trip_units", "All breakers fitted with microprocessor based true RMS electronic trip units with three "
                          "current sensors") + " and adjustable time-current settings.",
        "Incomer trip unit with digital display of phase and ground current, LED trip cause indication and "
        "communication to the BMS.",
        d.E("mimic", "Mimic bus provided on the front of each switchboard showing the bus structure") + ".",
        "Front doors with padlockable vault handles and three point latching; bolt-on side covers and hinged rear "
        "covers.",
        "Space heaters 250 W, 120 V in each section with thermostat and humidistat, fed from internal control "
        "transformer.",
        "Indicating lamps: LED, 22.5 mm, 120 V AC, push-to-test.",
        "Control wiring 2.5 sq. mm copper, ferruled at both ends; CT circuits with shorting terminals."])

    d.heading(toc[5][1])
    d.bullets([
        "Design (type) tests on KSB-UL Series per UL 891: short circuit, temperature rise, dielectric and enclosure "
        "tests. Test certificates furnished as separate file KE-2611-TC.",
        "Routine (production) tests on each switchboard per UL 891 and NEMA PB 2: dielectric test, mechanical "
        "operation, electrical operation and control wiring checks, ground fault sensing equipment test. Routine "
        "test reports submitted before despatch.",
        "Customer inspection at Chakan works with 30 days notice.",
        "Konkan Electricals is ISO 9001:2015 certified.",
        "Test instruments calibrated every 12 months, traceable to national standards."])

    d.heading(toc[6][1])
    d.add(d.P("6.1 Mandatory spares", "h2"))
    d.para(d.E("spares", "Spares as per specification clause 1.6.3: one MCCB of each frame size and trip rating used "
                         "for feeders rated 250 A and below, six indicating lamps of each type and one touch-up paint "
                         "kit") + ", plus two fuses of each type and size.")
    d.add(d.table([["Sl.", "Item", "Qty"],
                   ["1", "MCCB 250 AF / 225 AT", "1 no."], ["2", "MCCB 250 AF / 150 AT", "1 no."],
                   ["3", "MCCB 250 AF / 125 AT", "1 no."], ["4", "MCCB 250 AF / 100 AT", "1 no."],
                   ["5", "Indicating lamps, each type", "6 nos. each"], ["6", "Fuses, each type and size", "2 nos. each"],
                   ["7", "Touch-up paint kit, ANSI 61", "1 no."]],
                  [0.45 * inch, 4.5 * inch, 2.05 * inch], small=True, center=(0, 2)), Spacer(1, 6))
    d.add(d.P("6.2 Warranty", "h2"))
    d.para("Konkan Electricals warrants the switchboards, including all components and accessories, for a period of "
           + d.E("warranty", "three (3) years from the date of substantial completion") + ", covering parts, labour and "
           "travel.")
    d.add(d.P("6.3 Notes", "h2"))
    d.numbered(["Unloading at site, shifting and erection by others.",
                "Breaker settings as per the coordination study furnished by the Engineer.",
                "Delivery: 22 to 26 weeks after approval of this submittal."])

    d.add(NextPageTemplate("landscape"))
    d.heading(toc[7][1], width=LANDSCAPE_FRAME_W)
    d.add(Elevation(d.t, 9.95 * inch, 6.15 * inch,
                    [("SWBD-1 (3000 A) - FRONT VIEW", beta_sections("SWBD-1", (1100, 1050, 1050), "KIC-30 ICCB", "KMC")),
                     ("SWBD-2 (2000 A) - FRONT VIEW", beta_sections("SWBD-2", (1000, 770, 770), "KIC-20 ICCB", "KMC"))],
                    height=2286, plenum=0, unit="mm",
                    notes=["All dimensions in mm. Not to scale.", "Depth 1525 mm, front and rear aligned.",
                           "Cable entry from bottom.", "Rear access required for load terminations."],
                    title_rows=[("Vendor", "KONKAN ELECTRICALS"), ("Project", "Project Beta - Edge Data Center"),
                                ("Title", "GA - SWBD-1 & SWBD-2"), ("Drg. no.", "KE-2611-GA-01   Rev R0"),
                                ("Date", "03.12.2026   Scale NTS"), ("Drawn / checked", "P. Jadhav / A. Deshpande")]))


# --------------------------------------------------------------------------------------------
# 6. Submittal Q - Vector Switchgear Works (aluminium bus, SWBD-1 42 kA)
# --------------------------------------------------------------------------------------------

def theme_Q() -> Theme:
    t = Theme("Times-Roman", "Times-Bold", "Times-Italic", 9.4, colors.HexColor("#0B5563"),
              colors.HexColor("#DDEEF0"), colors.HexColor("#5F8A90"), "bar")
    t.deco, t.pageno = header_footer("VECTOR SWITCHGEAR WORKS", "VSW-P2611-TS-01  |  Rev 0  |  02-Dec-2026",
                                     "Submittal 26 24 13-001 Rev 0  |  Project Beta - Edge Data Center  |  "
                                     "BP-26-07 Distribution Switchboards", "Page {page} of {total}", t)
    return t


def compose_Q(d: Doc) -> None:
    toc = [("Cover sheet", "VENDOR DOCUMENT - TECHNICAL SUBMITTAL"),
           ("Data sheet - SWBD-1", "DATA SHEET - SWBD-1"),
           ("Data sheet - SWBD-2", "DATA SHEET - SWBD-2"),
           ("Feeder schedule", "FEEDER SCHEDULE"),
           ("Construction features", "CONSTRUCTION FEATURES"),
           ("Quality assurance, spares and warranty", "QUALITY ASSURANCE, SPARES AND WARRANTY"),
           ("General arrangement", "GENERAL ARRANGEMENT VSW-P2611-GA-01")]
    d.add(d.P("VECTOR SWITCHGEAR WORKS", "title"),
          d.P("LV Switchboards  |  Power Control Centres  |  Motor Control Centres", "small"),
          d.P("Gat No. 312, Sanaswadi, Pune-Nagar Road, Pune 412208, India  |  submittals@vectorswitchgear.example",
              "small"), Spacer(1, 8))
    d.heading(toc[0][1], page_break=False)
    L = d.L
    tb = d.table([[L("Client"), plain(BETA["general_contractor"]), L("Vendor doc. no."), "VSW-P2611-TS-01"],
                  [L("Owner"), plain(BETA["owner"]), L("Revision"), "0"],
                  [L("Project"), "Project Beta - Edge Data Center", L("Date"), "02-Dec-2026"],
                  [L("Package"), "BP-26-07 Distribution Switchboards", L("Submittal no."), "26 24 13-001 Rev 0"],
                  [L("Spec. ref."), "Section 26 24 13 Switchboards", L("Status"), "Issued for Approval (IFA)"],
                  [L("Equipment"), "SWBD-1 (3000 A), SWBD-2 (2000 A)", L("Product"), "Vector VX-SB Series, UL 891"]],
                 [0.95 * inch, 2.55 * inch, 1.1 * inch, 2.4 * inch], header=False)
    tb.setStyle(TableStyle([("BACKGROUND", (0, 0), (0, -1), d.t.light), ("BACKGROUND", (2, 0), (2, -1), d.t.light)]))
    d.add(tb, Spacer(1, 8))
    d.add(d.P("List of contents", "h2"))
    d.add(d.table([["No.", "Document", "Page"]] +
                  [[str(i), lab, d.page_of(h)] for i, (lab, h) in enumerate(toc, 1)],
                  [0.5 * inch, 5.7 * inch, 0.8 * inch], center=(0, 2)), Spacer(1, 8))
    d.add(d.P("Document review status", "h2"))
    d.add(stamp_boxes(d, "CONTRACTOR (SAHYADRI CONSTRUCTORS)", "ENGINEER", REVIEW_CODES), Spacer(1, 8))
    d.para("Prepared: R. Shinde (Design Engineer)  |  Checked: M. Pawar (Engineering Manager)  |  Approved: "
           "K. Bhosale (Head - Projects)", "small")

    def sheet(swbd: str) -> None:
        main = BETA_MAINS[swbd]
        heading = f"DATA SHEET - {swbd}"
        d.heading(heading)
        first = swbd == "SWBD-1"
        anchor = heading if first else None

        def e(key, text):
            return d.E(key, text, anchor) if first else text

        rows = [["Description", "Data"],
                ["Tag no.", swbd],
                ["Service", "LV main distribution, Edge Data Center"],
                ["Applicable standard", e("std", "UL 891 / NEMA PB 2")],
                ["Listing", e("ul", "UL 891 listed and labelled")],
                ["System voltage", e("voltage", "480Y/277 V, 3 phase, 4 wire, solidly grounded")],
                ["Frequency", "50/60 Hz"],
                (d.R("main_bus", ["Main busbar rating", f"{main} A"], anchor) if first
                 else ["Main busbar rating", f"{main} A"]),
                ["Busbar material", e("bus_material", "Aluminium (EC grade), tin plated joints")],
                ["Neutral busbar", e("neutral", "100% of main busbar rating")],
                ["Earth (ground) busbar", e("ground_bus", "Copper, 6.35 x 50.8 mm (1/4 x 2 in.), full length")],
                ["Short circuit current rating", e("sccr", "42 kA rms sym at 480 V")],
                ["Busbar bracing", "42 kA"],
                ["Incomer", f"ICCB {main} AF / {main} AT, 3 pole, drawout, electrically operated, 100% rated, UL 489"],
                ["Incomer breaking capacity", e("main_aic", "65 kA rms sym at 480 V")],
                ["Outgoing feeders", "MCCB, fixed, manually operated, standard rated, UL 489"],
                ["Outgoing breaking capacity", e("mccb_aic", "50 kA rms sym at 480 V")],
                ["Series rating", e("series", "Not applicable - all devices fully rated")],
                ["Enclosure", e("enclosure", "NEMA ICS 6 Type 1, indoor")],
                ["Arrangement", e("aligned", "Front and rear aligned") + ", " + e("rear_access",
                                                                              "rear accessible load terminations")],
                ["Paint", e("paint", "ANSI 61 light grey (ASTM D1535) over zinc phosphate primer")],
                ["Cable entry", "Bottom"],
                ["Overall dimensions (W x D x H)", "3150 x 1500 x 2286 mm" if first else "2400 x 1500 x 2286 mm"],
                ["Approximate weight", "3900 kg" if first else "2950 kg"]]
        d.add(d.table(rows, [2.2 * inch, 4.8 * inch], bold_col0=True, zebra=True))

    sheet("SWBD-1")
    sheet("SWBD-2")

    d.heading(toc[3][1])
    rows = [["Board", "Feeder", "Device", "Frame / Trip", "Trip unit", "Load"]]
    for swbd, feeders in BETA_FEEDERS.items():
        main = BETA_MAINS[swbd]
        rows.append([swbd, "Incomer", "ICCB VIC-" + str(main // 100), f"{main} AF / {main} AT", "LSIG", "Incoming supply"])
        for des, frame, trip, load in feeders:
            if des:
                rows.append([swbd, des, f"MCCB VMC-{frame}", f"{frame} AF / {trip} AT",
                             "LSI" if frame >= 400 else "LI", load])
            else:
                rows.append([swbd, "-", "Space", f"{frame} AF", "-", "Future"])
    d.add(d.table(rows, [0.7 * inch, 0.7 * inch, 1.2 * inch, 1.3 * inch, 0.8 * inch, 2.3 * inch], small=True,
                  center=(0, 1, 3, 4), zebra=True))

    d.heading(toc[4][1])
    d.bullets([
        "Vertical sections of bolted construction, front and rear aligned, with rear accessible load terminations "
        "and hinged rear covers.",
        "Busbars: Aluminium (EC grade), tin plated at joints, bare phase bars, braced as per data sheet; copper earth "
        "bus.",
        d.E("through_bus", "Main (through) busbar rated at the full ampacity of the incomer throughout the "
                           "switchboard") + ".",
        d.E("main_device", "Incomer section: individually mounted drawout insulated case circuit breaker") + "; "
        + d.E("drawout", "drawout incomer of each switchboard with four positions - connected, test, disconnected "
                         "and withdrawn") + ".",
        d.E("feeder_device", "Distribution sections: group-mounted molded case circuit breakers") + ".",
        d.E("trip_units", "Microprocessor based true RMS trip units with three current sensors on all breakers")
        + ", adjustable time-current characteristics.",
        "Incomer trip unit: " + d.E("main_lsig", "long time, short time, instantaneous and ground fault (LSIG)")
        + " settings; " + d.E("trip_comm", "Modbus communication over twisted pair cable for remote monitoring")
        + "; digital display of phase and ground current.",
        d.E("erms", "Energy reducing maintenance switch with local status indicator on all trip units of 1200 A and "
                    "above") + ".",
        "Multifunction meter VPM-200 on each incomer, true RMS, +/-0.5% accuracy: "
        + d.E("meter_comm", "Modbus RTU protocol through RS485 serial port") + "; "
        + d.E("thd", "THD measurement up to 31st order") + "; demand logging.",
        d.E("mimic", "Mimic bus on the front of each switchboard") + ".",
        "Space heaters 250 W, 120 V per section, thermostat and humidistat controlled.",
        "LED indicating lamps 22.5 mm, 120 V AC, push-to-test.",
        "Control wiring 1.5 sq. mm (CT circuits 2.5 sq. mm) copper, with printed ferrules at both ends."])

    d.heading(toc[5][1])
    d.add(d.P("Quality assurance and testing", "h2"))
    d.bullets(["Vector Switchgear Works is ISO 9001:2015 certified.",
               "Type (design) test reports per UL 891 for the VX-SB Series are available for review at works.",
               "Routine tests per UL 891 on each switchboard: dielectric, mechanical operation, electrical operation "
               "and wiring check, ground fault sensing test. Routine test certificates furnished with despatch.",
               "Stage and final inspection by client with 15 days notice."])
    d.add(d.P("Mandatory spares", "h2"))
    d.add(d.table([["Item", "Qty"],
                   [d.E("spares", "One MCCB of each frame size and trip rating used for feeders of 250 A and below "
                                  "(250 AF / 225, 150, 125 and 100 AT)"), "4 nos."],
                   ["Indicating lamps of each type", "6 nos. each"],
                   ["Fuses of each type and size", "2 nos. each"],
                   ["Touch-up paint kit", "1 no."]],
                  [5.5 * inch, 1.5 * inch], small=True, center=(1,)), Spacer(1, 6))
    d.add(d.P("Warranty", "h2"))
    d.para("Warranty: " + d.E("warranty", "36 months from date of substantial completion") + " (extended warranty as "
           "per our offer), covering parts, labour and travel.")
    d.add(d.P("Notes", "h2"))
    d.numbered(["Freight, unloading and site handling by others.",
                "Startup and field testing excluded as per our offer.",
                "Delivery: 30 weeks from approval of drawings."])

    d.add(NextPageTemplate("landscape"))
    d.heading(toc[6][1], width=LANDSCAPE_FRAME_W)
    d.add(Elevation(d.t, 9.95 * inch, 6.15 * inch,
                    [("SWBD-1 - FRONT ELEVATION", beta_sections("SWBD-1", (1050, 1050, 1050), "VIC-30 ICCB", "VMC")),
                     ("SWBD-2 - FRONT ELEVATION", beta_sections("SWBD-2", (1000, 700, 700), "VIC-20 ICCB", "VMC"))],
                    height=2286, plenum=0, unit="mm",
                    notes=["All dimensions in mm.", "Not to scale.", "Bottom cable entry.", "Depth 1500 mm."],
                    title_rows=[("Vendor", "VECTOR SWITCHGEAR WORKS"), ("Project", "Project Beta - Edge Data Center"),
                                ("Title", "GENERAL ARRANGEMENT SWBD-1 / SWBD-2"),
                                ("Drawing no.", "VSW-P2611-GA-01   Rev 0"), ("Date", "02-Dec-2026   NTS"),
                                ("Prepared / checked", "R. Shinde / M. Pawar")]))


# --------------------------------------------------------------------------------------------
# 7. Ground truth
# --------------------------------------------------------------------------------------------

@dataclass
class Exp:
    verdict: str                    # COMPLIES | DEVIATES | MISSING
    key: str | None = None          # evidence key in the submittal's registry
    severity: str | None = None     # major | minor (DEVIATES only)
    note: str | None = None


def C(key: str, note: str | None = None) -> Exp:
    return Exp("COMPLIES", key, None, note)


def D(key: str, severity: str, note: str) -> Exp:
    return Exp("DEVIATES", key, severity, note)


def M(note: str) -> Exp:
    return Exp("MISSING", None, None, note)


@dataclass
class Req:
    id: str
    clause: str
    text: str
    attribute: str
    kind: str
    spec_value: str | None
    expected: dict[str, Exp]


def alpha_requirements() -> list[Req]:
    r = []

    def add(i, clause, text, attribute, kind, spec_value, a: Exp, c: Exp):
        r.append(Req(f"AL-{i:02d}", clause, text, attribute, kind, spec_value, {"A": a, "C": c}))

    add(1, "2.2", "IEEE C37.20.1 and UL 1558.", "construction_standards", "standard", "IEEE C37.20.1; UL 1558",
        C("standards"), C("standards"))
    add(2, "2.2.1.a", "Voltage rating: 480Y/277 volts AC, three-phase, 4-wire.", "system_voltage", "enum",
        "480Y/277 V, 3-phase, 4-wire", C("voltage"), C("voltage"))
    add(3, "2.2.1.b", "Continuous current rating of the main bus: 4000 amperes.", "main_bus_continuous_rating",
        "numeric", "4000 A", C("main_bus"), C("main_bus"))
    add(4, "2.2.1.c", "Short-circuit current rating: 65,000 rms symmetrical amperes.", "short_circuit_current_rating",
        "numeric", "65,000 A rms symmetrical", C("sccr"),
        D("sccr", "major", "Offered 50,000 A rms symmetrical; specification requires 65,000 A."))
    add(5, "2.2.1.d", "The assembly must be rated to withstand mechanical forces exerted during short-circuit "
                      "conditions when connected directly to a power source having available fault current of 65,000 "
                      "amperes symmetrical at rated voltage.", "bus_bracing", "numeric", "65,000 A symmetrical",
        C("bracing"), D("bracing", "major", "Bus bracing offered at 50 kA; 65 kA required."))
    add(6, "2.2.1.e", "The bus system must have a minimum ANSI short-circuit withstand rating of 65,000 amperes "
                      "symmetrical tested in accordance with IEEE C37.20.1, CSA C22.2 No. 31, and UL 1558.",
        "bus_short_time_withstand", "numeric", "65,000 A symmetrical", C("withstand"),
        D("withstand", "major", "Short-time withstand offered at 50 kA; 65 kA required."))
    add(7, "2.2.1.f", "UL listed and labeled as service entrance equipment.", "ul_service_entrance_label", "boolean",
        "required", C("ul_se"), C("ul_se"))
    add(8, "2.2.2.a", "Switchgear: consisting of vertical sections bolted together to form a rigid assembly and front "
                      "and rear aligned.", "section_alignment", "enum", "front and rear aligned",
        C("aligned"), C("aligned"))
    add(9, "2.2.2.c", "Compartmentalized switchgear: vertical insulating barriers between the front device section, "
                      "the main bus section, and the cable compartment with full front to rear vertical insulating "
                      "barriers between adjacent sections.", "compartmentalization", "prose", None,
        C("compartments"), C("compartments"))
    add(10, "2.2.2.e", "Insulating barriers: provided in accordance with NEMA LI 1, Type GPO-3, 6.35 mm 0.25 inch "
                       "minimum thickness.", "insulating_barriers", "standard", "NEMA LI 1 Type GPO-3, 0.25 in. minimum",
        C("barriers"), C("barriers"))
    add(11, "2.2.2.g", "Switchgear: Arc-resistant Type 2B, tested in accordance with IEEE C37.20.7.",
        "arc_resistant_type", "enum", "Type 2B per IEEE C37.20.7", C("arc_type"),
        D("arc_type", "major", "Arc-resistant Type 2 offered; Type 2B (arc resistance also with the low-voltage "
                               "instrument compartment door open) required."))
    add(12, "2.2.2.2", "Provide Arc resistant switchgear with an arc plenum included that has been tested according to "
                       "IEEE C37.20.7 from the same manufacture as the switchgear.", "arc_plenum", "boolean",
        "required, same manufacturer, tested per IEEE C37.20.7", C("arc_plenum"), C("arc_plenum"))
    add(13, "2.2.2.1.a", "Enclosure: NEMA ICS 6 Type 1.", "enclosure_type", "enum", "NEMA ICS 6 Type 1",
        C("enclosure"), C("enclosure"))
    add(14, "2.2.2.1.e", "Paint color: ASTM D1535 light gray No. 61 or No. 49 over rust inhibitor.", "paint_finish",
        "enum", "ASTM D1535 light gray No. 61 or No. 49", C("paint"), C("paint"))
    add(15, "2.2.2.1.f", "Infrared viewing windows: install to allow the use of an infrared camera or thermal imager "
                         "direct line of sight to inspect electrical connections without requiring the opening of "
                         "panels and doors.", "ir_viewing_windows", "boolean", "required", C("ir"),
        M("Infrared viewing windows are not mentioned anywhere in the submittal (data sheet, construction, "
          "accessories or drawing)."))
    add(16, "2.2.2.1.f(1)", "The infrared viewing window must be a UL recognized component.",
        "ir_window_ul_recognized", "boolean", "required", C("ir_ul"),
        M("No infrared viewing windows offered, so no UL recognition data."))
    add(17, "2.2.2.3.a", "Bus bars: copper with silver-plated contact surfaces.", "bus_material", "enum",
        "copper, silver-plated contact surfaces", C("bus_material"),
        D("bus_material", "major", "Aluminum bus with tin-plated joints offered; copper with silver-plated contact "
                                   "surfaces required."))
    add(18, "2.2.2.3.a(2)", "Neutral bus: rated 100 percent of the main bus continuous current rating.",
        "neutral_bus_rating", "numeric", "100 percent of main bus", C("neutral"), C("neutral"))
    add(19, "2.2.2.3.c", "Main-bus (through bus): rated at the full ampacity of the main throughout the switchgear.",
        "through_bus_rating", "boolean", "full ampacity, no tapering", C("through_bus"), C("through_bus"))
    add(20, "2.2.2.3.d", "Minimum 6.35 mm by 50.8 mm one-quarter by 2 inch copper ground bus secured to each vertical "
                         "section along the entire length of the switchgear.", "ground_bus", "numeric",
        "copper, 1/4 x 2 in. minimum, full length", C("ground_bus"), C("ground_bus"))
    add(21, "2.2.2.4", "Provide the main section consisting of a drawout air power circuit breaker.", "main_device",
        "enum", "drawout air power circuit breaker", C("main_device"), C("main_device"))
    add(22, "2.2.2.5", "Provide the distribution sections consisting of drawout air power circuit breakers as "
                       "indicated.", "feeder_devices", "enum", "drawout air power circuit breakers",
        C("feeder_device"), C("feeder_device"))
    add(23, "2.2.3", "Low-voltage power circuit breakers must be listed to UL 1066.", "breaker_listing", "standard",
        "UL 1066", C("ul1066"), C("breaker_type"))
    add(24, "2.2.3.a", "IEEE C37.13. 120 Vac electrically operated drawout, unfused, low-voltage power circuit breaker "
                       "with a short-circuit current rating of 65,000 rms amperes symmetrical at 480 volts.",
        "breaker_interrupting_rating", "numeric", "65,000 A rms symmetrical at 480 V", C("aic"),
        D("aic", "major", "Breakers rated 50 kA at 480 V; 65 kA required."))
    add(25, "2.2.3.d", "Provide relays capable of communicating with Modbus TCP.", "relay_protocol", "enum",
        "Modbus TCP", C("relay"), C("relay"))
    add(26, "2.2.4", "Provide drawout compartment shutters to protect operators from accidental contact with breaker "
                     "stabs when the breaker is withdrawn from its cubicle.", "drawout_shutters", "boolean", "required",
        C("shutters"), C("shutters"))
    add(27, "2.2.4", "Provide each drawout breaker with four-position operation with each position clearly identified "
                     "by an indicator on the circuit breaker front panel as follows.", "drawout_positions", "enum",
        "connected / test / disconnected / withdrawn", C("positions"), C("positions"))
    add(28, "2.2.5.a", "Zone Selective Interlocking", "zone_selective_interlocking", "boolean", "required",
        C("zsi"), C("zsi"))
    add(29, "2.2.5.b(1)", "For each Main, Tie, or Feeder circuit breaker, provide a maintenance OFF-ON selector switch "
                          "on the breaker compartment door to temporarily switch the circuit breaker to ERMS-mode "
                          "tripping characteristics during maintenance activities.", "erms_switch", "boolean",
        "each main, tie and feeder", C("erms"), C("erms"))
    add(30, "2.2.6", "Provide a remote racking mechanism to allow an operator to rack a circuit breaker in or out from "
                     "at least 20 feet away from the front of the equipment.", "remote_racking_distance", "numeric",
        ">= 20 ft", C("remote_racking"), C("remote_racking"))
    add(31, "2.2.7", "Equip main and distribution breakers with a solid-state tripping system consisting of three "
                     "current sensors and a microprocessor-based trip unit that provides true rms sensing adjustable "
                     "time-current circuit protection.", "trip_unit_type", "prose", "true rms microprocessor trip units",
        C("trip_units"), C("trip_units"))
    add(32, "2.2.7.c", "Ground fault protection: residual type sensing.", "ground_fault_sensing", "enum", "residual",
        C("residual"), C("residual", "Sensing type is residual where ground fault is furnished; the missing feeder "
                                     "ground fault function is scored under AL-34."))
    add(33, "2.2.7.d(2)", "Main breakers: include short delay pick-up and time settings, instantaneous settings and "
                          "ground fault settings.", "main_trip_functions", "enum", "LSIG", C("lsig"),
        C("gf_note", "Main breakers are LSIG in the breaker schedule."))
    add(34, "2.2.7.d(3)", "Distribution breakers: include short delay pick-up and time settings, instantaneous "
                          "settings, and ground fault settings.", "feeder_trip_functions", "enum", "LSIG", C("lsig"),
        D("gf_note", "major", "Feeder and tie trip units are LSI in the breaker schedule; ground fault furnished on "
                              "main breakers only."))
    add(35, "2.2.7.d(5)", "Breakers: include provisions for communication via a network twisted pair cable for remote "
                          "monitoring and control. Provide the following communications protocol: Modbus.",
        "trip_unit_communication", "enum", "Modbus", C("trip_comm"), C("trip_comm"))
    add(36, "2.2.8.1", "Provide a digital multi-function meter on each main circuit breaker of each lineup.",
        "main_metering", "boolean", "meter on each main", C("meter"), C("meter"))
    add(37, "2.2.8.1.e", "Provide digital communications in a Modbus RTU protocol via a RS485 serial port.",
        "meter_protocol", "enum", "Modbus RTU via RS-485", C("meter_comm"), C("meter_comm"))
    add(38, "2.2.8.1.h", "Provide meter with a display of Total Harmonic Distortion (THD) measurement to a minimum of "
                         "the thirty-first order.", "meter_thd_order", "numeric", ">= 31st harmonic",
        C("thd", "63rd harmonic exceeds the 31st-order minimum."), C("thd"))
    add(39, "2.2.9", "Provide heaters of sufficient capacity to control moisture condensation in the section, 250 watts "
                     "minimum, and controlled by a thermostat and humidistat located in the section.", "space_heaters",
        "numeric", ">= 250 W per section, thermostat and humidistat", C("heaters"), C("heaters"))
    add(40, "2.8", "Provide a mimic bus on the front of the equipment to diagrammatically show the internal bus "
                   "structure of the lineup.", "mimic_bus", "boolean", "required", C("mimic"), C("mimic"))
    add(41, "1.5.2.b", "For the equipment specified herein, the manufacturer must be ISO 9001 certified.",
        "iso_9001", "standard", "ISO 9001", C("iso"), C("iso"))
    add(42, "1.6.1", "Submit Operation and Maintenance Manuals in accordance with Section 01 78 23 OPERATION AND "
                     "MAINTENANCE DATA.", "om_manuals", "document", "O&M data per Section 01 78 23 (SD-10)",
        D("om", "minor", "O&M manuals deferred to time of shipment; SD-10 data not included with this submittal."),
        C("om"))
    add(43, "1.6.3.b", "Quantity 1 - Electronic trip unit of each type and rating furnished; quantity 1 - circuit "
                       "breaker lifting device and racking crank for each lineup; quantity 10 - indicating lamps of "
                       "each type.", "spare_parts", "document", "trip units, lifting device and crank per lineup, "
                                                                "10 lamps per type",
        C("spares"), C("spares"))
    add(44, "1.7", "Provide a written manufacturer's warranty for the switchgear assemblies, including all components "
                   "and accessories furnished under this section, covering parts, labor, and travel for a period of 5 "
                   "years from the date of substantial completion.", "warranty", "numeric",
        "5 years from substantial completion, parts, labor and travel", C("warranty"),
        D("warranty", "major", "Standard warranty of 18 months from shipment (parts only) offered; 5 years from "
                               "substantial completion required."))
    add(45, "2.5.3", "Furnish reports which include results of production tests performed on the actual equipment for "
                     "this project.", "production_test_reports", "document", "required", C("production_tests"),
        C("production_tests"))
    return r


def beta_requirements() -> list[Req]:
    r = []

    def add(i, clause, text, attribute, kind, spec_value, p: Exp, q: Exp):
        r.append(Req(f"BE-{i:02d}", clause, text, attribute, kind, spec_value, {"P": p, "Q": q}))

    add(1, "2.2", "NEMA PB 2 and UL 891.", "construction_standards", "standard", "NEMA PB 2; UL 891",
        C("std"), C("std"))
    add(2, "2.2.1.a", "Voltage rating: 480Y/277 volts AC, three-phase, 4-wire.", "system_voltage", "enum",
        "480Y/277 V, 3-phase, 4-wire", C("voltage"), C("voltage"))
    add(3, "2.2.1.b", "Continuous current rating of the main bus: 3000 amperes (SWBD-1); 2000 amperes (SWBD-2).",
        "main_bus_continuous_rating", "numeric", "SWBD-1 3000 A; SWBD-2 2000 A", C("main_bus"),
        C("main_bus", "SWBD-1 data sheet 3000 A; SWBD-2 data sheet 2000 A."))
    add(4, "2.2.1.c", "Short-circuit current rating: 50,000 rms symmetrical amperes (SWBD-1); 42,000 rms symmetrical "
                      "amperes (SWBD-2).", "short_circuit_current_rating", "numeric", "SWBD-1 50 kA; SWBD-2 42 kA",
        C("sccr", "SWBD-1 65 kA exceeds 50 kA; SWBD-2 42 kA meets 42 kA."),
        D("sccr", "major", "SWBD-1 offered at 42 kA rms sym; 50 kA required. SWBD-2 (42 kA) complies."))
    add(5, "2.2.1.d", "UL listed and labeled.", "ul_label", "boolean", "required", C("ul"), C("ul"))
    add(6, "2.2.2.a", "Switchboard: consisting of one or more vertical sections bolted together to form a rigid "
                      "assembly and front and rear aligned.", "section_alignment", "enum", "front and rear aligned",
        C("aligned"), C("aligned"))
    add(7, "2.2.2.c", "Front and rear aligned switchboards: rear accessible load connections.",
        "load_connection_access", "enum", "rear accessible", C("rear_access"), C("rear_access"))
    add(8, "2.2.2.1.a", "Enclosure: NEMA ICS 6 Type 1.", "enclosure_type", "enum", "NEMA ICS 6 Type 1",
        C("enclosure"), C("enclosure"))
    add(9, "2.2.2.1.e", "Paint color: ASTM D1535 light gray No. 61 or No. 49 over rust inhibitor.", "paint_finish",
        "enum", "ASTM D1535 light gray No. 61 or No. 49", C("paint"), C("paint"))
    add(10, "2.2.2.2.a", "Bus bars: copper with silver-plated contact surfaces.", "bus_material", "enum",
        "copper, silver-plated contact surfaces", C("bus_material"),
        D("bus_material", "major", "Aluminium (EC grade) busbars with tin-plated joints offered; copper with "
                                   "silver-plated contact surfaces required."))
    add(11, "2.2.2.2.a(2)", "Neutral bus: rated 100 percent of the main bus continuous current rating.",
        "neutral_bus_rating", "numeric", "100 percent of main bus", C("neutral"), C("neutral"))
    add(12, "2.2.2.2.c", "Main-bus (through bus): rated at the full ampacity of the main throughout the switchboard.",
        "through_bus_rating", "boolean", "full ampacity", C("through_bus"), C("through_bus"))
    add(13, "2.2.2.2.d", "Minimum 6.35 mm by 50.8 mm one-quarter by 2 inch copper ground bus secured to each vertical "
                         "section along the entire length of the switchboard.", "ground_bus", "numeric",
        "copper, 1/4 x 2 in. minimum, full length", C("ground_bus"), C("ground_bus"))
    add(14, "2.2.2.3", "Provide the main section consisting of an individually mounted drawout insulated-case circuit "
                       "breaker.", "main_device", "enum", "individually mounted drawout ICCB", C("main_device"),
        C("main_device"))
    add(15, "2.2.2.4", "Provide the distribution sections consisting of molded-case circuit breakers as indicated.",
        "feeder_devices", "enum", "molded-case circuit breakers", C("feeder_device"), C("feeder_device"))
    add(16, "2.2.3.1.a", "UL 489. UL listed and labeled, 100 percent rated main breaker, electrically operated, low "
                         "voltage, insulated-case circuit breaker, with a short-circuit current rating of 50,000 "
                         "(SWBD-1) and 42,000 (SWBD-2) rms symmetrical amperes at 480 volts.", "main_breaker_rating",
        "numeric", "SWBD-1 50 kA; SWBD-2 42 kA at 480 V", C("main_aic", "65 kA (SWBD-1) and 50 kA (SWBD-2)."),
        C("main_aic", "Incomer ICCB 65 kA at 480 V on both switchboards."))
    add(17, "2.2.3.1.c", "Series rated circuit breakers are unacceptable.", "series_rating", "boolean",
        "fully rated, no series ratings", C("series"), C("series"))
    add(18, "2.2.3.2.a", "UL 489. UL listed and labeled, standard rated branch breakers, manually operated, low "
                         "voltage molded-case circuit breaker, with a short-circuit current rating of 50,000 (SWBD-1) "
                         "and 42,000 (SWBD-2) rms symmetrical amperes at 480 volts.", "feeder_breaker_rating",
        "numeric", "SWBD-1 50 kA; SWBD-2 42 kA at 480 V", C("mccb_aic"),
        C("mccb_aic", "Feeder MCCBs 50 kA at 480 V on both switchboards."))
    add(19, "2.2.4", "Provide drawout breakers for the main circuit breaker of each switchboard.",
        "main_breaker_drawout", "boolean", "drawout main on each switchboard", C("drawout"), C("drawout"))
    add(20, "2.2.5", "Equip main and distribution breakers as indicated with a solid-state tripping system consisting "
                     "of three current sensors and a microprocessor-based trip unit that provides true rms sensing "
                     "adjustable time-current circuit protection.", "trip_unit_type", "prose",
        "true rms microprocessor trip units", C("trip_units"), C("trip_units"))
    add(21, "2.2.5.d(2)", "Main breakers: include short delay pick-up and time settings, instantaneous settings and "
                          "ground fault settings.", "main_trip_functions", "enum", "LSIG", C("main_lsig"),
        C("main_lsig"))
    add(22, "2.2.5.d(5)", "Main Breakers: include provisions for communication via a network twisted pair cable for "
                          "remote monitoring and control. Provide the following communications protocol: Modbus.",
        "trip_unit_communication", "enum", "Modbus", C("trip_comm"), C("trip_comm"))
    add(23, "2.2.5.d(6)", "For electronic trip units that are rated for or can be adjusted to 1,200 amperes or higher, "
                          "provide arc energy reduction capability with an energy-reducing maintenance switch with "
                          "local status indicator.", "arc_energy_reduction", "boolean", "required >= 1200 A",
        C("erms"), C("erms"))
    add(24, "2.2.6.1.e", "Provide digital communications in a Modbus RTU protocol via a RS485 serial port.",
        "meter_protocol", "enum", "Modbus RTU via RS-485", C("meter_comm"), C("meter_comm"))
    add(25, "2.2.6.1.h", "Provide meter with a display of Total Harmonic Distortion (THD) measurement to a minimum of "
                         "the thirty-first order.", "meter_thd_order", "numeric", ">= 31st harmonic", C("thd"),
        C("thd"))
    add(26, "2.7", "Provide a mimic bus on the front of the equipment to diagrammatically show the internal bus "
                   "structure of the lineup.", "mimic_bus", "boolean", "required", C("mimic"), C("mimic"))
    add(27, "1.6.3.b", "Quantity 1 - Molded-case circuit breaker of each frame size and trip rating used for feeders "
                       "rated 250 amperes and below; quantity 6 - indicating lamps of each type; quantity 1 - touch-up "
                       "paint kit.", "spare_parts", "document", "MCCBs <= 250 A, 6 lamps per type, paint kit",
        C("spares"), C("spares"))
    add(28, "1.7", "Provide a written manufacturer's warranty for the switchboards, including all components and "
                   "accessories furnished under this section, covering parts, labor, and travel for a period of 3 years "
                   "from the date of substantial completion.", "warranty", "numeric",
        "3 years from substantial completion, parts, labor and travel", C("warranty"), C("warranty"))
    return r


# --------------------------------------------------------------------------------------------
# 8. Rendering, verification and output
# --------------------------------------------------------------------------------------------

@dataclass
class Submittal:
    code: str
    package: str
    vendor: str
    file: Path
    number: str
    date: str
    theme: Callable[[], Theme]
    compose: Callable[[Doc], None]
    title: str
    expected_code: str
    rationale: str
    doc: Doc | None = None
    pages: list[str] = field(default_factory=list)
    located: dict[str, int] = field(default_factory=dict)


def render_submittal(sub: Submittal) -> None:
    def build(pages):
        d = Doc(sub.theme(), pages)
        sub.compose(d)
        build_pdf(sub.file, d.t, d.story,
                  {"title": sub.title, "author": sub.vendor,
                   "subject": f"Submittal {sub.number} - sample vendor document for the Plumb test packages "
                              f"(fictional company)"})
        return d

    d = build(None)
    texts = pdf_page_texts(sub.file)
    heading_pages = {}
    for h in d.headings:
        hits = [i + 1 for i, t in enumerate(texts) if norm(h) in t]
        if not hits:
            raise SystemExit(f"{sub.code}: heading not found in PDF: {h}")
        heading_pages[h] = hits[0]
    d = build(heading_pages)                      # second pass fills in the contents page numbers
    texts = pdf_page_texts(sub.file)
    for h, p in heading_pages.items():
        if norm(h) not in texts[p - 1]:
            raise SystemExit(f"{sub.code}: pagination changed between passes ({h})")
    sub.doc, sub.pages = d, texts
    for key, ev in d.ev.items():
        target = norm(ev.text)
        hits = [i + 1 for i, t in enumerate(texts)
                if (target in t or squash(target) in squash(t)) and (ev.anchor is None or norm(ev.anchor) in t)]
        if not hits:
            raise SystemExit(f"{sub.code}: evidence '{key}' not found in extracted text: {ev.text}")
        sub.located[key] = hits[0]


def spec_locator(pdf_path: Path, paras: list) -> Callable[[str, str], int]:
    """Return f(clause, text) -> page of the requirement in the project-edition PDF.

    The body is walked paragraph by paragraph (after the table of contents) so that repeated phrases
    resolve to the occurrence that belongs to the requested clause.
    """
    texts = pdf_page_texts(pdf_path)
    full, starts = "", []
    for t in texts:
        starts.append(len(full))
        full += t + " "
    marker = "-- End of Section Table of Contents --"
    cursor = full.index(marker) + len(marker)
    para_pos: list[tuple[object, int]] = []
    for p in paras:
        if p.kind in ("end",):
            continue
        words = norm(mps.paragraph_text(p)).split()
        probe = " ".join(words[:6])
        pos = full.find(probe, cursor)
        if pos < 0:
            raise SystemExit(f"spec paragraph not found in PDF text: {probe}")
        para_pos.append((p, pos))
        cursor = pos + len(probe)

    def page_at(pos: int) -> int:
        page = 1
        for i, s in enumerate(starts):
            if pos >= s:
                page = i + 1
        return page

    def locate(clause: str, text: str) -> int:
        cands = [(p, pos) for p, pos in para_pos if p.clause == clause and p.kind != "heading"
                 and norm(text) in norm(p.text)]
        if not cands:
            raise SystemExit(f"requirement text is not verbatim in clause {clause}: {text}")
        p, pos = cands[0]
        words = norm(text).split()
        for n in (len(words), 12, 8, 5, 3):
            probe = " ".join(words[:n])
            hit = full.find(probe, pos)
            if hit >= 0:
                return page_at(hit)
        raise SystemExit(f"requirement not located in spec PDF: {clause} {text}")

    return locate


def review_code(verdicts: list[Exp]) -> str:
    if any(e.verdict == "MISSING" or (e.verdict == "DEVIATES" and e.severity == "major") for e in verdicts):
        return "Revise and Resubmit"
    if any(e.verdict == "DEVIATES" for e in verdicts):
        return "Approved as Noted"
    return "Approved"


VERDICT_DEFS = {
    "COMPLIES": "The submittal states a value or feature that meets or exceeds the requirement.",
    "DEVIATES": "The submittal addresses the requirement but offers something that does not meet it "
                "(severity major = technical or contractual shortfall; minor = documentation or timing item that "
                "can be resolved without resubmittal).",
    "MISSING": "The submittal does not address the requirement anywhere (evidence is null).",
}
REVIEW_CODE_RULES = {
    "Approved": "Every requirement COMPLIES.",
    "Approved as Noted": "Only minor deviations; they are noted on the review and corrected without resubmittal.",
    "Revise and Resubmit": "At least one major deviation or one MISSING requirement.",
}


def write_gold(pkg_key: str, spec_pdf: Path, subs: list[Submittal], reqs: list[Req], out: Path) -> dict:
    pkg = MANIFEST["packages"][pkg_key]
    packages = mps.load_packages()
    ed = mps.build_edition(packages[pkg_key])
    locate = spec_locator(spec_pdf, ed.paras)
    by_code = {s.code: s for s in subs}
    req_out = []
    for rq in reqs:
        page = locate(rq.clause, rq.text)
        exp_out = {}
        for code, e in rq.expected.items():
            sub = by_code[code]
            item: dict = {"verdict": e.verdict}
            if e.verdict == "DEVIATES":
                item["severity"] = e.severity
            if e.key is None:
                if e.verdict != "MISSING":
                    raise SystemExit(f"{rq.id}/{code}: evidence key required for {e.verdict}")
                item["page"] = None
                item["evidence"] = None
            else:
                if e.verdict == "MISSING":
                    raise SystemExit(f"{rq.id}/{code}: MISSING must not carry evidence")
                if e.key not in sub.doc.ev:
                    raise SystemExit(f"{rq.id}/{code}: unknown evidence key {e.key}")
                item["page"] = sub.located[e.key]
                item["evidence"] = sub.doc.ev[e.key].text
            if e.note:
                item["note"] = e.note
            exp_out[code] = item
        entry = {"id": rq.id, "clause": rq.clause, "page": page, "text": rq.text, "attribute": rq.attribute,
                 "kind": rq.kind}
        if rq.spec_value:
            entry["spec_value"] = rq.spec_value
        entry["expected"] = exp_out
        req_out.append(entry)

    sub_out = {}
    for s in subs:
        verdicts = [rq.expected[s.code] for rq in reqs]
        code = review_code(verdicts)
        if code != s.expected_code:
            raise SystemExit(f"{s.code}: computed review code {code} != expected {s.expected_code}")
        counts = {v: sum(1 for e in verdicts if e.verdict == v) for v in ("COMPLIES", "DEVIATES", "MISSING")}
        sub_out[s.code] = {"vendor": s.vendor, "file": str(s.file.relative_to(ROOT)), "submittal_no": s.number,
                           "date": s.date, "pages": len(s.pages), "expected_review_code": code,
                           "verdict_counts": counts, "rationale": s.rationale}
    gold = {
        "package": pkg_key,
        "package_id": pkg["package_id"],
        "package_name": pkg["package_name"],
        "spec": {"file": str(spec_pdf.relative_to(ROOT)), "section": pkg["spec_section"],
                 "source": pkg["spec_source"]},
        "notes": "Requirement text is verbatim from the project edition of the spec; page numbers are 1-based PDF "
                 "pages. Evidence is a verbatim snippet of the submittal text (table cells of one row joined by "
                 "single spaces); whitespace may differ from a given text extractor.",
        "verdict_definitions": VERDICT_DEFS,
        "review_code_rules": REVIEW_CODE_RULES,
        "submittals": sub_out,
        "requirements": req_out,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w") as f:
        f.write(f"# Ground truth for the {pkg_key} submittal review. Generated by scripts/make_submittals.py.\n")
        yaml.safe_dump(gold, f, sort_keys=False, allow_unicode=True, width=120)
    return gold


def write_labeling_sheet(gold: dict, out: Path) -> int:
    rows = 0
    with out.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "clause", "requirement_text", "submittal", "evidence_snippet", "labeler_1_verdict",
                    "labeler_2_verdict"])
        for rq in gold["requirements"]:
            for code, e in rq["expected"].items():
                w.writerow([rq["id"], rq["clause"], rq["text"], code, e["evidence"] or "", "", ""])
                rows += 1
    return rows


def check_outputs(subs: list[Submittal]) -> None:
    """The Meridian package must stay silent on IR windows (the gold verdict is MISSING)."""
    meridian = next(s for s in subs if s.code == "C")
    low = " ".join(meridian.pages).lower()
    for word in ("infrared", "ir window", "viewing window", "thermograph"):
        if word in low:
            raise SystemExit(f"Meridian submittal must be silent on IR windows, found '{word}'")


def main() -> None:
    A, Cb = ALPHA["bidders"]["A"], ALPHA["bidders"]["C"]
    P, Q = BETA["bidders"]["P"], BETA["bidders"]["Q"]
    subs = [
        Submittal("A", "alpha", plain(A["name"]), PKG_DIR / "alpha" / "submittals" / "A_Ridgeline_SWGR_Submittal.pdf",
                  "26 23 00-001 Rev 0", "2026-12-01", theme_A, compose_A,
                  "Submittal 26 23 00-001 Rev 0 - SWGR-1A/1B Low-Voltage Switchgear - Ridgeline Power Systems",
                  "Approved as Noted",
                  "All technical requirements comply. O&M manuals (SD-10, 1.6.1) are deferred to time of shipment; "
                  "note on the review and require them before shipment."),
        Submittal("C", "alpha", plain(Cb["name"]), PKG_DIR / "alpha" / "submittals" / "C_Meridian_SWGR_Submittal.pdf",
                  "26 23 00-001 Rev 0", "2026-12-02", theme_C, compose_C,
                  "Submittal 26 23 00-001 Rev 0 - MLV-2 Series Switchgear - Meridian Switchgear Co.",
                  "Revise and Resubmit",
                  "50 kA short-circuit, bracing, withstand and breaker ratings (65 kA required); aluminum tin-plated "
                  "bus (copper silver-plated required); arc-resistant Type 2 (Type 2B required); no infrared viewing "
                  "windows; ground fault on mains only (mains and feeders required); 18-month warranty from shipment "
                  "(5 years from substantial completion required)."),
        Submittal("P", "beta", plain(P["name"]), PKG_DIR / "beta" / "submittals" / "P_Konkan_SWBD_Submittal.pdf",
                  "26 24 13-001 Rev R0", "2026-12-03", theme_P, compose_P,
                  "Technical Submittal 26 24 13-001 R0 - SWBD-1 & SWBD-2 - Konkan Electricals",
                  "Approved", "All checked requirements comply (SWBD-1 offered at 65 kA, above the 50 kA required)."),
        Submittal("Q", "beta", plain(Q["name"]), PKG_DIR / "beta" / "submittals" / "Q_Vector_SWBD_Submittal.pdf",
                  "26 24 13-001 Rev 0", "2026-12-02", theme_Q, compose_Q,
                  "Technical Submittal VSW-P2611-TS-01 Rev 0 - SWBD-1 & SWBD-2 - Vector Switchgear Works",
                  "Revise and Resubmit",
                  "Aluminium busbars (copper required); SWBD-1 short-circuit current rating 42 kA (50 kA required)."),
    ]
    manifest_codes = {"A": "Approved as Noted", "C": "Revise and Resubmit", "P": "Approved", "Q": "Revise and Resubmit"}
    for s in subs:
        if s.expected_code != manifest_codes[s.code] or manifest_codes[s.code] not in (
                ALPHA["submittals"].get(s.code, "") + BETA["submittals"].get(s.code, "")):
            raise SystemExit(f"{s.code}: expected review code disagrees with the manifest")
        render_submittal(s)
        print(f"{s.code}: {s.file.relative_to(ROOT)} | {len(s.pages)} pages | {len(s.doc.ev)} evidence phrases")
    check_outputs(subs)

    alpha_gold = write_gold("alpha", PKG_DIR / "alpha" / "spec" / "Section_26_23_00_Project_Alpha.pdf",
                            [s for s in subs if s.package == "alpha"], alpha_requirements(),
                            PKG_DIR / "alpha" / "truth" / "compliance_gold.yaml")
    beta_gold = write_gold("beta", PKG_DIR / "beta" / "spec" / "Section_26_24_13_Project_Beta.pdf",
                           [s for s in subs if s.package == "beta"], beta_requirements(),
                           PKG_DIR / "beta" / "truth" / "compliance_gold.yaml")
    n = write_labeling_sheet(alpha_gold, PKG_DIR / "alpha" / "truth" / "labeling_sheet.csv")
    for g in (alpha_gold, beta_gold):
        codes = ", ".join(f"{k}={v['expected_review_code']} {v['verdict_counts']}" for k, v in g["submittals"].items())
        print(f"{g['package']}: {len(g['requirements'])} gold requirements | {codes}")
    print(f"alpha labeling sheet: {n} rows")


if __name__ == "__main__":
    main()
