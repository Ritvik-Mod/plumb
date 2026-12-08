"""Write a review workbook with enough context to audit it outside the dashboard."""

from __future__ import annotations

from io import BytesIO

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

_CURRENCY = '"$"#,##0.00;[Red]("$"#,##0.00)'
_PERCENT = "0.0%"


def _append(sheet, values) -> None:
    sheet.append([ILLEGAL_CHARACTERS_RE.sub("", value) if isinstance(value, str) else value for value in values])
    # Excel must treat document text as data, including values beginning with '='.
    for cell in sheet[sheet.max_row]:
        if isinstance(cell.value, str):
            cell.data_type = "s"


def _finish(sheet, *, widths, formats=None, filters=True) -> None:
    fill = PatternFill("solid", fgColor="17344D")
    font = Font(bold=True, color="FFFFFF")
    for cell in sheet[1]:
        cell.fill, cell.font = fill, font
    for column, width in enumerate(widths, 1):
        sheet.column_dimensions[get_column_letter(column)].width = width
    if formats:
        for row in sheet.iter_rows(min_row=2):
            for column, number_format in formats.items():
                cell = row[column - 1]
                if cell.data_type == "n" and cell.value is not None:
                    cell.number_format = number_format
    if filters:
        sheet.auto_filter.ref = sheet.dimensions
    sheet.freeze_panes = "A2"


def _leveling(workbook, review) -> None:
    sheet = workbook.active
    sheet.title = "Leveling"
    leveling = review["leveling"]
    bids = leveling["bids"]
    coverage = [{item["scope_id"]: item for item in bid["coverage"]} for bid in bids]
    adjustments = []
    for bid in bids:
        grouped = {}
        for plug in bid["plugs"]:
            grouped.setdefault(plug["scope_id"], []).append(plug)
        adjustments.append(grouped)
    _append(sheet, ["Scope item", *(bid["bidder"] for bid in bids)])
    for scope in leveling["scope"]:
        sid = scope["scope_id"]
        row = [f'{sid} {scope["name"]}']
        for items, plugs in zip(coverage, adjustments, strict=True):
            item = items.get(sid, {})
            amounts = plugs.get(sid, [])
            if any(plug.get("needs_estimator") or plug["amount"] is None for plug in amounts):
                row.append("ESTIMATOR INPUT")
            elif amounts:
                row.append(f'{item.get("status", "Adjustment")}: plug ${sum(plug["amount"] for plug in amounts):,.2f}')
            else:
                row.append(item["price"] if item.get("price") is not None else item.get("status"))
        _append(sheet, row)
    sheet.append([])
    _append(sheet, ["Stated total", *(b["base_total"] for b in bids)])
    _append(sheet, ["Plugs", *(sum(p["amount"] or 0 for p in b["plugs"]) for b in bids)])
    _append(sheet, ["Leveled total", *(b["leveled_total"] for b in bids)])
    _finish(sheet, widths=[55, *([23] * len(bids))], formats={i + 2: _CURRENCY for i in range(len(bids))}, filters=False)
    sheet.freeze_panes = "B2"


def _options(workbook, review) -> None:
    sheet = workbook.create_sheet("Options")
    _append(sheet, ["Bidder", "Paper total", "Leveled total", "Submittal", "Lead time", "P50 arrival", "P(late)",
                    "Blocking", "Notes", "P10 arrival", "P90 arrival"])
    for option in review["options"]:
        _append(sheet, [option["bidder"], option["paper_total"], option["leveled_total"], option.get("compliance_action"),
                        (option.get("lead_time") or {}).get("text"), option.get("arrival_p50"), option.get("p_late"),
                        "\n".join(option["blocking"]), "\n".join(option["notes"]), option.get("arrival_p10"), option.get("arrival_p90")])
    _finish(sheet, widths=[24, 18, 18, 24, 38, 16, 14, 54, 52, 16, 16], formats={2: _CURRENCY, 3: _CURRENCY, 7: _PERCENT})


def _submittals(workbook, review) -> None:
    sheet = workbook.create_sheet("Submittal findings")
    _append(sheet, ["Bidder", "Clause", "Requirement", "Verdict", "Submittal shows", "Submittal page", "Method", "Confidence",
                    "Reviewer comment", "Submittal file", "Stamp", "Human review", "Question"])
    red = PatternFill("solid", fgColor="FDE2E2")
    for bidder, report in review["compliance"].items():
        for finding in report["findings"]:
            requirement = finding["requirement"]
            handoff = finding.get("handoff") or {}
            _append(sheet, [bidder, requirement["clause"], requirement["text"], finding["verdict"],
                            finding.get("submittal_value"), (finding.get("submittal_evidence") or {}).get("page"),
                            finding["method"], finding["confidence"], finding.get("reviewer_comment"),
                            report.get("submittal_doc"), report.get("action_code"), handoff.get("needs_human"), handoff.get("question")])
            if finding["verdict"] == "DEVIATES":
                for cell in sheet[sheet.max_row]:
                    cell.fill = red
    _finish(sheet, widths=[24, 15, 72, 20, 34, 15, 20, 14, 50, 38, 26, 16, 50], formats={8: _PERCENT})


