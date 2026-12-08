"""Builds Plumb_Pitch_Deck.pptx (16:9).

Run from this folder:
    uv run --with python-pptx --with pillow python build_deck.py
    soffice --headless --convert-to pdf Plumb_Pitch_Deck.pptx

The Results and Cost slides read ../out/bench/summary.json when it comes from a live
run (at least one model call). Otherwise they show only what is verified without a model.
Set TEAM="Name (College), ..." to fill the team line on the title slide.
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Emu, Inches, Pt

HERE = Path(__file__).resolve().parent
SUMMARY = HERE.parent / "out" / "bench" / "summary.json"
OUT = HERE / "Plumb_Pitch_Deck.pptx"

INK = RGBColor(0x1D, 0x24, 0x33)
MUTED = RGBColor(0x5B, 0x64, 0x75)
LINE = RGBColor(0xD8, 0xDE, 0xE8)
PANEL = RGBColor(0xF3, 0xF6, 0xFA)
BLUE = RGBColor(0x25, 0x7D, 0xE0)
ORANGE = RGBColor(0xF4, 0x72, 0x30)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
FONT = "Arial"
MONO = "Courier New"

prs = Presentation()
prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
BLANK = prs.slide_layouts[6]
W = 13.333


# ----------------------------------------------------------------------------- helpers

def text(slide, x, y, w, h, runs, size=18, color=INK, bold=False, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP,
         font=FONT, spacing=1.1, space_after=6):
    """runs: a string, or a list of paragraphs; a paragraph is a string or a list of (text, {style}) pieces."""
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = Inches(0.05)
    tf.margin_top = tf.margin_bottom = Inches(0.03)
    paras = [runs] if isinstance(runs, str) else runs
    for i, para in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = spacing
        p.space_after = Pt(space_after)
        pieces = [(para, {})] if isinstance(para, str) else para
        for t, st in pieces:
            r = p.add_run()
            r.text = t
            f = r.font
            f.name = st.get("font", font)
            f.size = Pt(st.get("size", size))
            f.bold = st.get("bold", bold)
            f.color.rgb = st.get("color", color)
    return tb


def box(slide, x, y, w, h, fill=PANEL, line=None, shape=MSO_SHAPE.ROUNDED_RECTANGLE, radius=0.08):
    s = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    s.fill.solid()
    s.fill.fore_color.rgb = fill
    if line is None:
        s.line.fill.background()
    else:
        s.line.color.rgb = line
        s.line.width = Pt(1.25)
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        s.adjustments[0] = radius
    s.shadow.inherit = False
    sp = s._element.spPr
    sp.append(sp.makeelement("{http://schemas.openxmlformats.org/drawingml/2006/main}effectLst", {}))
    s.text_frame.text = ""
    return s


def arrow(slide, x1, y1, x2, y2, color=MUTED):
    c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    c.line.color.rgb = color
    c.line.width = Pt(1.5)
    ln = c.line._get_or_add_ln()
    tail = ln.makeelement("{http://schemas.openxmlformats.org/drawingml/2006/main}tailEnd", {"type": "triangle", "w": "med", "len": "med"})
    ln.append(tail)
    return c


def slide_base(title, kicker=None, number=None):
    s = prs.slides.add_slide(BLANK)
    if kicker:
        text(s, 0.7, 0.45, 11.5, 0.4, kicker.upper(), size=13, color=BLUE, bold=True)
    text(s, 0.7, 0.78, 12.0, 1.0, title, size=32, bold=True)
    if number:
        text(s, W - 1.4, 7.0, 0.8, 0.3, str(number), size=11, color=MUTED, align=PP_ALIGN.RIGHT)
    text(s, 0.7, 7.0, 6, 0.3, "Plumb  ·  Kaya AI Grand Challenge, Track 03", size=11, color=MUTED)
    return s


def money(v):
    return f"${v:,.0f}"


# ----------------------------------------------------------------------------- results source

def live_summary():
    """The benchmark summary, only if it comes from a run that actually called the model."""
    if not SUMMARY.is_file():
        return None
    try:
        data = json.loads(SUMMARY.read_text())
    except (OSError, ValueError):
        return None
    pkgs = data.get("packages") or []
    if not any(((p.get("cost") or {}).get("llm_calls") or 0) + ((p.get("cost") or {}).get("cache_hits") or 0) > 0 for p in pkgs):
        return None
    return data


def pct(x):
    return "n/a" if x is None else f"{x * 100:.0f}%"


def frac(r):
    if not r or not r.get("n"):
        return "n/a"
    return f"{pct(r.get('rate'))} ({r['hits']}/{r['n']})"


def get(d, *path):
    for k in path:
        if not isinstance(d, dict) or k not in d:
            return None
        d = d[k]
    return d


SUM = live_summary()

# ----------------------------------------------------------------------------- 1. title

s = prs.slides.add_slide(BLANK)
box(s, 0, 0, 0.28, 7.5, fill=BLUE, shape=MSO_SHAPE.RECTANGLE)
text(s, 1.0, 1.55, 11, 1.4, "Plumb", size=72, bold=True)
text(s, 1.0, 2.85, 11, 0.8, "Procurement specialists that show their work", size=30, color=INK)
text(s, 1.0, 3.75, 11, 1.2, [
    "Bid leveling, submittal compliance, lead-time forecasts and delivery risk for construction",
    "procurement. Every number cites its page; anything uncertain goes to a person.",
], size=18, color=MUTED, space_after=2)
text(s, 1.0, 5.25, 11, 0.4, "Kaya AI Grand Challenge  ·  Track 03: Vertical Agents (Amber sub-agents)  ·  Students division",
     size=16, color=INK, bold=True)
text(s, 1.0, 5.7, 11, 0.4, "Team: " + (os.environ.get("TEAM") or "[names]"), size=16, color=MUTED)
text(s, 1.0, 6.15, 11, 0.4, "github.com/Ritvik-Mod/plumb", size=14, color=BLUE)

# ----------------------------------------------------------------------------- 2. problem

s = slide_base("A switchgear package is won or lost in the fine print", "The problem", 2)
cols = [
    ("Bids don't line up",
     ["Six bids arrive as letters, tables, emails, scans and Excel forms.",
      "Exclusions sit in a footnote: freight, startup, warranty.",
      "The cheapest bid on paper is often not the cheapest bid."]),
    ("Deviations get missed",
     ["Hundreds of spec lines are checked by hand against vendor data.",
      "\"50 kA\" where the spec says 65 kA is one line on one page.",
      "Miss it and the wrong gear is built."]),
    ("Long-lead gear slips",
     ["Switchgear, transformers and generators take 30 to 70+ weeks.",
      "One returned submittal adds weeks before the factory starts.",
      "On a data center job, late gear delays energization."]),
]
for i, (head, lines) in enumerate(cols):
    x = 0.7 + i * 4.05
    box(s, x, 2.05, 3.8, 4.3)
    box(s, x, 2.05, 3.8, 0.09, fill=BLUE if i < 2 else ORANGE, shape=MSO_SHAPE.RECTANGLE)
    text(s, x + 0.3, 2.35, 3.3, 0.6, head, size=21, bold=True)
    text(s, x + 0.3, 3.1, 3.25, 3.1, lines, size=16, color=INK, space_after=12)
text(s, 0.7, 6.45, 12, 0.45, "Procurement teams do all three by hand, for every package, under schedule pressure.", size=16, color=MUTED)

# ----------------------------------------------------------------------------- 3. what Plumb is

s = slide_base("Four specialists and a conductor, all callable over MCP", "What Plumb is", 3)
inputs = ["RFQ + bids\n(PDF, scan, email, Excel)", "Spec + submittals", "Quoted lead times\n+ published ranges", "Equipment schedule\n(xlsx / csv)"]
tools = [("level_bids", "true cost of every bid"), ("check_submittal", "spec line by line"),
         ("forecast_lead_time", "P10 / P50 / P90 weeks"), ("assess_delivery_risk", "P(late), order-by date")]
y0, dy = 2.0, 1.15
for i, (inp, (tool, what)) in enumerate(zip(inputs, tools)):
    y = y0 + i * dy
    box(s, 0.7, y, 2.75, 0.92, fill=WHITE, line=LINE)
    text(s, 0.8, y, 2.55, 0.92, inp, size=13, color=MUTED, anchor=MSO_ANCHOR.MIDDLE, align=PP_ALIGN.CENTER, space_after=0)
    arrow(s, 3.5, y + 0.46, 4.05, y + 0.46)
    box(s, 4.1, y, 3.35, 0.92, fill=PANEL)
    text(s, 4.25, y + 0.08, 3.1, 0.45, tool, size=16, bold=True, font=MONO, color=INK, space_after=0)
    text(s, 4.25, y + 0.47, 3.1, 0.4, what, size=13, color=MUTED, space_after=0)
    arrow(s, 7.5, y + 0.46, 8.1, 3.0 + 0.85)
box(s, 8.15, 2.75, 2.15, 2.2, fill=BLUE)
text(s, 8.2, 2.85, 2.05, 2.0, [[("review_package", {"bold": True, "font": MONO, "size": 15, "color": WHITE})],
                               [("cross-checks the specialists' answers", {"size": 13, "color": WHITE})]],
     anchor=MSO_ANCHOR.MIDDLE, align=PP_ALIGN.CENTER)
outs = ["Award recommendation\nwith reasons", "Conflicts between\nspecialists", "Clarification emails,\nwaiting for approval"]
for i, o in enumerate(outs):
    y = 2.15 + i * 1.15
    arrow(s, 10.35, 3.85, 10.75, y + 0.45)
    box(s, 10.8, y, 1.95, 0.9, fill=WHITE, line=LINE)
    text(s, 10.85, y, 1.85, 0.9, o, size=12, color=INK, anchor=MSO_ANCHOR.MIDDLE, align=PP_ALIGN.CENTER, space_after=0)
text(s, 0.7, 6.5, 12, 0.4, "Each tool also runs on its own; one tool's output feeds the next.", size=14, color=MUTED)

# ----------------------------------------------------------------------------- 4. the Alpha story

s = slide_base("On the sample package, the cheapest bid lost", "Example: 480 V switchgear, six bids", 4)
rows = [
    ("C  Meridian", 1688900, 1788150, "Blocked", "Excludes freight, startup and testing, extended warranty; submittal must be resubmitted"),
    ("E  Trident", 1799000, 1809500, "Blocked", "Qualification conflicts with the spec; bid lapses before award"),
    ("A  Ridgeline", 1842600, 1842600, "Recommended", "Lowest leveled bid with no blocking issue"),
    ("F  Bluegrass", 1823750, 1845400, "", "Silent on training and spare parts, priced in"),
    ("B  Halverson", 1796400, 1849200, "Blocked", "Bid lapses before the planned award"),
    ("D  Cobalt", 1911250, 1911250, "", "Complete, but highest"),
]
hx = [0.7, 2.6, 4.2, 5.8, 7.75]
heads = ["Bidder", "On paper", "Leveled", "Status", "Why"]
for x, hd in zip(hx, heads):
    text(s, x, 1.95, 2.0, 0.35, hd, size=13, color=MUTED, bold=True)
for i, (b, paper, lev, status, why) in enumerate(rows):
    y = 2.35 + i * 0.6
    if status == "Recommended":
        box(s, 0.6, y - 0.04, 12.1, 0.56, fill=RGBColor(0xE6, 0xF0, 0xFC), shape=MSO_SHAPE.RECTANGLE)
    text(s, hx[0], y + 0.04, 2.0, 0.45, b, size=15, bold=status == "Recommended")
    text(s, hx[1], y + 0.04, 1.6, 0.45, money(paper), size=15, color=MUTED)
    text(s, hx[2], y + 0.04, 1.6, 0.45, money(lev), size=15, bold=True)
    col = BLUE if status == "Recommended" else ORANGE if status == "Blocked" else MUTED
    text(s, hx[3], y + 0.04, 1.95, 0.45, ("✓ " if status == "Recommended" else "✕ " if status == "Blocked" else "") + status,
         size=15, color=col, bold=bool(status))
    text(s, hx[4], y + 0.04, 5.0, 0.5, why, size=13, color=INK)
text(s, 0.7, 6.05, 12, 0.8, [
    [("C was $153,700 below A on paper. ", {"bold": True}),
     ("Its three exclusions are priced at what the other bidders charged ($20,250 + $46,000 + $33,000), and its submittal "
      "offers aluminum bus, 50 kA bracing and an 18-month warranty where the spec asks for copper, 65 kA and 5 years.", {})],
], size=14, color=INK)

# ----------------------------------------------------------------------------- 5. trust

s = slide_base("Every answer is checkable; doubt goes to a person", "Trust", 5)
items = [
    ("Quotes are checked by code", "The model must copy the words it relied on. Code finds them on the cited page and rejects a quote whose numbers differ from the page."),
    ("Rules first, model second", "Unit-aware comparisons (50 kA against 65,000 A) and text rules (aluminum against copper) decide where they can. Each finding says which decided."),
    ("No invented prices", "A missing scope item is priced at the median of the other bidders' quotes. With no basis, Plumb asks the estimator."),
    ("Confidence from signals", "Built from checkable signals: how the answer was reached, whether its quote was found, OCR, a second reading. Calibrated against answer keys."),
    ("It asks when it should", "Below 0.70 confidence, or 0.80 for critical requirements such as ratings and materials, an answer goes to a person with the exact question to ask."),
    ("Emails wait for approval", "Clarification emails are drafted with the clause and page, and wait for approval. Approving saves an .eml; nothing is sent."),
]
for i, (h, b) in enumerate(items):
    cx, cy = 0.7 + (i % 3) * 4.05, 2.0 + (i // 3) * 2.35
    box(s, cx, cy, 3.8, 2.15)
    text(s, cx + 0.25, cy + 0.18, 3.35, 0.5, h, size=17, bold=True, color=BLUE if i != 4 else ORANGE)
    text(s, cx + 0.25, cy + 0.72, 3.35, 1.4, b, size=13, color=INK)

# ----------------------------------------------------------------------------- 6. delivery risk

s = slide_base("Delivery risk: a range of arrival dates, not one guess", "Lead time and schedule", 6)
text(s, 0.7, 1.95, 5.6, 4.6, [
    "For every schedule line, 20,000 simulated runs add up what is still ahead: submittal review (with a chance of being sent back), manufacturing and shipping.",
    "The vendor's quote sets the middle of the lead-time forecast; published market ranges set how long the slow tail is.",
    "Output per item: chance of arriving late, P10 / P50 / P90 arrival dates, the latest order date that keeps an 80% chance of being on time, and actions.",
], size=16, color=INK, space_after=14)
cards = [
    ("TX-1B  transformer", "98%", "chance of arriving after its 31 Jan 2028 need date if ordered on its planned date, 1 Feb 2027 (quoted 60-70 weeks).",
     "Action: the 80% order-by date has passed. Place the PO now and ask for an expedited production slot.", ORANGE),
    ("CH-1..3  chillers", "10%", "chance of being late. Approved 12 Aug 2026, likely arrival 7 Apr 2027 against a 1 Jun 2027 need date.",
     "The approval date on the schedule starts the factory clock, so an on-time item is not flagged.", BLUE),
]
for i, (h, big, body, act, col) in enumerate(cards):
    y = 1.95 + i * 2.45
    box(s, 6.75, y, 5.9, 2.25, fill=PANEL)
    text(s, 7.0, y + 0.15, 3.5, 0.4, h, size=15, bold=True, color=MUTED)
    text(s, 7.0, y + 0.5, 1.6, 0.9, big, size=40, bold=True, color=col)
    text(s, 8.6, y + 0.55, 3.9, 1.0, body, size=13, color=INK)
    text(s, 7.0, y + 1.5, 5.5, 0.7, act, size=12, color=MUTED)
text(s, 0.7, 6.55, 12, 0.4, "From the sample equipment schedule, evaluated as of 5 Dec 2026.", size=12, color=MUTED)

# ----------------------------------------------------------------------------- 7. MCP

s = slide_base("Amber calls Plumb like any other tool", "Integration", 7)
cfg = ('{\n  "mcpServers": {\n    "plumb": {\n      "command": "uv",\n'
       '      "args": ["run", "--directory",\n               "/path/to/plumb",\n               "plumb", "serve"]\n    }\n  }\n}')
box(s, 0.7, 1.95, 6.0, 3.55, fill=RGBColor(0x1D, 0x24, 0x33))
text(s, 0.95, 2.1, 5.6, 3.3, cfg.split("\n"), size=14, font=MONO, color=WHITE, space_after=0, spacing=1.0)
text(s, 0.7, 5.65, 6.0, 1.0, "stdio by default; HTTP with plumb serve --http. Structured JSON out of every tool, with the model, tokens, cost and time of the run.",
     size=13, color=MUTED)
ev = ('"evidence": {\n  "doc_id": "C_Meridian_SWGR_Submittal",\n  "page": 2,\n  "quote": "Bus bracing 50kA",\n  "verified": true\n},\n'
      '"confidence": 0.91,\n"handoff": {\n  "needs_human": false,\n  "question": "..."\n}')
text(s, 7.1, 1.95, 5.6, 0.4, "Shared types across every tool", size=17, bold=True)
box(s, 7.1, 2.45, 5.55, 3.05, fill=PANEL)
text(s, 7.3, 2.55, 5.2, 2.9, ev.split("\n"), size=13, font=MONO, color=INK, space_after=0, spacing=1.0)
text(s, 7.1, 5.65, 5.6, 1.0, "Illustrative shape. Every answer carries its source, a confidence and a handoff with the exact question for a person.",
     size=13, color=MUTED)

# ----------------------------------------------------------------------------- 8. results

s = slide_base("Results against the answer keys", "Accuracy", 8)
if SUM:
    pk = {p.get("package"): p for p in SUM.get("packages", [])}
    names = [n for n in ("alpha", "beta") if n in pk] or list(pk)
    metrics = [
        ("Stated totals read exactly", lambda p: frac(get(p, "leveling", "stated_total_exact"))),
        ("Leveled totals exact", lambda p: frac(get(p, "leveling", "leveled_total_exact"))),
        ("Deviations caught or sent to a person (recall)", lambda p: pct(get(p, "compliance", "deviations_caught_or_sent_to_a_person", "recall"))),
        ("Deviations flagged that were real (precision)", lambda p: pct(get(p, "compliance", "deviations_caught_or_sent_to_a_person", "precision"))),
        ("Citations verified on the page", lambda p: frac(get(p, "trust", "citations_verified"))),
        ("Calibration error (ECE, lower is better)", lambda p: "n/a" if get(p, "calibration", "ece") is None else f"{get(p, 'calibration', 'ece'):.3f}"),
    ]
    text(s, 0.7, 1.95, 6.5, 0.4, "Measure", size=13, color=MUTED, bold=True)
    for j, n in enumerate(names[:2]):
        label = "Alpha (development)" if n == "alpha" else "Beta (held out)" if n == "beta" else n
        text(s, 7.4 + j * 2.7, 1.95, 2.6, 0.4, label, size=13, color=MUTED, bold=True)
    for i, (label, fn) in enumerate(metrics):
        y = 2.4 + i * 0.62
        box(s, 0.6, y - 0.02, 12.1, 0.02, fill=LINE, shape=MSO_SHAPE.RECTANGLE)
        text(s, 0.7, y + 0.08, 6.6, 0.45, label, size=16)
        for j, n in enumerate(names[:2]):
            try:
                v = fn(pk[n])
            except Exception:
                v = "n/a"
            text(s, 7.4 + j * 2.7, y + 0.08, 2.6, 0.45, v, size=16, bold=True)
    text(s, 0.7, 6.3, 12, 0.5, f"Scored with plumb bench on {SUM.get('run_at', '')[:10]}. Prompts were tuned on Alpha only; Beta was run once.",
         size=13, color=MUTED)
else:
    facts = [("100%", "of leveled totals match the answer key (6 of 6 bids)"), ("54 / 54", "scope statuses: priced, included, excluded, silent"),
             ("28 + 8", "line prices and gap plugs, exact to the dollar"), ("93", "automated tests, runnable without a key")]
    text(s, 0.7, 1.95, 12, 0.5, "Verified without a model: the leveling rules against the independently built answer key for Alpha.", size=16, color=INK)
    for i, (big, small) in enumerate(facts):
        x = 0.7 + i * 3.05
        box(s, x, 2.65, 2.85, 2.2)
        text(s, x + 0.2, 2.85, 2.5, 0.9, big, size=38, bold=True, color=BLUE)
        text(s, x + 0.2, 3.8, 2.5, 1.0, small, size=14, color=INK)
    box(s, 0.7, 5.2, 11.95, 0.85, fill=RGBColor(0xFE, 0xF1, 0xEA))
    text(s, 0.95, 5.2, 11.5, 0.85, [[("Live scoring: ", {"bold": True, "color": BLUE}),
                                    ("Reading accuracy, deviation recall, citation checks and calibration on both packages are measured by plumb bench.", {})]],
         size=15, anchor=MSO_ANCHOR.MIDDLE)

# ----------------------------------------------------------------------------- 9. data and honesty

s = slide_base("Data we can stand behind", "Data and limits", 9)
left = [
    [("Two sample packages. ", {"bold": True}), ("Alpha: 480 V switchgear, six bids in different formats (letter, table, email, scan, Excel), two submittals, a schedule. Beta: switchboards, four bids. Beta is held out.", {})],
    [("Answer keys ", {"bold": True}), ("written by the same scripts that build the documents, so every price, plug, exclusion, deviation and page is known exactly.", {})],
    [("Public specifications: ", {"bold": True}), ("project editions of the US government's public-domain UFGS 26 23 00 and 26 24 13.", {})],
    [("Lead-time references ", {"bold": True}), ("for 15 equipment categories, each with publisher, date, link and a quote checked on the page.", {})],
    [("All companies and people are fictional. ", {"bold": True}), ("No client data.", {})],
]
text(s, 0.7, 1.95, 6.6, 4.8, left, size=15, space_after=12)
box(s, 7.75, 1.95, 4.9, 4.55, fill=PANEL)
text(s, 8.0, 2.1, 4.5, 0.4, "Limits we state openly", size=17, bold=True, color=ORANGE)
text(s, 8.0, 2.65, 4.45, 3.8, [
    "Sample documents are synthetic; real bids are messier.",
    "Lead-time references are a late-2026 public snapshot, thin for some categories. CRAC units have no reliable source, so Plumb asks for a quote.",
    "Review and shipping times use industry ranges, not a company's own history.",
    "Handwriting on scans is out of scope.",
], size=14, space_after=10)

# ----------------------------------------------------------------------------- 10. cost and next

s = slide_base("Cost, speed and what comes next", "Running it", 10)
cost_lines = []
if SUM:
    for p in SUM.get("packages", []):
        c = p.get("cost") or {}
        if c.get("cost_usd") is not None:
            cost_lines.append(f"{p.get('package', '').title()}: {c.get('llm_calls', 0)} model calls, ${c['cost_usd']:.4f}, {c.get('seconds', 0):.0f} s")
model = (SUM or {}).get("packages", [{}])[0].get("model") if SUM else None
text(s, 0.7, 1.95, 5.9, 0.4, "Per full package review", size=17, bold=True)
text(s, 0.7, 2.45, 5.9, 2.5, ([f"Model: {model or 'Gemini Flash-Lite'}"] + (cost_lines or ["Every review reports its model calls, tokens, estimated cost and time; repeated runs reuse cached responses."]) + [
    "Runs on a free Gemini key; other providers, including any OpenAI-compatible endpoint, work by changing one setting.",
] + (["The sample packages replay a recorded run, so they work with no key at all."]
       if (HERE.parent / "replay" / "llm.sqlite").is_file() else [])), size=15, space_after=10)
box(s, 0.7, 5.05, 5.9, 1.55, fill=RGBColor(0x1D, 0x24, 0x33))
text(s, 0.9, 5.15, 5.6, 1.4, ["uv sync", "uv run plumb review data/packages/alpha", "uv run plumb web"], size=14, font=MONO,
     color=WHITE, space_after=4)
text(s, 7.1, 1.95, 5.6, 0.4, "Round 2", size=17, bold=True, color=BLUE)
text(s, 7.1, 2.45, 5.55, 3.8, [
    "Calibrate review and shipping times on a contractor's own submittal log.",
    "Read change orders and revised bids, and re-level automatically.",
    "Watch vendor emails for ship-date changes and re-run delivery risk.",
    "Track each vendor's actual deliveries against its quotes to tune the forecasts.",
], size=15, space_after=10)

# ----------------------------------------------------------------------------- save

cp = prs.core_properties
cp.author = "Ritvik"
cp.last_modified_by = "Ritvik"
cp.title = "Plumb: procurement specialists that show their work"
cp.subject = "Kaya AI Grand Challenge, Track 03"
cp.comments = ""
cp.keywords = ""
cp.created = cp.modified = datetime.now()
prs.save(OUT)
print(f"wrote {OUT} ({len(prs.slides)} slides; results from {'live benchmark' if SUM else 'verified facts, live benchmark pending'})")
