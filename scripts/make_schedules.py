#!/usr/bin/env python3
"""Build the long-lead equipment logs and P6-style activity exports for the delivery-risk agent.

Equipment tags, descriptions, PO dates, quoted lead times, submittal status and required-on-job (ROJ)
dates come from data/packages/manifest.yaml. Activity dates are computed with a small critical-path
calculation (5-day work week, no holidays, finish-to-start links with zero lag): delivery milestones
are constrained "start on or after" their ROJ date and key milestones carry "finish on or before"
deadlines, so total float is consistent with the logic. Deterministic; re-running gives the same files.

    uv run python scripts/make_schedules.py

Writes
    data/packages/alpha/schedule/Equipment_Schedule_Alpha.xlsx
    data/packages/alpha/schedule/Schedule_Activities_Alpha.csv
    data/packages/beta/schedule/Equipment_Schedule_Beta.xlsx
    data/packages/beta/schedule/Schedule_Activities_Beta.csv
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import openpyxl
import yaml
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

ROOT = Path(__file__).resolve().parents[1]
PKG_DIR = ROOT / "data" / "packages"
MANIFEST = yaml.safe_load((PKG_DIR / "manifest.yaml").read_text())
ALPHA = MANIFEST["packages"]["alpha"]
BETA = MANIFEST["packages"]["beta"]
DATA_DATE = MANIFEST["today"]
D = dt.date

# ------------------------------------------------------------------------------- 5-day calendar
WORKDAYS: list[dt.date] = []
_d = D(2026, 6, 1)
while _d <= D(2029, 12, 31):
    if _d.weekday() < 5:
        WORKDAYS.append(_d)
    _d += dt.timedelta(days=1)
IDX = {d: i for i, d in enumerate(WORKDAYS)}


def on_or_after(d: dt.date) -> int:
    while d.weekday() >= 5:
        d += dt.timedelta(days=1)
    return IDX[d]


def on_or_before(d: dt.date) -> int:
    while d.weekday() >= 5:
        d -= dt.timedelta(days=1)
    return IDX[d]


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


@dataclass
class Act:
    id: str
    name: str
    wbs: str
    dur: int                      # working days; 0 = milestone
    preds: list[str] = field(default_factory=list)
    tag: str = ""
    snet: dt.date | None = None   # start on or after
    fnlt: dt.date | None = None   # finish on or before
    es: int = 0
    ef: int = 0
    ls: int = 0
    lf: int = 0


def cpm(acts: list[Act]) -> dict[str, Act]:
    by = {a.id: a for a in acts}
    seen: set[str] = set()
    for a in acts:                                    # forward pass (list is in logic order)
        assert all(p in seen for p in a.preds), f"{a.id}: predecessor listed later"
        seen.add(a.id)
        cands = [by[p].ef + (1 if a.dur > 0 else 0) for p in a.preds]
        if a.snet:
            cands.append(on_or_after(a.snet))
        a.es = max(cands) if cands else on_or_after(DATA_DATE)
        a.ef = a.es + a.dur - 1 if a.dur > 0 else a.es
    succ: dict[str, list[str]] = {a.id: [] for a in acts}
    for a in acts:
        for p in a.preds:
            succ[p].append(a.id)
    end = max(a.ef for a in acts)
    for a in reversed(acts):                          # backward pass
        cands = [by[s].ls - 1 if by[s].dur > 0 else by[s].lf for s in succ[a.id]]
        if a.fnlt:
            cands.append(on_or_before(a.fnlt))
        a.lf = min(cands) if cands else end
        a.ls = a.lf - a.dur + 1 if a.dur > 0 else a.lf
    return by


def status_of(a: Act) -> str:
    s, f = WORKDAYS[a.es], WORKDAYS[a.ef]
    if f < DATA_DATE:
        return "Completed"
    if s <= DATA_DATE:
        return "In Progress"
    return "Not Started"


def write_activities_csv(path: Path, acts: list[Act]) -> None:
    cols = ["activity_id", "activity_name", "start", "finish", "predecessors", "equipment_tag", "wbs",
            "original_duration_days", "total_float_days", "constraint", "activity_status"]
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for a in acts:
            cons = (f"Start On or After {a.snet.isoformat()}" if a.snet else
                    f"Finish On or Before {a.fnlt.isoformat()}" if a.fnlt else "")
            w.writerow([a.id, a.name, WORKDAYS[a.es].isoformat(), WORKDAYS[a.ef].isoformat(), "; ".join(a.preds),
                        a.tag, a.wbs, a.dur, a.lf - a.ef, cons, status_of(a)])


# ------------------------------------------------------------------------------- alpha
def alpha_activities() -> list[Act]:
    eq = {e["tag"]: e for e in ALPHA["equipment"]}
    ll = {e["tag"]: e for e in ALPHA["other_long_lead_items"]}
    roj = {**{k: v["required_on_job"] for k, v in eq.items()}, **{k: v["required_on_job"] for k, v in ll.items()}}
    W = "ALPHA"
    return [
        Act("PRC-1000", "BP-26-01 LV switchgear - RFQ issued", f"{W}.PROC", 0, [], "SWGR-1A; SWGR-1B",
            snet=ALPHA["rfq_issued"]),
        Act("PRC-1010", "BP-26-01 LV switchgear - bids received", f"{W}.PROC", 0, ["PRC-1000"], "SWGR-1A; SWGR-1B",
            snet=ALPHA["bids_due"]),
        Act("PRC-1020", "BP-26-01 bid leveling & award recommendation", f"{W}.PROC", 20, ["PRC-1010"],
            "SWGR-1A; SWGR-1B"),
        Act("PRC-1030", "BP-26-01 award - LV switchgear SWGR-1A/1B", f"{W}.PROC", 0, ["PRC-1020"], "SWGR-1A; SWGR-1B",
            snet=ALPHA["planned_award"]),
        Act("PRC-1040", "BP-26-01 purchase order issued (order-by date)", f"{W}.PROC", 0, ["PRC-1030"],
            "SWGR-1A; SWGR-1B", fnlt=ALPHA["order_by"]),
        Act("DEL-2000", "CH-1..3 air-cooled chillers delivered to site (ROJ)", f"{W}.DEL", 0, [], "CH-1..3",
            snet=roj["CH-1..3"]),
        Act("DEL-2010", "UPS-1A delivered to site (ROJ)", f"{W}.DEL", 0, [], "UPS-1A", snet=roj["UPS-1A"]),
        Act("DEL-2020", "TX-1A unit substation transformer delivered (ROJ)", f"{W}.DEL", 0, [], "TX-1A",
            snet=roj["TX-1A"]),
        Act("DEL-2030", "MVS-1 15 kV switchgear delivered (ROJ)", f"{W}.DEL", 0, [], "MVS-1", snet=roj["MVS-1"]),
        Act("DEL-2040", "BD-1 4000 A busway delivered (ROJ)", f"{W}.DEL", 0, [], "BD-1", snet=roj["BD-1"]),
        Act("DEL-2050", "GEN-1..4 generators delivered (ROJ)", f"{W}.DEL", 0, [], "GEN-1..4", snet=roj["GEN-1..4"]),
        Act("DEL-2060", "SWGR-1A LV switchgear delivered (ROJ)", f"{W}.DEL", 0, ["PRC-1040"], "SWGR-1A",
            snet=roj["SWGR-1A"]),
        Act("DEL-2070", "TX-1B unit substation transformer delivered (ROJ)", f"{W}.DEL", 0, [], "TX-1B",
            snet=roj["TX-1B"]),
        Act("DEL-2080", "SWGR-1B LV switchgear delivered (ROJ)", f"{W}.DEL", 0, ["PRC-1040"], "SWGR-1B",
            snet=roj["SWGR-1B"]),
        Act("MEC-3000", "Set CH-1..3 chillers on roof (crane pick)", f"{W}.MECH", 5, ["DEL-2000"], "CH-1..3"),
        Act("MEC-3010", "CH-1..3 chilled water piping & power connections", f"{W}.MECH", 40, ["MEC-3000"], "CH-1..3"),
        Act("ELE-4000", "Set UPS-1A modules & battery cabinets", f"{W}.ELEC.DH1", 10, ["DEL-2010"], "UPS-1A"),
        Act("ELE-4010", "UPS-1A cabling & terminations", f"{W}.ELEC.DH1", 20, ["ELE-4000"], "UPS-1A"),
        Act("ELE-4100", "Set TX-1A unit substation transformer", f"{W}.ELEC.DH1", 3, ["DEL-2020"], "TX-1A"),
        Act("ELE-4110", "TX-1A terminations & testing", f"{W}.ELEC.DH1", 10, ["ELE-4100"], "TX-1A"),
        Act("ELE-4200", "Set MVS-1 15 kV switchgear", f"{W}.ELEC.MV", 5, ["DEL-2030"], "MVS-1"),
        Act("ELE-4210", "MVS-1 terminations & NETA acceptance testing", f"{W}.ELEC.MV", 15, ["ELE-4200"], "MVS-1"),
        Act("ELE-4220", "Utility energizes 15 kV service - MVS-1 energized", f"{W}.ELEC.MV", 2, ["ELE-4210"], "MVS-1"),
        Act("ELE-4300", "Set SWGR-1A (rig & set by EC)", f"{W}.ELEC.DH1", 5, ["DEL-2060"], "SWGR-1A"),
        Act("ELE-4310", "SWGR-1A splices / terminations / NETA acceptance testing", f"{W}.ELEC.DH1", 15, ["ELE-4300"],
            "SWGR-1A"),
        Act("ELE-4400", "Install BD-1 busway TX-1A to SWGR-1A", f"{W}.ELEC.DH1", 8,
            ["DEL-2040", "ELE-4100", "ELE-4300"], "BD-1"),
        Act("ELE-4500", "Energize TX-1A / SWGR-1A - Data Hall 1 normal power", f"{W}.ELEC.DH1", 3,
            ["ELE-4110", "ELE-4220", "ELE-4310", "ELE-4400"], "SWGR-1A; TX-1A; BD-1"),
        Act("MS-9000", "Data Hall 1 energized (permanent power)", f"{W}.MS", 0, ["ELE-4500"], "",
            fnlt=ALPHA["energization_data_hall_1"]),
        Act("ELE-4600", "Set GEN-1..4 generators & sub-base fuel tanks", f"{W}.ELEC.GEN", 10, ["DEL-2050"], "GEN-1..4"),
        Act("ELE-4610", "GEN-1..4 cabling & paralleling switchgear connections", f"{W}.ELEC.GEN", 20, ["ELE-4600"],
            "GEN-1..4"),
        Act("CX-6000", "GEN-1..4 load bank testing", f"{W}.CX", 8, ["ELE-4610"], "GEN-1..4"),
        Act("ELE-5000", "Set TX-1B unit substation transformer", f"{W}.ELEC.DH2", 3, ["DEL-2070"], "TX-1B"),
        Act("ELE-5010", "TX-1B terminations & testing", f"{W}.ELEC.DH2", 10, ["ELE-5000"], "TX-1B"),
        Act("ELE-5100", "Set SWGR-1B (rig & set by EC)", f"{W}.ELEC.DH2", 5, ["DEL-2080"], "SWGR-1B"),
        Act("ELE-5110", "SWGR-1B splices / terminations / NETA acceptance testing", f"{W}.ELEC.DH2", 15, ["ELE-5100"],
            "SWGR-1B"),
        Act("ELE-5200", "Energize TX-1B / SWGR-1B - Data Hall 2 normal power", f"{W}.ELEC.DH2", 3,
            ["ELE-5010", "ELE-5110", "ELE-4220"], "SWGR-1B; TX-1B"),
        Act("MS-9010", "Data Hall 2 energized (permanent power)", f"{W}.MS", 0, ["ELE-5200"], "", fnlt=D(2028, 4, 3)),
        Act("CX-6100", "UPS-1A start-up & battery discharge test", f"{W}.CX", 10, ["ELE-4010", "MS-9000"], "UPS-1A"),
        Act("CX-6200", "CH-1..3 chiller start-up", f"{W}.CX", 5, ["MEC-3010", "MS-9000"], "CH-1..3"),
        Act("CX-6300", "Level 5 integrated systems test - Data Hall 1", f"{W}.CX", 15, ["CX-6000", "CX-6100", "CX-6200"],
            ""),
        Act("MS-9100", "Data Hall 1 ready for service (IST complete)", f"{W}.MS", 0, ["CX-6300"], "", fnlt=D(2028, 4, 28)),
        Act("CX-6400", "Level 5 integrated systems test - Data Hall 2", f"{W}.CX", 15, ["MS-9010", "MS-9100"], ""),
        Act("MS-9200", "Substantial completion", f"{W}.MS", 0, ["CX-6400"], "", fnlt=D(2028, 6, 30)),
    ]


ALPHA_EXTRA = {
    "SWGR-1A": dict(category="lv_switchgear", spec="26 23 00", pkg="BP-26-01", vendor=None, po_no=None,
                    planned_order=ALPHA["planned_award"],
                    lead="Pending award - BP-26-01 bids: 30-32 to 52-56 wks after approved submittals; 42 wks ARO",
                    status_date=None, install="ELE-4300", roj_ms="DEL-2060",
                    notes=f"6 bids received {ALPHA['bids_due']}; leveling in progress. PO must be issued by "
                          f"{ALPHA['order_by']} to hold ROJ."),
    "SWGR-1B": dict(category="lv_switchgear", spec="26 23 00", pkg="BP-26-01", vendor=None, po_no=None,
                    planned_order=ALPHA["planned_award"],
                    lead="Pending award - same package as SWGR-1A (BP-26-01)", status_date=None,
                    install="ELE-5100", roj_ms="DEL-2080", notes="Same purchase order as SWGR-1A."),
    "MVS-1": dict(spec="26 13 00", pkg="BP-26-02", vendor="Cardinal Medium Voltage, Inc.", po_no="PO-26-0412",
                  lead="{w} wks ARO", status_date=D(2026, 11, 3), install="ELE-4200", roj_ms="DEL-2030",
                  notes="Utility witness of metering section required at factory test."),
    "TX-1A": dict(spec="26 11 16", pkg="BP-26-03", vendor="Harbor Point Transformer Co.", po_no="PO-26-0377",
                  lead="{w} wks ARO", status_date=D(2026, 9, 14), install="ELE-4100", roj_ms="DEL-2020",
                  notes="Feeds SWGR-1A main M1 via BD-1 busway."),
    "TX-1B": dict(spec="26 11 16", pkg="BP-26-03", vendor=None, po_no=None, planned_order=D(2027, 2, 1),
                  lead="{w} wks ARO (option price per TX-1A quote)", status_date=None, install="ELE-5000",
                  roj_ms="DEL-2070",
                  notes="Option on the TX-1A purchase; release pending Owner funding approval. Option price held to "
                        "2027-01-31."),
    "GEN-1..4": dict(spec="26 32 13", pkg="BP-26-05", vendor="Buckeye Standby Power LLC", po_no="PO-26-0455",
                     lead="{w} wks after approved submittals", status_date=D(2026, 11, 24), install="ELE-4600",
                     roj_ms="DEL-2050",
                     notes="Returned Revise and Resubmit 2026-11-24 (alternator data, paralleling controls); "
                           "resubmittal due 2026-12-08."),
    "UPS-1A": dict(spec="26 33 53", pkg="BP-26-06", vendor="Lumen Critical Power Systems", po_no="PO-26-0471",
                   lead="{w} wks after approved submittals", status_date=D(2026, 12, 1), install="ELE-4000",
                   roj_ms="DEL-2010", notes="Submittal under Engineer review."),
    "CH-1..3": dict(spec="23 64 26", pkg="BP-26-04", vendor="Polar Ridge Mechanical Equipment", po_no="PO-26-0318",
                    lead="{w} wks after approved submittals", status_date=D(2026, 8, 12), install="MEC-3000",
                    roj_ms="DEL-2000", notes="Roof crane pick; early delivery acceptable (store on roof dunnage)."),
    "BD-1": dict(spec="26 25 00", pkg="BP-26-08", vendor=None, po_no=None, planned_order=D(2027, 4, 5),
                 lead="{w} wks after approved drawings (budgetary)", status_date=None, install="ELE-4400",
                 roj_ms="DEL-2040",
                 notes="Order held for switchgear vendor selection (throat and flange coordination with SWGR-1A)."),
}

STATUS_LABEL = {"approved": "Approved", "not_started": "Not Started", "revise_and_resubmit": "Revise and Resubmit",
                "submitted": "Submitted"}


def alpha_rows(acts: dict[str, Act]) -> list[dict]:
    rows = []
    for e in ALPHA["equipment"]:
        x = ALPHA_EXTRA[e["tag"]]
        rows.append(dict(tag=e["tag"], desc=e["desc"] if e["tag"] == "SWGR-1A" else
                         "480Y/277 V, 3-phase 4-wire, 4000 A main bus, 65 kA SCCR, main-tie-main LV metal-enclosed "
                         "drawout switchgear, Data Hall 2 (same as SWGR-1A)",
                         po_date=None, status="not_started", roj=e["required_on_job"], **x))
    for e in ALPHA["other_long_lead_items"]:
        x = dict(ALPHA_EXTRA[e["tag"]])
        x["lead"] = x["lead"].format(w=e["quoted_weeks"])
        rows.append(dict(tag=e["tag"], desc=e["desc"], category=e["category"], po_date=e["po_date"],
                         status=e["submittal_status"], roj=e["required_on_job"], **x))
    for r in rows:
        a = acts[r["install"]]
        r["act_name"] = a.name
        r["install_start"] = WORKDAYS[a.es]
        assert WORKDAYS[acts[r["roj_ms"]].es] == r["roj"] or r["roj"].weekday() >= 5, r["tag"]
    return rows


# ------------------------------------------------------------------------------- beta
def beta_activities() -> list[Act]:
    eq = {e["tag"]: e for e in BETA["equipment"]}
    W = "BETA"
    return [
        Act("PRC-B100", "BP-26-07 switchboards - RFQ issued", f"{W}.PROC", 0, [], "SWBD-1; SWBD-2",
            snet=BETA["rfq_issued"]),
        Act("PRC-B110", "BP-26-07 switchboards - offers received", f"{W}.PROC", 0, ["PRC-B100"], "SWBD-1; SWBD-2",
            snet=BETA["bids_due"]),
        Act("PRC-B120", "BP-26-07 techno-commercial evaluation", f"{W}.PROC", 15, ["PRC-B110"], "SWBD-1; SWBD-2"),
        Act("PRC-B130", "BP-26-07 award - switchboards SWBD-1/2", f"{W}.PROC", 0, ["PRC-B120"], "SWBD-1; SWBD-2",
            snet=BETA["planned_award"]),
        Act("PRC-B140", "BP-26-07 purchase order issued (order-by date)", f"{W}.PROC", 0, ["PRC-B130"],
            "SWBD-1; SWBD-2", fnlt=D(2027, 2, 17)),
        Act("DEL-B200", "TR-1 2500 kVA transformer delivered (ROJ)", f"{W}.DEL", 0, [], "TR-1", snet=D(2027, 7, 15)),
        Act("DEL-B210", "TR-2 1600 kVA transformer delivered (ROJ)", f"{W}.DEL", 0, [], "TR-2", snet=D(2027, 8, 2)),
        Act("DEL-B220", "DG-1/DG-2 diesel generator sets delivered (ROJ)", f"{W}.DEL", 0, [], "DG-1..2",
            snet=D(2027, 8, 16)),
        Act("DEL-B230", "UPS-1 delivered (ROJ)", f"{W}.DEL", 0, [], "UPS-1", snet=D(2027, 9, 1)),
        Act("DEL-B240", "SWBD-1 switchboard delivered (ROJ)", f"{W}.DEL", 0, ["PRC-B140"], "SWBD-1",
            snet=eq["SWBD-1"]["required_on_job"]),
        Act("DEL-B250", "SWBD-2 switchboard delivered (ROJ)", f"{W}.DEL", 0, ["PRC-B140"], "SWBD-2",
            snet=eq["SWBD-2"]["required_on_job"]),
        Act("ELE-B300", "Position TR-1 on plinth", f"{W}.ELEC", 2, ["DEL-B200"], "TR-1"),
        Act("ELE-B310", "Position TR-2 on plinth", f"{W}.ELEC", 2, ["DEL-B210"], "TR-2"),
        Act("ELE-B320", "TR-1 / TR-2 terminations & testing", f"{W}.ELEC", 8, ["ELE-B300", "ELE-B310"], "TR-1; TR-2"),
        Act("ELE-B400", "Position DG-1/DG-2 with exhaust & fuel connections", f"{W}.ELEC", 15, ["DEL-B220"], "DG-1..2"),
        Act("ELE-B500", "Install UPS-1 & battery cabinets", f"{W}.ELEC", 8, ["DEL-B230"], "UPS-1"),
        Act("ELE-B600", "Position SWBD-1 (unload & shift by EC)", f"{W}.ELEC", 3, ["DEL-B240"], "SWBD-1"),
        Act("ELE-B610", "SWBD-1 cabling / termination / field testing", f"{W}.ELEC", 12, ["ELE-B600"], "SWBD-1"),
        Act("ELE-B700", "Position SWBD-2 (unload & shift by EC)", f"{W}.ELEC", 3, ["DEL-B250"], "SWBD-2"),
        Act("ELE-B710", "SWBD-2 cabling / termination / field testing", f"{W}.ELEC", 10, ["ELE-B700"], "SWBD-2"),
        Act("ELE-B800", "Energize SWBD-1 & SWBD-2 - LV distribution", f"{W}.ELEC", 3,
            ["ELE-B320", "ELE-B610", "ELE-B710"], "SWBD-1; SWBD-2"),
        Act("MS-B900", "LV distribution energized", f"{W}.MS", 0, ["ELE-B800"], "", fnlt=D(2027, 11, 1)),
        Act("CX-B910", "DG load bank & UPS integrated testing", f"{W}.CX", 10, ["MS-B900", "ELE-B400", "ELE-B500"],
            "DG-1..2; UPS-1"),
        Act("MS-B950", "Ready for service - Project Beta", f"{W}.MS", 0, ["CX-B910"], "", fnlt=D(2027, 12, 15)),
    ]


def beta_rows(acts: dict[str, Act]) -> list[dict]:
    eq = {e["tag"]: e for e in BETA["equipment"]}
    rows = [
        dict(tag="SWBD-1", desc=eq["SWBD-1"]["desc"], type="LV Switchboard", spec="26 24 13", ref="RFQ BP-26-07",
             supplier=None, po=None, planned=BETA["planned_award"],
             lead="Under evaluation - offers 22-26 wks to 34-38 wks", status="Not Started", status_date=None,
             roj=eq["SWBD-1"]["required_on_job"], act="ELE-B600",
             remarks=f"BP-26-07: 4 offers received {BETA['bids_due']:%d-%b-%Y}; techno-commercial evaluation in progress."),
        dict(tag="SWBD-2", desc=eq["SWBD-2"]["desc"], type="LV Switchboard", spec="26 24 13", ref="RFQ BP-26-07",
             supplier=None, po=None, planned=BETA["planned_award"], lead="Under evaluation - same RFQ as SWBD-1",
             status="Not Started", status_date=None, roj=eq["SWBD-2"]["required_on_job"], act="ELE-B700",
             remarks="Same purchase order as SWBD-1."),
        dict(tag="TR-1", desc="11 kV / 480Y-277 V, 2500 kVA cast-resin dry-type transformer (feeds SWBD-1)",
             type="Transformer", spec="26 12 16", ref="PO SCPL/B/0091", supplier="Sinhagad Transformers Pvt. Ltd.",
             po=D(2026, 10, 5), planned=None, lead="16-18 weeks from drawing approval", status="Approved",
             status_date=D(2026, 10, 28), roj=D(2027, 7, 15), act="ELE-B300", remarks="Routine tests at works witnessed."),
        dict(tag="TR-2", desc="11 kV / 480Y-277 V, 1600 kVA cast-resin dry-type transformer (feeds SWBD-2)",
             type="Transformer", spec="26 12 16", ref="PO SCPL/B/0091", supplier="Sinhagad Transformers Pvt. Ltd.",
             po=D(2026, 10, 5), planned=None, lead="16-18 weeks from drawing approval", status="Approved",
             status_date=D(2026, 10, 28), roj=D(2027, 8, 2), act="ELE-B310", remarks="Same PO as TR-1."),
        dict(tag="DG-1..2", desc="1500 kVA diesel generator sets with acoustic enclosures (2 nos.)", type="DG Set",
             spec="26 32 13", ref="PO SCPL/B/0104", supplier="Western Ghats Power Systems", po=D(2026, 11, 16),
             planned=None, lead="20-24 weeks after approved drawings", status="Submitted", status_date=D(2026, 11, 30),
             roj=D(2027, 8, 16), act="ELE-B400", remarks="GA drawings under consultant review."),
        dict(tag="UPS-1", desc="500 kVA modular UPS with Li-ion battery cabinets", type="UPS", spec="26 33 53",
             ref="RFQ BP-26-09 (planned)", supplier=None, po=None, planned=D(2027, 3, 1),
             lead="12-16 weeks ARO (budgetary)", status="Not Started", status_date=None, roj=D(2027, 9, 1),
             act="ELE-B500", remarks="RFQ to be issued Jan 2027."),
    ]
    for r in rows:
        a = acts[r["act"]]
        r["act_name"] = a.name
        r["install_start"] = WORKDAYS[a.es]
    return rows


# ------------------------------------------------------------------------------- xlsx writer
THIN = Side(style="thin", color="A6A6A6")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)


def write_sheet(ws, headers: list[str], rows: list[list], widths: list[int], date_fmt: str, fill: str) -> None:
    for c, h in enumerate(headers, 1):
        cell = ws.cell(1, c, h)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor=fill)
        cell.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
        cell.border = BOX
        ws.column_dimensions[get_column_letter(c)].width = widths[c - 1]
    ws.row_dimensions[1].height = 32
    for r, row in enumerate(rows, 2):
        for c, v in enumerate(row, 1):
            cell = ws.cell(r, c, v)
            cell.border = BOX
            cell.alignment = Alignment(wrap_text=True, vertical="top")
            if isinstance(v, dt.date):
                cell.number_format = date_fmt
                cell.alignment = Alignment(vertical="top", horizontal="center")
    ws.freeze_panes = "B2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{len(rows) + 1}"


def build_alpha() -> None:
    out_dir = PKG_DIR / "alpha" / "schedule"
    out_dir.mkdir(parents=True, exist_ok=True)
    acts_list = alpha_activities()
    acts = cpm(acts_list)
    write_activities_csv(out_dir / "Schedule_Activities_Alpha.csv", acts_list)
    rows = alpha_rows(acts)
    headers = ["Tag", "Description", "Category", "Spec Section", "Bid Package", "Vendor", "PO No.", "PO Date",
               "Planned Order Date", "Quoted Lead Time", "Submittal Status", "Submittal Status Date", "ROJ Date",
               "Schedule Activity ID", "Schedule Activity", "Install Start", "ROJ Milestone ID", "Notes"]
    data = [[r["tag"], r["desc"], r["category"], r["spec"], r["pkg"], r["vendor"], r["po_no"], r["po_date"],
             r.get("planned_order"), r["lead"], STATUS_LABEL[r["status"]], r["status_date"], r["roj"], r["install"],
             r["act_name"], r["install_start"], r["roj_ms"], r["notes"]] for r in rows]
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Long Lead Equipment"
    write_sheet(ws, headers, data, [10, 46, 20, 10, 10, 26, 11, 12, 12, 34, 16, 13, 12, 11, 34, 12, 11, 52],
                "yyyy-mm-dd", "1F3A5F")
    info = wb.create_sheet("Read Me")
    lines = [
        ("Project", "Project Alpha - Data Hall 1 & 2"),
        ("Log", "Long-lead equipment procurement log (Stonebridge Builders, project controls)"),
        ("Data date", DATA_DATE),
        ("Schedule", "Activity IDs refer to Schedule_Activities_Alpha.csv (P6 export, same data date)"),
        ("ARO", "After receipt of order"),
        ("ROJ", "Required on job - date the equipment must be delivered to site"),
        ("Submittal status", "Approved / Submitted / Revise and Resubmit / Not Started"),
        ("Planned Order Date", "Filled only for items not yet on order"),
    ]
    for i, (k, v) in enumerate(lines, 1):
        info.cell(i, 1, k).font = Font(bold=True)
        c = info.cell(i, 2, v)
        if isinstance(v, dt.date):
            c.number_format = "yyyy-mm-dd"
            c.alignment = Alignment(horizontal="left")
    info.column_dimensions["A"].width = 20
    info.column_dimensions["B"].width = 90
    wb.properties.creator = "Stonebridge Builders - Project Controls"
    wb.properties.created = dt.datetime(2026, 7, 6, 9, 0)
    wb.properties.modified = dt.datetime(2026, 12, 4, 16, 45)
    save_xlsx(wb, out_dir / "Equipment_Schedule_Alpha.xlsx", wb.properties.modified)
    report(acts, "alpha", rows)


def build_beta() -> None:
    out_dir = PKG_DIR / "beta" / "schedule"
    out_dir.mkdir(parents=True, exist_ok=True)
    acts_list = beta_activities()
    acts = cpm(acts_list)
    write_activities_csv(out_dir / "Schedule_Activities_Beta.csv", acts_list)
    rows = beta_rows(acts)
    headers = ["Equipment Tag", "Item Description", "Equipment Type", "Spec Ref.", "RFQ / PO Ref.", "Supplier",
               "PO Date", "Planned PO Date", "Delivery Period (Quoted)", "Drawing Approval Status", "Status Date",
               "Required at Site", "Schedule Activity ID", "Activity Description", "Installation Start", "Remarks"]
    data = [[r["tag"], r["desc"], r["type"], r["spec"], r["ref"], r["supplier"], r["po"], r["planned"], r["lead"],
             r["status"], r["status_date"], r["roj"], r["act"], r["act_name"], r["install_start"], r["remarks"]]
            for r in rows]
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "LLI Tracker"
    write_sheet(ws, headers, data, [12, 44, 15, 10, 18, 28, 12, 12, 30, 15, 12, 12, 12, 34, 12, 46],
                "dd-mmm-yyyy", "00695C")
    info = wb.create_sheet("Notes")
    for i, (k, v) in enumerate([("Project", "Project Beta - Edge Data Centre (4 MW)"),
                                ("Prepared by", "Sahyadri Constructors Pvt. Ltd. - Planning"),
                                ("Data date", DATA_DATE),
                                ("Schedule", "Activity IDs refer to Schedule_Activities_Beta.csv"),
                                ("ARO", "After receipt of order")], 1):
        info.cell(i, 1, k).font = Font(bold=True)
        c = info.cell(i, 2, v)
        if isinstance(v, dt.date):
            c.number_format = "dd-mmm-yyyy"
            c.alignment = Alignment(horizontal="left")
    info.column_dimensions["A"].width = 16
    info.column_dimensions["B"].width = 70
    wb.properties.creator = "Sahyadri Constructors - Planning"
    wb.properties.created = dt.datetime(2026, 10, 1, 10, 0)
    wb.properties.modified = dt.datetime(2026, 12, 4, 18, 5)
    save_xlsx(wb, out_dir / "Equipment_Schedule_Beta.xlsx", wb.properties.modified)
    report(acts, "beta", rows)


def report(acts: dict[str, Act], pkey: str, rows: list[dict]) -> None:
    print(f"[{pkey}] {len(acts)} activities, {len(rows)} equipment rows")
    for r in rows:
        ms = acts.get(r.get("roj_ms", ""), None)
        if ms is None:
            ms = next(a for a in acts.values() if a.id.startswith("DEL") and r["tag"] in a.tag.split("; "))
        print(f"    {r['tag']:<9} ROJ {r['roj']}  install {r['install_start']}  delivery float "
              f"{ms.lf - ms.ef:>3} wd")
    for a in acts.values():
        if a.id.startswith("MS-"):
            print(f"    {a.id:<9} {a.name:<48} {WORKDAYS[a.ef]}  float {a.lf - a.ef} wd")


def main() -> None:
    build_alpha()
    build_beta()
    for p in ("alpha", "beta"):
        f = PKG_DIR / p / "schedule" / f"Equipment_Schedule_{p.capitalize()}.xlsx"
        wb = openpyxl.load_workbook(str(f), data_only=True)
        ws = wb.worksheets[0]
        assert ws.max_row >= 7, f
        with (PKG_DIR / p / "schedule" / f"Schedule_Activities_{p.capitalize()}.csv").open() as fh:
            n = sum(1 for _ in csv.DictReader(fh))
        print(f"  ok {f.relative_to(ROOT)}: {ws.max_row - 1} rows; activities csv: {n} rows")


if __name__ == "__main__":
    main()
