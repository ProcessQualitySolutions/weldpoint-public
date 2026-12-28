"""Seed-derived synthetic Liquid Penetrant (PT) & Magnetic Particle (MT) Report generator.

Generates deterministic, domain-valid PT and MT examination reports matching
``generators/schemas/pt_mt.schema.json`` across 3 realistic templates
(``pt_consumables``, ``mt_yoke_matrix``, ``field_sketch_photo``) and all output
quality levels via ``generators/degrade.py``.

Usage:
    python -m generators.pt_mt --seed practice-pt-0001 --level scan-light --out-dir tmp/pt_demo
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import date, timedelta
import hashlib
import inspect
import io
import json
from pathlib import Path
import random
from typing import Any

from fpdf import FPDF
from PIL import Image, ImageDraw

from generators.degrade import LEVEL_NAMES, degrade_pdf, parse_level

TEMPLATES = ("pt_consumables", "mt_yoke_matrix", "field_sketch_photo")

NDE_COMPANIES = [
    ("Cimarron Surface NDE Services LLC", "Tulsa, OK"),
    ("Brazos Nondestructive Testing Inc.", "Pasadena, TX"),
    ("Great Lakes Integrity Inspection Co.", "Toledo, OH"),
    ("Bluewater Quality Assurance Group", "Lake Charles, LA"),
    ("Summit Industrial NDE Partners", "Pittsburgh, PA"),
]

CLIENTS = [
    ("Heartland Refining Co.", "FCCU Piping Turnaround", "Lima, OH"),
    ("Bayou Process Energy LLC", "Crude Unit Nozzle Repairs", "Lake Charles, LA"),
    ("Midwest Power & Steam Corp.", "Turbine Extraction Piping", "Joliet, IL"),
    ("Cascade Chemical Partners", "Amine Absorber Tie-Ins", "Anacortes, WA"),
    ("Red River Pipeline Operators", "Metering Skid Fabrication", "Shreveport, LA"),
]

INSPECTORS = [
    ("Elena Morales", "ASNT-II-PTMT-44821"),
    ("Trevor Alston", "ASNT-II-PTMT-63219"),
    ("Nadia Haddad", "ASNT-II-PTMT-38705"),
    ("Brian O'Sullivan", "ASNT-II-PTMT-72910"),
    ("Daniel Kowalski", "ASNT-II-PTMT-55104"),
    ("Priya Subramanian", "ASNT-II-PTMT-60832"),
]

CUSTOMER_REPS = [
    "Walter Jennings",
    "Sandra Kowalczyk",
    "Robert Holloway",
    "Laura Callahan",
    "Thomas Takahashi",
]

PT_BRANDS = [
    ("Magnaflux SKC-S", "Magnaflux SKL-SP2", "N/A", "Magnaflux SKD-S2", "Visible", "Solvent Removable"),
    ("Sherwin DR-60", "Sherwin DP-51", "N/A", "Sherwin D-100", "Visible", "Solvent Removable"),
    ("Magnaflux SKC-S", "Magnaflux ZL-60D", "N/A", "Magnaflux ZP-9F", "Fluorescent", "Water Washable"),
    ("Met-L-Chek E-59", "Met-L-Chek VP-30", "N/A", "Met-L-Chek D-70", "Visible", "Solvent Removable"),
]

MT_SETUPS = [
    # (media, contrast, equip, method, current, yoke_model, lift_lb)
    ("Wet", "Visible", "Yoke", "Continuous", "AC", "Parker B-300S Contour Probe", "10 lb AC Verified"),
    ("Dry", "Visible", "Yoke", "Continuous", "AC", "Magnaflux Y-7 AC/DC Yoke", "10 lb AC Verified"),
    ("Wet", "Fluorescent", "Yoke", "Continuous", "AC", "Magnaflux Y-8 Articulating Yoke", "10 lb AC Verified"),
    ("Dry", "Visible", "Yoke", "Continuous", "HWDC", "Parker DA-400S Dual Yoke", "40 lb DC Verified"),
]

PIPE_SIZES = [
    '2" SCH 80',
    '3" SCH 40',
    '4" SCH 40',
    '6" SCH 80',
    '8" SCH 40',
    '10" STD',
]

INDICATIONS_PT = [
    "Linear crack indication 3/16 in at toe",
    "Rounded porosity cluster (4 indications)",
    "Linear crater crack 1/4 in at stop",
]

INDICATIONS_MT = [
    "Linear toe crack 5/16 in",
    "Surface undercut / linear seam 3/8 in",
    "Transverse weld crack 1/4 in",
]

DATE_FORMATS = ("iso", "us_slash", "dd_mon_yyyy")


def _validate_seed(seed: str) -> str:
    if not isinstance(seed, str) or not seed.strip():
        raise ValueError("seed must be a non-empty string")
    return seed


def _rng_for_seed(seed: str) -> random.Random:
    digest = hashlib.sha256(f"weldpoint.pt_mt.v1|{seed}".encode("utf-8")).digest()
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
class PtConsumableStage:
    stage: str
    brand_product: str
    batch_number: str
    dwell_time: str
    temp_f: str


@dataclass
class PtMtWeldRow:
    drawing_number: str
    weld_id: str
    size_schedule: str
    welder_id: str
    pass_fail: str
    indication_remarks: str


@dataclass
class PtMtSpec:
    seed: str
    template: str
    date_style: str
    nde_company: str
    nde_city: str
    customer_rep: str
    light_meter_cal_due: str
    surface_prep: str
    # PT specific
    pt_type: str  # Visible / Fluorescent
    pt_removal: str  # Solvent Removable / Water Washable
    pt_stages: list[PtConsumableStage]
    # MT specific
    mt_media: str
    mt_contrast: str
    mt_equipment: str
    mt_method: str
    mt_current: str
    yoke_model_sn: str
    yoke_lift_check: str
    gauss_meter_sn: str
    demag_applied: str
    # Field sketch vs photo mode for field_sketch_photo
    field_visual_mode: str  # "sketch" or "photo"
    rows: list[PtMtWeldRow]
    truth: dict[str, Any]


def synthesize_pt_mt(
    seed: str,
    *,
    template: str | None = None,
    method: str | None = None,
    num_items: int | None = None,
) -> PtMtSpec:
    """Deterministically synthesize a domain-valid PT or MT report and truth."""
    _validate_seed(seed)
    rng = _rng_for_seed(seed)

    if method is not None and method not in ("PT", "MT"):
        raise ValueError(f"Unknown method {method!r}; expected 'PT' or 'MT'")
    if template is not None and template not in TEMPLATES:
        raise ValueError(f"Unknown template {template!r}; expected one of {TEMPLATES}")

    if template is None:
        if method == "PT":
            chosen_template = rng.choice(("pt_consumables", "field_sketch_photo"))
        elif method == "MT":
            chosen_template = rng.choice(("mt_yoke_matrix", "field_sketch_photo"))
        else:
            chosen_template = rng.choice(TEMPLATES)
    else:
        chosen_template = template

    if chosen_template == "pt_consumables":
        chosen_method = "PT"
    elif chosen_template == "mt_yoke_matrix":
        chosen_method = "MT"
    else:
        chosen_method = method if method is not None else rng.choice(("PT", "MT"))

    nde_co, nde_city = rng.choice(NDE_COMPANIES)
    client_name, project_name, location = rng.choice(CLIENTS)
    insp_name, insp_cert = rng.choice(INSPECTORS)
    cust_rep = rng.choice(CUSTOMER_REPS)

    rep_day = date(2024, 2, 10) + timedelta(days=rng.randint(0, 900))
    cal_due = rep_day + timedelta(days=rng.randint(28, 170))
    date_style = rng.choice(DATE_FORMATS)

    surf_temp = rng.randint(58, 108)
    light_fc = rng.randint(108, 165)
    lm_serial = f"LM-{rng.randint(10000, 99999)}"
    surf_prep = rng.choice(["Wire Brushed", "Solvent Cleaned", "Ground Smooth"])

    # PT data
    cln, pen, emul, dev, pt_type, pt_rem = rng.choice(PT_BRANDS)
    b_cln = f"B{rng.randint(10000, 99999)}"
    b_pen = f"B{rng.randint(10000, 99999)}"
    b_dev = f"B{rng.randint(10000, 99999)}"
    pen_dwell = f"{rng.choice([10, 12, 15])} min"
    dev_dwell = f"{rng.choice([10, 15, 20])} min"
    pt_stages = [
        PtConsumableStage("Cleaner", cln, b_cln, "2 min dry", f"{surf_temp} F"),
        PtConsumableStage("Penetrant", pen, b_pen, pen_dwell, f"{surf_temp} F"),
        PtConsumableStage("Emulsifier", emul, "N/A", "N/A", "N/A"),
        PtConsumableStage("Developer", dev, b_dev, dev_dwell, f"{surf_temp} F"),
    ]

    # MT data
    mt_media, mt_contrast, mt_equip, mt_method, mt_curr, yoke_mod, yoke_lift = rng.choice(MT_SETUPS)
    yoke_sn = f"YK-{rng.randint(1000, 9999)}"
    gauss_sn = f"GM-{rng.randint(1000, 9999)}"
    demag = "Yes (< 3 Gauss)" if mt_curr != "AC" else "N/A (AC)"

    if chosen_method == "PT":
        report_num = f"PT-{rep_day.strftime('%y')}-{rng.randint(10000, 99999)}"
        proc_std = "NDE-PT-06 Rev. 11 / ASME Sec. V Art. 6"
        acc_crit = "ASME B31.3 / ASME Sec. VIII Div. 1 App. 8"
        tech_summary = f"{pt_type} {pt_rem}"
        cons_summary = f"Cleaner {cln} ({b_cln}), Penetrant {pen} ({b_pen}, {pen_dwell}), Developer {dev} ({b_dev}, {dev_dwell})"
    else:
        report_num = f"MT-{rep_day.strftime('%y')}-{rng.randint(10000, 99999)}"
        proc_std = "NDE-MT-07 Rev. 8 / ASME Sec. V Art. 7"
        acc_crit = "ASME B31.3 / AWS D1.1 Sec. 6"
        tech_summary = f"{mt_media} {mt_contrast} {mt_curr} {mt_equip} {mt_method}"
        cons_summary = f"{yoke_mod} S/N {yoke_sn} ({yoke_lift}), Gauss Meter S/N {gauss_sn}, Demag: {demag}"

    n_rows = rng.randint(4, 7) if num_items is None else max(1, min(10, int(num_items)))
    dwg_base = f"ISO-{rng.randint(100, 999)}-{rng.randint(1, 9):02d}"
    weld_base = rng.randint(100, 600)
    rows: list[PtMtWeldRow] = []
    welds_truth: list[dict[str, str]] = []
    any_fail = False

    for i in range(n_rows):
        wid = f"W{weld_base + i:03d}"
        sz = rng.choice(PIPE_SIZES)
        welder = f"{rng.choice(['JM', 'KT', 'DH', 'RP', 'AL'])}{rng.randint(10, 99)}"
        is_fail = (i == n_rows - 1 and rng.random() < 0.50) or (rng.random() < 0.12)
        if is_fail:
            any_fail = True
            pf = "Fail"
            rem = rng.choice(INDICATIONS_PT if chosen_method == "PT" else INDICATIONS_MT)
        else:
            pf = "Pass"
            rem = "None"
        rows.append(PtMtWeldRow(
            drawing_number=dwg_base,
            weld_id=wid,
            size_schedule=sz,
            welder_id=welder,
            pass_fail=pf,
            indication_remarks=rem,
        ))
        welds_truth.append({
            "drawing_number": dwg_base,
            "weld_id": wid,
            "size_schedule": sz,
            "welder_id": welder,
            "pass_fail": pf,
            "indication_remarks": rem,
        })

    conclusion = "Reject - Repair Required" if any_fail else "Accept"
    field_visual_mode = rng.choice(("sketch", "photo"))

    truth = {
        "report_number": report_num,
        "report_date": rep_day.isoformat(),
        "nde_method": chosen_method,
        "technique_summary": tech_summary,
        "client_name": client_name,
        "project_name": project_name,
        "location": location,
        "inspector_name": insp_name,
        "inspector_certification_number": insp_cert,
        "test_procedure_standard": proc_std,
        "acceptance_criteria": acc_crit,
        "surface_temperature_f": surf_temp,
        "light_intensity_fc": light_fc,
        "light_meter_serial": lm_serial,
        "consumables_or_equipment": cons_summary,
        "welds_inspected": welds_truth,
        "conclusion": conclusion,
    }

    return PtMtSpec(
        seed=seed,
        template=chosen_template,
        date_style=date_style,
        nde_company=nde_co,
        nde_city=nde_city,
        customer_rep=cust_rep,
        light_meter_cal_due=_format_date(cal_due, date_style),
        surface_prep=surf_prep,
        pt_type=pt_type,
        pt_removal=pt_rem,
        pt_stages=pt_stages,
        mt_media=mt_media,
        mt_contrast=mt_contrast,
        mt_equipment=mt_equip,
        mt_method=mt_method,
        mt_current=mt_curr,
        yoke_model_sn=f"{yoke_mod} S/N {yoke_sn}",
        yoke_lift_check=yoke_lift,
        gauss_meter_sn=gauss_sn,
        demag_applied=demag,
        field_visual_mode=field_visual_mode,
        rows=rows,
        truth=truth,
    )


generate_pt_mt_record = synthesize_pt_mt


def _chk(cond: bool) -> str:
    return "[X]" if cond else "[ ]"


def _draw_pipe_spool_sketch(pdf: FPDF, x: float, y: float, w: float, h: float, weld_ids: list[str]) -> None:
    """Draw a procedural vector pipe-spool isometric sketch with labeled weld callouts."""
    pdf.set_draw_color(40, 48, 60)
    pdf.set_line_width(1.6)
    # Main run -> elbow -> vertical riser -> branch tee
    p1 = (x + 56, y + h - 42)
    p2 = (x + 195, y + h - 42)
    p3 = (x + 245, y + h - 92)
    p4 = (x + 245, y + 34)
    p5 = (x + 390, y + 34)
    p6 = (x + 470, y + 74)

    for a, b in ((p1, p2), (p2, p3), (p3, p4), (p4, p5), (p5, p6)):
        pdf.line(a[0], a[1], b[0], b[1])

    # Flanges at endpoints
    pdf.set_line_width(1.4)
    pdf.line(p1[0], p1[1] - 12, p1[0], p1[1] + 12)
    pdf.line(p1[0] - 4, p1[1] - 12, p1[0] - 4, p1[1] + 12)
    pdf.line(p6[0], p6[1] - 11, p6[0], p6[1] + 11)
    pdf.line(p6[0] + 4, p6[1] - 11, p6[0] + 4, p6[1] + 11)

    # Weld tick marks & circled callout bubbles
    weld_pts = [
        (x + 92, y + h - 42),
        (x + 160, y + h - 42),
        (x + 245, y + h - 68),
        (x + 245, y + 60),
        (x + 320, y + 34),
        (x + 428, y + 53),
    ]
    pdf.set_line_width(0.8)
    pdf.set_font("Helvetica", "B", 7.5)
    for idx, wid in enumerate(weld_ids[:6]):
        wx, wy = weld_pts[idx]
        pdf.set_fill_color(175, 28, 36)
        pdf.ellipse(wx - 2.5, wy - 2.5, 5, 5, style="F")
        lx = wx + (18 if idx % 2 == 0 else -34)
        ly = wy - 22 if idx % 2 == 0 else wy + 18
        pdf.set_draw_color(150, 30, 40)
        pdf.line(wx, wy, lx, ly)
        pdf.set_fill_color(255, 255, 255)
        pdf.rect(lx - 16, ly - 7, 36, 13, style="DF")
        pdf.set_text_color(150, 24, 34)
        pdf.set_xy(lx - 16, ly - 6)
        pdf.cell(36, 11, wid, align="C")

    pdf.set_text_color(20, 24, 30)
    pdf.set_draw_color(45, 52, 62)
    pdf.set_line_width(0.5)
    pdf.set_font("Helvetica", "", 7)
    pdf.set_xy(x + 10, y + 6)
    pdf.cell(180, 10, "FLOW --->   NORTH ^   (NOT TO SCALE)")


def _make_synthetic_weld_photo(seed_str: str, method: str, weld_id: str, passed: bool) -> io.BytesIO:
    """Create a procedural color weld-inspection frame thumbnail via Pillow."""
    rng = _rng_for_seed(f"photo|{seed_str}|{weld_id}")
    w, h = 240, 140
    img = Image.new("RGB", (w, h), (76, 82, 88))
    draw = ImageDraw.Draw(img)

    # Metallic pipe shading bands
    for row in range(h):
        shade = int(105 + 48 * (1.0 - abs((row - h * 0.5) / (h * 0.5))) + rng.randint(-4, 4))
        c = max(40, min(210, shade))
        draw.line([(0, row), (w, row)], fill=(c, c + 2, c + 5))

    # White developer band (PT) or gray yoke contrast paint (MT) around weld seam
    cx = w // 2 + rng.randint(-8, 8)
    if method == "PT":
        draw.rectangle([cx - 34, 10, cx + 34, h - 10], fill=(236, 234, 228))
    else:
        draw.rectangle([cx - 36, 10, cx + 36, h - 10], fill=(208, 212, 216))

    # Weld ripple beads
    for ry in range(14, h - 14, 9):
        col = (182, 184, 186) if method == "PT" else (142, 146, 152)
        draw.arc([cx - 14, ry, cx + 14, ry + 12], start=200, end=340, fill=col, width=2)

    # If Fail, draw realistic red bleed-out (PT) or dark particle buildup (MT)
    if not passed:
        iy = rng.randint(40, h - 45)
        ind_col = (202, 26, 38) if method == "PT" else (32, 34, 38)
        draw.line([(cx - 4, iy), (cx + 12, iy + 8)], fill=ind_col, width=3)
        draw.ellipse([cx - 8, iy - 4, cx + 16, iy + 12], outline=(235, 195, 20), width=2)

    # Scale bar & photo stamp overlay
    draw.rectangle([8, h - 22, 110, h - 6], fill=(20, 24, 30))
    draw.text((12, h - 19), f"{method} {weld_id} {'ACC' if passed else 'REJ'}", fill=(245, 220, 90))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf


def _render_pt_consumables(spec: PtMtSpec, out_pdf: Path) -> None:
    """Dense boxed PT checkbox matrix + explicit 4-stage consumable table + multi-weld table."""
    t = spec.truth
    rep_disp = _format_date(date.fromisoformat(t["report_date"]), spec.date_style)

    pdf = FPDF(unit="pt", format="letter")
    pdf.set_auto_page_break(False)
    pdf.add_page()
    pdf.set_text_color(18, 22, 28)
    pdf.set_draw_color(42, 48, 56)

    pdf.set_font("Helvetica", "B", 13.5)
    pdf.set_xy(36, 22)
    pdf.cell(350, 17, "LIQUID PENETRANT (PT) EXAMINATION REPORT")
    pdf.set_font("Helvetica", "B", 9.5)
    pdf.set_xy(390, 22)
    pdf.cell(186, 12, _safe(spec.nde_company), align="R")
    pdf.set_font("Helvetica", "", 8)
    pdf.set_xy(390, 35)
    pdf.cell(186, 11, _safe(spec.nde_city), align="R")

    # Header metadata boxes
    y = 50
    meta = [
        ("CLIENT", t["client_name"], "REPORT NO.", t["report_number"], "DATE", rep_disp),
        ("PROJECT", t["project_name"], "LOCATION", t["location"], "CONCLUSION", t["conclusion"]),
        ("PROCEDURE / CODE", t["test_procedure_standard"], "ACCEPTANCE", t["acceptance_criteria"], "SURF TEMP", f"{t['surface_temperature_f']} deg F"),
    ]
    for l1, v1, l2, v2, l3, v3 in meta:
        rx = 36
        for lbl, val, cw in ((l1, v1, 210), (l2, v2, 195), (l3, v3, 135)):
            pdf.rect(rx, y, cw, 23)
            pdf.set_font("Helvetica", "B", 6.5)
            pdf.set_xy(rx + 3, y + 2)
            pdf.cell(cw - 6, 8, lbl)
            pdf.set_font("Helvetica", "", 8)
            pdf.set_xy(rx + 3, y + 11)
            pdf.cell(cw - 6, 10, _safe(val))
            rx += cw
        y += 23

    # Dense boxed checkbox matrix
    y += 6
    pdf.set_fill_color(235, 238, 244)
    pdf.set_font("Helvetica", "B", 7.8)
    pdf.set_xy(36, y)
    pdf.cell(540, 14, "  EXAMINATION TECHNIQUE & LIGHTING VERIFICATION", border=1, fill=True)
    y += 14
    pdf.set_font("Helvetica", "", 8)
    pdf.set_xy(36, y)
    pdf.cell(
        270, 17,
        f" TYPE:  {_chk(spec.pt_type == 'Visible')} Visible (Type II)    {_chk(spec.pt_type == 'Fluorescent')} Fluorescent (Type I)",
        border=1,
    )
    pdf.cell(
        270, 17,
        f" METHOD: {_chk(spec.pt_removal == 'Solvent Removable')} Solvent Rem.  {_chk(spec.pt_removal == 'Water Washable')} Water Wash.  [ ] Post-Emul.",
        border=1,
    )
    y += 17
    pdf.set_xy(36, y)
    pdf.cell(
        270, 17,
        f" PREP: {_chk(spec.surface_prep == 'Wire Brushed')} Wire Brush  {_chk(spec.surface_prep == 'Solvent Cleaned')} Solvent  {_chk(spec.surface_prep == 'Ground Smooth')} Ground",
        border=1,
    )
    pdf.cell(
        270, 17,
        f" LIGHT: {t['light_intensity_fc']} fc  |  Meter S/N: {t['light_meter_serial']} (Cal Due: {spec.light_meter_cal_due})",
        border=1,
    )
    y += 23

    # Explicit 4-stage consumable table
    pdf.set_font("Helvetica", "B", 8)
    pdf.set_xy(36, y)
    pdf.cell(540, 15, "  4-STAGE LIQUID PENETRANT CONSUMABLES (BRAND, BATCH #, DWELL TIME & TEMP)", border=1, fill=True)
    y += 15
    c_cols = [("Stage", 90), ("Brand / Product", 170), ("Batch #", 95), ("Dwell Time", 95), ("Temp", 90)]
    pdf.set_xy(36, y)
    for lbl, cw in c_cols:
        pdf.cell(cw, 15, lbl, border=1, align="C", fill=True)
    y += 15
    pdf.set_font("Helvetica", "", 8)
    for st in spec.pt_stages:
        pdf.set_xy(36, y)
        pdf.set_font("Helvetica", "B", 8)
        pdf.cell(90, 16, f" {st.stage}", border=1)
        pdf.set_font("Helvetica", "", 8)
        pdf.cell(170, 16, _safe(f" {st.brand_product}"), border=1)
        pdf.cell(95, 16, st.batch_number, border=1, align="C")
        pdf.cell(95, 16, st.dwell_time, border=1, align="C")
        pdf.cell(90, 16, st.temp_f, border=1, align="C")
        y += 16

    # Multi-weld table
    y += 12
    w_cols = [
        ("DWG #", 104),
        ("Weld #", 62),
        ("Size / Sch", 72),
        ("Welder #", 58),
        ("Accept / Reject", 78),
        ("Indication Remarks", 166),
    ]
    pdf.set_font("Helvetica", "B", 8)
    pdf.set_xy(36, y)
    for lbl, cw in w_cols:
        pdf.cell(cw, 17, lbl, border=1, align="C", fill=True)
    y += 17
    for r in spec.rows:
        pdf.set_xy(36, y)
        pdf.set_font("Helvetica", "", 8)
        pdf.cell(104, 18, r.drawing_number, border=1, align="C")
        pdf.set_font("Helvetica", "B", 8)
        pdf.cell(62, 18, r.weld_id, border=1, align="C")
        pdf.set_font("Helvetica", "", 8)
        pdf.cell(72, 18, r.size_schedule, border=1, align="C")
        pdf.cell(58, 18, r.welder_id, border=1, align="C")
        if r.pass_fail == "Fail":
            pdf.set_text_color(180, 24, 34)
            pdf.set_font("Helvetica", "B", 8)
        pdf.cell(78, 18, "Accept" if r.pass_fail == "Pass" else "Reject", border=1, align="C")
        pdf.set_text_color(18, 22, 28)
        pdf.set_font("Helvetica", "", 7.5)
        pdf.cell(166, 18, _safe(f" {r.indication_remarks}"), border=1)
        y += 18

    for _ in range(max(2, 9 - len(spec.rows))):
        pdf.set_xy(36, y)
        for _lbl, cw in w_cols:
            pdf.cell(cw, 17, "", border=1)
        y += 17

    # Bottom signatures
    sy = 686
    pdf.rect(36, sy, 270, 62)
    pdf.rect(306, sy, 270, 62)
    pdf.set_font("Helvetica", "B", 8.5)
    pdf.set_xy(44, sy + 8)
    pdf.cell(254, 13, _safe(f"Level II Inspector: {t['inspector_name']}"))
    pdf.set_font("Helvetica", "", 8)
    pdf.set_xy(44, sy + 24)
    pdf.cell(254, 12, _safe(f"Cert #: {t['inspector_certification_number']}"))
    pdf.set_xy(44, sy + 42)
    pdf.cell(254, 12, f"Date: {rep_disp}")

    pdf.set_font("Helvetica", "B", 8.5)
    pdf.set_xy(314, sy + 8)
    pdf.cell(254, 13, _safe(f"Client / Customer Rep: {spec.customer_rep}"))
    pdf.set_font("Helvetica", "", 8)
    pdf.set_xy(314, sy + 24)
    pdf.cell(254, 12, _safe(f"Overall Disposition: {t['conclusion']}"))
    pdf.set_xy(314, sy + 42)
    pdf.cell(254, 12, "Reviewed / Accepted: _______________________")

    pdf.output(str(out_pdf))


def _render_mt_yoke_matrix(spec: PtMtSpec, out_pdf: Path) -> None:
    """2D magnetization checkbox matrix + yoke lift/gauss check + multi-weld table + dual signatures."""
    t = spec.truth
    rep_disp = _format_date(date.fromisoformat(t["report_date"]), spec.date_style)

    pdf = FPDF(unit="pt", format="letter")
    pdf.set_auto_page_break(False)
    pdf.add_page()
    pdf.set_text_color(18, 22, 28)
    pdf.set_draw_color(40, 46, 56)

    pdf.set_font("Helvetica", "B", 13.5)
    pdf.set_xy(36, 22)
    pdf.cell(360, 17, "MAGNETIC PARTICLE (MT) EXAMINATION REPORT")
    pdf.set_font("Helvetica", "B", 9.5)
    pdf.set_xy(396, 22)
    pdf.cell(180, 12, _safe(spec.nde_company), align="R")
    pdf.set_font("Helvetica", "", 8)
    pdf.set_xy(396, 35)
    pdf.cell(180, 11, _safe(spec.nde_city), align="R")

    y = 50
    meta = [
        ("CLIENT", t["client_name"], "REPORT NO.", t["report_number"], "DATE", rep_disp),
        ("PROJECT", t["project_name"], "LOCATION", t["location"], "TEMP / LIGHT", f"{t['surface_temperature_f']}F / {t['light_intensity_fc']} fc"),
        ("PROCEDURE", t["test_procedure_standard"], "ACCEPTANCE", t["acceptance_criteria"], "CONCLUSION", t["conclusion"]),
    ]
    for l1, v1, l2, v2, l3, v3 in meta:
        rx = 36
        for lbl, val, cw in ((l1, v1, 205), (l2, v2, 195), (l3, v3, 140)):
            pdf.rect(rx, y, cw, 23)
            pdf.set_font("Helvetica", "B", 6.5)
            pdf.set_xy(rx + 3, y + 2)
            pdf.cell(cw - 6, 8, lbl)
            pdf.set_font("Helvetica", "", 8)
            pdf.set_xy(rx + 3, y + 11)
            pdf.cell(cw - 6, 10, _safe(val))
            rx += cw
        y += 23

    # 2D Magnetization Checkbox Matrix
    y += 8
    pdf.set_fill_color(232, 236, 244)
    pdf.set_font("Helvetica", "B", 8)
    pdf.set_xy(36, y)
    pdf.cell(540, 15, "  MAGNETIZATION TECHNIQUE MATRIX & DAILY EQUIPMENT VERIFICATION", border=1, fill=True)
    y += 15

    matrix_rows = [
        ("PARTICLE MEDIA", f"{_chk(spec.mt_media == 'Wet')} Wet Suspension   {_chk(spec.mt_media == 'Dry')} Dry Powder",
         "CONTRAST", f"{_chk(spec.mt_contrast == 'Visible')} Visible   {_chk(spec.mt_contrast == 'Fluorescent')} Fluorescent"),
        ("EQUIPMENT", f"{_chk(spec.mt_equipment == 'Yoke')} Yoke   {_chk(spec.mt_equipment == 'Prod')} Prod   {_chk(spec.mt_equipment == 'Coil')} Coil",
         "APPLICATION", f"{_chk(spec.mt_method == 'Continuous')} Continuous   {_chk(spec.mt_method == 'Residual')} Residual"),
        ("CURRENT", f"{_chk(spec.mt_current == 'AC')} AC   {_chk(spec.mt_current == 'DC')} DC   {_chk(spec.mt_current == 'HWDC')} HWDC",
         "FIELD CHECK", "[X] Pie Gauge   [X] 2 Directions (90 deg)"),
    ]
    for l1, v1, l2, v2 in matrix_rows:
        pdf.set_xy(36, y)
        pdf.set_font("Helvetica", "B", 7.2)
        pdf.cell(82, 17, f" {l1}", border=1, fill=True)
        pdf.set_font("Helvetica", "", 8)
        pdf.cell(188, 17, f" {v1}", border=1)
        pdf.set_font("Helvetica", "B", 7.2)
        pdf.cell(82, 17, f" {l2}", border=1, fill=True)
        pdf.set_font("Helvetica", "", 8)
        pdf.cell(188, 17, f" {v2}", border=1)
        y += 17

    # Yoke lift weight verification + Gauss meter + Light meter strip
    pdf.set_xy(36, y)
    pdf.set_font("Helvetica", "", 7.8)
    pdf.cell(270, 17, _safe(f" Yoke: {spec.yoke_model_sn}"), border=1)
    pdf.cell(270, 17, _safe(f" Daily Lift Weight Check: {spec.yoke_lift_check}"), border=1)
    y += 17
    pdf.set_xy(36, y)
    pdf.cell(270, 17, _safe(f" Gauss Meter S/N: {spec.gauss_meter_sn}  |  Demag: {spec.demag_applied}"), border=1)
    pdf.cell(270, 17, f" Light Meter S/N: {t['light_meter_serial']} (Cal Due: {spec.light_meter_cal_due})", border=1)
    y += 24

    # Multi-weld table
    w_cols = [
        ("DWG #", 104),
        ("Weld #", 62),
        ("Size / Sch", 72),
        ("Welder #", 58),
        ("Accept / Reject", 78),
        ("Indication Remarks", 166),
    ]
    pdf.set_font("Helvetica", "B", 8)
    pdf.set_xy(36, y)
    for lbl, cw in w_cols:
        pdf.cell(cw, 17, lbl, border=1, align="C", fill=True)
    y += 17

    for r in spec.rows:
        pdf.set_xy(36, y)
        pdf.set_font("Helvetica", "", 8)
        pdf.cell(104, 18, r.drawing_number, border=1, align="C")
        pdf.set_font("Helvetica", "B", 8)
        pdf.cell(62, 18, r.weld_id, border=1, align="C")
        pdf.set_font("Helvetica", "", 8)
        pdf.cell(72, 18, r.size_schedule, border=1, align="C")
        pdf.cell(58, 18, r.welder_id, border=1, align="C")
        if r.pass_fail == "Fail":
            pdf.set_text_color(180, 24, 34)
            pdf.set_font("Helvetica", "B", 8)
        pdf.cell(78, 18, "Accept" if r.pass_fail == "Pass" else "Reject", border=1, align="C")
        pdf.set_text_color(18, 22, 28)
        pdf.set_font("Helvetica", "", 7.5)
        pdf.cell(166, 18, _safe(f" {r.indication_remarks}"), border=1)
        y += 18

    for _ in range(max(2, 10 - len(spec.rows))):
        pdf.set_xy(36, y)
        for _lbl, cw in w_cols:
            pdf.cell(cw, 17, "", border=1)
        y += 17

    # Dual sign-off: Level II & Customer Rep
    sy = 682
    pdf.rect(36, sy, 270, 66)
    pdf.rect(306, sy, 270, 66)
    pdf.set_font("Helvetica", "B", 8.5)
    pdf.set_xy(44, sy + 8)
    pdf.cell(254, 13, _safe(f"ASNT Level II Technician: {t['inspector_name']}"))
    pdf.set_font("Helvetica", "", 8)
    pdf.set_xy(44, sy + 24)
    pdf.cell(254, 12, _safe(f"Certification #: {t['inspector_certification_number']}"))
    pdf.set_xy(44, sy + 44)
    pdf.cell(254, 12, f"Signature: _____________________  Date: {rep_disp}")

    pdf.set_font("Helvetica", "B", 8.5)
    pdf.set_xy(314, sy + 8)
    pdf.cell(254, 13, _safe(f"Customer Representative: {spec.customer_rep}"))
    pdf.set_font("Helvetica", "", 8)
    pdf.set_xy(314, sy + 24)
    pdf.cell(254, 12, _safe(f"Client: {t['client_name']}"))
    pdf.set_xy(314, sy + 44)
    pdf.cell(254, 12, f"Signature: _____________________  Date: {rep_disp}")

    pdf.output(str(out_pdf))


def _render_field_sketch_photo(spec: PtMtSpec, out_pdf: Path) -> None:
    """Hybrid field record with boxed technique header + bottom SKETCH / PHOTO FRAME."""
    t = spec.truth
    rep_disp = _format_date(date.fromisoformat(t["report_date"]), spec.date_style)

    pdf = FPDF(unit="pt", format="letter")
    pdf.set_auto_page_break(False)
    pdf.add_page()
    pdf.set_text_color(18, 22, 28)
    pdf.set_draw_color(45, 52, 62)

    method_title = "LIQUID PENETRANT (PT)" if t["nde_method"] == "PT" else "MAGNETIC PARTICLE (MT)"
    pdf.set_font("Helvetica", "B", 13)
    pdf.set_xy(36, 22)
    pdf.cell(350, 16, f"FIELD {method_title} INSPECTION RECORD")
    pdf.set_font("Helvetica", "B", 9)
    pdf.set_xy(390, 22)
    pdf.cell(186, 12, _safe(spec.nde_company), align="R")
    pdf.set_font("Helvetica", "", 8)
    pdf.set_xy(390, 35)
    pdf.cell(186, 11, _safe(spec.nde_city), align="R")

    # Boxed technique & project header
    y = 50
    top_rows = [
        (f"REPORT #: {t['report_number']}   |   DATE: {rep_disp}", f"CLIENT: {t['client_name']}  |  PROJ: {t['project_name']}"),
        (f"LOCATION: {t['location']}   |   TECHNIQUE: {t['technique_summary']}", f"PROCEDURE: {t['test_procedure_standard']}"),
        (f"ACCEPTANCE: {t['acceptance_criteria']}", f"SURF TEMP: {t['surface_temperature_f']} F  |  LIGHT: {t['light_intensity_fc']} fc (S/N {t['light_meter_serial']}, Due {spec.light_meter_cal_due})"),
    ]
    for left_t, right_t in top_rows:
        pdf.set_xy(36, y)
        ls, rs = _safe(f" {left_t}"), _safe(f" {right_t}")
        pdf.set_font("Helvetica", "", 7.0 if len(ls) > 54 else 7.5)
        pdf.cell(270, 17, ls, border=1)
        pdf.set_font("Helvetica", "", 6.9 if len(rs) > 56 else 7.5)
        pdf.cell(270, 17, rs, border=1)
        y += 17
    pdf.set_xy(36, y)
    pdf.set_font("Helvetica", "", 7.0)
    pdf.multi_cell(540, 11, _safe(f"EQUIPMENT / CONSUMABLES: {t['consumables_or_equipment']}   |   CONCLUSION: {t['conclusion']}"), border=1)
    y = pdf.get_y()

    # Compact weld pass/fail list
    y += 10
    w_cols = [("DWG #", 98), ("Weld #", 58), ("Size", 68), ("Welder", 56), ("Result", 64), ("Remarks", 196)]
    pdf.set_fill_color(234, 238, 244)
    pdf.set_font("Helvetica", "B", 8)
    pdf.set_xy(36, y)
    for lbl, cw in w_cols:
        pdf.cell(cw, 16, lbl, border=1, align="C", fill=True)
    y += 16

    for r in spec.rows:
        pdf.set_xy(36, y)
        pdf.set_font("Helvetica", "", 8)
        pdf.cell(98, 17, r.drawing_number, border=1, align="C")
        pdf.set_font("Helvetica", "B", 8)
        pdf.cell(58, 17, r.weld_id, border=1, align="C")
        pdf.set_font("Helvetica", "", 8)
        pdf.cell(68, 17, r.size_schedule, border=1, align="C")
        pdf.cell(56, 17, r.welder_id, border=1, align="C")
        if r.pass_fail == "Fail":
            pdf.set_text_color(180, 24, 34)
            pdf.set_font("Helvetica", "B", 8)
        pdf.cell(64, 17, "Accept" if r.pass_fail == "Pass" else "Reject", border=1, align="C")
        pdf.set_text_color(18, 22, 28)
        pdf.set_font("Helvetica", "", 7.5)
        pdf.cell(196, 17, _safe(f" {r.indication_remarks}"), border=1)
        y += 17

    # Bottom SKETCH / PHOTO FRAME
    fy = max(y + 14, 340)
    fh = 320
    pdf.rect(36, fy, 540, fh)
    pdf.set_fill_color(236, 240, 246)
    pdf.rect(36, fy, 540, 18, style="DF")
    pdf.set_font("Helvetica", "B", 8.5)
    pdf.set_xy(42, fy + 4)
    if spec.field_visual_mode == "sketch":
        pdf.cell(528, 11, "SKETCH / PHOTO FRAME  -  FIELD PIPE SPOOL ISOMETRIC SKETCH")
        _draw_pipe_spool_sketch(pdf, 44, fy + 22, 524, fh - 30, [r.weld_id for r in spec.rows])
    else:
        pdf.cell(528, 11, "SKETCH / PHOTO FRAME  -  DIGITAL WELD EXAMINATION THUMBNAILS")
        thumbs = spec.rows[:4]
        for idx, r in enumerate(thumbs):
            col = idx % 2
            row = idx // 2
            tx = 54 + col * 260
            ty = fy + 28 + row * 142
            buf = _make_synthetic_weld_photo(spec.seed, t["nde_method"], r.weld_id, r.pass_fail == "Pass")
            pdf.image(buf, x=tx, y=ty, w=232, h=118)
            pdf.set_font("Helvetica", "B", 7.5)
            pdf.set_xy(tx, ty + 120)
            pdf.cell(232, 11, _safe(f"Photo {idx + 1}: {r.weld_id} ({r.size_schedule}) - {r.pass_fail}"), align="C")

    # Inspector footer
    sy = 682
    pdf.rect(36, sy, 540, 60)
    pdf.set_font("Helvetica", "B", 8.5)
    pdf.set_xy(44, sy + 10)
    pdf.cell(280, 14, _safe(f"Inspector: {t['inspector_name']}  ({t['inspector_certification_number']})"))
    pdf.set_xy(330, sy + 10)
    pdf.cell(238, 14, _safe(f"Customer Rep: {spec.customer_rep}"), align="R")
    pdf.set_font("Helvetica", "", 8)
    pdf.set_xy(44, sy + 32)
    pdf.cell(280, 12, _safe(f"Conclusion: {t['conclusion']}"))
    pdf.set_xy(330, sy + 32)
    pdf.cell(238, 12, f"Report Date: {rep_disp}", align="R")

    pdf.output(str(out_pdf))


RENDERERS = {
    "pt_consumables": _render_pt_consumables,
    "mt_yoke_matrix": _render_mt_yoke_matrix,
    "field_sketch_photo": _render_field_sketch_photo,
}


def render_pt_mt_pdf(record: PtMtSpec, pdf_path: Path | str) -> Path:
    """Render a synthesized PT/MT record to a clean vector PDF."""
    out_path = Path(pdf_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    RENDERERS[record.template](record, out_path)
    return out_path


def generate_pt_mt_document(
    seed: str,
    out_dir: Path | str,
    *,
    level: int | str = 0,
    template: str | None = None,
    method: str | None = None,
    num_items: int | None = None,
    save_png: bool = True,
    **degrade_kwargs: Any,
) -> dict[str, Any]:
    lvl = parse_level(level)
    level_name = LEVEL_NAMES[lvl]
    out_root = Path(out_dir)
    out_root.mkdir(parents=True, exist_ok=True)

    spec = synthesize_pt_mt(seed, template=template, method=method, num_items=num_items)
    safe_seed = "".join(c if c.isalnum() or c in "-_" else "_" for c in seed)
    clean_pdf = out_root / f"{safe_seed}_L0_clean.pdf"
    render_pt_mt_pdf(spec, clean_pdf)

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
        "schema_id": "weldpoint.pt_mt.v1",
        "track": "pt-mt-extract",
        "seed": seed,
        "template": spec.template,
        "nde_method": spec.truth["nde_method"],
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
    method = degrade_kwargs.pop("method", None)
    num_items = degrade_kwargs.pop("num_items", None)
    save_png = degrade_kwargs.pop("save_png", True)
    return generate_pt_mt_document(
        seed,
        out_dir,
        level=level,
        template=template,
        method=method,
        num_items=num_items,
        save_png=save_png,
        **degrade_kwargs,
    )


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--seed", required=True, help="Deterministic seed (e.g. practice-pt-0001)")
    p.add_argument("--out-dir", type=Path, required=True, help="Output directory")
    p.add_argument("--level", default="0", help="0/digital-clean, 1/raster-clean, 2/scan-light, 3/scan-bad")
    p.add_argument("--template", default=None, choices=TEMPLATES)
    p.add_argument("--method", default=None, choices=("PT", "MT"))
    p.add_argument("--num-items", type=int, default=None, help="Override welds_inspected row count")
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
    meta = generate_pt_mt_document(
        args.seed,
        args.out_dir,
        level=args.level,
        template=args.template,
        method=args.method,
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
