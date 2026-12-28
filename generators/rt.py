"""Seed-derived synthetic Radiographic Testing (RT) Report generator (RT-Extract).

Generates deterministic, domain-valid NDE RT examination reports matching
``generators/schemas/rt.schema.json`` across 3 distinct NDE lab templates and
all 4 output quality levels (via ``generators/degrade.py``).

Usage:
    python -m generators.rt --seed practice-rt-0001 --level scan-bad --out-dir tmp/rt_demo
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import date, timedelta
import hashlib
import json
from pathlib import Path
import random
from typing import Any

from fpdf import FPDF

from generators.degrade import LEVEL_NAMES, add_empirical_degrade_cli_args, degrade_pdf, parse_level

TEMPLATES = ("matrix_sketch_form", "numbered_proc_in_code", "landscape_digital")

NDE_COMPANIES = [
    ("Vanguard Nondestructive Inspection LLC", "Lima, OH"),
    ("Brazos Technical NDE Services Inc.", "Pasadena, TX"),
    ("Great Lakes Radiography & QA Corp.", "Toledo, OH"),
    ("Cimarron Pipeline Inspection Co.", "Tulsa, OK"),
    ("Bluewater Industrial NDE Group", "Lake Charles, LA"),
]

CLIENTS = [
    ("Heartland Refining Co.", "Sulfur Recovery Unit Turnaround", "Lima, OH"),
    ("Bayou Process Energy LLC", "Crude Unit Piping Upgrade", "Lake Charles, LA"),
    ("Midwest Power & Steam Corp.", "Main Steam Header Replacement", "Joliet, IL"),
    ("Cascade Chemical Partners", "Amine Treating Expansion", "Anacortes, WA"),
    ("Red River Pipeline Operators", "Compressor Station Tie-Ins", "Shreveport, LA"),
]

INSPECTORS = [
    ("Kenneth Vance", "ASNT-II-44821"),
    ("Elena Morales", "ASNT-II-51092"),
    ("Derek Lindquist", "ASNT-III-19844"),
    ("Trevor Alston", "ASNT-II-63219"),
    ("Nadia Haddad", "ASNT-II-38705"),
    ("Brian O'Sullivan", "ASNT-II-72910"),
]

RT_SETUPS = [
    ("Gamma Ray (Ir-192)", "Ir-192 Camera SPEC-150, X-Rite 301 Densitometer", "AGFA D5", "38 Ci, SOD 14 in, OFD 0.28 in, 90 sec", "ASTM 1B Wire Set (FE)"),
    ("Gamma Ray (Ir-192)", "Sentinel 880 Delta Ir-192, X-Rite 331 Densitometer", "AGFA D4", "52 Ci, SOD 12 in, OFD 0.25 in, 120 sec", "ASTM E747 1A Wire Set"),
    ("Gamma Ray (Co-60)", "Sentinel 660B Co-60, Tobias TBX Densitometer", "AGFA D7", "45 Ci, SOD 24 in, OFD 0.85 in, 180 sec", "ASTM 2B Hole Type IQI"),
    ("X-Ray", "Yxlon Smart EVO 225D X-Ray Tube, X-Rite 301 Densitometer", "Kodak AA400", "210 kV, 4.5 mA, SOD 28 in, 75 sec", "ASTM 1B Wire Set (SS)"),
]

PIPE_SAMPLES = [
    ('4" SCH 40 Carbon Steel Butt Welds', "4\"", "0.237\"", "C/S"),
    ('6" SCH 80 Carbon Steel Butt Welds', "6\"", "0.432\"", "C/S"),
    ('2" SCH 160 Stainless Steel Butt Welds', "2\"", "0.344\"", "S/S"),
    ('8" SCH 40 Carbon Steel Butt Welds', "8\"", "0.322\"", "C/S"),
    ('3" SCH 40S Alloy Butt Welds', "3\"", "0.216\"", "Alloy"),
]

PROCEDURES = [
    ("RT-1 Rev. 32 / ASME Sec. V", "ASME B31.3 Normal Fluid Service"),
    ("NDE-RT-04 Rev. 7 / ASME Sec. V", "ASME B31.1 Power Piping"),
    ("RT-100 Rev. 12 / API 1104", "API 1104 21st Edition"),
]

DISCONTINUITIES = [
    ("Porosity", "P", "Root 2\"-4\""),
    ("Slag Inclusion", "SL", "Fill pass 3 o'clock"),
    ("Incomplete Penetration", "IP", "Root 6\"-7.5\""),
    ("Lack of Fusion", "IF", "Sidewall 1.5\" from 0"),
    ("Internal Undercut", "IU", "Root 9 o'clock"),
    ("Linear Indication", "LI", "Cap 4\"-5\""),
]

DATE_FORMATS = ("iso", "us_slash", "dd_mon_yyyy")


def _rng_for_seed(seed: str) -> random.Random:
    digest = hashlib.sha256(f"weldpoint.rt.v1|{seed}".encode("utf-8")).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))


def _format_date(d: date, style: str) -> str:
    if style == "iso":
        return d.strftime("%Y-%m-%d")
    if style == "us_slash":
        return d.strftime("%m/%d/%Y")
    return d.strftime("%d-%b-%Y")


def _safe(text: str) -> str:
    return text.replace("\u2014", "-").replace("\u2013", "-")


def _draw_technique_sketches(pdf: FPDF, x: float, y: float) -> None:
    """Draw 8 vector radiographic exposure-technique diagrams (A-H) in a 2x4 grid."""
    diagrams = [
        ("A  SWE/SWV Pan", "panoramic"),
        ("B  SWE/SWV Int", "internal_offset"),
        ("C  DWE/SWV Off", "dwe_swv"),
        ("D  DWE/DWV Ellip", "dwe_dwv_ellip"),
        ("E  DWE/DWV Super", "dwe_dwv_super"),
        ("F  SWE/SWV Plate", "plate_butt"),
        ("G  DWE/SWV Cont", "dwe_contact"),
        ("H  SWE/SWV Noz", "nozzle_fillet"),
    ]
    pdf.set_draw_color(55, 62, 72)
    pdf.set_fill_color(45, 52, 62)
    col_w = 132.0
    row_h = 39.0
    for idx, (lbl, kind) in enumerate(diagrams):
        col = idx % 4
        row = idx // 4
        bx = x + col * col_w
        by = y + row * row_h
        cx = bx + 64.0
        cy = by + 15.0

        if kind == "panoramic":
            pdf.ellipse(cx - 10, cy - 10, 20, 20)
            pdf.ellipse(cx - 6.5, cy - 6.5, 13, 13)
            pdf.ellipse(cx - 1.5, cy - 1.5, 3, 3, style="F")
            pdf.ellipse(cx - 12.5, cy - 12.5, 25, 25)
        elif kind == "internal_offset":
            pdf.ellipse(cx - 10, cy - 10, 20, 20)
            pdf.ellipse(cx - 6.5, cy - 6.5, 13, 13)
            pdf.ellipse(cx - 5.0, cy - 1.5, 3, 3, style="F")
            pdf.line(cx - 3.5, cy, cx + 12, cy - 9)
            pdf.line(cx - 3.5, cy, cx + 12, cy + 9)
            pdf.line(cx + 13, cy - 10, cx + 13, cy + 10)
        elif kind == "dwe_swv":
            pdf.ellipse(cx - 9, cy - 9, 18, 18)
            pdf.ellipse(cx - 5.5, cy - 5.5, 11, 11)
            sx = cx - 22
            pdf.ellipse(sx - 1.5, cy - 1.5, 3, 3, style="F")
            pdf.line(sx, cy, cx + 11, cy - 8)
            pdf.line(sx, cy, cx + 11, cy + 8)
            pdf.line(cx + 12, cy - 9, cx + 12, cy + 9)
        elif kind == "dwe_dwv_ellip":
            pdf.ellipse(cx - 9, cy - 9, 18, 18)
            pdf.ellipse(cx - 5.5, cy - 5.5, 11, 11)
            sx, sy = cx - 21, cy - 6
            pdf.ellipse(sx - 1.5, sy - 1.5, 3, 3, style="F")
            pdf.line(sx, sy, cx + 11, cy - 7)
            pdf.line(sx, sy, cx + 11, cy + 10)
            pdf.line(cx + 12, cy - 8, cx + 12, cy + 11)
        elif kind == "dwe_dwv_super":
            pdf.ellipse(cx - 9, cy - 9, 18, 18)
            pdf.ellipse(cx - 5.5, cy - 5.5, 11, 11)
            sx = cx - 24
            pdf.ellipse(sx - 1.5, cy - 1.5, 3, 3, style="F")
            pdf.line(sx, cy, cx + 12, cy - 9)
            pdf.line(sx, cy, cx + 12, cy + 9)
            pdf.line(cx + 13, cy - 10, cx + 13, cy + 10)
        elif kind == "plate_butt":
            pdf.ellipse(cx - 1.5, cy - 11.5, 3, 3, style="F")
            pdf.line(cx, cy - 10, cx - 15, cy + 6)
            pdf.line(cx, cy - 10, cx + 15, cy + 6)
            pdf.rect(cx - 18, cy + 2, 36, 4)
            pdf.line(cx - 16, cy + 9, cx + 16, cy + 9)
        elif kind == "dwe_contact":
            pdf.ellipse(cx - 9, cy - 9, 18, 18)
            pdf.ellipse(cx - 5.5, cy - 5.5, 11, 11)
            sx = cx - 10.5
            pdf.ellipse(sx - 1.5, cy - 1.5, 3, 3, style="F")
            pdf.line(sx, cy, cx + 11, cy - 9)
            pdf.line(sx, cy, cx + 11, cy + 9)
            pdf.line(cx + 12, cy - 10, cx + 12, cy + 10)
        else:  # nozzle_fillet
            pdf.line(cx - 18, cy + 6, cx + 18, cy + 6)
            pdf.line(cx - 6, cy - 8, cx - 6, cy + 6)
            pdf.line(cx + 6, cy - 8, cx + 6, cy + 6)
            sx, sy = cx - 18, cy - 8
            pdf.ellipse(sx - 1.5, sy - 1.5, 3, 3, style="F")
            pdf.line(sx, sy, cx + 10, cy + 9)
            pdf.line(cx - 12, cy + 9, cx + 14, cy + 9)

        pdf.set_font("Helvetica", "", 6.8)
        pdf.set_xy(bx, by + 27.5)
        pdf.cell(col_w - 4, 9, lbl, align="C")


def _draw_qr_placeholder(pdf: FPDF, x: float, y: float, size: float, seed_str: str) -> None:
    """Draw a deterministic synthetic QR-like finder grid for digital NDE reports."""
    rng = _rng_for_seed(f"qr|{seed_str}")
    n = 11
    cell = size / n
    pdf.set_fill_color(170, 30, 48)
    for r in range(n):
        for c in range(n):
            in_finder = (r < 3 and c < 3) or (r < 3 and c >= n - 3) or (r >= n - 3 and c < 3)
            if in_finder or rng.random() < 0.45:
                pdf.rect(x + c * cell, y + r * cell, cell, cell, style="F")


@dataclass
class RtSubView:
    view_tag: str
    density: float
    pass_fail: str
    discontinuity: str
    disc_location: str


@dataclass
class RtWeldRow:
    item_id: str
    item_description: str
    pass_fail: str
    discontinuity: str
    disc_code: str
    disc_location: str
    welder_id: str
    view: str
    density_iqi: float
    density_weld: float
    sub_views: list[RtSubView]


@dataclass
class RtSpec:
    seed: str
    template: str
    date_style: str
    nde_company: str
    nde_city: str
    pipe_dia: str
    wall_thick: str
    material_short: str
    densitometer_serial: str
    densitometer_cal_due: str  # real-world date distractor!
    ug_value: str
    density_range: str
    rows: list[RtWeldRow]
    truth: dict[str, Any]


def synthesize_rt(seed: str, *, template: str | None = None, num_items: int | None = None) -> RtSpec:
    rng = _rng_for_seed(seed)
    chosen_template = template if template in TEMPLATES else rng.choice(TEMPLATES)
    if template is not None and template not in TEMPLATES:
        raise ValueError(f"Unknown template {template!r}; expected one of {TEMPLATES}")

    nde_co, nde_city = rng.choice(NDE_COMPANIES)
    client_name, project_name, location = rng.choice(CLIENTS)
    insp_name, insp_cert = rng.choice(INSPECTORS)
    method, equip, film, exposure, iqi = rng.choice(RT_SETUPS)
    sample_desc, pipe_dia, wall_thick, mat_short = rng.choice(PIPE_SAMPLES)
    proc_std, acc_crit = rng.choice(PROCEDURES)

    rep_day = date(2024, 2, 1) + timedelta(days=rng.randint(0, 920))
    cal_due = rep_day + timedelta(days=rng.randint(25, 160))
    date_style = rng.choice(DATE_FORMATS)

    report_num = f"RT-{rep_day.strftime('%y')}-{rng.randint(10000, 99999)}"
    rad_num = f"FILM-{rng.randint(1000, 9999)}"
    line_tag = f"{rng.randint(2, 12):02d}-PL-{rng.randint(100, 999)}"
    weld_prefix = rng.choice(["W", "FW", "A", "B"])
    base_weld_n = rng.randint(10, 800)

    n_rows = rng.randint(3, 6) if num_items is None else max(1, min(8, int(num_items)))
    rows: list[RtWeldRow] = []
    items_truth: list[dict[str, str]] = []
    any_fail = False
    for i in range(n_rows):
        wid = f"{weld_prefix}{base_weld_n + i:03d}"
        desc = f"{pipe_dia} {mat_short} Butt Weld - Line {line_tag}"
        is_fail = (i == n_rows - 1 and rng.random() < 0.55) or (rng.random() < 0.14)
        if is_fail:
            any_fail = True
            disc, dcode, dloc = rng.choice(DISCONTINUITIES)
            pf = "Fail"
        else:
            disc, dcode, dloc = None, "", None
            pf = "Pass"
        welder = f"{rng.choice(['DH', 'JM', 'KT', 'RP', 'BW'])}{rng.randint(10, 99)}"
        view_tags = ["T-2", "2-3", "3-T"] if n_rows <= 5 else ["T-2", "2-3"]
        fail_view_idx = len(view_tags) - 1 if is_fail else -1
        sub_views: list[RtSubView] = []
        for v_i, v_tag in enumerate(view_tags):
            v_dens = round(rng.uniform(2.15, 3.75), 2)
            if v_i == fail_view_idx:
                sub_views.append(RtSubView(v_tag, v_dens, "Fail", disc or "None", dloc or "None"))
            else:
                sub_views.append(RtSubView(v_tag, v_dens, "Pass", "None", "None"))
        rows.append(
            RtWeldRow(
                item_id=wid,
                item_description=desc,
                pass_fail=pf,
                discontinuity=disc or "None",
                disc_code=dcode,
                disc_location=dloc or "None",
                welder_id=welder,
                view="/".join(view_tags),
                density_iqi=round(rng.uniform(2.4, 3.4), 2),
                density_weld=sub_views[0].density,
                sub_views=sub_views,
            )
        )
        items_truth.append({
            "item_id": wid,
            "item_description": desc,
            "pass_fail": pf,
            "discontinuity": disc,
            "disc_location": dloc,
        })

    conclusion = "Reject - Repair Required" if any_fail else "Accept"
    ug_val = f"0.0{rng.randint(10, 19)} in (<=0.020 in)"
    dens_range = "2.0 - 4.0 H&D"
    truth = {
        "report_number": report_num,
        "report_date": rep_day.isoformat(),
        "client_name": client_name,
        "project_name": project_name,
        "location": location,
        "inspector_name": insp_name,
        "inspector_certification_number": insp_cert,
        "equipment_used": equip,
        "radiographic_method": method,
        "film_type": film,
        "exposure_parameters": exposure,
        "sample_description": sample_desc,
        "test_procedure_standard": proc_std,
        "image_quality_indicator": iqi,
        "radiograph_number": rad_num,
        "items_inspected": items_truth,
        "acceptance_criteria": acc_crit,
        "conclusion": conclusion,
    }

    return RtSpec(
        seed=seed,
        template=chosen_template,
        date_style=date_style,
        nde_company=nde_co,
        nde_city=nde_city,
        pipe_dia=pipe_dia,
        wall_thick=wall_thick,
        material_short=mat_short,
        densitometer_serial=f"DN-{rng.randint(10000, 99999)}",
        densitometer_cal_due=_format_date(cal_due, date_style),
        ug_value=ug_val,
        density_range=dens_range,
        rows=rows,
        truth=truth,
    )


def _render_matrix_sketch_form(spec: RtSpec, out_pdf: Path) -> None:
    t = spec.truth
    rep_disp = _format_date(date.fromisoformat(t["report_date"]), spec.date_style)

    pdf = FPDF(unit="pt", format="letter")
    pdf.set_auto_page_break(False)
    pdf.add_page()
    pdf.set_text_color(20, 24, 30)
    pdf.set_draw_color(45, 52, 62)

    pdf.set_font("Helvetica", "B", 14)
    pdf.set_xy(36, 26)
    pdf.cell(340, 18, "RADIOGRAPHIC EXAMINATION REPORT")
    pdf.set_font("Helvetica", "B", 10)
    pdf.set_xy(380, 26)
    pdf.cell(196, 13, _safe(spec.nde_company), align="R")
    pdf.set_font("Helvetica", "", 8.5)
    pdf.set_xy(380, 40)
    pdf.cell(196, 12, _safe(spec.nde_city), align="R")

    # Top metadata grid
    y = 58
    meta_rows = [
        ("CLIENT", t["client_name"], "REPORT NO.", t["report_number"], "DATE", rep_disp),
        ("PROJECT", t["project_name"], "LOCATION", t["location"], "FILM / RAD #", t["radiograph_number"]),
        ("PROCEDURE / CODE", t["test_procedure_standard"], "ACCEPTANCE", t["acceptance_criteria"], "CONCLUSION", t["conclusion"]),
    ]
    for l1, v1, l2, v2, l3, v3 in meta_rows:
        pdf.set_xy(36, y)
        for lbl, val, w in ((l1, v1, 200), (l2, v2, 190), (l3, v3, 150)):
            pdf.rect(pdf.get_x(), y, w, 24)
            rx = pdf.get_x()
            pdf.set_font("Helvetica", "B", 6.5)
            pdf.set_xy(rx + 3, y + 2)
            pdf.cell(w - 6, 8, lbl)
            pdf.set_font("Helvetica", "", 8.5)
            pdf.set_xy(rx + 3, y + 11)
            pdf.cell(w - 6, 11, _safe(val))
            pdf.set_xy(rx + w, y)
        y += 24

    # Technical parameter block (includes Ug & 2.0-4.0 film density range)
    y += 4
    tech = [
        ("Sample Description", t["sample_description"], "Radiographic Method", t["radiographic_method"]),
        ("Equipment Used", t["equipment_used"], "Film Type", t["film_type"]),
        ("Exposure Parameters", t["exposure_parameters"], "IQI / Penetrameter", t["image_quality_indicator"]),
        ("Geom. Unsharpness Ug", spec.ug_value, "Film Density Range", spec.density_range),
    ]
    for l1, v1, l2, v2 in tech:
        pdf.set_xy(36, y)
        pdf.set_font("Helvetica", "B", 7.3)
        pdf.cell(100, 14.5, f" {l1}:", border=1)
        pdf.set_font("Helvetica", "", 7.8)
        pdf.cell(190, 14.5, _safe(f" {v1}"), border=1)
        pdf.set_font("Helvetica", "B", 7.3)
        pdf.cell(100, 14.5, f" {l2}:", border=1)
        pdf.set_font("Helvetica", "", 7.8)
        pdf.cell(150, 14.5, _safe(f" {v2}"), border=1)
        y += 14.5

    # 8-diagram Technique Sketches (A-H)
    y += 4
    pdf.rect(36, y, 540, 80)
    _draw_technique_sketches(pdf, 42, y + 1)
    y += 83

    # Source checkboxes + Densitometer calibration due date (distractor!)
    ir_chk = "X" if "Ir-192" in t["radiographic_method"] else " "
    co_chk = "X" if "Co-60" in t["radiographic_method"] else " "
    xr_chk = "X" if "X-Ray" in t["radiographic_method"] else " "
    pdf.set_xy(36, y)
    pdf.set_font("Helvetica", "B", 7.8)
    pdf.cell(260, 16, f" SOURCE:  [{ir_chk}] Ir-192   [{co_chk}] Co-60   [{xr_chk}] X-Ray", border=1)
    pdf.set_font("Helvetica", "", 7.8)
    pdf.cell(145, 16, f" Densitometer S/N: {spec.densitometer_serial}", border=1)
    pdf.cell(135, 16, f" Cal Due: {spec.densitometer_cal_due}", border=1)
    y += 19

    # Defect legend
    pdf.set_font("Helvetica", "", 6.8)
    pdf.set_xy(36, y)
    pdf.cell(540, 10, "LEGEND: C-Crack  SL-Slag Inclusion  P-Porosity  IP-Incomplete Penetration  IF-Lack of Fusion  IU-Internal Undercut  LI-Linear Indication")
    y += 12

    # Weld table with multi-view sub-rows (T-2, 2-3, 3-T)
    headers = [
        ("Item / Weld ID", 62),
        ("Description", 150),
        ("View", 42),
        ("Dens.", 42),
        ("Pass / Fail", 54),
        ("Discontinuity", 98),
        ("Location", 92),
    ]
    pdf.set_fill_color(232, 236, 242)
    pdf.set_font("Helvetica", "B", 7.8)
    pdf.set_xy(36, y)
    for h_txt, cw in headers:
        pdf.cell(cw, 16, h_txt, border=1, align="C", fill=True)
    y += 16

    total_sub = sum(len(r.sub_views) for r in spec.rows)
    row_h = min(14.0, max(10.5, 322.0 / max(1, total_sub)))
    pdf.set_font("Helvetica", "", 7.4)
    for r in spec.rows:
        for sv_i, sv in enumerate(r.sub_views):
            pdf.set_xy(36, y)
            pdf.set_font("Helvetica", "B" if sv_i == 0 else "", 7.4)
            pdf.cell(62, row_h, r.item_id if sv_i == 0 else "", border=1, align="C")
            pdf.set_font("Helvetica", "", 7.3)
            pdf.cell(150, row_h, _safe(f" {r.item_description}") if sv_i == 0 else "   (cont. exposure view)", border=1)
            pdf.cell(42, row_h, sv.view_tag, border=1, align="C")
            pdf.cell(42, row_h, f"{sv.density:.2f}", border=1, align="C")
            pdf.cell(54, row_h, "Accept" if sv.pass_fail == "Pass" else "Reject", border=1, align="C")
            pdf.cell(98, row_h, _safe(sv.discontinuity), border=1, align="C")
            pdf.cell(92, row_h, _safe(sv.disc_location), border=1, align="C")
            y += row_h

    # Blank filler rows up to signoff box
    while y + 14.0 <= 682:
        pdf.set_xy(36, y)
        for _h, cw in headers:
            pdf.cell(cw, 14.0, "", border=1)
        y += 14.0

    # Inspector signoff
    y = 690
    pdf.rect(36, y, 540, 56)
    pdf.set_font("Helvetica", "B", 8.5)
    pdf.set_xy(44, y + 8)
    pdf.cell(260, 13, _safe(f"Certified Inspector: {t['inspector_name']}"))
    pdf.set_xy(320, y + 8)
    pdf.cell(248, 13, _safe(f"Cert #: {t['inspector_certification_number']}"), align="R")
    pdf.set_font("Helvetica", "", 8.5)
    pdf.set_xy(44, y + 28)
    pdf.cell(260, 13, _safe(f"Overall Conclusion: {t['conclusion']}"))
    pdf.set_xy(320, y + 28)
    pdf.cell(248, 13, f"Report Date: {rep_disp}", align="R")

    pdf.output(str(out_pdf))


def _render_numbered_proc_in_code(spec: RtSpec, out_pdf: Path) -> None:
    """NDE lab form using IN CODE [Y | N] checkmarks and numbered procedure rows."""
    t = spec.truth
    rep_disp = _format_date(date.fromisoformat(t["report_date"]), spec.date_style)

    pdf = FPDF(unit="pt", format="letter")
    pdf.set_auto_page_break(False)
    pdf.add_page()
    pdf.set_text_color(18, 22, 28)
    pdf.set_draw_color(40, 44, 52)

    pdf.set_font("Helvetica", "B", 13)
    pdf.set_xy(36, 26)
    pdf.cell(540, 16, _safe(f"{spec.nde_company.upper()} - RADIOGRAPHIC TEST REPORT"), align="C")

    y = 48
    top_rows = [
        (f"DATE: {rep_disp}", f"CLIENT: {t['client_name']}"),
        (f"REPORT NO: {t['report_number']}   FILM #: {t['radiograph_number']}", f"PROJECT / SITE: {t['project_name']} ({t['location']})"),
        (f"PROCEDURE: {t['test_procedure_standard']}", f"ACCEPTANCE CRITERIA: {t['acceptance_criteria']}"),
        (f"SAMPLE: {t['sample_description']}", f"METHOD: {t['radiographic_method']}  |  FILM: {t['film_type']}"),
        (f"EQUIPMENT: {t['equipment_used']}", f"EXPOSURE: {t['exposure_parameters']}  |  IQI: {t['image_quality_indicator']}"),
    ]
    pdf.set_font("Helvetica", "", 8)
    for left_t, right_t in top_rows:
        pdf.set_xy(36, y)
        pdf.cell(270, 16, _safe(f" {left_t}"), border=1)
        pdf.cell(270, 16, _safe(f" {right_t}"), border=1)
        y += 16

    # Procedure summary mini-table (includes Ug & 2.0-4.0 density range)
    y += 6
    pdf.set_fill_color(235, 238, 244)
    pdf.set_font("Helvetica", "B", 7.2)
    pdf.set_xy(36, y)
    for lbl, cw in (("Proc #", 34), ("Mat/Dia", 62), ("Wall", 42), ("Film", 56), ("Ug", 92), ("Density Range", 76), ("IQI", 98), ("Densitometer", 80)):
        pdf.cell(cw, 15, lbl, border=1, align="C", fill=True)
    y += 15
    pdf.set_font("Helvetica", "", 7)
    pdf.set_xy(36, y)
    pdf.cell(34, 15, "7", border=1, align="C")
    pdf.cell(62, 15, f"{spec.material_short} {spec.pipe_dia}", border=1, align="C")
    pdf.cell(42, 15, spec.wall_thick, border=1, align="C")
    pdf.cell(56, 15, t["film_type"], border=1, align="C")
    pdf.cell(92, 15, spec.ug_value, border=1, align="C")
    pdf.cell(76, 15, spec.density_range, border=1, align="C")
    pdf.cell(98, 15, _safe(t["image_quality_indicator"]), border=1, align="C")
    pdf.cell(80, 15, f"{spec.densitometer_serial}", border=1, align="C")
    y += 20

    # Weld inspection table with multi-view sub-rows & IN CODE [Y | N] columns!
    pdf.set_font("Helvetica", "B", 7.6)
    pdf.set_xy(36, y)
    pdf.cell(56, 22, "ITEM ID", border=1, align="C", fill=True)
    pdf.cell(138, 22, "ITEM DESCRIPTION", border=1, align="C", fill=True)
    pdf.cell(38, 22, "VIEW", border=1, align="C", fill=True)
    pdf.cell(36, 22, "DENS.", border=1, align="C", fill=True)
    pdf.cell(44, 11, "IN CODE", border=1, align="C", fill=True)
    pdf.cell(98, 22, "DISCONTINUITY", border=1, align="C", fill=True)
    pdf.cell(94, 22, "DISC. LOCATION", border=1, align="C", fill=True)
    pdf.cell(36, 22, "PROC", border=1, align="C", fill=True)
    pdf.set_xy(304, y + 11)
    pdf.cell(22, 11, "Y", border=1, align="C", fill=True)
    pdf.cell(22, 11, "N", border=1, align="C", fill=True)
    y += 22

    total_sub = sum(len(r.sub_views) for r in spec.rows)
    row_h = min(15.5, max(11.0, 400.0 / max(1, total_sub)))
    for r in spec.rows:
        for sv_i, sv in enumerate(r.sub_views):
            pdf.set_xy(36, y)
            if sv_i == 0:
                pdf.set_text_color(150, 24, 34)
                pdf.set_font("Helvetica", "B", 8)
                pdf.cell(56, row_h, r.item_id, border=1, align="C")
            else:
                pdf.set_text_color(100, 106, 116)
                pdf.set_font("Helvetica", "", 7.2)
                pdf.cell(56, row_h, "", border=1, align="C")
            pdf.set_text_color(18, 22, 28)
            pdf.set_font("Helvetica", "", 7.3)
            pdf.cell(138, row_h, _safe(f" {r.item_description}") if sv_i == 0 else "   (sub-view)", border=1)
            pdf.cell(38, row_h, sv.view_tag, border=1, align="C")
            pdf.cell(36, row_h, f"{sv.density:.2f}", border=1, align="C")
            pdf.cell(22, row_h, "X" if sv.pass_fail == "Pass" else "", border=1, align="C")
            pdf.cell(22, row_h, "X" if sv.pass_fail == "Fail" else "", border=1, align="C")
            pdf.cell(98, row_h, _safe(sv.discontinuity), border=1, align="C")
            pdf.cell(94, row_h, _safe(sv.disc_location), border=1, align="C")
            pdf.cell(36, row_h, "7" if sv_i == 0 else "", border=1, align="C")
            y += row_h

    while y + 15.0 <= 638:
        pdf.set_xy(36, y)
        for cw in (56, 138, 38, 36, 22, 22, 98, 94, 36):
            pdf.cell(cw, 15.0, "", border=1)
        y += 15.0

    y += 12
    pdf.set_font("Helvetica", "", 7)
    pdf.set_xy(36, y)
    pdf.multi_cell(
        540, 10,
        "EVALUATION KEY: 1-Inadequate Penetration  3-Lack of Fusion  4-Slag Inclusion  5-Internal Undercut  "
        "8-Porosity  12-Crack  13-Linear Indication.  IN CODE Y = Pass / Accept, N = Fail / Reject.",
    )

    y = 684
    pdf.rect(36, y, 540, 56)
    pdf.set_font("Helvetica", "B", 8.5)
    pdf.set_xy(44, y + 8)
    pdf.cell(260, 14, _safe(f"LEVEL II/III INSPECTOR: {t['inspector_name']} ({t['inspector_certification_number']})"))
    pdf.set_xy(320, y + 8)
    pdf.cell(248, 14, _safe(f"SUMMARY CONCLUSION: {t['conclusion']}"), align="R")
    pdf.set_font("Helvetica", "", 8)
    pdf.set_xy(44, y + 30)
    pdf.cell(520, 12, "Synthetic NDE RT report generated for WeldPoint AI extraction benchmarking.")

    pdf.output(str(out_pdf))


def _render_landscape_digital(spec: RtSpec, out_pdf: Path) -> None:
    """Landscape digital NDE RT report with QR badge and vertical right-hand technique sidebar."""
    t = spec.truth
    rep_disp = _format_date(date.fromisoformat(t["report_date"]), spec.date_style)

    pdf = FPDF(unit="pt", format=(792, 612))
    pdf.set_auto_page_break(False)
    pdf.add_page()
    pdf.set_text_color(20, 24, 32)
    pdf.set_draw_color(120, 128, 140)

    _draw_qr_placeholder(pdf, 24, 20, 52, spec.seed)
    pdf.set_font("Helvetica", "B", 18)
    pdf.set_xy(84, 22)
    pdf.cell(120, 20, "RT REPORT")
    pdf.set_font("Helvetica", "", 9)
    pdf.set_xy(84, 44)
    pdf.cell(130, 12, rep_disp)
    pdf.set_xy(84, 57)
    pdf.cell(150, 12, _safe(f"Report #: {t['report_number']}"))

    pdf.set_font("Helvetica", "", 8.5)
    pdf.set_xy(230, 22)
    pdf.cell(290, 12, _safe(f"CLIENT: {t['client_name']}   |   PROJECT: {t['project_name']}"))
    pdf.set_xy(230, 35)
    pdf.cell(290, 12, _safe(f"LOCATION: {t['location']}   |   SAMPLE: {t['sample_description']}"))
    pdf.set_xy(230, 48)
    pdf.cell(290, 12, _safe(f"PROCEDURE: {t['test_procedure_standard']}   |   ACCEPTANCE: {t['acceptance_criteria']}"))
    pdf.set_xy(230, 61)
    pdf.cell(290, 12, _safe(f"CONCLUSION: {t['conclusion']}   |   FILM / RAD #: {t['radiograph_number']}"))

    # Left weld table (x=24..568), right sidebar (x=576..768)
    y = 84
    pdf.set_fill_color(236, 239, 245)
    pdf.set_font("Helvetica", "B", 7.8)
    pdf.set_xy(24, y)
    cols = [
        ("Weld / Item ID", 62),
        ("Description", 142),
        ("View", 38),
        ("Dens.", 38),
        ("Pass/Fail", 48),
        ("Discontinuity", 104),
        ("Location in Weld", 112),
    ]
    for lbl, cw in cols:
        pdf.cell(cw, 17, lbl, border=1, align="C", fill=True)
    y += 17
    total_sub = sum(len(r.sub_views) for r in spec.rows)
    row_h = min(18.0, max(12.0, 408.0 / max(1, total_sub)))
    for r in spec.rows:
        for sv_i, sv in enumerate(r.sub_views):
            pdf.set_xy(24, y)
            pdf.set_font("Helvetica", "B" if sv_i == 0 else "", 7.8)
            pdf.cell(62, row_h, r.item_id if sv_i == 0 else "", border=1, align="C")
            pdf.set_font("Helvetica", "", 7.4)
            pdf.cell(142, row_h, _safe(f" {r.item_description}") if sv_i == 0 else "   (exposure view)", border=1)
            pdf.cell(38, row_h, sv.view_tag, border=1, align="C")
            pdf.cell(38, row_h, f"{sv.density:.2f}", border=1, align="C")
            if sv.pass_fail == "Fail":
                pdf.set_text_color(185, 24, 34)
                pdf.set_font("Helvetica", "B", 7.8)
            pdf.cell(48, row_h, sv.pass_fail, border=1, align="C")
            pdf.set_text_color(20, 24, 32)
            pdf.set_font("Helvetica", "", 7.4)
            pdf.cell(104, row_h, _safe(sv.discontinuity), border=1, align="C")
            pdf.cell(112, row_h, _safe(sv.disc_location), border=1, align="C")
            y += row_h

    # Right technique sidebar (includes Ug & 2.0-4.0 density range)
    sy = 84
    sidebar_items = [
        ("NDE COMPANY", spec.nde_company),
        ("RADIOGRAPHIC METHOD", t["radiographic_method"]),
        ("EQUIPMENT USED", t["equipment_used"]),
        ("FILM / DETECTOR", t["film_type"]),
        ("EXPOSURE PARAMETERS", t["exposure_parameters"]),
        ("GEOM. UNSHARPNESS (Ug)", spec.ug_value),
        ("FILM DENSITY RANGE", spec.density_range),
        ("IMAGE QUALITY INDICATOR", t["image_quality_indicator"]),
        ("ACCEPTANCE CRITERIA", t["acceptance_criteria"]),
        ("DENSITOMETER S/N & CAL DUE", f"{spec.densitometer_serial}  (Due {spec.densitometer_cal_due})"),
    ]
    for lbl, val in sidebar_items:
        pdf.rect(576, sy, 192, 42)
        pdf.set_font("Helvetica", "B", 6.5)
        pdf.set_xy(580, sy + 2)
        pdf.cell(184, 9, lbl)
        pdf.set_font("Helvetica", "", 7.3)
        pdf.set_xy(580, sy + 12)
        pdf.multi_cell(184, 9.5, _safe(val))
        sy += 42

    # Footer technician bar
    pdf.rect(24, 520, 744, 62)
    pdf.set_font("Helvetica", "B", 9)
    pdf.set_xy(34, 530)
    pdf.cell(340, 14, _safe(f"Inspector: {t['inspector_name']}  |  Cert #: {t['inspector_certification_number']}"))
    pdf.set_xy(420, 530)
    pdf.cell(336, 14, _safe(f"Overall Conclusion: {t['conclusion']}"), align="R")
    pdf.set_font("Helvetica", "", 8)
    pdf.set_xy(34, 552)
    pdf.cell(720, 12, _safe(f"Report Date: {rep_disp}  |  Synthetic WeldPoint RT-Extract benchmark specimen."))

    pdf.output(str(out_pdf))


RENDERERS = {
    "matrix_sketch_form": _render_matrix_sketch_form,
    "numbered_proc_in_code": _render_numbered_proc_in_code,
    "landscape_digital": _render_landscape_digital,
}


def generate_rt_document(
    seed: str,
    out_dir: Path | str,
    *,
    level: int | str = 0,
    template: str | None = None,
    num_items: int | None = None,
    save_png: bool = True,
    bilevel_fax: bool = False,
    camera_photo: bool = False,
    qc_annotations: bool = False,
    multi_gen_copy: bool = False,
    misoriented_scan: str | None = None,
) -> dict[str, Any]:
    lvl = parse_level(level)
    level_name = LEVEL_NAMES[lvl]
    out_root = Path(out_dir)
    out_root.mkdir(parents=True, exist_ok=True)

    spec = synthesize_rt(seed, template=template, num_items=num_items)
    safe_seed = "".join(c if c.isalnum() or c in "-_" else "_" for c in seed)
    clean_pdf = out_root / f"{safe_seed}_L0_clean.pdf"
    RENDERERS[spec.template](spec, clean_pdf)

    final_pdf = out_root / f"{safe_seed}_L{lvl}_{level_name}.pdf"
    png_dir = out_root / "png" if save_png else None
    deg = degrade_pdf(
        clean_pdf,
        final_pdf,
        seed=seed,
        level=lvl,
        png_dir=png_dir,
        bilevel_fax=bilevel_fax,
        camera_photo=camera_photo,
        qc_annotations=qc_annotations,
        multi_gen_copy=multi_gen_copy,
        misoriented_scan=misoriented_scan,
    )
    if (lvl > 0 or deg.applied_artifacts) and clean_pdf.exists():
        clean_pdf.unlink()

    truth_path = out_root / f"{safe_seed}_L{lvl}_{level_name}.truth.json"
    truth_path.write_text(json.dumps(spec.truth, indent=2) + "\n", encoding="utf-8")

    meta = {
        "schema_id": "weldpoint.rt.v1",
        "track": "rt-extract",
        "seed": seed,
        "template": spec.template,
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


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--seed", required=True, help="Deterministic seed (e.g. practice-rt-0001)")
    p.add_argument("--out-dir", type=Path, required=True, help="Output directory")
    p.add_argument("--level", default="0", help="0/digital-clean, 1/raster-clean, 2/scan-light, 3/scan-bad")
    p.add_argument("--template", default=None, choices=TEMPLATES)
    p.add_argument("--num-items", type=int, default=None, help="Override items_inspected row count (1..8)")
    p.add_argument("--no-png", action="store_true")
    add_empirical_degrade_cli_args(p)
    args = p.parse_args()
    meta = generate_rt_document(
        args.seed,
        args.out_dir,
        level=args.level,
        template=args.template,
        num_items=args.num_items,
        save_png=not args.no_png,
        bilevel_fax=args.bilevel_fax,
        camera_photo=args.camera_photo,
        qc_annotations=args.qc_annotations,
        multi_gen_copy=args.multi_gen_copy,
        misoriented_scan=args.misoriented_scan,
    )
    print(json.dumps({"pdf": meta["pdf_path"], "truth": meta["truth_path"], "template": meta["template"]}))


if __name__ == "__main__":
    main()
