#!/usr/bin/env python3
"""Build the "project edition" of the two UFGS guide specifications used by the sample packages.

    uv run python scripts/make_project_specs.py

Inputs  : data/specs/ufgs/UFGS_26_23_00.pdf, data/specs/ufgs/UFGS_26_24_13.pdf (public domain, WBDG)
          data/packages/manifest.yaml (project values)
Outputs : data/packages/alpha/spec/Section_26_23_00_Project_Alpha.pdf
          data/packages/alpha/spec/project_edition_choices.md
          data/packages/beta/spec/Section_26_24_13_Project_Beta.pdf
          data/packages/beta/spec/project_edition_choices.md

Pipeline
  1. Extract the guide-spec text line by line (pdfplumber). A vertical gap larger than one line
     height marks a paragraph break. Page footers, the table of contents and every block between
     two lines of asterisks (editor NOTEs and the UFGS banner) are removed.
  2. Parse editor brackets into a tree. Adjacent bracket groups ("][") form one "run". Each run is
     resolved top-down by an explicit rule (keep option indices, or literal replacement text);
     options inside dropped groups are never evaluated. Runs without a rule keep their first option
     and are reported as defaults. Every blank "[_____]" must be filled by a rule.
  3. Apply a small list of editorial fixes, reflow into paragraphs, renumber paragraphs and
     re-letter list items after deletions, reconcile the reference list against the text, add the
     project-specific paragraphs (definitions, warranty) and render a Letter-size PDF.

The script is deterministic: the same inputs always produce the same text and PDFs.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from xml.sax.saxutils import escape

import pdfplumber
import yaml
from reportlab import rl_config
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import (BaseDocTemplate, Frame, PageBreak, PageTemplate, Paragraph, Spacer, Table,
                                TableStyle)

rl_config.invariant = 1  # fixed timestamps and document IDs -> byte-identical PDFs on every run

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "data" / "packages" / "manifest.yaml"
UFGS_DIR = ROOT / "data" / "specs" / "ufgs"

STAR_BLOCK = re.compile(r"\*{20,}.*?\*{20,}", re.S)
BLANK = "_____"


def norm(s: str) -> str:
    return " ".join(s.split())


# --------------------------------------------------------------------------------------------
# 1. Extraction
# --------------------------------------------------------------------------------------------

def extract_guide_text(pdf_path: Path, section: str) -> tuple[list[tuple[str, str]], str]:
    """Return (toc_entries, body_text). Paragraph breaks in the body are encoded as blank lines."""
    footer = re.compile(r"SECTION %s Page \d+" % re.escape(section))
    lines: list[str] = []
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            prev_bottom = None
            for ln in page.extract_text_lines(use_text_flow=True):   # content-stream order
                text = ln["text"].replace("\u2019", "'").replace("\ufffe", "-")
                if footer.fullmatch(text.strip()):
                    continue
                if prev_bottom is not None and ln["top"] - prev_bottom > 6:
                    lines.append("")
                lines.append(text)
                prev_bottom = ln["bottom"]
    full = "\n".join(lines)
    toc_end = full.index("-- End of Section Table of Contents --")
    toc = []
    for line in full[:toc_end].splitlines():
        m = re.match(r"^\s*(\d+(?:\.\d+)+)\s+(.+?)\s*$", line)
        if m:
            toc.append((m.group(1), m.group(2)))
    body = STAR_BLOCK.sub("", full[toc_end:])
    start = body.index("PART 1 GENERAL")
    end = body.index("-- End of Section --")
    return toc, body[start:end]


# --------------------------------------------------------------------------------------------
# 2. Bracket tree and resolution
# --------------------------------------------------------------------------------------------

def parse_brackets(s: str) -> list:
    root: list = []
    stack = [root]
    buf: list[str] = []
    for ch in s:
        if ch == "[":
            if buf:
                stack[-1].append("".join(buf))
                buf = []
            group: list = []
            stack[-1].append(group)
            stack.append(group)
        elif ch == "]":
            if buf:
                stack[-1].append("".join(buf))
                buf = []
            stack.pop()
            if not stack:
                raise ValueError("unbalanced ']'")
        else:
            buf.append(ch)
    if buf:
        stack[-1].append("".join(buf))
    if len(stack) != 1:
        raise ValueError("unbalanced '['")
    return root


def raw(node) -> str:
    if isinstance(node, str):
        return node
    return "[" + "".join(raw(c) for c in node) + "]"


@dataclass
class Rule:
    key: str                    # regex searched in the normalized raw text of the run
    choice: object              # list[int] (option indices to keep) or str (replacement text)
    note: str
    ctx: str | None = None      # regex searched in the normalized resolved text preceding the run
    n: int | None = 1           # expected number of uses; None = one or more
    used: int = 0


@dataclass
class Decision:
    where: str
    options: list[str]
    chosen: str
    note: str


class Resolver:
    def __init__(self, rules: list[Rule], heading_re: re.Pattern):
        self.rules = rules
        self.heading_re = heading_re
        self.out: list[str] = []
        self.decisions: list[Decision] = []
        self.defaults: list[str] = []

    def resolve(self, tree: list) -> str:
        self._emit(tree)
        problems = []
        for r in self.rules:
            if r.used == 0 or (r.n is not None and r.used != r.n):
                problems.append(f"rule used {r.used}x (expected {r.n}): key={r.key!r} ctx={r.ctx!r}")
        if problems:
            raise SystemExit("Bracket rules out of sync with the guide text:\n  " + "\n  ".join(problems))
        return "".join(self.out)

    def _tail(self, n: int = 300) -> str:
        return norm("".join(self.out)[-1500:])[-n:]

    def _where(self) -> str:
        found = None
        for m in self.heading_re.finditer("".join(self.out)[-20000:]):
            found = m
        return f"{found.group(1)} {found.group(2)}" if found else "(start)"

    def _match(self, key: str, ctx: str) -> Rule | None:
        for r in self.rules:
            if re.search(r.key, key) and (r.ctx is None or re.search(r.ctx, ctx)):
                return r
        return None

    def _emit(self, children: list) -> None:
        i = 0
        while i < len(children):
            c = children[i]
            if isinstance(c, str):
                self.out.append(c)
                i += 1
                continue
            j = i
            while j < len(children) and isinstance(children[j], list):
                j += 1
            run = children[i:j]
            key = norm("".join(raw(g) for g in run))
            ctx = self._tail()
            rule = self._match(key, ctx)
            options = [norm(raw(g)[1:-1]) for g in run]
            if rule is None:
                choice, note = [0], "default (no rule): keep first option"
                self.defaults.append(f"{self._where()}: {key[:120]}")
            else:
                rule.used += 1
                choice, note = rule.choice, rule.note
            if isinstance(choice, str):
                chosen = f"text: \"{norm(choice)}\"" if norm(choice) else "(deleted)"
            elif not choice:
                chosen = "(deleted)"
            else:
                chosen = " + ".join(f"[{k}] \"{shorten(options[k], 70)}\"" for k in choice)
            self.decisions.append(Decision(self._where(), options, chosen, note))
            if isinstance(choice, str):
                self.out.append(choice)
            else:
                for k in choice:
                    self._emit(run[k])
            i = j


def shorten(s: str, n: int) -> str:
    return s if len(s) <= n else s[: n - 3].rstrip() + "..."


# --------------------------------------------------------------------------------------------
# 3. Project configuration (decisions per package)
# --------------------------------------------------------------------------------------------

G_RULE = Rule(r"^\[; G, \[_____\]\]$", "; G",
              "Keep 'G' (approval required; Government = Owner per 1.3). Army approving-authority code not used.",
              n=None)
NETA_RULE = Rule(r"^\[ per NETA ATS ", [0], "Keep NETA ATS paragraph references.", n=None)


def alpha_rules(v: dict) -> list[Rule]:
    return [
        G_RULE, NETA_RULE,
        Rule(r"^\[ and Section 25 05 11 CYBERSECURITY", [], "No Section 25 05 11 in this project manual."),
        Rule(r"^\[ Request for Settings", [1], "Protective device settings furnished by the Designer of Record."),
        Rule(r"^\[ Service Entrance Available Fault Current Label", [0], "Lineups are service entrance equipment."),
        Rule(r"^\[ a\. Switchgear must be the product of a single manufacturer", [0, 1, 2, 4],
             "Keep a, b, c, e. Item d (catalog/distributor wording) deleted; a covers single-source."),
        Rule(r"^\[ a\. Testing personnel must be familiar", [2], "Require NETA-accredited testing service."),
        Rule(r"^\[ and manufacturer's acceptance testing recommendations\]$", [0], "Keep."),
        Rule(r"^\[, fuses\]\[, current transformers, and meters\]$", [1], "No power fuses; CTs and meters shown."),
        Rule(r"^\[, including fuse information", [], "No power fuses."),
        Rule(r"^\[ For Navy installations", [], "Not a Navy project."),
        Rule(r"^\[ h\. Relaying and SCADA", [0], "Protective relays are provided (2.2.3)."),
        Rule(r"^\[ i\. Provisions for future expansion", [0], "Data hall growth - keep."),
        Rule(r"^\[ e\. Information on metering\.", [0], "Digital metering provided."),
        Rule(r"^\[1\.6\.3 Spare Parts", [0], "Spare parts required (RFQ scope item S6)."),
        Rule(r"^\[ b\. \[_____\]", [0], "Project spare parts added."),
        Rule(r"^\[_____\]$", " " + v["spare_parts_b"], "Project spare parts list.",
             ctx=r"Fuses of each type and size\. b\.$"),
        Rule(r"^\[480Y/277\]\[208Y/120\]\[_____\]$", [0], f"Project voltage: {v['voltage']}."),
        Rule(r"^\[three-phase, \[3\]\[4\]-wire\]\[as indicated\]$", [0], "State phases and wires."),
        Rule(r"^\[3\]\[4\]$", [1], "4-wire system.", ctx=r"three-phase,$"),
        Rule(r"^\[_____ amperes\]\[as indicated\]$", v["main_bus_continuous"], "Project main bus rating."),
        Rule(r"^\[_____ rms symmetrical amperes\]\[as indicated\]$", v["short_circuit_rating"],
             "Project short-circuit current rating."),
        Rule(r"^\[_____\]$", v["sc_amperes"], "Available fault current (project value).",
             ctx=r"available fault current of$"),
        Rule(r"^\[ as shown on the drawings\]$", [], "Value stated in the text."),
        Rule(r"^\[_____\]$", v["sc_amperes"], "Bus withstand (project value).", ctx=r"withstand rating of$"),
        Rule(r"^\[ for its intended use\]\[ as service entrance equipment\]$", [1], "Service entrance equipment."),
        Rule(r"^\[rear\]\[front and rear\]$", [1], "Front and rear aligned lineups."),
        Rule(r"^\[ as indicated\]$", [], "Alignment stated.", ctx=r"front and rear aligned$"),
        Rule(r"^\[ with full front to rear vertical insulating barriers", [0], "Full compartmentalization."),
        Rule(r"^\[ f\. Moisture resistant coating", [0, 1], "Keep moisture coating and arc-resistant item."),
        Rule(r"^\[ Type 1\[B\]\[C\]\]\[ Type 2\[B\]\[C\]\]$", [1], "Arc-resistant Type 2 (front, sides, rear)."),
        Rule(r"^\[B\]\[C\]$", [0], "Suffix B (LV instrument compartment door open).", ctx=r"Type 2$"),
        Rule(r"^\[ outdoor\]$", [], "Indoor electrical rooms."),
        Rule(r"^\[3R\]\[1\]\[_____\]\[as indicated\]\[fabricated", [1], "NEMA ICS 6 Type 1 (indoor)."),
        Rule(r"^\[ hinged\]$", [0], "Hinged rear covers."),
        Rule(r"^\[, and sloping roof", [], "Indoor - no roof."),
        Rule(r"^\[ c\. Front\[ and rear\] doors", [0], "Keep padlockable door handles; delete corrosion-resistant bases."),
        Rule(r"^\[ and rear\]$", [0], "Front and rear doors.", ctx=r"c\. Front$"),
        Rule(r"^\[ stainless steel\]$", [], "Indoor - standard handles.", ctx=r"doors: provided with$"),
        Rule(r"^\[ f\. Galvanized steel", [], "Indoor painted steel."),
        Rule(r"^\[ h\. Paint coating system", [1], "Infrared viewing windows required; no galvanized/stainless coating system; no continuous thermal monitoring."),
        Rule(r"^\[ Provide switchgear with a ventilation system", [2], "Arc plenum ducted to exterior."),
        Rule(r"^\[copper with silver-plated contact surfaces\]\[ or \]\[aluminum", [0], "Copper bus, silver-plated contact surfaces."),
        Rule(r"^\[uninsulated\]\[insulated with an epoxy", [0], "Indoor, conditioned space."),
        Rule(r"^\[100\]\[_____\]$", [0], "Full-rated neutral."),
        Rule(r"^\[ as indicated\]$", [], "Value stated.", ctx=r"continuous current rating$"),
        Rule(r"^\[ main lugs only\]\[ an individually mounted\]\[ drawout\]", " a drawout air power circuit breaker",
             "Drawout main breaker (article added for grammar)."),
        Rule(r"^\[s\]$", [0], "Plural."),
        Rule(r"^\[ \[individually mounted,\]\[drawout,\]\]\[ air power circuit breakers", [0, 1], "Drawout power circuit breakers."),
        Rule(r"^\[individually mounted,\]\[drawout,\]$", "drawout", "Drawout (list comma removed)."),
        Rule(r"^\[ with current-limiting fuses\]$", [], "Breakers fully rated; no current-limiting fuses."),
        Rule(r"^\[2\.2\.2\.6 Auxiliary Sections", [0, 1], "Keep auxiliary sections and handles; seismic design category A/B - delete seismic."),
        Rule(r"^\[ instruments,\]\[ metering equipment,\]", [0, 1, 2, 4, 5], "No transformer in auxiliary sections."),
        Rule(r"^\[ main and\]$", [0], "Main and branch devices.", ctx=r"Protective Device Provide$"),
        Rule(r"^\[120 Vac\]\[ electrically\]\[ manually\]$", [0, 1], "120 Vac electrically operated."),
        Rule(r"^\[unfused\]\[fused\]$", [0], "Unfused breakers."),
        Rule(r"^\[ of \[_____\] rms amperes symmetrical\]\[ as indicated\]$", [0], "State breaker rating."),
        Rule(r"^\[_____\]$", v["sc_amperes"], "Breaker short-circuit rating (project value).", ctx=r"current rating of$"),
        Rule(r"^\[_____\]$", "480", "System voltage.", ctx=r"rms amperes symmetrical at$"),
        Rule(r"^\[ as indicated\]\[\[_____\] amperes\]$", [0], "Frame sizes on one-line diagram."),
        Rule(r"^\[ c\. Equip electrically operated breakers with motor-charged", [0], "Stored-energy mechanism."),
        Rule(r"^\[Modbus RTU\]\[Modbus TCP\]\[RS485\]\[_____\]$", [1], "Relays on Ethernet (Modbus TCP)."),
        Rule(r"^\[ \(1\) Overcurrent protection with time overcurrent", [0, 1, 2, 4],
             "Relay functions (1)-(3); delete transformer terminal unit; keep 2.2.4 Drawout Breakers."),
        Rule(r"^\[ (Red|Yellow|Blue) Indicator\]\[ Manufacture standard indicator\]$", [0], "Color-coded position indicators.", n=3),
        Rule(r"^\[ a\. Arc Flash Limiting Feeder breakers", [1, 2, 4],
             "Zone selective interlocking + ERMS; keep 2.2.6 Remote Racking. No flash-limiting breakers or light-sensing relay."),
        Rule(r"^\[Main\]\[Tie\]\[ or Feeder\]$", "Main, Tie, or Feeder", "All three (list punctuation added)."),
        Rule(r"^\[ \(6\) Provide ERMS mode indication", [0], "ERMS status to the monitoring system."),
        Rule(r"^\[ main and\]\[ distribution\]$", [0, 1], "All breakers have electronic trip units."),
        Rule(r"^\[ as indicated\]$", [], "Applies to all breakers.", ctx=r"distribution breakers$"),
        Rule(r"^\[ as indicated\]\[ \[_____\] amperes\]\[ the same as the breaker frame rating\]$", [2], "Sensors = frame rating."),
        Rule(r"^\[ as indicated\]\[ \[_____\] amperes\]$", [0], "Trip ratings on one-line diagram."),
        Rule(r"^\[ c\. Ground fault protection:", [0, 1], "Keep ground fault and additional features."),
        Rule(r"^\[ as indicated\]\[ zero sequence sensing\]\[ residual type sensing\]$", [2], "Residual sensing."),
        Rule(r"^\[ as indicated\]$", [], "Features listed below.", ctx=r"additional features$"),
        Rule(r"^\[ \(1\) \[Indicated \]Breakers", [0, 1, 2, 3, 6, 7, 8, 10],
             "Trip unit items (1)-(4), (7), (8); metering via digital meters, so (5)-(6) deleted; keep 2.2.8 Metering and 2.2.10 Heaters; delete 2.2.9 Transformer."),
        Rule(r"^\[Indicated \]$", [], "Applies to all breakers."),
        Rule(r"^\[ short delay pick-up and time settings\]\[ and\]\[, instantaneous settings\]\[ and\]\[ ground fault settings\]\[ as indicated\]$",
             [0, 2, 3, 4], "Mains: LSIG."),
        Rule(r"^\[ short delay pick-up and time settings\]\[, instantaneous settings\]\[, and ground fault settings\]\[ as indicated\]$",
             [0, 1, 2], "Feeders: LSIG (ground fault on mains and feeders)."),
        Rule(r"^\[Main \]$", [], "Display on all breakers.", ctx=r"\(4\)$"),
        Rule(r"^\[Main \]$", [], "Communications on all breakers.", ctx=r"\(7\)$"),
        Rule(r"^\[DNP3\]\[Modbus\]\[IEC 61850\]$", " Modbus", "Modbus (space added)."),
        Rule(r"^\[1,200\]\[_____\]$", [0], "NFPA 70 threshold."),
        Rule(r"^\[2\.2\.8\.1 Digital Meters", [0], f"Digital meters ({v['metering']}); no utility-style watthour meter or submetering."),
        Rule(r"^\[ \(1\) Multi-Function Meter", [0], "Multi-function meter."),
        Rule(r"^\[ input from standard 5A secondary", [0, 1, 2], "CT input and direct voltage input."),
        Rule(r"^\[300\]\[600\]$", [1], "480 V system."),
        Rule(r"^\[RTU\]$", [0], "Modbus RTU."),
        Rule(r"^\[RS232C\]\[RS485\]$", [1], "RS485."),
        Rule(r"^\[ and an independently addressable", [], "Single port."),
        Rule(r"^\[ h\. Provide meter with a display of Total Harmonic", [0, 1, 2], "THD, trend logging and waveform capture."),
        Rule(r"^\[ and humidistat\]$", [0], "Thermostat and humidistat."),
        Rule(r"^\[ Provide humidistat with a range", [0], "Keep."),
        Rule(r"^\[ Energize electric heaters in switchgear", [0], "Long storage before energization - keep."),
        Rule(r"^\[ showing on, off, stand-by", [1], "As indicated on plans."),
        Rule(r"^\[metal bezel \]$", [0], "Metal bezel."),
        Rule(r"^\[120 VAC\]\[24 VDC\]\[125VDC\]$", [0], "120 VAC control."),
        Rule(r"^\[ Provide factory installed, white, plastic tubing", [1], "Cured-ink wire marking (reads with 'on factory-installed wiring')."),
        Rule(r"^\[For all shipping split control wires", [0], "Keep."),
        Rule(r"^\[black\]\[_____\]$", [0], "Black core."),
        Rule(r"^\[ Provide red laminated plastic label", [], "No emergency breakers in these lineups."),
        Rule(r"^\[IEEE C37\.20\.1 and UL 1558\]\[IEEE C37\.20\.1, IEEE C37\.20\.7, and UL 1558\]$", [1], "Arc-resistant design tests."),
        Rule(r"^\[2\.5\.2\.2 Additional Design Tests", [], "Main bus not greater than 4000 A."),
        Rule(r"^\[2\.5\.4 Cybersecurity Equipment", [], "Delete cybersecurity paragraph and power system study (study by the Engineer)."),
        Rule(r"^\[ Provide warning label data from Section 26 05 73", [0], "Label data from the Engineer's study."),
        Rule(r"^\[2\.8 SERVICE ENTRANCE AVAILABLE FAULT CURRENT LABEL", [0, 1], "Service entrance label and mimic bus."),
        Rule(r"^\[IEEE C2\]\[NFPA 70\]$", [1], "NFPA 70."),
        Rule(r"^\[3\.2 GROUNDING", [0], "Keep grounding paragraph."),
        Rule(r"^\[NFPA 70\]\[IEEE C2\]$", [0], "NFPA 70."),
        Rule(r"^\[5\]\[25\]$", [0], "5 ohms (data center).", n=2),
        Rule(r"^\[ Submit request for settings of breakers", [1], "Required Settings (see 1.4)."),
        Rule(r"^\[ \(1\) Compare equipment nameplate data", [0], "Keep inspection list.", n=None),
        Rule(r"^\[ fuse and\]$", [], "No power fuses."),
        Rule(r"^\[ and operation\]$", [0], "Keep."),
        Rule(r"^\[ \(6\) Perform phasing check on double-ended switchgear", [0, 1], "Main-tie-main lineups; heaters provided."),
        Rule(r"^\[ \(6\) Determine short-time pickup and delay", [0, 1, 2, 3], "LSIG trip units, electrically operated."),
        Rule(r"^\[ \(1\) Perform resistance measurements through all bolted", [0], "Keep."),
        Rule(r"^\[ \(1\) Determine accuracy of meters", [0], "Keep."),
        Rule(r"^\[ \(1\) Inspect ground system", [0], "Keep."),
        Rule(r"^\[ \(1\) IEEE 81\. Perform ground-impedance", [0], "Keep ground tests; delete cybersecurity installation paragraph."),
    ]


def beta_rules(v: dict) -> list[Rule]:
    return [
        G_RULE,
        Rule(r"^\[ Request for Settings", [1], "Protective device settings furnished by the Designer of Record."),
        Rule(r"^\[ Service Entrance Available Fault Current Label", [], "Switchboards are fed from owner transformers; not service equipment."),
        Rule(r"^\[, fuses\]\[, current transformers, and meters\]$", [1], "No power fuses; CTs and meters shown."),
        Rule(r"^\[, including fuse information", [], "No power fuses."),
        Rule(r"^\[ For Navy installations", [], "Not a Navy project."),
        Rule(r"^\[ h\. Provisions for future expansion", [], "No future sections planned."),
        Rule(r"^\[ e\. Information on metering\.", [0], "Digital metering provided."),
        Rule(r"^\[1\.6\.3 Spare Parts", [0], "Spare parts required."),
        Rule(r"^\[ b\. \[_____\]", [0], "Project spare parts added."),
        Rule(r"^\[_____\]$", " " + v["spare_parts_b"], "Project spare parts list.",
             ctx=r"Fuses of each type and size\. b\.$"),
        Rule(r"^\[480Y/277\]\[208Y/120\]\[_____\]$", [0], f"Project voltage: {v['voltage']}."),
        Rule(r"^\[three-phase, \[3\]\[4\]-wire\]\[as indicated\]$", [0], "State phases and wires."),
        Rule(r"^\[3\]\[4\]$", [1], "4-wire system.", ctx=r"three-phase,$"),
        Rule(r"^\[_____ amperes\]\[as indicated\]$", v["main_bus_text"], "Project main bus ratings per switchboard."),
        Rule(r"^\[_____ rms symmetrical amperes\]\[as indicated\]$", v["sccr_text"], "Project short-circuit ratings per switchboard."),
        Rule(r"^\[ as service entrance equipment\]$", [], "Not service equipment."),
        Rule(r"^\[ bolted together to form a rigid assembly\]$", [0], "Keep."),
        Rule(r"^\[rear\]\[front and rear\]$", [1], "Front and rear aligned."),
        Rule(r"^\[ as indicated\]$", [], "Alignment stated.", ctx=r"front and rear aligned$"),
        Rule(r"^\[ c\. Rear aligned switchboards", [1], "Front and rear aligned with rear load connections."),
        Rule(r"^\[: rear accessible load connections\]$", [0], "Keep."),
        Rule(r"^\[3R\]\[1\]\[_____\]\[as indicated\]\[ fabricated", [1], f"{v['enclosure']} (indoor)."),
        Rule(r"^\[ hinged\]$", [0], "Hinged rear covers."),
        Rule(r"^\[, and sloping roof", [], "Indoor - no roof."),
        Rule(r"^\[ c\. Front\[ and rear\] doors", [0], "Keep padlockable handles; delete corrosion-resistant bases."),
        Rule(r"^\[ and rear\]$", [], "Front doors only.", ctx=r"c\. Front$"),
        Rule(r"^\[ stainless steel\]$", [], "Indoor - standard handles.", ctx=r"doors: provided with$"),
        Rule(r"^\[ f\. Galvanized steel", [], "Indoor painted steel."),
        Rule(r"^\[ h\. Paint coating system", [], "Indoor painted steel."),
        Rule(r"^\[copper with silver-plated contact surfaces\]\[ or\]\[aluminum", [0], "Copper bus (project requirement)."),
        Rule(r"^\[uninsulated\]\[insulated with a tape wrap", [0], "Conditioned electrical room."),
        Rule(r"^\[100\]\[_____\]$", [0], "Full-rated neutral."),
        Rule(r"^\[ as indicated\]$", [], "Value stated.", ctx=r"continuous current rating$"),
        Rule(r"^\[a combination section with", [2], f"Main device: {v['main_device']}."),
        Rule(r"^\[fixed\]\[ drawout\]\[ air power circuit breaker", [1, 3], "Drawout insulated-case main breaker."),
        Rule(r"^\[2\.2\.2\.4 Distribution Sections", [0, 1, 2], "Keep distribution, auxiliary sections and handles."),
        Rule(r"^\[s\]$", [0], "Plural."),
        Rule(r"^\[ \[individually mounted,\]\[drawout,\]\]\[ air power circuit breakers", [3], "Group-mounted molded-case feeders."),
        Rule(r"^\[ instruments,\]\[ metering equipment,\]", [0, 1, 2, 4, 5], "No transformer in auxiliary sections."),
        Rule(r"^\[ main and\]$", [0], "Main and branch devices.", ctx=r"Protective Device Provide$"),
        Rule(r"^\[2\.2\.3\.1 Power Circuit Breaker", [1, 2, 5],
             "Insulated-case main and molded-case feeders; keep 2.2.4 Drawout Breakers. No power breakers, fusible switches or integral fuse breakers."),
        Rule(r"^\[ 100 percent rated main breaker\]\[ standard rated branch breakers\]$", [0], "100 percent rated main.",
             ctx=r"Insulated-Case Breaker Provide the following: a\. UL 489\. UL listed and labeled,$"),
        Rule(r"^\[ electrically\]$", [0], "Electrically operated main."),
        Rule(r"^\[manually\]$", [], "Electrically operated main."),
        Rule(r"^\[ of \[_____\] rms symmetrical amperes\]\[ as indicated\]$", [0], "State breaker rating."),
        Rule(r"^\[_____\]$", v["breaker_sccr"], "Breaker rating = switchboard rating.", ctx=r"current rating of$", n=2),
        Rule(r"^\[_____\]$", "480", "System voltage.", ctx=r"symmetrical amperes at$", n=2),
        Rule(r"^\[ \[_____\] amperes\]\[ as indicated\]$", [1], "Frame sizes on one-line diagram.", n=2),
        Rule(r"^\[ 100 percent rated main breaker\]\[ standard rated branch breakers\]$", [1], "Standard rated feeders.",
             ctx=r"Molded-Case Circuit Breaker Provide the following: a\. UL 489\. UL listed and labeled,$"),
        Rule(r"^\[ electrically\]\[ manually\]$", [1], "Manually operated feeders."),
        Rule(r"^\[ \[_____\] rms symmetrical amperes\]\[ as indicated\]$", [0], "State breaker rating."),
        Rule(r"^\[ as indicated\]\[_____\]$", " for the main circuit breaker of each switchboard", "Main breakers drawout."),
        Rule(r"^\[ main and\]\[ distribution\]$", [0, 1], "Mains and large feeders."),
        Rule(r"^\[ as indicated\]$", [0], "Electronic trip on breakers indicated (small feeders thermal-magnetic).",
             ctx=r"distribution breakers$"),
        Rule(r"^\[ as indicated\]\[ \[_____\] amperes\]\[ the same as the breaker frame rating\]$", [2], "Sensors = frame rating."),
        Rule(r"^\[ as indicated\]\[ \[_____\] amperes\]$", [0], "Trip ratings on one-line diagram."),
        Rule(r"^\[ c\. Ground fault protection:", [0, 1], "Keep ground fault and additional features."),
        Rule(r"^\[ as indicated\]\[ zero sequence sensing\]\[ residual type sensing\]$", [2], "Residual sensing."),
        Rule(r"^\[ as indicated\]$", [], "Features listed below.", ctx=r"additional features$"),
        Rule(r"^\[ \(1\) \[Indicated \]Breakers", [0, 1, 2, 3, 6, 7, 8, 10],
             "Trip unit items (1)-(4), (7), (8); keep 2.2.6 Metering and 2.2.8 Heaters; delete 2.2.7 Transformer."),
        Rule(r"^\[Indicated \]$", [], "Applies to breakers with electronic trip units."),
        Rule(r"^\[ short delay pick-up and time settings\]\[ and\]\[, instantaneous settings\]\[ and\]\[ ground fault settings\]\[ as indicated\]$",
             [0, 2, 3, 4], "Mains: LSIG."),
        Rule(r"^\[ short delay pick-up and time settings\]\[, instantaneous settings\]\[, and ground fault settings\]\[ as indicated\]$",
             [0, 1, 2], "Feeders with electronic trips: LSIG."),
        Rule(r"^\[Main \]$", [0], "Main breakers only.", ctx=r"\(4\)$"),
        Rule(r"^\[Main \]$", [0], "Main breakers only.", ctx=r"\(7\)$"),
        Rule(r"^\[DNP3\]\[Modbus\]\[IEC 61850\]$", " Modbus", "Modbus (space added)."),
        Rule(r"^\[2\.2\.6\.1 Digital Meters", [0], "Digital meters; no utility-style watthour meter or submetering."),
        Rule(r"^\[ \(1\) Multi-Function Meter", [0], "Multi-function meter."),
        Rule(r"^\[ input from standard 5A secondary", [0, 1, 2], "CT input and direct voltage input."),
        Rule(r"^\[300\]\[600\]$", [1], "480 V system."),
        Rule(r"^\[RTU\]$", [0], "Modbus RTU."),
        Rule(r"^\[RS232C\]\[RS485\]$", [1], "RS485."),
        Rule(r"^\[ and an independently addressable", [], "Single port."),
        Rule(r"^\[ h\. Provide meter with a display of Total Harmonic", [0], "THD display only."),
        Rule(r"^\[ and humidistat\]$", [0], "Humid monsoon climate - thermostat and humidistat."),
        Rule(r"^\[ Provide humidistat with a range", [0], "Keep."),
        Rule(r"^\[ Energize electric heaters in switchboard", [0], "Keep."),
        Rule(r"^\[black\]\[_____\]$", [0], "Black core."),
        Rule(r"^\[ Provide red laminated plastic label", [], "No emergency breakers."),
        Rule(r"^\[2\.5\.2\.2 Additional Design Tests", [], "Main bus not greater than 4000 A."),
        Rule(r"^\[2\.6 COORDINATED POWER SYSTEM PROTECTION", [], "Study by the Engineer."),
        Rule(r"^\[2\.8 SERVICE ENTRANCE AVAILABLE FAULT CURRENT LABEL", [1], "Not service equipment; keep mimic bus."),
        Rule(r"^\[3\.2 GROUNDING", [0], "Keep grounding paragraph."),
        Rule(r"^\[25\]\[_____\]$", "5", "5 ohms (data center)."),
        Rule(r"^\[ Submit request for settings of breakers", [1], "Required Settings (see 1.4)."),
        Rule(r"^\[ fuse and\]$", [], "No power fuses."),
        Rule(r"^\[ \(7\) Verify that current transformer ratios", [0], "Keep."),
        Rule(r"^\[ and operation\]$", [0], "Keep."),
        Rule(r"^\[ \(6\) Perform phasing check on double-ended switchboard", [1],
             "Single-ended switchboards; heaters provided. Delete power circuit breaker tests (none provided)."),
        Rule(r"^\[Low Voltage - Insulated-Case\]\[ and \]\[Low Voltage Molded Case", [0, 1, 2], "Both breaker types provided."),
        Rule(r"^\[ \(5\) Determine short-time pickup and delay", [0, 1, 2, 3], "Keep all."),
        Rule(r"^\[3\.5\.1\.7 Cybersecurity Installation Certification", [], "No Section 25 05 11 in this project manual."),
    ]


@dataclass
class Package:
    key: str
    section: str
    title: str
    guide_pdf: Path
    out_pdf: Path
    out_choices: Path
    project_name: str
    owner: str
    package_line: str
    issued: str
    rules: list[Rule]
    pre_edits: list[tuple[str, str, str]]      # (regex, replacement, note) on raw guide text
    post_edits: list[tuple[str, str, str, bool]]   # (regex, replacement, note, required) on resolved text
    additions: dict[str, list[tuple[str, str]]]    # heading number (project numbering) -> [(position, text)]
    values_table: list[tuple[str, str]]
    equipment_word: str = "switchgear"
    ref_additions: list[tuple[str, str, str]] = field(default_factory=list)   # (organization, designation, title)


TYPO_FIXES = [
    (r"Testing personal must show", "Testing personnel must show", "Editorial: 'personal' -> 'personnel'.", False),
    (r"direct line of site", "direct line of sight", "Editorial: 'site' -> 'sight'.", False),
    (r"must maintaina the", "must maintain the", "Editorial: 'maintaina' -> 'maintain'.", False),
    (r"Type 1 enclosure\.\"", "Type 1 enclosure.", "Editorial: stray quotation mark removed.", False),
    (r"to allowing viewing", "to allow viewing", "Editorial: 'allowing' -> 'allow'.", False),
]


def load_packages() -> dict[str, Package]:
    man = yaml.safe_load(MANIFEST.read_text())["packages"]
    a, b = man["alpha"], man["beta"]
    av, bv = a["project_spec_values"], b["project_spec_values"]

    alpha_values = {
        "voltage": av["voltage"],
        "main_bus_continuous": av["main_bus_continuous"],
        "short_circuit_rating": av["short_circuit_rating"],
        "sc_amperes": av["bus_withstand"].split()[0],            # "65,000"
        "metering": av["metering"],
        "spare_parts_b": ("Quantity 1 - Electronic trip unit of each type and rating furnished; quantity 1 - "
                          "circuit breaker lifting device and racking crank for each lineup; quantity 10 - "
                          "indicating lamps of each type."),
    }
    beta_values = {
        "voltage": bv["voltage"],
        "main_bus_text": "3000 amperes (SWBD-1); 2000 amperes (SWBD-2)",
        "sccr_text": "50,000 rms symmetrical amperes (SWBD-1); 42,000 rms symmetrical amperes (SWBD-2)",
        "breaker_sccr": "50,000 (SWBD-1) and 42,000 (SWBD-2)",
        "enclosure": "NEMA ICS 6 Type 1",
        "main_device": bv["main_device"],
        "spare_parts_b": ("Quantity 1 - Molded-case circuit breaker of each frame size and trip rating used for "
                          "feeders rated 250 amperes and below; quantity 6 - indicating lamps of each type; "
                          "quantity 1 - touch-up paint kit."),
    }

    def definitions(owner: str) -> str:
        return (f"For this project, \"Government\" and \"Contracting Officer\" mean the Owner, {owner}, acting "
                "through the Owner's Representative, and \"Engineer\" and \"Designer of Record\" mean the "
                "Owner's electrical engineer of record.")

    def warranty(years: int, what: str) -> str:
        return (f"Provide a written manufacturer's warranty for the {what}, including all components and "
                f"accessories furnished under this section, covering parts, labor, and travel for a period of "
                f"{years} years from the date of substantial completion.")

    alpha_owner = a["owner"].replace(" (fictional)", "")
    beta_owner = b["owner"].replace(" (fictional)", "")
    pk = {
        "alpha": Package(
            key="alpha", section=a["spec_section"], title="LOW-VOLTAGE SWITCHGEAR",
            guide_pdf=UFGS_DIR / "UFGS_26_23_00.pdf",
            out_pdf=ROOT / "data/packages/alpha/spec/Section_26_23_00_Project_Alpha.pdf",
            out_choices=ROOT / "data/packages/alpha/spec/project_edition_choices.md",
            project_name="Project Alpha - Data Hall 1 & 2", owner=alpha_owner,
            package_line=f"Bid Package {a['package_id']} - {a['package_name']} (SWGR-1A, SWGR-1B)",
            issued=str(a["rfq_issued"]),
            rules=alpha_rules(alpha_values),
            pre_edits=[(r"volts AC, \[3\]\[4\]-wire\s+\[three-phase", "volts AC, [three-phase",
                        "Duplicate '[3][4]-wire' token in UFGS 2.2.1.a removed before resolution.")],
            post_edits=list(TYPO_FIXES),
            additions={"1.3": [("end", definitions(alpha_owner))],
                       "1.7": [("end", warranty(5, "switchgear assemblies"))],
                       "2.2.3": [("start", "Low-voltage power circuit breakers must be listed to UL 1066.")],
                       "2.2.8.1": [("start", "Provide a digital multi-function meter on each main circuit breaker "
                                            "of each lineup.")]},
            ref_additions=[("UL SOLUTIONS (UL)", "UL 1066",
                            "(2012) UL Standard for Safety Low-Voltage AC and DC Power Circuit Breakers Used in "
                            "Enclosures")],
            values_table=[(k, str(v)) for k, v in av.items()],
            equipment_word="switchgear",
        ),
        "beta": Package(
            key="beta", section=b["spec_section"], title="SWITCHBOARDS",
            guide_pdf=UFGS_DIR / "UFGS_26_24_13.pdf",
            out_pdf=ROOT / "data/packages/beta/spec/Section_26_24_13_Project_Beta.pdf",
            out_choices=ROOT / "data/packages/beta/spec/project_edition_choices.md",
            project_name="Project Beta - Edge Data Center", owner=beta_owner,
            package_line=f"Bid Package {b['package_id']} - {b['package_name']} (SWBD-1, SWBD-2)",
            issued=str(b["rfq_issued"]),
            rules=beta_rules(beta_values),
            pre_edits=[(r"SD-07 Certificates\s+Cybersecurity Installation Certification\[; G, \[_____\]\]\s+"
                        r"Submit certification indicating conformance with the paragraph\s+"
                        r"CYBERSECURITY INSTALLATION CERTIFICATION\.\s*\n",
                        "", "SD-07 cybersecurity certificate deleted (paragraph 3.5.1.7 not used).")],
            post_edits=list(TYPO_FIXES) + [
                (r"3\.5\.1\.3 Circuit Breakers\s+Low Voltage - Insulated-Case and Low Voltage Molded Case with Solid\s+State\s+Trips",
                 "3.5.1.3 Circuit Breakers - Low Voltage Insulated-Case and Molded Case with Solid State Trips",
                 "UFGS 3.5.1.3 heading and its bracketed subtitle joined into one title line.", True),
            ],
            additions={"1.3": [("end", definitions(beta_owner))],
                       "1.7": [("end", warranty(3, "switchboards"))]},
            values_table=[(k, str(v)) for k, v in bv.items()],
            equipment_word="switchboard",
        ),
    }
    return pk


# --------------------------------------------------------------------------------------------
# 4. Reflow, numbering, references
# --------------------------------------------------------------------------------------------

@dataclass
class Para:
    kind: str                 # part | heading | text | item | subitem | ref_org | ref | sd_head | sd_item | end
    text: str
    num: str = ""             # heading number (project numbering)
    orig_num: str = ""        # heading number in the guide
    label: str = ""           # item / subitem label in project numbering ("a.", "(1)")
    clause: str = ""          # e.g. "2.2.1.c" or "2.2.2.3.a(2)"
    extra: dict = field(default_factory=dict)


ITEM_RE = re.compile(r"^([a-z])\.\s+(.*)$", re.S)
SUB_RE = re.compile(r"^\((\d+)\)\s+(.*)$", re.S)
PART_RE = re.compile(r"^PART ([1-3]) ([A-Z ]+)$")
HEAD_RE = re.compile(r"^(\d+(?:\.\d+)+)\s+(.+)$")
REF_RE = re.compile(r"^(.*?)\s+(\((?:19|20)\d\d.*)$", re.S)
REF_START = re.compile(r"^(?:ANSI/NEMA|ANSI|ASCE|ASHRAE|ASTM|IEEE|NETA|ISO|NEMA|NFPA|UL) [^()]*\((?:19|20)\d\d")


def split_paragraphs(text: str, toc: list[tuple[str, str]]) -> list[Para]:
    toc_titles: dict[str, list[str]] = {}
    for num, title in toc:
        toc_titles.setdefault(num, []).append(title)

    def is_heading(line: str) -> bool:
        m = HEAD_RE.match(line)
        return bool(m) and any(m.group(2).startswith(t) for t in toc_titles.get(m.group(1), []))

    def starts_para(line: str) -> bool:
        return bool(PART_RE.match(line) or is_heading(line) or ITEM_RE.match(line) or SUB_RE.match(line)
                    or REF_START.match(line))

    paras: list[str] = []
    for block in re.split(r"\n[ \t]*\n", text):
        cur: list[str] = []
        for line in block.split("\n"):
            line = line.strip()
            if not line:
                continue
            if cur and starts_para(line):
                paras.append(" ".join(cur))
                cur = []
            cur.append(line)
            if PART_RE.match(line) or is_heading(line):       # headings are single-line paragraphs
                paras.append(" ".join(cur))
                cur = []
        if cur:
            paras.append(" ".join(cur))

    out: list[Para] = []
    zone = ""
    for p in paras:
        p = norm(p)
        p = re.sub(r"\s+([.,;:])", r"\1", p)
        p = re.sub(r"\(\s+", "(", p)
        if not p:
            continue
        if PART_RE.match(p):
            out.append(Para("part", p))
            zone = ""
            continue
        m = HEAD_RE.match(p)
        if m and is_heading(p):
            out.append(Para("heading", m.group(2), orig_num=m.group(1)))
            zone = m.group(1)
            continue
        if zone == "1.1" and out[-1].kind != "heading":
            if re.fullmatch(r"[A-Z][A-Z ,&/\-]+(\([A-Z]+\))?", p):
                out.append(Para("ref_org", p))
            else:
                mr = REF_RE.match(p)
                if not mr:
                    raise ValueError(f"cannot parse reference: {p}")
                out.append(Para("ref", mr.group(2), extra={"designation": mr.group(1)}))
            continue
        if zone == "1.4" and out[-1].kind in ("sd_head", "sd_item") or (zone == "1.4" and out[-1].text.endswith("SUBMITTAL PROCEDURES:")):
            out.append(Para("sd_head" if p.startswith("SD-") else "sd_item", p))
            continue
        mi = ITEM_RE.match(p)
        if mi:
            out.append(Para("item", mi.group(2), label=mi.group(1) + "."))
            continue
        ms = SUB_RE.match(p)
        if ms:
            out.append(Para("subitem", ms.group(2), label=f"({ms.group(1)})"))
            continue
        out.append(Para("text", p))
    return out


def renumber(paras: list[Para]) -> list[tuple[str, str, str]]:
    """Renumber headings and re-letter list items in place. Returns (orig, new, title) for changed headings."""
    counters: dict[str, int] = {}
    last_at_level: dict[int, str] = {}
    changes = []
    heading = ""
    item_idx = -1
    sub_idx = 0
    item_label = ""
    for p in paras:
        if p.kind == "part":
            heading, item_idx, item_label = PART_RE.match(p.text).group(1), -1, ""
            continue
        if p.kind == "heading":
            parts = p.orig_num.split(".")
            level = len(parts)
            parent = parts[0] if level == 2 else last_at_level[level - 1]
            counters[parent] = counters.get(parent, 0) + 1
            p.num = f"{parent}.{counters[parent]}"
            last_at_level[level] = p.num
            for deeper in [k for k in last_at_level if k > level]:
                del last_at_level[deeper]
            if p.num != p.orig_num:
                changes.append((p.orig_num, p.num, p.text))
            heading, item_idx, item_label = p.num, -1, ""
            p.clause = p.num
            continue
        if p.kind == "item":
            item_idx = 0 if p.label == "a." else item_idx + 1
            item_label = "abcdefghijklmnopqrstuvwxyz"[item_idx]
            p.label = item_label + "."
            sub_idx = 0
            p.clause = f"{heading}.{item_label}"
            continue
        if p.kind == "subitem":
            sub_idx = 1 if p.label == "(1)" else sub_idx + 1
            p.label = f"({sub_idx})"
            p.clause = f"{heading}.{item_label}({sub_idx})" if item_label else f"{heading}({sub_idx})"
            continue
        p.clause = heading
    return changes


def reconcile_references(paras: list[Para]) -> list[str]:
    body = " ".join(p.text for p in paras if p.kind not in ("ref", "ref_org"))
    removed = []
    keep: list[Para] = []
    for p in paras:
        if p.kind == "ref":
            d = p.extra["designation"]
            if not re.search(re.escape(d) + r"(?!\.?\w)", body):
                removed.append(d)
                continue
        keep.append(p)
    # drop organization headings without entries
    final: list[Para] = []
    for i, p in enumerate(keep):
        if p.kind == "ref_org" and (i + 1 >= len(keep) or keep[i + 1].kind != "ref"):
            continue
        final.append(p)
    paras[:] = final
    return removed


def insert_additions(paras: list[Para], additions: dict[str, list[tuple[str, str]]]) -> None:
    """Insert project paragraphs under a heading: 'start' = after the heading's first text paragraph,
    'end' = after the last paragraph of the heading block."""
    for num, entries in additions.items():
        for position, text in entries:
            idx = next(i for i, p in enumerate(paras) if p.kind == "heading" and p.num == num)
            if position == "start":
                j = idx + 2 if idx + 1 < len(paras) and paras[idx + 1].kind == "text" else idx + 1
            else:
                j = idx + 1
                while j < len(paras) and paras[j].kind not in ("heading", "part"):
                    j += 1
            paras.insert(j, Para("text", text, clause=num, extra={"added": True}))


def insert_references(paras: list[Para], refs: list[tuple[str, str, str]]) -> None:
    def sort_key(designation: str):
        return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", designation)]
    for org, designation, title in refs:
        start = next(i for i, p in enumerate(paras) if p.kind == "ref_org" and p.text == org)
        j = start + 1
        while j < len(paras) and paras[j].kind == "ref" and sort_key(paras[j].extra["designation"]) < sort_key(designation):
            j += 1
        paras.insert(j, Para("ref", title, clause="1.1", extra={"designation": designation, "added": True}))


@dataclass
class Edition:
    pkg: Package
    paras: list[Para]
    decisions: list[Decision]
    defaults: list[str]
    renumbered: list[tuple[str, str, str]]
    removed_refs: list[str]
    pre_notes: list[str]
    post_notes: list[str]


def build_edition(pkg: Package) -> Edition:
    toc, body = extract_guide_text(pkg.guide_pdf, pkg.section)
    pre_notes = []
    for pat, rep, note in pkg.pre_edits:
        body, n = re.subn(pat, rep, body)
        if n != 1:
            raise SystemExit(f"pre-edit matched {n}x: {pat}")
        pre_notes.append(note)
    heading_re = re.compile(r"(?m)^\W*(\d+(?:\.\d+)+) ([A-Z][A-Za-z' &/,-]+?)\s*$")
    resolver = Resolver(pkg.rules, heading_re)
    text = resolver.resolve(parse_brackets(body))
    if BLANK in text or "[" in text or "]" in text:
        raise SystemExit("unresolved brackets or blanks remain")
    post_notes = []
    for pat, repl, note, required in pkg.post_edits:
        text, n = re.subn(pat, repl, text)
        if required and n != 1:
            raise SystemExit(f"post-edit matched {n}x: {pat}")
        if n:
            post_notes.append(note)
    paras = split_paragraphs(text, toc)
    changes = renumber(paras)
    insert_additions(paras, pkg.additions)
    insert_references(paras, pkg.ref_additions)
    removed = reconcile_references(paras)
    return Edition(pkg, paras, resolver.decisions, resolver.defaults, changes, removed, pre_notes, post_notes)


def paragraph_text(p: Para) -> str:
    if p.kind == "heading":
        return f"{p.num} {p.text}"
    if p.kind in ("item", "subitem"):
        return f"{p.label} {p.text}"
    if p.kind == "ref":
        return f"{p.extra['designation']} {p.text}"
    return p.text


# --------------------------------------------------------------------------------------------
# 5. Rendering
# --------------------------------------------------------------------------------------------

FONT, FONT_B, FONT_I = "Helvetica", "Helvetica-Bold", "Helvetica-Oblique"
BODY = ParagraphStyle("body", fontName=FONT, fontSize=10, leading=12.6, leftIndent=0.3 * inch, spaceAfter=6)
PART = ParagraphStyle("part", parent=BODY, fontName=FONT_B, leftIndent=0, spaceBefore=10, spaceAfter=6, keepWithNext=1)
HEAD = ParagraphStyle("head", parent=BODY, fontName=FONT_B, leftIndent=0, spaceBefore=6, spaceAfter=5, keepWithNext=1)
ITEM = ParagraphStyle("item", parent=BODY, leftIndent=0.62 * inch, bulletIndent=0.3 * inch, bulletFontName=FONT)
SUB = ParagraphStyle("sub", parent=BODY, leftIndent=1.0 * inch, bulletIndent=0.62 * inch, bulletFontName=FONT)
SD_HEAD = ParagraphStyle("sdh", parent=BODY, leftIndent=0.3 * inch, spaceAfter=2, spaceBefore=4, keepWithNext=1)
SD_ITEM = ParagraphStyle("sdi", parent=BODY, leftIndent=0.62 * inch, spaceAfter=2)
ORG = ParagraphStyle("org", parent=BODY, fontName=FONT, fontSize=9, leading=11, leftIndent=0.3 * inch,
                     spaceBefore=4, spaceAfter=2, keepWithNext=1)
REF_STYLE = ParagraphStyle("ref", parent=BODY, fontSize=9, leading=11, leftIndent=0, spaceAfter=0)
TITLE = ParagraphStyle("title", parent=BODY, fontName=FONT_B, fontSize=12, leading=15, leftIndent=0,
                       alignment=1, spaceAfter=2)
SMALL = ParagraphStyle("small", parent=BODY, fontName=FONT_I, fontSize=8, leading=10, leftIndent=0,
                       alignment=1, textColor=colors.HexColor("#444444"))
TOC = ParagraphStyle("toc", parent=BODY, fontSize=9, leading=11, spaceAfter=0)


def render(ed: Edition) -> None:
    pkg = ed.pkg
    header = f"{pkg.key.upper().replace('ALPHA', 'PROJECT ALPHA').replace('BETA', 'PROJECT BETA')} \u2014 SECTION {pkg.section} \u2014 {pkg.title}"

    def on_page(canv, doc):
        canv.saveState()
        w, h = letter
        canv.setFont(FONT_B, 8)
        canv.drawString(0.9 * inch, h - 0.55 * inch, header)
        canv.setFont(FONT, 8)
        canv.drawRightString(w - 0.9 * inch, h - 0.55 * inch, pkg.package_line.split(" - ")[0])
        canv.setLineWidth(0.5)
        canv.line(0.9 * inch, h - 0.62 * inch, w - 0.9 * inch, h - 0.62 * inch)
        canv.line(0.9 * inch, 0.72 * inch, w - 0.9 * inch, 0.72 * inch)
        canv.drawString(0.9 * inch, 0.55 * inch, f"{pkg.project_name} | Issued for Bid {pkg.issued}")
        canv.drawRightString(w - 0.9 * inch, 0.55 * inch, f"{pkg.section} - {doc.page}")
        canv.restoreState()

    doc = BaseDocTemplate(str(pkg.out_pdf), pagesize=letter, leftMargin=0.9 * inch, rightMargin=0.9 * inch,
                          topMargin=0.85 * inch, bottomMargin=0.9 * inch,
                          title=f"Section {pkg.section} {pkg.title} - {pkg.project_name}",
                          author=f"{pkg.owner} - Owner's electrical engineer of record",
                          subject=f"Project edition derived from UFGS {pkg.section} (public domain, WBDG); fictional sample project")
    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="f")
    doc.addPageTemplates([PageTemplate(id="p", frames=[frame], onPage=on_page)])

    story = []
    story += [Paragraph(escape(pkg.project_name.upper()), TITLE),
              Paragraph(escape(pkg.owner), ParagraphStyle("o", parent=TITLE, fontName=FONT, fontSize=10)),
              Paragraph(escape(pkg.package_line), ParagraphStyle("o2", parent=TITLE, fontName=FONT, fontSize=10)),
              Spacer(1, 8),
              Paragraph(f"SECTION {pkg.section}", TITLE), Paragraph(pkg.title, TITLE),
              Paragraph(f"ISSUED FOR BID {pkg.issued}", ParagraphStyle("o3", parent=TITLE, fontName=FONT, fontSize=9)),
              Spacer(1, 4),
              Paragraph(f"Project edition derived from UFGS {pkg.section} (public domain, WBDG)", SMALL),
              Spacer(1, 12),
              Paragraph("SECTION TABLE OF CONTENTS", ParagraphStyle("t2", parent=HEAD, alignment=1)),
              Spacer(1, 4)]
    for p in ed.paras:
        if p.kind == "part":
            story.append(Paragraph(escape(p.text), ParagraphStyle("tp", parent=TOC, fontName=FONT_B, leftIndent=0.3 * inch, spaceBefore=4)))
        elif p.kind == "heading":
            depth = p.num.count(".")
            story.append(Paragraph(f"{p.num}&nbsp;&nbsp;{escape(p.text)}",
                                   ParagraphStyle(f"t{depth}", parent=TOC, leftIndent=(0.3 + 0.25 * depth) * inch)))
    story.append(Paragraph("-- End of Section Table of Contents --", ParagraphStyle("te", parent=TOC, alignment=1, spaceBefore=8)))
    story.append(PageBreak())
    story += [Paragraph(f"SECTION {pkg.section}", TITLE), Paragraph(pkg.title, TITLE),
              Paragraph(f"ISSUED FOR BID {pkg.issued}", ParagraphStyle("o4", parent=TITLE, fontName=FONT, fontSize=9)),
              Spacer(1, 10)]

    ref_rows: list = []

    def flush_refs():
        if ref_rows:
            t = Table([[""] + r for r in ref_rows],
                      colWidths=[0.3 * inch, 1.75 * inch, doc.width - 0.3 * inch - 1.75 * inch], hAlign="LEFT")
            t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                   ("BOTTOMPADDING", (0, 0), (-1, -1), 3), ("TOPPADDING", (0, 0), (-1, -1), 0)]))
            story.append(t)
            story.append(Spacer(1, 4))
            ref_rows.clear()

    for p in ed.paras:
        if p.kind != "ref":
            flush_refs()
        if p.kind == "part":
            story.append(Paragraph(escape(p.text), PART))
        elif p.kind == "heading":
            story.append(Paragraph(f"{p.num}&nbsp;&nbsp;{escape(p.text)}", HEAD))
        elif p.kind == "item":
            story.append(Paragraph(escape(p.text), ITEM, bulletText=p.label))
        elif p.kind == "subitem":
            story.append(Paragraph(escape(p.text), SUB, bulletText=p.label))
        elif p.kind == "ref_org":
            story.append(Paragraph(escape(p.text), ORG))
        elif p.kind == "ref":
            ref_rows.append([Paragraph(escape(p.extra["designation"]), REF_STYLE), Paragraph(escape(p.text), REF_STYLE)])
        elif p.kind == "sd_head":
            story.append(Paragraph(escape(p.text), SD_HEAD))
        elif p.kind == "sd_item":
            story.append(Paragraph(escape(p.text), SD_ITEM))
        else:
            story.append(Paragraph(escape(p.text), BODY))
    flush_refs()
    story.append(Spacer(1, 10))
    story.append(Paragraph("-- End of Section --", ParagraphStyle("end", parent=BODY, leftIndent=0, alignment=1)))
    pkg.out_pdf.parent.mkdir(parents=True, exist_ok=True)
    doc.build(story)


def md_cell(s: str) -> str:
    return s.replace("|", "\\|").replace("\n", " ")


def write_choices(ed: Edition) -> None:
    pkg = ed.pkg
    lines = [
        f"# Project edition choices - Section {pkg.section} {pkg.title} ({pkg.project_name})",
        "",
        f"Source: UFGS {pkg.section} guide specification (public domain, Whole Building Design Guide), "
        f"`data/specs/ufgs/{pkg.guide_pdf.name}`.",
        f"Output: `{pkg.out_pdf.relative_to(ROOT)}`. Regenerate with `uv run python scripts/make_project_specs.py`.",
        "",
        "How the edition was produced: editor NOTE blocks, the UFGS banner and page footers were removed; every "
        "bracket group was resolved by the rules in `scripts/make_project_specs.py` (top-down: options inside a "
        "deleted group are never evaluated); blanks were filled with the project values below or the option "
        "\"as indicated\"; paragraphs were renumbered and list items re-lettered after deletions; the reference list "
        "was reduced to the publications cited in the edited text. All other wording is the UFGS wording.",
        "",
        "## Project values (from data/packages/manifest.yaml)",
        "",
        "| Item | Value |",
        "|---|---|",
    ]
    lines += [f"| {k} | {md_cell(v)} |" for k, v in pkg.values_table]
    lines += ["", "## Project additions (not in the UFGS text)", ""]
    for num, entries in pkg.additions.items():
        for _, t in entries:
            lines.append(f"- **{num}**: {t}")
    for org, designation, title in pkg.ref_additions:
        lines.append(f"- **1.1** ({org}): {designation} {title}")
    lines += ["", "## Edits outside the bracket choices", ""]
    lines += [f"- {n}" for n in ed.pre_notes + ed.post_notes]
    lines += ["", f"## Bracket decisions ({len(ed.decisions)})", "",
              "Location is the governing UFGS paragraph (original numbering). Options are shown as written in the "
              "guide (nested brackets kept); `[n]` is the option index.", "",
              "| # | Location (UFGS) | Original options | Chosen | Reason |", "|---|---|---|---|---|"]
    for i, d in enumerate(ed.decisions, 1):
        opts = "<br>".join(f"[{k}] {md_cell(shorten(o, 110))}" for k, o in enumerate(d.options))
        lines.append(f"| {i} | {md_cell(d.where)} | {opts} | {md_cell(d.chosen)} | {md_cell(d.note)} |")
    lines += ["", "## Paragraph renumbering after deletions", "", "| UFGS | Project edition | Title |", "|---|---|---|"]
    lines += [f"| {o} | {n} | {md_cell(t)} |" for o, n, t in ed.renumbered] or ["| - | - | (none) |"]
    lines += ["", "## References removed (not cited in the project edition)", ""]
    lines += [f"- {d}" for d in ed.removed_refs] or ["- (none)"]
    if ed.defaults:
        lines += ["", "## Runs resolved by the default rule (first option kept)", ""]
        lines += [f"- {md_cell(d)}" for d in ed.defaults]
    lines.append("")
    pkg.out_choices.write_text("\n".join(lines))


def main(argv: list[str]) -> None:
    packages = load_packages()
    selected = argv[1:] or list(packages)
    for key in selected:
        ed = build_edition(packages[key])
        render(ed)
        write_choices(ed)
        print(f"{key}: {ed.pkg.out_pdf.relative_to(ROOT)} | {len(ed.paras)} paragraphs | "
              f"{len(ed.decisions)} bracket decisions ({len(ed.defaults)} default) | "
              f"{len(ed.renumbered)} renumbered | {len(ed.removed_refs)} references removed")


if __name__ == "__main__":
    main(sys.argv)