def _decision(workbook, review) -> None:
    sheet = workbook.create_sheet("Decision")
    rec = review.get("recommendation") or {}
    handoff = rec.get("handoff") or {}
    _append(sheet, ["Decision field", "Value"])
    _append(sheet, ["Package", review.get("package")])
    _append(sheet, ["Status", "Provisional award" if rec.get("choice") and handoff.get("needs_human") else
                    "Recommended award" if rec.get("choice") else "No recommendation"])
    _append(sheet, ["Bidder", rec.get("choice")])
    _append(sheet, ["Planned award", review["leveling"].get("award_date")])
    _append(sheet, ["Required on site", review.get("need_by")])
    _append(sheet, ["Confidence", rec.get("confidence")])
    sheet["B7"].number_format = _PERCENT
    _append(sheet, ["Human review required", handoff.get("needs_human")])
    _append(sheet, ["Handoff reason", handoff.get("reason")])
    _append(sheet, ["Reviewer question", handoff.get("question")])
    for label, rows in (("Reason", rec.get("reasons", [])), ("Conflict", review.get("conflicts", [])),
                        ("Audit trail", review.get("trail", [])), ("Warning", (review.get("meta") or {}).get("warnings", []))):
        for text in rows:
            _append(sheet, [label, text])
    for row in sheet.iter_rows(min_row=2, min_col=2):
        row[0].alignment = Alignment(wrap_text=True, vertical="top")
    _finish(sheet, widths=[25, 95], filters=False)


def _review_citations(review):
    leveling = review["leveling"]
    for scope in leveling["scope"]:
        yield "RFQ scope", None, scope["scope_id"], scope.get("evidence")
    for bid in leveling["bids"]:
        name = bid["bidder"]
        yield "Base total", name, None, bid.get("base_evidence")
        yield "Lead time", name, None, (bid.get("lead_time") or {}).get("evidence")
        for label, entries, field in (("Scope coverage", bid["coverage"], "scope_id"),
                                      ("Bid line", bid.get("line_items", []), "description"),
                                      ("Bid statement", bid.get("statements", []), "kind"),
                                      ("Commercial term", bid.get("terms", []), "name")):
            for entry in entries:
                yield label, name, entry.get(field), entry.get("evidence")
    for name, report in review["compliance"].items():
        for finding in report["findings"]:
            requirement = finding["requirement"]
            yield "Specification", name, requirement.get("clause"), requirement.get("evidence")
            yield "Submittal", name, requirement.get("clause"), finding.get("submittal_evidence")


def _evidence(workbook, review) -> None:
    sheet = workbook.create_sheet("Evidence")
    _append(sheet, ["Context", "Bidder or report", "Item or clause", "Document ID", "Source file", "Page", "Quote",
                    "Verified at review", "Match score", "Note", "Source SHA-256"])
    sources = review.get("sources") or {}
    hashes = review.get("source_hashes") or {}
    for context, who, item, evidence in _review_citations(review):
        if evidence:
            doc = evidence["doc_id"]
            _append(sheet, [context, who, item, doc, sources.get(doc), evidence["page"], evidence["quote"],
                            evidence.get("verified"), evidence.get("match_score"), evidence.get("note"), hashes.get(doc)])
    _finish(sheet, widths=[22, 25, 32, 34, 58, 10, 85, 20, 14, 50, 67])


def _adjustments(workbook, review) -> None:
    sheet = workbook.create_sheet("Adjustments")
    _append(sheet, ["Bidder", "Scope item", "Adjustment", "Basis", "Estimator needed"])
    for bid in review["leveling"]["bids"]:
        for plug in bid["plugs"]:
            _append(sheet, [bid["bidder"], plug["scope_id"], plug["amount"], plug["basis"], plug.get("needs_estimator", False)])
    _finish(sheet, widths=[24, 20, 18, 95, 20], formats={3: _CURRENCY})


def review_workbook(review: dict) -> bytes:
    workbook = Workbook()
    _leveling(workbook, review)
    _options(workbook, review)
    _submittals(workbook, review)
    _decision(workbook, review)
    _evidence(workbook, review)
    _adjustments(workbook, review)
    with BytesIO() as buffer:
        workbook.save(buffer)
        return buffer.getvalue()
