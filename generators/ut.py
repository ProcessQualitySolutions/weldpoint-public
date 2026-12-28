"""Seed-derived synthetic Ultrasonic Testing (UT / UTT / PAUT) Report generator.

Generates deterministic, domain-valid ultrasonic examination reports matching
``generators/schemas/ut.schema.json`` across 3 realistic templates
(``utt_cml``, ``uts_shear_dac``, ``paut_landscape``) and all output quality
levels via ``generators/degrade.py``.

Usage:
    python -m generators.ut --seed practice-ut-0001 --level scan-light --out-dir tmp/ut_demo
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

TEMPLATES = ("utt_cml", "uts_shear_dac", "paut_landscape")

NDE_COMPANIES = [
    ("Meridian Ultrasonic & NDE Corp.", "Pasadena, TX"),
    ("Heartland Nondestructive Testing LLC", "Toledo, OH"),
    ("Red River Advanced Inspection Inc.", "Baton Rouge, LA"),
    ("Cascade Integrity NDE Services", "Tacoma, WA"),
    ("Keystone Phased Array & UT Group", "Pittsburgh, PA"),
]

CLIENTS = [
    ("Gulfstream Refining Partners", "Alkylation Unit Turnaround", "Freeport, TX"),
    ("Mid-Continent Petrochemical LLC", "Catalytic Cracker Piping Upgrade", "Lima, OH"),
    ("Bluewater Process Energy Corp.", "Hydrotreater Effluent Header", "Lake Charles, LA"),
    ("Ironwood Steam & Power Co.", "High-Pressure Feedwater Line", "Joliet, IL"),
    ("Sabine Basin Midstream LP", "Compressor Discharge Manifold", "Shreveport, LA"),
]

INSPECTORS = [
    ("Marcus Holloway", "ASNT-II-UT-48210"),
    ("Hannah Lindstrom", "ASNT-II-UT-53904"),
    ("Carlos Mendoza", "ASNT-III-PAUT-21873"),
    ("Rachel Whitaker", "ASNT-II-UT-61428"),
    ("Devon Brooks", "ASNT-II-PAUT-39512"),
    ("Tessa Gallagher", "ASNT-II-UT-70241"),
]

LEVEL_III_REVIEWERS = [
    ("Gregory Halvorsen", "ASNT-III-14029"),
    ("Patricia Lindholm", "ASNT-III-18455"),
    ("Kenneth Osei", "ASNT-III-22918"),
]

UTT_INSTRUMENTS = [
    ("Olympus 38DL PLUS", "5.0 MHz / 0.375 in Dual Element (D790-SM)", "5-Step Carbon Steel Block (0.100-0.500 in)", "Ultragel II", "0.2330 in/us"),
    ("GE Krautkramer DM5E DL", "5.0 MHz / 0.250 in Dual Element (DA501)", "4-Step Stainless Block (0.125-0.500 in)", "Sonotech Pyrogel", "0.2260 in/us"),
    ("Dakota ZX6-DL", "7.5 MHz / 0.250 in Dual Element", "5-Step Carbon Steel Block (0.100-0.500 in)", "EchoPure Gel", "0.2330 in/us"),
]

SHEAR_INSTRUMENTS = [
    ("Olympus EPOCH 650", "2.25 MHz / 0.500 in Shear 45 deg & 60 deg", "IIW Type 1 + Curved Pipe Cal Block (0.375 in)", "Ultragel II", "0.1280 in/us"),
    ("GE USM Go+ Advanced", "4.0 MHz / 0.375 in Shear 60 deg & 70 deg", "IIW Type 2 + Curved Pipe Cal Block (0.432 in)", "Sonotech Soundsafe", "0.1280 in/us"),
    ("Sonatest Masterscan D-70", "2.25 MHz / 0.500 in Shear 45 deg & 60 deg", "IIW Type 1 + DSC + Curved Pipe Block", "EchoPure Gel", "0.1275 in/us"),
]

PAUT_INSTRUMENTS = [
    ("Olympus OmniScan X3 64:128PR", "5L64-A32 5.0 MHz 64-El Linear Array (40-70 deg SW)", "IIW Type 1 + NAVSHIPS + 8 in Sch 80 Pipe Block", "Water / Cellulose Gel", "0.1280 in/us"),
    ("Eddyfi Mantis 16:64PR", "5L32-A11 5.0 MHz 32-El Phased Array (45-70 deg SW)", "ASME Basic Cal Block + Curved Pipe Block", "Ultragel II", "0.1280 in/us"),
    ("Zetec TOPAZ32", "5.0 MHz 64-El Phased Array + Encoded Scanner", "IIW Type 1 + Custom Pipe Notch Block", "Filtered Water Feed", "0.1278 in/us"),
]

PIPE_SPECS = [
    ('6" SCH 40', 0.280, 0.210, "A106 Gr. B"),
    ('8" SCH 40', 0.322, 0.245, "A106 Gr. B"),
    ('6" SCH 80', 0.432, 0.340, "A335 P11"),
    ('10" SCH 40', 0.365, 0.280, "A106 Gr. B"),
    ('4" SCH 80', 0.337, 0.255, "A312 TP316L"),
    ('12" STD', 0.375, 0.290, "A106 Gr. B"),
]

DATE_FORMATS = ("iso", "us_slash", "dd_mon_yyyy")


def _validate_seed(seed: str) -> str:
    if not isinstance(seed, str) or not seed.strip():
        raise ValueError("seed must be a non-empty string")
    return seed


def _rng_for_seed(seed: str) -> random.Random:
    digest = hashlib.sha256(f"weldpoint.ut.v1|{seed}".encode("utf-8")).digest()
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
        .replace("\u00b5", "u")
    )
    return cleaned.encode("latin-1", "replace").decode("latin-1")


def _filter_degrade_kwargs(kwargs: dict[str, Any]) -> dict[str, Any]:
    sig = inspect.signature(degrade_pdf)
    if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()):
        return dict(kwargs)
    return {k: v for k, v in kwargs.items() if k in sig.parameters}


@dataclass
class UtRow:
    item_id: str
    component_description: str
    line_group: str
    nominal_thickness_in: float
    t_min_in: float
    # UTT 4-quadrant readings
    q_t: float | None = None
    q_n: float | None = None
    q_b: float | None = None
    q_s: float | None = None
    # UT-Shear / PAUT fields
    beam_angle: str = ""
    sound_path_in: float | None = None
    depth_in: float | None = None
    pct_dac_or_fsh: int | None = None
    length_in: float | None = None
    height_in: float | None = None
    pos_x_in: float | None = None
    pos_y_in: float | None = None
    surface_or_sub: str = ""
    characterization: str = ""
    pass_fail: str = "Pass"
    remarks: str = "No reportable indications"


@dataclass
class UtSpec:
    seed: str
    template: str
    date_style: str
    nde_company: str
    nde_city: str
    pipe_size: str
    material_grade: str
    cal_block_serial: str
    instrument_cal_due: str
    reviewer_name: str
    reviewer_cert: str
    dac_points: list[tuple[float, float]]  # (sweep_div 0..10, amplitude_pct 0..100)
    rows: list[UtRow]
    truth: dict[str, Any]


def synthesize_ut(
    seed: str,
    *,
    template: str | None = None,
    num_items: int | None = None,
) -> UtSpec:
    """Deterministically synthesize a domain-valid UT / UTT / PAUT record and truth."""
    _validate_seed(seed)
    rng = _rng_for_seed(seed)
    if template is not None and template not in TEMPLATES:
        raise ValueError(f"Unknown template {template!r}; expected one of {TEMPLATES}")
    chosen_template = template if template is not None else rng.choice(TEMPLATES)

    nde_co, nde_city = rng.choice(NDE_COMPANIES)
    client_name, project_name, location = rng.choice(CLIENTS)
    insp_name, insp_cert = rng.choice(INSPECTORS)
    rev_name, rev_cert = rng.choice(LEVEL_III_REVIEWERS)
    pipe_size, nom_wall, t_min, mat_grade = rng.choice(PIPE_SPECS)

    rep_day = date(2024, 3, 1) + timedelta(days=rng.randint(0, 880))
    cal_due = rep_day + timedelta(days=rng.randint(30, 175))
    date_style = rng.choice(DATE_FORMATS)

    line_num_1 = f"{rng.randint(4, 12):02d}-PR-{rng.randint(100, 899)}"
    line_num_2 = f"{rng.randint(4, 12):02d}-PR-{rng.randint(100, 899)}"
    if line_num_2 == line_num_1:
        line_num_2 = f"{rng.randint(4, 12):02d}-PR-{rng.randint(900, 999)}"
    iso_ref = f"ISO-{line_num_1}-01"

    cal_block_sn = f"CB-{rng.randint(1000, 9999)}"
    inst_sn = f"SN-{rng.randint(100000, 999999)}"

    if chosen_template == "utt_cml":
        exam_type = "UTT"
        inst_model, probe_spec, cal_block_desc, couplant, velocity = rng.choice(UTT_INSTRUMENTS)
        proc_std = "UTT-05 Rev. 9 / ASME Sec. V Art. 23 (SE-797)"
        acc_crit = f"API 570 / T-min >= {t_min:.3f} in"
        report_num = f"UTT-{rep_day.strftime('%y')}-{rng.randint(10000, 99999)}"
        n_rows = rng.randint(6, 9) if num_items is None else max(1, min(12, int(num_items)))
    elif chosen_template == "uts_shear_dac":
        exam_type = "UT-Shear"
        inst_model, probe_spec, cal_block_desc, couplant, velocity = rng.choice(SHEAR_INSTRUMENTS)
        proc_std = "UT-SW-12 Rev. 6 / ASME Sec. V Art. 4"
        acc_crit = "ASME B31.3 Normal Fluid Service (DAC)"
        report_num = f"UT-{rep_day.strftime('%y')}-{rng.randint(10000, 99999)}"
        n_rows = rng.randint(5, 7) if num_items is None else max(1, min(10, int(num_items)))
    else:
        exam_type = "PAUT"
        inst_model, probe_spec, cal_block_desc, couplant, velocity = rng.choice(PAUT_INSTRUMENTS)
        proc_std = "PAUT-08 Rev. 4 / ASME Sec. V Art. 4 Mandatory App. IV"
        acc_crit = "ASME B31.3 / Code Case 2235-9"
        report_num = f"PAUT-{rep_day.strftime('%y')}-{rng.randint(10000, 99999)}"
        n_rows = rng.randint(6, 8) if num_items is None else max(1, min(12, int(num_items)))

    inst_full = f"{inst_model} ({inst_sn})"
    cal_block_full = f"{cal_block_desc} S/N {cal_block_sn}"

    # Deterministic realistic DAC calibration points (sweep 1.5..8.5, amp 85% down to 22%)
    dac_start = rng.uniform(78.0, 88.0)
    decay = rng.uniform(0.16, 0.22)
    dac_points = [
        (round(x, 2), round(max(14.0, dac_start * math.exp(-decay * (x - 1.5))), 1))
        for x in (1.5, 3.0, 4.5, 6.0, 7.5, 9.0)
    ]

    rows: list[UtRow] = []
    truth_items: list[dict[str, Any]] = []
    any_fail = False
    base_num = rng.randint(10, 400)

    for i in range(n_rows):
        is_fail = (i == n_rows - 1 and rng.random() < 0.50) or (rng.random() < 0.12)
        if chosen_template == "utt_cml":
            cml_id = f"CML-{i + 1:02d}"
            comp = rng.choice([
                f"{pipe_size} 90 deg Elbow Extrados",
                f"{pipe_size} Straight Pipe Run",
                f"{pipe_size} Tee Branch",
                f"{pipe_size} Downstream of Reducer",
                f"{pipe_size} Valve Outlet Spool",
            ])
            if is_fail:
                any_fail = True
                q_t = round(nom_wall - rng.uniform(0.015, 0.045), 3)
                q_n = round(nom_wall - rng.uniform(0.020, 0.055), 3)
                q_b = round(t_min - rng.uniform(0.012, 0.038), 3)
                q_s = round(nom_wall - rng.uniform(0.018, 0.050), 3)
                pf = "Fail"
                rem = f"Bottom wall below T-min ({t_min:.3f} in)"
            else:
                q_t = round(nom_wall + rng.uniform(-0.025, 0.018), 3)
                q_n = round(nom_wall + rng.uniform(-0.028, 0.015), 3)
                q_b = round(max(t_min + 0.015, nom_wall - rng.uniform(0.005, 0.040)), 3)
                q_s = round(nom_wall + rng.uniform(-0.026, 0.016), 3)
                pf = "Pass"
                rem = "Acceptable wall thickness"
            min_q = min(q_t, q_n, q_b, q_s)
            measured_str = f"Min {min_q:.3f} in (T:{q_t:.3f} N:{q_n:.3f} B:{q_b:.3f} S:{q_s:.3f})"
            rows.append(UtRow(
                item_id=cml_id,
                component_description=comp,
                line_group=line_num_1,
                nominal_thickness_in=nom_wall,
                t_min_in=t_min,
                q_t=q_t,
                q_n=q_n,
                q_b=q_b,
                q_s=q_s,
                pass_fail=pf,
                remarks=rem,
            ))
        elif chosen_template == "uts_shear_dac":
            wid = f"FW-{base_num + i:03d}"
            comp = f"{pipe_size} {mat_grade} Butt Weld"
            angle = rng.choice(["45 deg", "60 deg"])
            if is_fail:
                any_fail = True
                sp = round(rng.uniform(0.55, 1.35), 2)
                depth = round(rng.uniform(0.10, nom_wall * 0.85), 2)
                pct = rng.randint(105, 145)
                length = round(rng.uniform(0.45, 1.25), 2)
                pf = "Fail"
                rem = rng.choice(["Planar LOF > 100% DAC", "Root IP exceeding length limit", "Linear slag > 100% DAC"])
                measured_str = f"{angle} | SP {sp:.2f} in | D {depth:.2f} in | {pct}% DAC | L {length:.2f} in"
            else:
                has_minor = rng.random() < 0.45
                if has_minor:
                    sp = round(rng.uniform(0.45, 1.15), 2)
                    depth = round(rng.uniform(0.08, nom_wall * 0.75), 2)
                    pct = rng.randint(25, 65)
                    length = round(rng.uniform(0.15, 0.35), 2)
                    rem = "Sub-eval indication < 80% DAC"
                    measured_str = f"{angle} | SP {sp:.2f} in | D {depth:.2f} in | {pct}% DAC | L {length:.2f} in"
                else:
                    sp = 0.0
                    depth = 0.0
                    pct = 0
                    length = 0.0
                    rem = "No recordable indications"
                    measured_str = f"{angle} | NRI (<20% DAC)"
                pf = "Pass"
            rows.append(UtRow(
                item_id=wid,
                component_description=comp,
                line_group=line_num_1,
                nominal_thickness_in=nom_wall,
                t_min_in=t_min,
                beam_angle=angle,
                sound_path_in=sp,
                depth_in=depth,
                pct_dac_or_fsh=pct,
                length_in=length,
                pass_fail=pf,
                remarks=rem,
            ))
        else:
            wid = f"PW-{base_num + i:03d}"
            grp = line_num_1 if i < (n_rows + 1) // 2 else line_num_2
            comp = f"{pipe_size} {mat_grade} Girth Weld"
            if is_fail:
                any_fail = True
                char = rng.choice(["Planar - LOF", "Planar - Root IP", "Linear Slag"])
                fsh = rng.randint(78, 98)
                ss = rng.choice(["Surface", "Subsurface"])
                ht = round(rng.uniform(0.09, 0.19), 2)
                ln = round(rng.uniform(0.55, 1.40), 2)
                dp = round(rng.uniform(0.06, max(0.10, nom_wall - 0.06)), 2)
                px = round(rng.uniform(1.2, 16.5), 2)
                py = round(rng.uniform(-0.35, 0.35), 2)
                pf = "Fail"
                rem = f"Rejectable {char}"
                measured_str = f"{char} | {fsh}% FSH | H:{ht:.2f} L:{ln:.2f} D:{dp:.2f} in"
            else:
                has_rec = rng.random() < 0.40
                if has_rec:
                    char = rng.choice(["Volumetric - Slag", "Isolated Porosity"])
                    fsh = rng.randint(25, 58)
                    ss = "Subsurface"
                    ht = round(rng.uniform(0.04, 0.07), 2)
                    ln = round(rng.uniform(0.12, 0.32), 2)
                    dp = round(rng.uniform(0.08, max(0.12, nom_wall - 0.08)), 2)
                    px = round(rng.uniform(0.8, 15.0), 2)
                    py = round(rng.uniform(-0.25, 0.25), 2)
                    rem = "Acceptable per Code Case 2235"
                    measured_str = f"{char} | {fsh}% FSH | H:{ht:.2f} L:{ln:.2f} D:{dp:.2f} in"
                else:
                    char = "NRI"
                    fsh = 0
                    ss = "-"
                    ht = 0.0
                    ln = 0.0
                    dp = 0.0
                    px = 0.0
                    py = 0.0
                    rem = "No reportable indications"
                    measured_str = "NRI (0% FSH)"
                pf = "Pass"
            rows.append(UtRow(
                item_id=wid,
                component_description=comp,
                line_group=grp,
                nominal_thickness_in=nom_wall,
                t_min_in=t_min,
                pct_dac_or_fsh=fsh,
                length_in=ln,
                height_in=ht,
                depth_in=dp,
                pos_x_in=px,
                pos_y_in=py,
                surface_or_sub=ss,
                characterization=char,
                pass_fail=pf,
                remarks=rem,
            ))

        truth_items.append({
            "item_id": rows[-1].item_id,
            "component_description": comp,
            "nominal_thickness_in": nom_wall,
            "measured_value": measured_str,
            "pass_fail": pf,
            "remarks": rem,
        })

    conclusion = "Reject - Repair Required" if any_fail else "Accept"
    truth = {
        "report_number": report_num,
        "report_date": rep_day.isoformat(),
        "examination_type": exam_type,
        "client_name": client_name,
        "project_name": project_name,
        "location": location,
        "line_or_drawing_number": f"{line_num_1} / {iso_ref}",
        "inspector_name": insp_name,
        "inspector_certification_number": insp_cert,
        "test_procedure_standard": proc_std,
        "acceptance_criteria": acc_crit,
        "instrument_model_serial": inst_full,
        "transducer_spec": probe_spec,
        "calibration_block": cal_block_full,
        "couplant": couplant,
        "material_velocity": velocity,
        "readings_or_indications": truth_items,
        "conclusion": conclusion,
    }

    return UtSpec(
        seed=seed,
        template=chosen_template,
        date_style=date_style,
        nde_company=nde_co,
        nde_city=nde_city,
        pipe_size=pipe_size,
        material_grade=mat_grade,
        cal_block_serial=cal_block_sn,
        instrument_cal_due=_format_date(cal_due, date_style),
        reviewer_name=rev_name,
        reviewer_cert=rev_cert,
        dac_points=dac_points,
        rows=rows,
        truth=truth,
    )


generate_ut_record = synthesize_ut


def _draw_dac_plot(
    pdf: FPDF,
    x: float,
    y: float,
    w: float,
    h: float,
    dac_points: list[tuple[float, float]],
) -> None:
    """Draw a vector 0-10 horizontal by 0-100% FSH screen grid with plotted DAC curve."""
    gx = x + 32
    gy = y + 16
    gw = w - 46
    gh = h - 34

    # Outer frame
    pdf.set_draw_color(45, 52, 62)
    pdf.set_line_width(0.8)
    pdf.rect(x, y, w, h)
    pdf.set_font("Helvetica", "B", 7.2)
    pdf.set_xy(x + 6, y + 3)
    pdf.cell(w - 12, 10, "DISTANCE AMPLITUDE CORRECTION (DAC) GRID (0-10 / 0-100% FSH)")

    # Grid lines (10x10)
    pdf.set_draw_color(185, 192, 204)
    pdf.set_line_width(0.4)
    for i in range(11):
        lx = gx + (gw * i / 10.0)
        pdf.line(lx, gy, lx, gy + gh)
        ly = gy + (gh * i / 10.0)
        pdf.line(gx, ly, gx + gw, ly)

    # Axes border
    pdf.set_draw_color(35, 40, 48)
    pdf.set_line_width(0.9)
    pdf.rect(gx, gy, gw, gh)

    # Axis ticks & labels
    pdf.set_font("Helvetica", "", 6.5)
    for i in range(0, 11, 2):
        lx = gx + (gw * i / 10.0)
        pdf.set_xy(lx - 8, gy + gh + 2)
        pdf.cell(16, 8, str(i), align="C")
    for pct in (0, 20, 40, 60, 80, 100):
        ly = gy + gh * (1.0 - pct / 100.0)
        pdf.set_xy(x + 2, ly - 4)
        pdf.cell(26, 8, f"{pct}%", align="R")

    # Plot -6 dB (50% DAC) reference curve
    pdf.set_draw_color(120, 130, 145)
    pdf.set_line_width(0.7)
    for idx in range(len(dac_points) - 1):
        x1, y1 = dac_points[idx]
        x2, y2 = dac_points[idx + 1]
        px1 = gx + gw * (x1 / 10.0)
        py1 = gy + gh * (1.0 - (y1 * 0.5) / 100.0)
        px2 = gx + gw * (x2 / 10.0)
        py2 = gy + gh * (1.0 - (y2 * 0.5) / 100.0)
        pdf.line(px1, py1, px2, py2)

    # Plot primary 100% DAC curve + reflector nodes
    pdf.set_draw_color(18, 60, 140)
    pdf.set_fill_color(18, 60, 140)
    pdf.set_line_width(1.3)
    for idx in range(len(dac_points) - 1):
        x1, y1 = dac_points[idx]
        x2, y2 = dac_points[idx + 1]
        px1 = gx + gw * (x1 / 10.0)
        py1 = gy + gh * (1.0 - y1 / 100.0)
        px2 = gx + gw * (x2 / 10.0)
        py2 = gy + gh * (1.0 - y2 / 100.0)
        pdf.line(px1, py1, px2, py2)
    for xv, yv in dac_points:
        px = gx + gw * (xv / 10.0)
        py = gy + gh * (1.0 - yv / 100.0)
        pdf.ellipse(px - 2.2, py - 2.2, 4.4, 4.4, style="F")

    # Legend label
    pdf.set_font("Helvetica", "", 6.5)
    pdf.set_xy(gx + gw - 140, gy + 4)
    pdf.cell(136, 9, "Solid: 100% DAC  |  Light: -6 dB", align="R")
    pdf.set_line_width(0.5)
    pdf.set_draw_color(45, 52, 62)


def _render_utt_cml(spec: UtSpec, out_pdf: Path) -> None:
    """Borderless tabular UT Thickness report with 4-quadrant T/N/B/S CML readings."""
    t = spec.truth
    rep_disp = _format_date(date.fromisoformat(t["report_date"]), spec.date_style)

    pdf = FPDF(unit="pt", format="letter")
    pdf.set_auto_page_break(False)
    pdf.add_page()
    pdf.set_text_color(20, 24, 30)

    # Clean borderless title banner with bottom accent rule
    pdf.set_font("Helvetica", "B", 14)
    pdf.set_xy(36, 26)
    pdf.cell(350, 18, "ULTRASONIC THICKNESS (UTT) REPORT")
    pdf.set_font("Helvetica", "B", 9.5)
    pdf.set_xy(386, 26)
    pdf.cell(190, 13, _safe(spec.nde_company), align="R")
    pdf.set_font("Helvetica", "", 8.5)
    pdf.set_xy(386, 40)
    pdf.cell(190, 12, _safe(spec.nde_city), align="R")

    pdf.set_draw_color(30, 62, 110)
    pdf.set_line_width(1.4)
    pdf.line(36, 56, 576, 56)
    pdf.set_line_width(0.5)

    # Borderless key-value metadata block (2 columns)
    y = 64
    meta_pairs = [
        ("Report No:", t["report_number"], "Report Date:", rep_disp),
        ("Client:", t["client_name"], "Project:", t["project_name"]),
        ("Location:", t["location"], "Line / Drawing:", t["line_or_drawing_number"]),
        ("Survey Mode:", "A-Scan (Digital / Waveform)", "Material / Size:", f"{spec.material_grade} / {spec.pipe_size}"),
        ("Instrument:", t["instrument_model_serial"], "Inst. Cal Due:", spec.instrument_cal_due),
        ("Transducer:", t["transducer_spec"], "Velocity:", t["material_velocity"]),
        ("Cal Block:", t["calibration_block"], "Couplant:", t["couplant"]),
        ("Procedure:", t["test_procedure_standard"], "Acceptance:", t["acceptance_criteria"]),
    ]
    for l1, v1, l2, v2 in meta_pairs:
        pdf.set_xy(36, y)
        pdf.set_font("Helvetica", "B", 8)
        pdf.cell(76, 14, l1)
        pdf.set_font("Helvetica", "", 8)
        pdf.cell(204, 14, _safe(v1))
        pdf.set_font("Helvetica", "B", 8)
        pdf.cell(74, 14, l2)
        pdf.set_font("Helvetica", "", 8)
        pdf.cell(186, 14, _safe(v2))
        y += 14

    y += 10
    pdf.set_draw_color(60, 68, 78)
    pdf.line(36, y, 576, y)
    y += 4

    # Borderless CML table header
    cols = [
        ("CML ID", 52, "L"),
        ("Component / Location", 142, "L"),
        ("Nom", 38, "R"),
        ("T-Min", 38, "R"),
        ("T (12)", 40, "R"),
        ("N (3)", 40, "R"),
        ("B (6)", 40, "R"),
        ("S (9)", 40, "R"),
        ("Min", 42, "R"),
        ("Result", 68, "C"),
    ]
    pdf.set_font("Helvetica", "B", 8)
    pdf.set_xy(36, y)
    for lbl, cw, al in cols:
        pdf.cell(cw, 16, lbl, align=al)
    y += 17
    pdf.set_draw_color(40, 48, 58)
    pdf.set_line_width(0.9)
    pdf.line(36, y, 576, y)
    pdf.set_line_width(0.4)
    y += 4

    for idx, r in enumerate(spec.rows):
        if idx % 2 == 1:
            pdf.set_fill_color(246, 248, 251)
            pdf.rect(36, y - 1, 540, 19, style="F")
        min_v = min(r.q_t or 0.0, r.q_n or 0.0, r.q_b or 0.0, r.q_s or 0.0)
        pdf.set_xy(36, y)
        pdf.set_font("Helvetica", "B", 8)
        pdf.cell(52, 17, r.item_id, align="L")
        pdf.set_font("Helvetica", "", 8)
        pdf.cell(142, 17, _safe(r.component_description), align="L")
        pdf.cell(38, 17, f"{r.nominal_thickness_in:.3f}", align="R")
        pdf.cell(38, 17, f"{r.t_min_in:.3f}", align="R")
        pdf.cell(40, 17, f"{r.q_t:.3f}", align="R")
        pdf.cell(40, 17, f"{r.q_n:.3f}", align="R")
        pdf.cell(40, 17, f"{r.q_b:.3f}", align="R")
        pdf.cell(40, 17, f"{r.q_s:.3f}", align="R")
        pdf.set_font("Helvetica", "B", 8)
        pdf.cell(42, 17, f"{min_v:.3f}", align="R")
        if r.pass_fail == "Fail":
            pdf.set_text_color(178, 24, 34)
        pdf.cell(68, 17, "ACCEPT" if r.pass_fail == "Pass" else "REJECT", align="C")
        pdf.set_text_color(20, 24, 30)
        y += 19
        pdf.set_draw_color(218, 224, 232)
        pdf.line(36, y, 576, y)

    y += 14
    pdf.set_font("Helvetica", "", 7.5)
    pdf.set_xy(36, y)
    pdf.multi_cell(
        540, 11,
        "Quadrant Orientation Key: T = Top (12 o'clock), N = North/East side (3 o'clock), "
        "B = Bottom (6 o'clock), S = South/West side (9 o'clock). All readings in inches (in).",
    )

    # Remarks summary if any failure
    y += 28
    pdf.set_font("Helvetica", "B", 8.5)
    pdf.set_xy(36, y)
    pdf.cell(540, 14, _safe(f"Overall Examination Conclusion: {t['conclusion']}"))

    # Clean borderless footer sign-off
    fy = 696
    pdf.set_draw_color(50, 58, 68)
    pdf.line(36, fy, 576, fy)
    pdf.set_font("Helvetica", "B", 8.5)
    pdf.set_xy(36, fy + 8)
    pdf.cell(280, 13, _safe(f"Inspector: {t['inspector_name']}  ({t['inspector_certification_number']})"))
    pdf.set_xy(330, fy + 8)
    pdf.cell(246, 13, f"Date: {rep_disp}", align="R")
    pdf.set_font("Helvetica", "", 8)
    pdf.set_xy(36, fy + 26)
    pdf.cell(540, 12, "Calibration verified on step wedge before and after survey per governing procedure.")

    pdf.output(str(out_pdf))


def _render_uts_shear_dac(spec: UtSpec, out_pdf: Path) -> None:
    """Classic numbered-field UT Shear Wave form with vector 0-10 DAC screen grid."""
    t = spec.truth
    rep_disp = _format_date(date.fromisoformat(t["report_date"]), spec.date_style)

    pdf = FPDF(unit="pt", format="letter")
    pdf.set_auto_page_break(False)
    pdf.add_page()
    pdf.set_text_color(18, 22, 28)
    pdf.set_draw_color(45, 52, 62)

    pdf.set_font("Helvetica", "B", 13)
    pdf.set_xy(36, 22)
    pdf.cell(350, 16, "ULTRASONIC SHEAR WAVE EXAMINATION REPORT")
    pdf.set_font("Helvetica", "B", 9)
    pdf.set_xy(390, 22)
    pdf.cell(186, 12, _safe(spec.nde_company), align="R")
    pdf.set_font("Helvetica", "", 8)
    pdf.set_xy(390, 35)
    pdf.cell(186, 11, _safe(spec.nde_city), align="R")

    # Classic numbered-field grid
    y = 50
    numbered_rows = [
        ("1. CLIENT", t["client_name"], "2. REPORT NO.", t["report_number"], "3. DATE", rep_disp),
        ("4. PROJECT", t["project_name"], "5. LOCATION", t["location"], "6. LINE / DWG", t["line_or_drawing_number"]),
        ("7. PROCEDURE", t["test_procedure_standard"], "8. ACCEPTANCE", t["acceptance_criteria"], "9. MATERIAL", f"{spec.material_grade} {spec.pipe_size}"),
        ("10. INSTRUMENT", t["instrument_model_serial"], "11. TRANSDUCER", t["transducer_spec"], "12. CAL DUE", spec.instrument_cal_due),
        ("13. CAL BLOCK", t["calibration_block"], "14. COUPLANT", t["couplant"], "15. VELOCITY", t["material_velocity"]),
    ]
    for l1, v1, l2, v2, l3, v3 in numbered_rows:
        rx = 36
        for lbl, val, cw in ((l1, v1, 200), (l2, v2, 200), (l3, v3, 140)):
            pdf.rect(rx, y, cw, 23)
            pdf.set_font("Helvetica", "B", 6.5)
            pdf.set_xy(rx + 3, y + 2)
            pdf.cell(cw - 6, 8, lbl)
            val_s = _safe(val)
            pdf.set_font("Helvetica", "", 6.8 if len(val_s) > 40 else 7.8)
            pdf.set_xy(rx + 3, y + 11)
            pdf.cell(cw - 6, 10, val_s)
            rx += cw
        y += 23

    # Vector DAC plot on 0-10 screen grid
    y += 8
    _draw_dac_plot(pdf, 36, y, 310, 152, spec.dac_points)

    # Right-side calibration parameters box beside DAC plot
    bx = 354
    pdf.rect(bx, y, 222, 152)
    pdf.set_fill_color(235, 238, 244)
    pdf.rect(bx, y, 222, 16, style="DF")
    pdf.set_font("Helvetica", "B", 8)
    pdf.set_xy(bx + 4, y + 3)
    pdf.cell(214, 10, "16. CALIBRATION & SENSITIVITY DATA")
    cal_lines = [
        f"Reference Gain: {42 + (len(spec.seed) % 9):.1f} dB",
        "Scanning Gain: +6.0 dB above Ref",
        "Transfer Correction: +2.0 dB",
        "Sweep Range: 0 - 5.0 in (Half/Full Skip)",
        "Reflector: 3/32 in Side-Drilled Hole (SDH)",
        f"Nominal Wall: {spec.rows[0].nominal_thickness_in:.3f} in",
        "Scan Pattern: Leg 1 & Leg 2 Both Sides",
        f"Conclusion: {t['conclusion']}",
    ]
    cy = y + 22
    pdf.set_font("Helvetica", "", 8)
    for cl in cal_lines:
        pdf.set_xy(bx + 6, cy)
        pdf.cell(210, 14, _safe(cl))
        cy += 15

    # Weld Indication Table
    y += 162
    headers = [
        ("Weld ID", 58),
        ("Angle", 44),
        ("Sound Path", 58),
        ("Depth (in)", 52),
        ("% DAC", 46),
        ("Length (in)", 56),
        ("Result", 54),
        ("Remarks / Disposition", 172),
    ]
    pdf.set_fill_color(232, 236, 242)
    pdf.set_font("Helvetica", "B", 8)
    pdf.set_xy(36, y)
    for h_txt, cw in headers:
        pdf.cell(cw, 18, h_txt, border=1, align="C", fill=True)
    y += 18

    pdf.set_font("Helvetica", "", 8)
    for r in spec.rows:
        pdf.set_xy(36, y)
        pdf.set_font("Helvetica", "B", 8)
        pdf.cell(58, 18, r.item_id, border=1, align="C")
        pdf.set_font("Helvetica", "", 8)
        pdf.cell(44, 18, r.beam_angle, border=1, align="C")
        sp_s = f"{r.sound_path_in:.2f}" if r.sound_path_in else "-"
        dp_s = f"{r.depth_in:.2f}" if r.depth_in else "-"
        dac_s = f"{r.pct_dac_or_fsh}%" if r.pct_dac_or_fsh else "NRI"
        ln_s = f"{r.length_in:.2f}" if r.length_in else "-"
        pdf.cell(58, 18, sp_s, border=1, align="C")
        pdf.cell(52, 18, dp_s, border=1, align="C")
        pdf.cell(46, 18, dac_s, border=1, align="C")
        pdf.cell(56, 18, ln_s, border=1, align="C")
        if r.pass_fail == "Fail":
            pdf.set_text_color(180, 24, 34)
            pdf.set_font("Helvetica", "B", 8)
        pdf.cell(54, 18, "Accept" if r.pass_fail == "Pass" else "Reject", border=1, align="C")
        pdf.set_text_color(18, 22, 28)
        pdf.set_font("Helvetica", "", 7.5)
        pdf.cell(172, 18, _safe(f" {r.remarks}"), border=1)
        y += 18

    for _ in range(max(2, 8 - len(spec.rows))):
        pdf.set_xy(36, y)
        for _h, cw in headers:
            pdf.cell(cw, 17, "", border=1)
        y += 17

    # Bottom sign-off block
    sy = 696
    pdf.rect(36, sy, 540, 56)
    pdf.set_font("Helvetica", "B", 8.5)
    pdf.set_xy(44, sy + 8)
    pdf.cell(280, 14, _safe(f"17. LEVEL II EXAMINER: {t['inspector_name']}"))
    pdf.set_xy(340, sy + 8)
    pdf.cell(228, 14, _safe(f"CERT #: {t['inspector_certification_number']}"), align="R")
    pdf.set_font("Helvetica", "", 8)
    pdf.set_xy(44, sy + 30)
    pdf.cell(280, 12, _safe(f"18. CONCLUSION: {t['conclusion']}"))
    pdf.set_xy(340, sy + 30)
    pdf.cell(228, 12, f"REPORT DATE: {rep_disp}", align="R")

    pdf.output(str(out_pdf))


def _render_paut_landscape(spec: UtSpec, out_pdf: Path) -> None:
    """Landscape digital PAUT weld summary with 3-tier nested headers and line sub-banners."""
    t = spec.truth
    rep_disp = _format_date(date.fromisoformat(t["report_date"]), spec.date_style)

    pdf = FPDF(unit="pt", format=(792, 612))
    pdf.set_auto_page_break(False)
    pdf.add_page()
    pdf.set_text_color(18, 24, 32)
    pdf.set_draw_color(60, 68, 80)

    # Top header banner
    pdf.set_fill_color(24, 46, 82)
    pdf.rect(24, 20, 744, 30, style="F")
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 13)
    pdf.set_xy(34, 27)
    pdf.cell(400, 16, "PHASED ARRAY ULTRASONIC TESTING (PAUT) SUMMARY REPORT")
    pdf.set_font("Helvetica", "", 9)
    pdf.set_xy(460, 28)
    pdf.cell(300, 14, _safe(f"{spec.nde_company}  |  {spec.nde_city}"), align="R")
    pdf.set_text_color(18, 24, 32)

    # Metadata 3-column strip
    y = 56
    meta_rows = [
        (f"Report No: {t['report_number']}", f"Client: {t['client_name']}", f"Report Date: {rep_disp}"),
        (f"Project: {t['project_name']}", f"Location: {t['location']}", f"Line / Iso: {t['line_or_drawing_number']}"),
        (f"Instrument: {t['instrument_model_serial']}", f"Probe: {t['transducer_spec']}", f"Cal Due: {spec.instrument_cal_due}"),
        (f"Cal Block: {t['calibration_block']}", f"Couplant / Vel: {t['couplant']} / {t['material_velocity']}", f"Procedure: {t['test_procedure_standard']}"),
    ]
    for c1, c2, c3 in meta_rows:
        pdf.set_xy(24, y)
        s1, s2, s3 = _safe(f" {c1}"), _safe(f" {c2}"), _safe(f" {c3}")
        pdf.set_font("Helvetica", "", 7.0 if len(s1) > 48 else 7.8)
        pdf.cell(248, 15, s1, border=1)
        pdf.set_font("Helvetica", "", 7.0 if len(s2) > 52 else 7.8)
        pdf.cell(264, 15, s2, border=1)
        pdf.set_font("Helvetica", "", 6.7 if len(s3) > 46 else 7.8)
        pdf.cell(232, 15, s3, border=1)
        y += 15

    # 3-Tier Nested Headers
    y += 10
    # Column widths total = 744
    # Weld ID(58) | Wall(44) | Characterization(108) | %FSH(42) | Surf/Sub(64) | H(48) | L(48) | D(48) | X(48) | Y(48) | Result(54) | Remarks(134)
    # Sum: 58+44+108+42+64+48+48+48+48+48+54+134 = 744!
    pdf.set_fill_color(224, 232, 244)
    pdf.set_font("Helvetica", "B", 7.5)

    # Tier 1
    pdf.set_xy(24, y)
    pdf.cell(102, 14, "WELD IDENT", border=1, align="C", fill=True)
    pdf.cell(454, 14, "INDICATION DETAILS", border=1, align="C", fill=True)
    pdf.cell(188, 14, "EVALUATION", border=1, align="C", fill=True)

    # Tier 2
    pdf.set_fill_color(236, 240, 248)
    pdf.set_xy(24, y + 14)
    pdf.cell(58, 28, "Weld ID", border=1, align="C", fill=True)
    pdf.cell(44, 28, "Nom (in)", border=1, align="C", fill=True)
    pdf.cell(108, 28, "Characterization", border=1, align="C", fill=True)
    pdf.cell(42, 28, "%FSH", border=1, align="C", fill=True)
    pdf.rect(276, y + 14, 64, 28, style="DF")
    pdf.set_xy(276, y + 19)
    pdf.cell(64, 9, "Surface /", align="C")
    pdf.set_xy(276, y + 29)
    pdf.cell(64, 9, "Subsurface", align="C")
    pdf.set_xy(340, y + 14)
    pdf.cell(96, 14, "Sizing (in)", border=1, align="C", fill=True)
    pdf.cell(144, 14, "Coordinates (in)", border=1, align="C", fill=True)
    pdf.cell(54, 28, "Result", border=1, align="C", fill=True)
    pdf.cell(134, 28, "Remarks", border=1, align="C", fill=True)

    # Tier 3 (under Sizing and Coordinates)
    pdf.set_xy(340, y + 28)
    for sub in ("Height", "Length", "Depth", "X", "Y"):
        pdf.cell(48, 14, sub, border=1, align="C", fill=True)

    y += 42

    # Group rows by line_group and insert line-number sub-banners
    current_group = None
    for r in spec.rows:
        if r.line_group != current_group:
            current_group = r.line_group
            pdf.set_fill_color(240, 244, 250)
            pdf.set_font("Helvetica", "B", 8)
            pdf.set_xy(24, y)
            pdf.cell(
                744, 16,
                _safe(f"  LINE NUMBER: {current_group}   |   PIPE: {spec.pipe_size} {spec.material_grade}   |   ACCEPTANCE: {t['acceptance_criteria']}"),
                border=1, fill=True,
            )
            y += 16

        pdf.set_xy(24, y)
        pdf.set_font("Helvetica", "B", 8)
        pdf.cell(58, 19, r.item_id, border=1, align="C")
        pdf.set_font("Helvetica", "", 7.8)
        pdf.cell(44, 19, f"{r.nominal_thickness_in:.3f}", border=1, align="C")
        pdf.cell(108, 19, _safe(r.characterization), border=1, align="C")
        pdf.cell(42, 19, f"{r.pct_dac_or_fsh}%" if r.pct_dac_or_fsh else "-", border=1, align="C")
        pdf.cell(64, 19, r.surface_or_sub, border=1, align="C")
        pdf.cell(48, 19, f"{r.height_in:.2f}" if r.height_in else "-", border=1, align="C")
        pdf.cell(48, 19, f"{r.length_in:.2f}" if r.length_in else "-", border=1, align="C")
        pdf.cell(48, 19, f"{r.depth_in:.2f}" if r.depth_in else "-", border=1, align="C")
        pdf.cell(48, 19, f"{r.pos_x_in:.2f}" if r.pos_x_in else "-", border=1, align="C")
        pdf.cell(48, 19, f"{r.pos_y_in:+.2f}" if r.pos_y_in else "-", border=1, align="C")
        if r.pass_fail == "Fail":
            pdf.set_text_color(180, 24, 34)
            pdf.set_font("Helvetica", "B", 8)
        pdf.cell(54, 19, "Accept" if r.pass_fail == "Pass" else "Reject", border=1, align="C")
        pdf.set_text_color(18, 24, 32)
        pdf.set_font("Helvetica", "", 7.3)
        pdf.cell(134, 19, _safe(f" {r.remarks}"), border=1)
        y += 19

    # Level II & Level III sign-off block at bottom
    sy = 516
    pdf.rect(24, sy, 372, 68)
    pdf.rect(396, sy, 372, 68)
    pdf.set_font("Helvetica", "B", 8.5)
    pdf.set_xy(32, sy + 8)
    pdf.cell(356, 13, _safe(f"PAUT Level II Examiner: {t['inspector_name']}"))
    pdf.set_font("Helvetica", "", 8)
    pdf.set_xy(32, sy + 24)
    pdf.cell(356, 13, _safe(f"Certification #: {t['inspector_certification_number']}   |   Date: {rep_disp}"))
    pdf.set_xy(32, sy + 44)
    pdf.cell(356, 12, "Signature: _______________________________   (Verified Digital Scan)")

    pdf.set_font("Helvetica", "B", 8.5)
    pdf.set_xy(404, sy + 8)
    pdf.cell(356, 13, _safe(f"ASNT Level III Review: {spec.reviewer_name}"))
    pdf.set_font("Helvetica", "", 8)
    pdf.set_xy(404, sy + 24)
    pdf.cell(356, 13, _safe(f"Certification #: {spec.reviewer_cert}   |   Conclusion: {t['conclusion']}"))
    pdf.set_xy(404, sy + 44)
    pdf.cell(356, 12, "Level III Approval: _______________________   Date: " + rep_disp)

    pdf.output(str(out_pdf))


RENDERERS = {
    "utt_cml": _render_utt_cml,
    "uts_shear_dac": _render_uts_shear_dac,
    "paut_landscape": _render_paut_landscape,
}


def render_ut_pdf(record: UtSpec, pdf_path: Path | str) -> Path:
    """Render a synthesized UT / UTT / PAUT record to a clean vector PDF."""
    out_path = Path(pdf_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    RENDERERS[record.template](record, out_path)
    return out_path


def generate_ut_document(
    seed: str,
    out_dir: Path | str,
    *,
    level: int | str = 0,
    template: str | None = None,
    num_items: int | None = None,
    save_png: bool = True,
    **degrade_kwargs: Any,
) -> dict[str, Any]:
    lvl = parse_level(level)
    level_name = LEVEL_NAMES[lvl]
    out_root = Path(out_dir)
    out_root.mkdir(parents=True, exist_ok=True)

    spec = synthesize_ut(seed, template=template, num_items=num_items)
    safe_seed = "".join(c if c.isalnum() or c in "-_" else "_" for c in seed)
    clean_pdf = out_root / f"{safe_seed}_L0_clean.pdf"
    render_ut_pdf(spec, clean_pdf)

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
        "schema_id": "weldpoint.ut.v1",
        "track": "ut-extract",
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


def generate_and_render(
    seed: str,
    out_dir: Path | str,
    level: int | str = 0,
    **degrade_kwargs: Any,
) -> dict[str, Any]:
    template = degrade_kwargs.pop("template", None)
    num_items = degrade_kwargs.pop("num_items", None)
    save_png = degrade_kwargs.pop("save_png", True)
    return generate_ut_document(
        seed,
        out_dir,
        level=level,
        template=template,
        num_items=num_items,
        save_png=save_png,
        **degrade_kwargs,
    )


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--seed", required=True, help="Deterministic seed (e.g. practice-ut-0001)")
    p.add_argument("--out-dir", type=Path, required=True, help="Output directory")
    p.add_argument("--level", default="0", help="0/digital-clean, 1/raster-clean, 2/scan-light, 3/scan-bad")
    p.add_argument("--template", default=None, choices=TEMPLATES)
    p.add_argument("--num-items", type=int, default=None, help="Override reading/indication row count")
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
    meta = generate_ut_document(
        args.seed,
        args.out_dir,
        level=args.level,
        template=args.template,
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
