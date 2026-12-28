"""Seed-derived synthetic Pressure Test (HYDRO) & Visual / Borescope (VT / VTBS) Report generator.

Generates deterministic, domain-valid hydrostatic/pneumatic pressure test and
visual/borescope inspection reports matching ``generators/schemas/hydro_vt.schema.json``
across 3 realistic templates (``hydro_form``, ``vt_inspection``,
``qr_digital_landscape``) and all output quality levels via ``generators/degrade.py``.

Usage:
    python -m generators.hydro_vt --seed practice-hydro-0001 --level scan-light --out-dir tmp/hydro_demo
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import date, timedelta
import hashlib
import inspect
import json
import math
from pathlib import Path
import random
from typing import Any

from fpdf import FPDF

from generators.degrade import LEVEL_NAMES, degrade_pdf, parse_level

TEMPLATES = ("hydro_form", "vt_inspection", "qr_digital_landscape")

CONTRACTORS = [
    ("Red River Mechanical Contractors LLC", "Pasadena, TX"),
    ("Blue Ridge Industrial Piping Inc.", "Toledo, OH"),
    ("Gulf Coast Process Fabricators", "Lake Charles, LA"),
    ("Midwest Energy Construction Co.", "Joliet, IL"),
    ("Cascade Piping & QA Services", "Tacoma, WA"),
]

CLIENTS = [
    ("Heartland Refining Co.", "Crude Distillation Unit Revamp", "Lima, OH"),
    ("Bayou Process Energy LLC", "Hydrotreater Piping Tie-Ins", "Lake Charles, LA"),
    ("Gulfstream Chemical Corp.", "Ethylene Cracker Utility Headers", "Freeport, TX"),
    ("Ironwood Steam & Power Co.", "Boiler Feedwater System", "Joliet, IL"),
    ("Sabine Basin Midstream LP", "Metering & Launcher Piping", "Shreveport, LA"),
]

INSPECTORS = [
    ("Kenneth Vance", "CWI-21048812"),
    ("Elena Morales", "ASNT-II-VT-51092"),
    ("Derek Lindquist", "CWI-19037741"),
    ("Tessa Gallagher", "ASNT-II-VT-64120"),
    ("Marcus Holloway", "CWI-22059104"),
]

WITNESSES = [
    "Walter Jennings (Client QA)",
    "Patricia Lindholm (Authorized Inspector)",
    "Robert Holloway (Owner Rep)",
    "Laura Callahan (Site QA Lead)",
]

HYDRO_MEDIA = [
    ("Hydrostatic - Potable Water (<50 ppm Cl)", "ASME B31.3 Para. 345.4", 1.5),
    ("Hydrostatic - Demineralized Water (<10 ppm Cl)", "ASME B31.3 Para. 345.4 (SS)", 1.5),
    ("Pneumatic - Dry Nitrogen (N2)", "ASME B31.3 Para. 345.5", 1.1),
]

VT_OPTICS = [
    ("Direct VT - 2 in Articulating Mirror & Bridge Cam Gauge", "VT"),
    ("Remote VTBS - Olympus IPLEX NX 4mm Video Borescope", "VTBS"),
    ("Remote VTBS - Everest Mentor Visual iQ 6mm Borescope", "VTBS"),
    ("Direct VT - 5x Magnifier, Fillet Gauge & Hi-Lo Gauge", "VT"),
]

VT_DEFECTS = [
    "Excessive root concavity (3/32 in)",
    "Surface undercut > 1/32 in at weld toe",
    "Incomplete root fusion observed via borescope",
    "Surface porosity cluster at 6 o'clock",
]

PIPE_SIZES = ['2" SCH 80', '3" SCH 40', '4" SCH 40', '6" SCH 80', '8" SCH 40', '10" STD']
DATE_FORMATS = ("iso", "us_slash", "dd_mon_yyyy")


def _validate_seed(seed: str) -> str:
    if not isinstance(seed, str) or not seed.strip():
        raise ValueError("seed must be a non-empty string")
    return seed


def _rng_for_seed(seed: str) -> random.Random:
    digest = hashlib.sha256(f"weldpoint.hydro_vt.v1|{seed}".encode("utf-8")).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))


def _format_date(d: date, style: str) -> str:
    if style == "iso":
        return d.strftime("%Y-%m-%d")
    if style == "us_slash":
        return d.strftime("%m/%d/%Y")
    return d.strftime("%d-%b-%Y")


def _safe(text: str) -> str:
    cleaned = (
        str(text)
        .replace("\u2014", "-")
        .replace("\u2013", "-")
        .replace("\u2018", "'")
        .replace("\u2019", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u00b0", " deg")
    )
    return cleaned.encode("latin-1", "replace").decode("latin-1")


def _filter_degrade_kwargs(kwargs: dict[str, Any]) -> dict[str, Any]:
    sig = inspect.signature(degrade_pdf)
    if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()):
        return dict(kwargs)
    return {k: v for k, v in kwargs.items() if k in sig.parameters}


@dataclass
class HydroVtRow:
    item_id: str
    drawing_number: str
    size_or_scope: str
    welder_or_gauge: str
    root_or_cap: str
    pass_fail: str
    remarks: str


@dataclass
class HydroVtSpec:
    seed: str
    template: str
    date_style: str
    contractor_name: str
    contractor_city: str
    witness_name: str
    # HYDRO specific
    test_medium: str
    design_pressure_psig: int
    test_pressure_psig: int
    hold_minutes: int
    ambient_temp_f: int
    water_temp_f: int
    gauge_1_sn: str
    gauge_1_range: str
    gauge_1_cal_due: str
    gauge_2_sn: str
    gauge_2_range: str
    gauge_2_cal_due: str
    chart_recorder_sn: str
    # VT / VTBS specific
    lighting_lux: int
    optics_device: str
    optics_sn: str
    surface_condition: str
    rows: list[HydroVtRow]
    truth: dict[str, Any]


def synthesize_hydro_vt(
    seed: str,
    *,
    template: str | None = None,
    inspection_type: str | None = None,
    num_items: int | None = None,
) -> HydroVtSpec:
    """Deterministically synthesize a HYDRO or VT/VTBS inspection record and truth."""
    _validate_seed(seed)
    rng = _rng_for_seed(seed)

    if inspection_type is not None and inspection_type not in ("HYDRO", "VT", "VTBS"):
        raise ValueError(f"Unknown inspection_type {inspection_type!r}; expected 'HYDRO', 'VT', or 'VTBS'")
    if template is not None and template not in TEMPLATES:
        raise ValueError(f"Unknown template {template!r}; expected one of {TEMPLATES}")

    if template is None:
        if inspection_type == "HYDRO":
            chosen_template = rng.choice(("hydro_form", "qr_digital_landscape"))
        elif inspection_type in ("VT", "VTBS"):
            chosen_template = rng.choice(("vt_inspection", "qr_digital_landscape"))
        else:
            chosen_template = rng.choice(TEMPLATES)
    else:
        chosen_template = template

    optics_desc, default_vt_code = rng.choice(VT_OPTICS)
    if chosen_template == "hydro_form":
        chosen_type = "HYDRO"
    elif chosen_template == "vt_inspection":
        chosen_type = inspection_type if inspection_type in ("VT", "VTBS") else default_vt_code
    else:
        chosen_type = inspection_type if inspection_type is not None else rng.choice(("HYDRO", "VT", "VTBS"))

    if chosen_type == "VTBS" and "Borescope" not in optics_desc:
        optics_desc = "Remote VTBS - Olympus IPLEX NX 4mm Video Borescope"
    elif chosen_type == "VT" and "Borescope" in optics_desc:
        optics_desc = "Direct VT - 2 in Articulating Mirror & Bridge Cam Gauge"

    contractor, contractor_city = rng.choice(CONTRACTORS)
    client_name, project_name, location = rng.choice(CLIENTS)
    insp_name, insp_cert = rng.choice(INSPECTORS)
    witness_name = rng.choice(WITNESSES)

    rep_day = date(2024, 3, 5) + timedelta(days=rng.randint(0, 890))
    cal_due_1 = rep_day + timedelta(days=rng.randint(30, 140))
    cal_due_2 = rep_day + timedelta(days=rng.randint(45, 180))
    date_style = rng.choice(DATE_FORMATS)

    # HYDRO params
    medium, hydro_code, factor = rng.choice(HYDRO_MEDIA)
    design_psig = rng.choice((150, 285, 400, 600, 740))
    test_psig = int(round(design_psig * factor))
    gauge_max = 600 if test_psig <= 400 else (1000 if test_psig <= 700 else 1500)
    hold_mins = rng.choice((30, 60, 120))
    amb_f = rng.randint(58, 94)
    water_f = rng.randint(62, 82)
    g1_sn = f"PG-{rng.randint(10000, 99999)}"
    g2_sn = f"PG-{rng.randint(10000, 99999)}"
    g1_range = f"0 - {gauge_max} psig"
    g2_range = f"0 - {gauge_max} psig"
    chart_sn = f"CR-{rng.randint(1000, 9999)}"

    # VT params
    lux = rng.randint(1120, 1850)
    optics_sn = f"BS-{rng.randint(10000, 99999)}" if chosen_type == "VTBS" else f"VG-{rng.randint(10000, 99999)}"
    surf_cond = rng.choice(("As-Welded (Wire Brushed)", "Cleaned & Dry", "Ground Smooth / Brushed"))

    test_pack = f"TP-{rng.randint(100, 999)}-{rng.choice(['A', 'B', 'C'])}"
    line_num = f"{rng.randint(2, 12):02d}-PR-{rng.randint(100, 899)}"
    dwg_base = f"ISO-{line_num}"

    n_rows = rng.randint(5, 8) if num_items is None else max(1, min(10, int(num_items)))
    rows: list[HydroVtRow] = []
    items_truth: list[dict[str, str]] = []
    any_fail = False

    if chosen_type == "HYDRO":
        report_num = f"HTP-{rep_day.strftime('%y')}-{rng.randint(10000, 99999)}"
        pack_or_line = f"{test_pack} / {line_num}"
        proc_std = f"PT-HYDRO-01 Rev. 5 / {hydro_code}"
        acc_crit = "Zero pressure drop and zero visible leakage during full hold period"
        params_summary = (
            f"{medium}; Design {design_psig} psig / Test {test_psig} psig; Hold {hold_mins} min; "
            f"Ambient {amb_f} F / Fluid {water_f} F; Gauges {g1_sn} & {g2_sn} ({g1_range})"
        )
        for i in range(n_rows):
            sp_id = f"SP-{line_num[-3:]}-{i + 1:02d}"
            dwg = f"{dwg_base}-{i + 1:02d}"
            sz = rng.choice(PIPE_SIZES)
            is_fail = (i == n_rows - 1 and rng.random() < 0.30)
            if is_fail:
                any_fail = True
                pf = "Fail"
                rem = "Minor weep at flanged joint; re-torque & re-test required"
            else:
                pf = "Pass"
                rem = f"Held {test_psig} psig for {hold_mins} min - zero leaks"
            rows.append(HydroVtRow(
                item_id=sp_id,
                drawing_number=dwg,
                size_or_scope=sz,
                welder_or_gauge=g1_sn,
                root_or_cap="Full Spool",
                pass_fail=pf,
                remarks=rem,
            ))
            items_truth.append({
                "item_id": sp_id,
                "drawing_number": dwg,
                "size_or_scope": sz,
                "welder_or_gauge": g1_sn,
                "pass_fail": pf,
                "remarks": rem,
            })
    else:
        report_num = f"{chosen_type}-{rep_day.strftime('%y')}-{rng.randint(10000, 99999)}"
        pack_or_line = f"{line_num} / {dwg_base}"
        proc_std = "NDE-VT-09 Rev. 6 / ASME Sec. V Art. 9"
        acc_crit = "ASME B31.3 Table 341.3.2 (Normal Fluid Service)"
        params_summary = f"Lighting {lux} lux; Device: {optics_desc} (S/N {optics_sn}); Surface: {surf_cond}"
        base_w = rng.randint(100, 650)
        for i in range(n_rows):
            wid = f"FW-{base_w + i:03d}"
            sz = rng.choice(PIPE_SIZES)
            welder = f"{rng.choice(['DH', 'JM', 'KT', 'RP', 'BW'])}{rng.randint(10, 99)}"
            stage = "Root (Borescope)" if chosen_type == "VTBS" else rng.choice(("Root & Cap", "Final Cap", "Root Pass"))
            is_fail = (i == n_rows - 1 and rng.random() < 0.45) or (rng.random() < 0.10)
            if is_fail:
                any_fail = True
                pf = "Fail"
                rem = rng.choice(VT_DEFECTS)
            else:
                pf = "Pass"
                rem = "Acceptable profile; smooth tie-in"
            rows.append(HydroVtRow(
                item_id=wid,
                drawing_number=dwg_base,
                size_or_scope=f"{sz} ({stage})",
                welder_or_gauge=welder,
                root_or_cap=stage,
                pass_fail=pf,
                remarks=rem,
            ))
            items_truth.append({
                "item_id": wid,
                "drawing_number": dwg_base,
                "size_or_scope": f"{sz} ({stage})",
                "welder_or_gauge": welder,
                "pass_fail": pf,
                "remarks": rem,
            })

    conclusion = "Reject - Repair Required" if any_fail else "Accept"
    truth = {
        "report_number": report_num,
        "report_date": rep_day.isoformat(),
        "inspection_type": chosen_type,
        "client_name": client_name,
        "project_name": project_name,
        "location": location,
        "test_pack_or_line_number": pack_or_line,
        "inspector_name": insp_name,
        "inspector_certification_number": insp_cert,
        "test_procedure_standard": proc_std,
        "acceptance_criteria": acc_crit,
        "test_parameters": params_summary,
        "items_tested": items_truth,
        "conclusion": conclusion,
    }

    return HydroVtSpec(
        seed=seed,
        template=chosen_template,
        date_style=date_style,
        contractor_name=contractor,
        contractor_city=contractor_city,
        witness_name=witness_name,
        test_medium=medium,
        design_pressure_psig=design_psig,
        test_pressure_psig=test_psig,
        hold_minutes=hold_mins,
        ambient_temp_f=amb_f,
        water_temp_f=water_f,
        gauge_1_sn=g1_sn,
        gauge_1_range=g1_range,
        gauge_1_cal_due=_format_date(cal_due_1, date_style),
        gauge_2_sn=g2_sn,
        gauge_2_range=g2_range,
        gauge_2_cal_due=_format_date(cal_due_2, date_style),
        chart_recorder_sn=chart_sn,
        lighting_lux=lux,
        optics_device=optics_desc,
        optics_sn=optics_sn,
        surface_condition=surf_cond,
        rows=rows,
        truth=truth,
    )


generate_hydro_vt_record = synthesize_hydro_vt


def _draw_crisp_qr_matrix(pdf: FPDF, x: float, y: float, size: float, seed_str: str) -> None:
    """Draw a crisp 21x21 Version-1 style synthetic QR matrix with proper 7x7 finder patterns."""
    rng = _rng_for_seed(f"qr21|{seed_str}")
    n = 21
    cell = size / n
    pdf.set_fill_color(255, 255, 255)
    pdf.rect(x - 2, y - 2, size + 4, size + 4, style="F")
    pdf.set_fill_color(18, 30, 52)

    def _in_finder(r: int, c: int, fr: int, fc: int) -> bool | None:
        dr, dc = r - fr, c - fc
        if 0 <= dr < 7 and 0 <= dc < 7:
            if dr in (0, 6) or dc in (0, 6):
                return True
            if 2 <= dr <= 4 and 2 <= dc <= 4:
                return True
            return False
        if -1 <= dr <= 7 and -1 <= dc <= 7:
            return False
        return None

    for r in range(n):
        for c in range(n):
            val = _in_finder(r, c, 0, 0)
            if val is None:
                val = _in_finder(r, c, 0, n - 7)
            if val is None:
                val = _in_finder(r, c, n - 7, 0)
            if val is None:
                if r == 6 or c == 6:
                    val = (r + c) % 2 == 0
                else:
                    val = rng.random() < 0.48
            if val:
                pdf.rect(x + c * cell, y + r * cell, cell + 0.1, cell + 0.1, style="F")


def _draw_tablet_blue_signature(pdf: FPDF, x: float, y: float, w: float, h: float, seed_str: str) -> None:
    """Draw a deterministic tablet-style blue-ink cursive vector signature."""
    rng = _rng_for_seed(f"sig|{seed_str}")
    pdf.set_draw_color(18, 66, 178)
    pdf.set_line_width(1.25)

    # First name stroke loop + flourish
    pts: list[tuple[float, float]] = []
    steps = 34
    base_y = y + h * 0.58
    amp = h * 0.34
    phase = rng.uniform(0.0, 3.14)
    freq = rng.uniform(2.6, 3.8)
    for i in range(steps):
        t = i / (steps - 1)
        px = x + t * w * 0.88 + math.sin(t * 14.0 + phase) * 2.8
        py = base_y - math.sin(t * math.pi * freq + phase) * amp * (0.45 + 0.55 * math.sin(t * math.pi))
        py += rng.uniform(-1.5, 1.5)
        pts.append((px, py))

    for i in range(len(pts) - 1):
        pdf.line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1])

    # Subtle trailing underline swoop
    pdf.set_line_width(0.95)
    pdf.line(x + w * 0.12, y + h * 0.82, x + w * 0.92, y + h * 0.72)
    pdf.set_draw_color(55, 62, 72)
    pdf.set_line_width(0.5)


def _render_hydro_form(spec: HydroVtSpec, out_pdf: Path) -> None:
    """Traditional contractor Hydrostatic / Pneumatic Pressure Test record."""
    t = spec.truth
    rep_disp = _format_date(date.fromisoformat(t["report_date"]), spec.date_style)

    pdf = FPDF(unit="pt", format="letter")
    pdf.set_auto_page_break(False)
    pdf.add_page()
    pdf.set_text_color(18, 22, 28)
    pdf.set_draw_color(42, 48, 56)

    pdf.set_font("Helvetica", "B", 13.5)
    pdf.set_xy(36, 22)
    pdf.cell(350, 17, "PRESSURE TEST RECORD (HYDRO / PNEUMATIC)")
    pdf.set_font("Helvetica", "B", 9)
    pdf.set_xy(390, 22)
    pdf.cell(186, 12, _safe(spec.contractor_name), align="R")
    pdf.set_font("Helvetica", "", 8)
    pdf.set_xy(390, 35)
    pdf.cell(186, 11, _safe(spec.contractor_city), align="R")

    # Project & Test Pack header
    y = 50
    meta = [
        ("CLIENT", t["client_name"], "REPORT NO.", t["report_number"], "TEST DATE", rep_disp),
        ("PROJECT", t["project_name"], "LOCATION", t["location"], "TEST PACK / LINE", t["test_pack_or_line_number"]),
        ("PROCEDURE / CODE", t["test_procedure_standard"], "TEST MEDIUM", spec.test_medium, "CONCLUSION", t["conclusion"]),
    ]
    for l1, v1, l2, v2, l3, v3 in meta:
        rx = 36
        for lbl, val, cw in ((l1, v1, 200), (l2, v2, 200), (l3, v3, 140)):
            pdf.rect(rx, y, cw, 23)
            pdf.set_font("Helvetica", "B", 6.5)
            pdf.set_xy(rx + 3, y + 2)
            pdf.cell(cw - 6, 8, lbl)
            pdf.set_font("Helvetica", "", 7.7)
            pdf.set_xy(rx + 3, y + 11)
            pdf.cell(cw - 6, 10, _safe(val))
            rx += cw
        y += 23

    # Test pressure, hold duration & temperatures
    y += 8
    pdf.set_fill_color(232, 236, 244)
    pdf.set_font("Helvetica", "B", 8)
    pdf.set_xy(36, y)
    pdf.cell(540, 15, "  PRESSURE TEST PARAMETERS & CALIBRATED INSTRUMENTATION", border=1, fill=True)
    y += 15

    p_cells = [
        ("Design Pressure", f"{spec.design_pressure_psig} psig", 108),
        ("Test Pressure", f"{spec.test_pressure_psig} psig", 108),
        ("Hold Duration", f"{spec.hold_minutes} minutes", 108),
        ("Ambient Temp", f"{spec.ambient_temp_f} deg F", 108),
        ("Water / Fluid Temp", f"{spec.water_temp_f} deg F", 108),
    ]
    rx = 36
    for lbl, val, cw in p_cells:
        pdf.rect(rx, y, cw, 24)
        pdf.set_font("Helvetica", "B", 6.8)
        pdf.set_xy(rx + 3, y + 2)
        pdf.cell(cw - 6, 8, lbl, align="C")
        pdf.set_font("Helvetica", "B", 8.5)
        pdf.set_xy(rx + 3, y + 11)
        pdf.cell(cw - 6, 11, val, align="C")
        rx += cw
    y += 24

    # Calibrated Gauges & Chart Recorder table
    g_cols = [("Instrument", 120), ("Serial Number", 110), ("Calibrated Range", 120), ("Cal Due Date", 95), ("Pre/Post Zero", 95)]
    pdf.set_font("Helvetica", "B", 7.5)
    pdf.set_xy(36, y)
    for lbl, cw in g_cols:
        pdf.cell(cw, 15, lbl, border=1, align="C", fill=True)
    y += 15
    gauges = [
        ("Pressure Gauge #1 (Low Pt)", spec.gauge_1_sn, spec.gauge_1_range, spec.gauge_1_cal_due, "OK / OK"),
        ("Pressure Gauge #2 (High Pt)", spec.gauge_2_sn, spec.gauge_2_range, spec.gauge_2_cal_due, "OK / OK"),
        ("Temp / Pressure Recorder", spec.chart_recorder_sn, spec.gauge_1_range, spec.gauge_2_cal_due, "Chart Attached"),
    ]
    pdf.set_font("Helvetica", "", 7.8)
    for g in gauges:
        pdf.set_xy(36, y)
        for val, (_lbl, cw) in zip(g, g_cols):
            pdf.cell(cw, 16, val, border=1, align="C")
        y += 16

    # Line / Spool List Table
    y += 12
    l_cols = [
        ("Spool / Line ID", 90),
        ("Drawing #", 110),
        ("Size / Sch", 72),
        ("Gauge S/N", 72),
        ("Result", 58),
        ("Inspection Remarks", 138),
    ]
    pdf.set_font("Helvetica", "B", 8)
    pdf.set_xy(36, y)
    for lbl, cw in l_cols:
        pdf.cell(cw, 17, lbl, border=1, align="C", fill=True)
    y += 17

    for r in spec.rows:
        pdf.set_xy(36, y)
        pdf.set_font("Helvetica", "B", 8)
        pdf.cell(90, 19, r.item_id, border=1, align="C")
        pdf.set_font("Helvetica", "", 7.8)
        pdf.cell(110, 19, r.drawing_number, border=1, align="C")
        pdf.cell(72, 19, r.size_or_scope, border=1, align="C")
        pdf.cell(72, 19, r.welder_or_gauge, border=1, align="C")
        if r.pass_fail == "Fail":
            pdf.set_text_color(180, 24, 34)
            pdf.set_font("Helvetica", "B", 8)
        pdf.cell(58, 19, "Accept" if r.pass_fail == "Pass" else "Reject", border=1, align="C")
        pdf.set_text_color(18, 22, 28)
        pdf.set_font("Helvetica", "", 7.2)
        pdf.cell(138, 19, _safe(f" {r.remarks}"), border=1)
        y += 19

    for _ in range(max(2, 9 - len(spec.rows))):
        pdf.set_xy(36, y)
        for _lbl, cw in l_cols:
            pdf.cell(cw, 17, "", border=1)
        y += 17

    # Acceptance note & Sign-offs
    sy = 668
    pdf.set_font("Helvetica", "", 7.5)
    pdf.set_xy(36, sy - 16)
    pdf.cell(540, 12, _safe(f"Acceptance Criteria: {t['acceptance_criteria']}"))

    pdf.rect(36, sy, 270, 72)
    pdf.rect(306, sy, 270, 72)
    pdf.set_font("Helvetica", "B", 8.5)
    pdf.set_xy(44, sy + 8)
    pdf.cell(254, 13, _safe(f"Contractor QC Inspector: {t['inspector_name']}"))
    pdf.set_font("Helvetica", "", 8)
    pdf.set_xy(44, sy + 24)
    pdf.cell(254, 12, _safe(f"Cert #: {t['inspector_certification_number']}"))
    pdf.set_xy(44, sy + 46)
    pdf.cell(254, 12, f"Sign: ______________________  Date: {rep_disp}")

    pdf.set_font("Helvetica", "B", 8.5)
    pdf.set_xy(314, sy + 8)
    pdf.cell(254, 13, _safe(f"Witness / Owner Rep: {spec.witness_name}"))
    pdf.set_font("Helvetica", "", 8)
    pdf.set_xy(314, sy + 24)
    pdf.cell(254, 12, _safe(f"Overall Test Result: {t['conclusion']}"))
    pdf.set_xy(314, sy + 46)
    pdf.cell(254, 12, f"Sign: ______________________  Date: {rep_disp}")

    pdf.output(str(out_pdf))


def _render_vt_inspection(spec: HydroVtSpec, out_pdf: Path) -> None:
    """Visual / Borescope (VT / VTBS) inspection report."""
    t = spec.truth
    rep_disp = _format_date(date.fromisoformat(t["report_date"]), spec.date_style)

    pdf = FPDF(unit="pt", format="letter")
    pdf.set_auto_page_break(False)
    pdf.add_page()
    pdf.set_text_color(18, 22, 28)
    pdf.set_draw_color(42, 48, 56)

    title = "REMOTE BORESCOPE (VTBS) EXAMINATION REPORT" if t["inspection_type"] == "VTBS" else "VISUAL EXAMINATION (VT) REPORT"
    pdf.set_font("Helvetica", "B", 13.5)
    pdf.set_xy(36, 22)
    pdf.cell(355, 17, title)
    pdf.set_font("Helvetica", "B", 9)
    pdf.set_xy(392, 22)
    pdf.cell(184, 12, _safe(spec.contractor_name), align="R")
    pdf.set_font("Helvetica", "", 8)
    pdf.set_xy(392, 35)
    pdf.cell(184, 11, _safe(spec.contractor_city), align="R")

    y = 50
    meta = [
        ("CLIENT", t["client_name"], "REPORT NO.", t["report_number"], "DATE", rep_disp),
        ("PROJECT", t["project_name"], "LOCATION", t["location"], "LINE / DWG", t["test_pack_or_line_number"]),
        ("PROCEDURE", t["test_procedure_standard"], "ACCEPTANCE", t["acceptance_criteria"], "CONCLUSION", t["conclusion"]),
    ]
    for l1, v1, l2, v2, l3, v3 in meta:
        rx = 36
        for lbl, val, cw in ((l1, v1, 200), (l2, v2, 200), (l3, v3, 140)):
            pdf.rect(rx, y, cw, 23)
            pdf.set_font("Helvetica", "B", 6.5)
            pdf.set_xy(rx + 3, y + 2)
            pdf.cell(cw - 6, 8, lbl)
            pdf.set_font("Helvetica", "", 7.7)
            pdf.set_xy(rx + 3, y + 11)
            pdf.cell(cw - 6, 10, _safe(val))
            rx += cw
        y += 23

    # VT / VTBS Examination Conditions box
    y += 8
    pdf.set_fill_color(232, 236, 244)
    pdf.set_font("Helvetica", "B", 8)
    pdf.set_xy(36, y)
    pdf.cell(540, 15, "  VISUAL / BORESCOPE EQUIPMENT & SURFACE CONDITIONS", border=1, fill=True)
    y += 15
    pdf.set_font("Helvetica", "", 8)
    pdf.set_xy(36, y)
    pdf.cell(270, 18, _safe(f" Lighting Intensity: {spec.lighting_lux} lux (>= 1076 lux req.)"), border=1)
    pdf.cell(270, 18, _safe(f" Surface Condition: {spec.surface_condition}"), border=1)
    y += 18
    pdf.set_xy(36, y)
    pdf.cell(350, 18, _safe(f" Optics / Aid: {spec.optics_device}"), border=1)
    pdf.cell(190, 18, f" Device S/N: {spec.optics_sn} (Cal Due: {spec.gauge_1_cal_due})", border=1)
    y += 26

    # Root/Cap Weld Inspection Table
    w_cols = [
        ("Weld ID", 62),
        ("DWG #", 88),
        ("Size / Stage", 112),
        ("Welder", 54),
        ("Accept / Reject", 76),
        ("Remarks / Discontinuity", 148),
    ]
    pdf.set_font("Helvetica", "B", 8)
    pdf.set_xy(36, y)
    for lbl, cw in w_cols:
        pdf.cell(cw, 18, lbl, border=1, align="C", fill=True)
    y += 18

    for r in spec.rows:
        pdf.set_xy(36, y)
        pdf.set_font("Helvetica", "B", 8)
        pdf.cell(62, 20, r.item_id, border=1, align="C")
        pdf.set_font("Helvetica", "", 7.8)
        pdf.cell(88, 20, r.drawing_number, border=1, align="C")
        pdf.cell(112, 20, _safe(r.size_or_scope), border=1, align="C")
        pdf.cell(54, 20, r.welder_or_gauge, border=1, align="C")
        if r.pass_fail == "Fail":
            pdf.set_text_color(180, 24, 34)
            pdf.set_font("Helvetica", "B", 8)
        pdf.cell(76, 20, "Accept" if r.pass_fail == "Pass" else "Reject", border=1, align="C")
        pdf.set_text_color(18, 22, 28)
        pdf.set_font("Helvetica", "", 7.3)
        pdf.cell(148, 20, _safe(f" {r.remarks}"), border=1)
        y += 20

    for _ in range(max(2, 11 - len(spec.rows))):
        pdf.set_xy(36, y)
        for _lbl, cw in w_cols:
            pdf.cell(cw, 18, "", border=1)
        y += 18

    sy = 682
    pdf.rect(36, sy, 540, 62)
    pdf.set_font("Helvetica", "B", 8.5)
    pdf.set_xy(44, sy + 9)
    pdf.cell(280, 14, _safe(f"Certified VT Examiner: {t['inspector_name']}"))
    pdf.set_xy(330, sy + 9)
    pdf.cell(238, 14, _safe(f"Cert #: {t['inspector_certification_number']}"), align="R")
    pdf.set_font("Helvetica", "", 8)
    pdf.set_xy(44, sy + 30)
    pdf.cell(280, 12, _safe(f"Witness: {spec.witness_name}"))
    pdf.set_xy(330, sy + 30)
    pdf.cell(238, 12, f"Report Date: {rep_disp}", align="R")

    pdf.output(str(out_pdf))


def _render_qr_digital_landscape(spec: HydroVtSpec, out_pdf: Path) -> None:
    """Modern in-app QR-coded digital landscape report with tablet blue-ink vector signature."""
    t = spec.truth
    rep_disp = _format_date(date.fromisoformat(t["report_date"]), spec.date_style)
    is_hydro = t["inspection_type"] == "HYDRO"

    pdf = FPDF(unit="pt", format=(792, 612))
    pdf.set_auto_page_break(False)
    pdf.add_page()
    pdf.set_text_color(20, 26, 36)
    pdf.set_draw_color(175, 184, 198)

    # Top-left procedural crisp QR graphic
    _draw_crisp_qr_matrix(pdf, 26, 20, 62, f"{spec.seed}|{t['report_number']}")

    # Title & digital badge beside QR
    pdf.set_font("Helvetica", "B", 16)
    pdf.set_xy(100, 20)
    hdr_title = "DIGITAL PRESSURE TEST REPORT" if is_hydro else f"DIGITAL {t['inspection_type']} INSPECTION REPORT"
    pdf.cell(320, 20, hdr_title)
    pdf.set_font("Helvetica", "", 8.5)
    pdf.set_xy(100, 42)
    pdf.cell(320, 12, _safe(f"Report #: {t['report_number']}   |   Issued: {rep_disp}"))
    pdf.set_xy(100, 56)
    pdf.cell(320, 12, _safe(f"Contractor: {spec.contractor_name} ({spec.contractor_city})"))

    # Status pill on top-right
    pill_ok = t["conclusion"] == "Accept"
    pdf.set_fill_color(224, 245, 232) if pill_ok else pdf.set_fill_color(252, 226, 228)
    pdf.set_draw_color(38, 130, 74) if pill_ok else pdf.set_draw_color(185, 36, 44)
    pdf.rect(612, 22, 156, 30, style="DF")
    pdf.set_text_color(20, 98, 50) if pill_ok else pdf.set_text_color(165, 20, 28)
    pdf.set_font("Helvetica", "B", 10)
    pdf.set_xy(612, 30)
    pdf.cell(156, 14, _safe(t["conclusion"].upper()), align="C")
    pdf.set_text_color(20, 26, 36)
    pdf.set_draw_color(175, 184, 198)

    # Clean 3-column metadata banner
    y = 92
    pdf.set_fill_color(244, 247, 252)
    pdf.rect(24, y, 744, 68, style="DF")
    col_data = [
        [
            ("CLIENT", t["client_name"]),
            ("PROJECT", t["project_name"]),
            ("LOCATION", t["location"]),
        ],
        [
            ("TEST PACK / LINE", t["test_pack_or_line_number"]),
            ("PROCEDURE", t["test_procedure_standard"]),
            ("ACCEPTANCE", t["acceptance_criteria"]),
        ],
        [
            ("EXAM TYPE", t["inspection_type"]),
            (
                "PARAMETERS",
                f"{spec.test_medium}, {spec.test_pressure_psig} psig, {spec.hold_minutes} min hold"
                if is_hydro
                else f"Lighting {spec.lighting_lux} lux; {spec.optics_device}",
            ),
            ("CAL DUE / REF", f"{spec.gauge_1_cal_due} | {spec.gauge_1_sn if is_hydro else spec.optics_sn}"),
        ],
    ]
    for ci, entries in enumerate(col_data):
        cx = 32 + ci * 246
        cy = y + 6
        for lbl, val in entries:
            pdf.set_font("Helvetica", "B", 6.8)
            pdf.set_text_color(85, 96, 114)
            pdf.set_xy(cx, cy)
            pdf.cell(236, 8, lbl)
            val_s = _safe(val)
            pdf.set_font("Helvetica", "", 6.4 if len(val_s) > 64 else (7.0 if len(val_s) > 48 else 8.0))
            pdf.set_text_color(20, 26, 36)
            pdf.set_xy(cx, cy + 8)
            pdf.cell(236, 10, val_s)
            cy += 20

    # Structured test/weld table
    y = 172
    if is_hydro:
        cols = [
            ("Spool / Line ID", 96),
            ("Drawing #", 118),
            ("Size / Sch", 88),
            ("Gauge S/N", 88),
            ("Result", 74),
            ("Test Hold & Remarks", 280),
        ]
    else:
        cols = [
            ("Weld ID", 82),
            ("Drawing #", 112),
            ("Size & Stage", 140),
            ("Welder ID", 74),
            ("Result", 74),
            ("Visual / Borescope Remarks", 262),
        ]
    pdf.set_fill_color(28, 52, 92)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 8.2)
    pdf.set_xy(24, y)
    for lbl, cw in cols:
        pdf.cell(cw, 20, lbl, border=1, align="C", fill=True)
    y += 20
    pdf.set_text_color(20, 26, 36)

    for idx, r in enumerate(spec.rows):
        if idx % 2 == 1:
            pdf.set_fill_color(246, 249, 253)
            fill = True
        else:
            fill = False
        pdf.set_xy(24, y)
        pdf.set_font("Helvetica", "B", 8)
        pdf.cell(cols[0][1], 22, r.item_id, border=1, align="C", fill=fill)
        pdf.set_font("Helvetica", "", 8)
        pdf.cell(cols[1][1], 22, r.drawing_number, border=1, align="C", fill=fill)
        pdf.cell(cols[2][1], 22, _safe(r.size_or_scope), border=1, align="C", fill=fill)
        pdf.cell(cols[3][1], 22, r.welder_or_gauge, border=1, align="C", fill=fill)
        if r.pass_fail == "Fail":
            pdf.set_text_color(180, 24, 34)
            pdf.set_font("Helvetica", "B", 8.2)
        pdf.cell(cols[4][1], 22, "PASS" if r.pass_fail == "Pass" else "FAIL", border=1, align="C", fill=fill)
        pdf.set_text_color(20, 26, 36)
        pdf.set_font("Helvetica", "", 7.8)
        pdf.cell(cols[5][1], 22, _safe(f" {r.remarks}"), border=1, fill=fill)
        y += 22

    # Bottom digital signature card with tablet-style blue-ink vector signature
    sy = 496
    pdf.set_draw_color(160, 170, 185)
    pdf.rect(24, sy, 744, 88)
    pdf.set_font("Helvetica", "B", 8.5)
    pdf.set_xy(36, sy + 10)
    pdf.cell(320, 13, _safe(f"Inspector: {t['inspector_name']}  ({t['inspector_certification_number']})"))
    pdf.set_font("Helvetica", "", 8)
    pdf.set_xy(36, sy + 26)
    pdf.cell(320, 12, _safe(f"Witness / Reviewer: {spec.witness_name}"))
    pdf.set_xy(36, sy + 42)
    param_line = _safe(f"Full Parameters: {t['test_parameters']}")
    pdf.set_font("Helvetica", "", 6.8 if len(param_line) > 88 else 7.6)
    pdf.cell(424, 12, param_line)
    pdf.set_font("Helvetica", "", 8)
    pdf.set_xy(36, sy + 58)
    pdf.cell(424, 12, f"Digital Sign-Off Timestamp: {rep_disp} 14:22 UTC")

    # Tablet signature box on right
    pdf.set_fill_color(250, 252, 255)
    pdf.rect(470, sy + 12, 282, 54, style="DF")
    _draw_tablet_blue_signature(pdf, 488, sy + 16, 246, 44, f"{spec.seed}|{t['inspector_name']}")
    pdf.set_font("Helvetica", "", 7)
    pdf.set_text_color(90, 98, 112)
    pdf.set_xy(470, sy + 68)
    pdf.cell(282, 10, _safe(f"Signed electronically by {t['inspector_name']} on Field QC Tablet"), align="C")

    pdf.output(str(out_pdf))


RENDERERS = {
    "hydro_form": _render_hydro_form,
    "vt_inspection": _render_vt_inspection,
    "qr_digital_landscape": _render_qr_digital_landscape,
}


def render_hydro_vt_pdf(record: HydroVtSpec, pdf_path: Path | str) -> Path:
    """Render a synthesized HYDRO or VT/VTBS record to a clean vector PDF."""
    out_path = Path(pdf_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    RENDERERS[record.template](record, out_path)
    return out_path


def generate_hydro_vt_document(
    seed: str,
    out_dir: Path | str,
    *,
    level: int | str = 0,
    template: str | None = None,
    inspection_type: str | None = None,
    num_items: int | None = None,
    save_png: bool = True,
    **degrade_kwargs: Any,
) -> dict[str, Any]:
    lvl = parse_level(level)
    level_name = LEVEL_NAMES[lvl]
    out_root = Path(out_dir)
    out_root.mkdir(parents=True, exist_ok=True)

    spec = synthesize_hydro_vt(
        seed,
        template=template,
        inspection_type=inspection_type,
        num_items=num_items,
    )
    safe_seed = "".join(c if c.isalnum() or c in "-_" else "_" for c in seed)
    clean_pdf = out_root / f"{safe_seed}_L0_clean.pdf"
    render_hydro_vt_pdf(spec, clean_pdf)

    final_pdf = out_root / f"{safe_seed}_L{lvl}_{level_name}.pdf"
    png_dir = out_root / "png" if save_png else None
    deg = degrade_pdf(
        clean_pdf,
        final_pdf,
        seed=seed,
        level=lvl,
        png_dir=png_dir,
        **_filter_degrade_kwargs(degrade_kwargs),
    )
    if clean_pdf.exists() and clean_pdf.resolve() != final_pdf.resolve():
        clean_pdf.unlink()

    truth_path = out_root / f"{safe_seed}_L{lvl}_{level_name}.truth.json"
    truth_path.write_text(json.dumps(spec.truth, indent=2) + "\n", encoding="utf-8")

    meta = {
        "schema_id": "weldpoint.hydro_vt.v1",
        "track": "hydro-vt-extract",
        "seed": seed,
        "template": spec.template,
        "inspection_type": spec.truth["inspection_type"],
        "date_display_style": spec.date_style,
        "quality_level": lvl,
        "quality_level_name": level_name,
        "pdf_path": str(final_pdf),
        "truth_path": str(truth_path),
        "degradation": deg.to_dict(),
    }
    meta_path = out_root / f"{safe_seed}_L{lvl}_{level_name}.meta.json"
    meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return meta


def generate_and_render(
    seed: str,
    out_dir: Path | str,
    level: int | str = 0,
    **degrade_kwargs: Any,
) -> dict[str, Any]:
    template = degrade_kwargs.pop("template", None)
    inspection_type = degrade_kwargs.pop("inspection_type", None)
    num_items = degrade_kwargs.pop("num_items", None)
    save_png = degrade_kwargs.pop("save_png", True)
    return generate_hydro_vt_document(
        seed,
        out_dir,
        level=level,
        template=template,
        inspection_type=inspection_type,
        num_items=num_items,
        save_png=save_png,
        **degrade_kwargs,
    )


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--seed", required=True, help="Deterministic seed (e.g. practice-hydro-0001)")
    p.add_argument("--out-dir", type=Path, required=True, help="Output directory")
    p.add_argument("--level", default="0", help="0/digital-clean, 1/raster-clean, 2/scan-light, 3/scan-bad")
    p.add_argument("--template", default=None, choices=TEMPLATES)
    p.add_argument("--inspection-type", default=None, choices=("HYDRO", "VT", "VTBS"))
    p.add_argument("--num-items", type=int, default=None, help="Override items_tested row count")
    p.add_argument("--no-png", action="store_true")
    p.add_argument("--add-scan-artifacts", action="store_true")
    p.add_argument("--decrease-contrast", action="store_true")
    p.add_argument("--add-noise", action="store_true")
    p.add_argument("--add-jpeg-artifacts", action="store_true")
    p.add_argument("--bilevel-fax", action="store_true")
    p.add_argument("--camera-photo", action="store_true")
    p.add_argument("--qc-annotations", action="store_true")
    p.add_argument("--multi-gen-copy", action="store_true")
    p.add_argument("--misoriented-scan", default=None, choices=("rot90", "rot270", "half_ledger"))
    args = p.parse_args(argv)
    meta = generate_hydro_vt_document(
        args.seed,
        args.out_dir,
        level=args.level,
        template=args.template,
        inspection_type=args.inspection_type,
        num_items=args.num_items,
        save_png=not args.no_png,
        add_scan_artifacts=args.add_scan_artifacts,
        decrease_contrast=args.decrease_contrast,
        add_noise=args.add_noise,
        add_jpeg_artifacts=args.add_jpeg_artifacts,
        bilevel_fax=args.bilevel_fax,
        camera_photo=args.camera_photo,
        qc_annotations=args.qc_annotations,
        multi_gen_copy=args.multi_gen_copy,
        misoriented_scan=args.misoriented_scan,
    )
    print(json.dumps({"pdf": meta["pdf_path"], "truth": meta["truth_path"], "template": meta["template"]}))


if __name__ == "__main__":
    main()
