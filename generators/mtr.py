"""Seed-derived synthetic Mill Test Report (MTR / CMTR) generator (MTR-Extract).

Generates deterministic, domain-valid MTRs matching
``generators/schemas/mtr.schema.json`` across 4 distinct mill layout archetypes
and all 4 output quality levels (via ``generators/degrade.py``).

Usage:
    python -m generators.mtr --seed practice-mtr-0001 --level scan-bad --out-dir tmp/mtr_demo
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

from generators.degrade import (
    LEVEL_NAMES,
    degrade_pdf,
    draw_highlighter_swipe,
    parse_level,
)

TEMPLATES = ("boxed_grid_cmtr", "two_col_vertical", "compact_forged", "monospace_cmtr")

MILLS = [
    ("Allegheny Seamless Tube & Pipe Co.", "Pittsburgh, PA", "USA"),
    ("Brazos Valley Forgings Inc.", "Houston, TX", "USA"),
    ("Keystone Alloy & Flange Works", "Allentown, PA", "USA"),
    ("Northshore Stainless Metals LLC", "Mobile, AL", "USA"),
    ("Valdosta Forged Fittings Corp.", "Valdosta, GA", "USA"),
    ("Lombardia Acciai Tubi S.p.A.", "Brescia, Italy", "Italy"),
    ("Kansai Precision Pipe Works Ltd.", "Osaka, Japan", "Japan"),
    ("Rheinland Rohrwerk GmbH", "Dusseldorf, Germany", "Germany"),
]

CUSTOMERS = [
    "Tri-County Pipe & Supply LP",
    "Gulfstream Industrial Distribution",
    "Great Lakes Mechanical Supply Co.",
    "Mid-Continent Process Piping Supply",
    "Sabine Basin Fabricators LLC",
]

INSPECTORS = [
    "Robert Holloway", "Sandra Kowalczyk", "David Morales",
    "Patricia Lindholm", "Kenneth Osei", "Laura Callahan",
    "Thomas Takahashi", "Rebecca Alvarez",
]

# Realistic metallurgy specs: (code_spec, grade, mat_type_options, chem_ranges, mech_ranges, tests)
ALLOY_SPECS = [
    (
        "ASTM A106 / ASME SA106-2025",
        "A106 Gr. B",
        [("Pipe", "NPS 4 SCH 40 SMLS PIPE"), ("Pipe", "NPS 6 SCH 80 SMLS PIPE"), ("Pipe", "NPS 8 SCH 40 SMLS PIPE")],
        {"C": (0.16, 0.24), "Mn": (0.72, 1.02), "P": (0.008, 0.022), "S": (0.005, 0.018), "Si": (0.18, 0.30), "Cr": (0.04, 0.14), "Ni": (0.04, 0.12), "Mo": (0.01, 0.05), "Cu": (0.05, 0.18), "V": (0.002, 0.02)},
        {"ts_psi": (64000, 79000), "ys_psi": (39000, 52000), "el_pct": (28.0, 38.0), "ra_pct": (55.0, 72.0), "hbw": (132, 168)},
        "Chemical Analysis, Tensile, Flattening, Hydrostatic",
        "Normalized",
    ),
    (
        "ASTM A105 / ASME SA105-2025",
        "A105N",
        [("Flange", "NPS 4 150# WN RF FLANGE SCH 40"), ("Fitting", "NPS 1 3000# THRD COUPLING"), ("Olet", "NPS 6 X 2 3000# SOCKOLET")],
        {"C": (0.17, 0.23), "Mn": (0.80, 1.05), "P": (0.006, 0.020), "S": (0.006, 0.020), "Si": (0.18, 0.29), "Cr": (0.05, 0.14), "Ni": (0.05, 0.15), "Mo": (0.01, 0.05), "Cu": (0.08, 0.20), "V": (0.003, 0.02)},
        {"ts_psi": (71000, 84000), "ys_psi": (42000, 54000), "el_pct": (30.0, 39.0), "ra_pct": (58.0, 70.0), "hbw": (137, 174)},
        "Chemical Analysis, Tensile, Brinell Hardness",
        "Normalized @ 1650F",
    ),
    (
        "ASTM A234 / ASME SA234-2024",
        "A234 WPB",
        [("Fitting", "NPS 6 SCH 40 BW 90 LR ELL"), ("Fitting", "NPS 4 SCH 80 BW TEE"), ("Fitting", "NPS 6 X 4 SCH 40 BW CONC REDUCER")],
        {"C": (0.16, 0.23), "Mn": (0.75, 1.04), "P": (0.008, 0.022), "S": (0.005, 0.019), "Si": (0.18, 0.30), "Cr": (0.05, 0.16), "Ni": (0.04, 0.14), "Mo": (0.01, 0.06), "Cu": (0.05, 0.18), "V": (0.002, 0.02)},
        {"ts_psi": (66000, 81000), "ys_psi": (40000, 53000), "el_pct": (29.0, 38.0), "ra_pct": (56.0, 71.0), "hbw": (136, 172)},
        "Chemical Analysis, Tensile, Hardness, Visual/Dimensional",
        "Normalized @ 1675F",
    ),
    (
        "ASTM A312 / ASME SA312-2024",
        "TP304/TP304L",
        [("Pipe", 'NPS 10 SCH 10S WELDED PIPE'), ("Pipe", "NPS 3 SCH 40S SMLS PIPE"), ("Pipe", "NPS 6 SCH 40S WELDED PIPE")],
        {"C": (0.015, 0.028), "Mn": (1.40, 1.85), "P": (0.020, 0.038), "S": (0.003, 0.015), "Si": (0.35, 0.65), "Cr": (18.05, 18.80), "Ni": (8.05, 8.65), "Mo": (0.18, 0.45), "Cu": (0.15, 0.40), "V": (0.02, 0.06)},
        {"ts_psi": (84000, 96000), "ys_psi": (38000, 48000), "el_pct": (46.0, 58.0), "ra_pct": (65.0, 76.0), "hbw": (148, 178)},
        "Chemical Analysis, Tensile, Hardness, Hydrostatic, Face Bend",
        "Solution Annealed @ 1925F, Water Quench",
    ),
    (
        "ASTM A182 / ASME SA182-2024",
        "F316/F316L",
        [("Fitting", "NPS 2 X 1 SCH 160 SW REDUCER"), ("Flange", "NPS 3 300# WN RF FLANGE SCH 40S"), ("Fitting", "NPS 1 3000# SW 90 ELL")],
        {"C": (0.012, 0.026), "Mn": (1.50, 1.88), "P": (0.018, 0.034), "S": (0.004, 0.022), "Si": (0.30, 0.60), "Cr": (16.40, 17.40), "Ni": (10.10, 10.90), "Mo": (2.02, 2.35), "Cu": (0.20, 0.42), "V": (0.02, 0.06)},
        {"ts_psi": (83000, 95000), "ys_psi": (39000, 49000), "el_pct": (45.0, 56.0), "ra_pct": (66.0, 76.0), "hbw": (152, 188)},
        "Chemical Analysis, Tensile, Hardness, PMI, Corrosion Practice E",
        "Solution Annealed @ 1922F, Water Quench",
    ),
    (
        "ASTM A335 / ASME SA335-2024",
        "P11",
        [("Pipe", "NPS 6 SCH 80 SMLS ALLOY PIPE"), ("Pipe", "NPS 4 SCH XS SMLS ALLOY PIPE")],
        {"C": (0.09, 0.14), "Mn": (0.38, 0.58), "P": (0.008, 0.020), "S": (0.004, 0.016), "Si": (0.55, 0.85), "Cr": (1.08, 1.38), "Ni": (0.08, 0.22), "Mo": (0.48, 0.60), "Cu": (0.05, 0.18), "V": (0.005, 0.02)},
        {"ts_psi": (68000, 82000), "ys_psi": (41000, 54000), "el_pct": (26.0, 35.0), "ra_pct": (58.0, 72.0), "hbw": (140, 175)},
        "Chemical Analysis, Tensile, Hardness, PMI, Hydrostatic",
        "Normalized & Tempered @ 1325F",
    ),
]

ACCEPTANCE_CRITERIA_POOL = [
    "ASME B31.3 / NACE MR0175",
    "EN 10204 Type 3.1 / ASME Section II",
    "ASME B16.9 & NACE MR0175/ISO 15156",
    "ASTM/ASME specification limits; no weld repair permitted",
]

DISCLAIMERS_POOL = [
    "This report shall not be altered or reproduced except in full without written approval. Results apply only to the heats listed.",
    "Material was not exposed to mercury or any low-melting metal alloy during processing. No weld repair has been performed.",
    "Synthetic benchmark material test report generated for AI evaluation; not valid for fabrication or pressure equipment.",
]

DATE_FORMATS = ("iso", "us_slash", "dd_mon_yyyy")


def _rng_for_seed(seed: str) -> random.Random:
    digest = hashlib.sha256(f"weldpoint.mtr.v1|{seed}".encode("utf-8")).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))


def _format_date(d: date, style: str) -> str:
    if style == "iso":
        return d.strftime("%Y-%m-%d")
    if style == "us_slash":
        return d.strftime("%m/%d/%Y")
    return d.strftime("%d-%b-%Y")


def _safe(text: str) -> str:
    return text.replace("\u2014", "-").replace("\u2013", "-").replace("\u00b0", " deg ")


def _draw_barcode(pdf: FPDF, x: float, y: float, w: float, h: float, seed_str: str) -> None:
    rng = _rng_for_seed(f"barcode|{seed_str}")
    pdf.set_fill_color(20, 20, 20)
    cx = x
    while cx < x + w - 2:
        bar_w = rng.choice([0.8, 1.3, 2.0, 2.6])
        gap_w = rng.choice([0.8, 1.2, 1.8])
        if cx + bar_w <= x + w:
            pdf.rect(cx, y, bar_w, h, style="F")
        cx += bar_w + gap_w


@dataclass
class MtrItemDetail:
    heat_number: str
    material_type: str
    material_description: str
    material_grade: str
    tests_performed: str
    test_results: str
    qty: int
    chem: dict[str, float]
    ce_long: float
    ts_psi: int
    ys_psi: int
    el_pct: float
    ra_pct: float
    hbw: int


@dataclass
class MtrSpec:
    seed: str
    template: str
    date_style: str
    mill_city: str
    customer_name: str
    po_number: str
    order_number: str
    cert_number: str
    printed_date: str
    heat_treatment: str
    use_highlighter: bool
    highlight_color: str
    items: list[MtrItemDetail]
    truth: dict[str, Any]


def synthesize_mtr(seed: str, *, template: str | None = None, num_items: int | None = None) -> MtrSpec:
    rng = _rng_for_seed(seed)
    chosen_template = template if template in TEMPLATES else rng.choice(TEMPLATES)
    if template is not None and template not in TEMPLATES:
        raise ValueError(f"Unknown template {template!r}; expected one of {TEMPLATES}")

    mill_name, mill_city, country = rng.choice(MILLS)
    code_spec, grade, mat_options, chem_ranges, mech_ranges, tests_perf, heat_treat = rng.choice(ALLOY_SPECS)

    # Single-heat most common, multi-heat (2-3 rows) on ~35% of sheets
    if num_items is None:
        n_items = 1 if chosen_template in ("boxed_grid_cmtr", "two_col_vertical") else rng.choice([1, 1, 2, 3])
    else:
        n_items = max(1, min(4, int(num_items)))

    test_day = date(2024, 1, 15) + timedelta(days=rng.randint(0, 950))
    print_day = test_day + timedelta(days=rng.randint(2, 45))
    date_style = rng.choice(DATE_FORMATS)
    is_cert = rng.random() < 0.85
    cert_num = f"MTR-{test_day.strftime('%y')}-{rng.randint(10000, 99999)}"
    if is_cert:
        cert_info = f"EN 10204 Type 3.1 Certified Material Test Report #{cert_num}"
    else:
        cert_info = f"Informational Mill Summary #{cert_num} (Uncertified Copy)"

    items: list[MtrItemDetail] = []
    tested_items_truth: list[dict[str, str]] = []
    for idx in range(n_items):
        mat_type, mat_desc = mat_options[idx % len(mat_options)]
        heat_style = rng.choice([
            f"{rng.randint(100000, 999999)}",
            f"{rng.choice('ABCDEFGHJKMNPQRSTVWXYZ')}{rng.randint(100, 999)}{rng.choice('ABCDEFGHJKMNPQ')}",
            f"{rng.randint(10, 99)}{rng.choice(['RRR', 'KLM', 'TWP', 'BXA'])}",
            f"H{rng.randint(10000, 99999)}",
        ])
        chem = {el: round(rng.uniform(lo, hi), 4) for el, (lo, hi) in chem_ranges.items()}
        ce_long = round(
            chem["C"] + chem["Mn"] / 6.0 + (chem["Cr"] + chem["Mo"] + chem["V"]) / 5.0 + (chem["Ni"] + chem["Cu"]) / 15.0,
            4,
        )
        ts = rng.randint(*mech_ranges["ts_psi"])
        ys = rng.randint(*mech_ranges["ys_psi"])
        el = round(rng.uniform(*mech_ranges["el_pct"]), 1)
        ra = round(rng.uniform(*mech_ranges["ra_pct"]), 1)
        hbw = rng.randint(*mech_ranges["hbw"])
        qty = rng.choice([1, 2, 4, 6, 12, 24])

        items.append(
            MtrItemDetail(
                heat_number=heat_style,
                material_type=mat_type,
                material_description=mat_desc,
                material_grade=grade,
                tests_performed=tests_perf,
                test_results="Pass",
                qty=qty,
                chem=chem,
                ce_long=ce_long,
                ts_psi=ts,
                ys_psi=ys,
                el_pct=el,
                ra_pct=ra,
                hbw=hbw,
            )
        )
        tested_items_truth.append({
            "heat_number": heat_style,
            "material_type": mat_type,
            "material_description": mat_desc,
            "material_grade": grade,
            "tests_performed": tests_perf,
            "test_results": "Pass",
        })

    truth = {
        "manufacturer_name": mill_name,
        "country_of_origin": country,
        "test_date": test_day.isoformat(),
        "inspector_name": rng.choice(INSPECTORS),
        "governing_code_spec_standard": code_spec,
        "acceptance_criteria": rng.choice(ACCEPTANCE_CRITERIA_POOL),
        "disclaimers": rng.choice(DISCLAIMERS_POOL),
        "is_certified": is_cert,
        "certification_information": cert_info,
        "tested_items": tested_items_truth,
    }

    return MtrSpec(
        seed=seed,
        template=chosen_template,
        date_style=date_style,
        mill_city=mill_city,
        customer_name=rng.choice(CUSTOMERS),
        po_number=f"PO-{rng.randint(200000, 999999)}",
        order_number=f"{rng.randint(100000, 999999)}",
        cert_number=cert_num,
        printed_date=_format_date(print_day, date_style),
        heat_treatment=heat_treat,
        use_highlighter=rng.random() < 0.45,
        highlight_color=rng.choice(["yellow", "pink"]),
        items=items,
        truth=truth,
    )


def _render_boxed_grid_cmtr(spec: MtrSpec, out_pdf: Path) -> None:
    t = spec.truth
    it = spec.items[0]
    test_disp = _format_date(date.fromisoformat(t["test_date"]), spec.date_style)

    pdf = FPDF(unit="pt", format="letter")
    pdf.set_auto_page_break(False)
    pdf.add_page()
    pdf.set_text_color(20, 24, 30)
    pdf.set_draw_color(30, 34, 40)

    # Top header with mill name & boxed Certified/Informational banner
    pdf.set_font("Helvetica", "B", 13)
    pdf.set_xy(40, 34)
    pdf.cell(260, 16, _safe(t["manufacturer_name"].upper()))
    pdf.set_font("Helvetica", "", 8.5)
    pdf.set_xy(40, 52)
    pdf.cell(260, 12, _safe(f"{spec.mill_city}  |  Origin: {t['country_of_origin']}"))

    banner = "Certified Material Test Report" if t["is_certified"] else "Material Test Report (Uncertified)"
    pdf.set_font("Helvetica", "B", 13)
    pdf.set_xy(308, 36)
    pdf.cell(264, 24, banner, border=1, align="C")

    # Dual date line (Printed vs Certified/Test Date distractor!)
    pdf.line(40, 74, 572, 74)
    pdf.set_font("Helvetica", "", 8.5)
    pdf.set_xy(40, 78)
    pdf.cell(180, 13, f"Printed: {spec.printed_date}")
    pdf.set_xy(230, 78)
    pdf.cell(200, 13, f"Test / Certified Date: {test_disp}")

    # Customer / PO / Heat / Material block
    y = 104
    pdf.set_font("Helvetica", "B", 9)
    pdf.set_xy(40, y)
    pdf.cell(170, 13, "Customer")
    pdf.set_xy(225, y)
    pdf.cell(160, 13, f"P.O.  {spec.po_number}")
    pdf.set_xy(420, y)
    if spec.use_highlighter:
        draw_highlighter_swipe(pdf, 475, y - 1, 90, 15, spec.highlight_color)
    pdf.cell(152, 13, f"Heat No:  {it.heat_number}")

    pdf.set_font("Helvetica", "", 9)
    pdf.set_xy(40, y + 15)
    pdf.cell(170, 13, _safe(spec.customer_name))
    pdf.set_xy(225, y + 15)
    pdf.cell(180, 13, _safe(f"Spec: {t['governing_code_spec_standard']}"))
    pdf.set_xy(420, y + 15)
    pdf.cell(152, 13, f"Order #:  {spec.order_number}")

    pdf.set_xy(40, y + 34)
    pdf.set_font("Helvetica", "B", 9)
    pdf.cell(140, 13, f"Type: {it.material_type}")
    pdf.set_xy(190, y + 34)
    pdf.cell(120, 13, f"Grade: {it.material_grade}")
    pdf.set_xy(320, y + 34)
    if spec.use_highlighter:
        draw_highlighter_swipe(pdf, 320, y + 33, 245, 15, spec.highlight_color)
    pdf.set_font("Helvetica", "", 9)
    pdf.cell(252, 13, _safe(f"Description: {it.material_description}"))

    # Chemical Properties boxed grid
    y = 172
    pdf.set_font("Helvetica", "B", 9.5)
    pdf.set_xy(40, y)
    pdf.cell(250, 14, "Chemical Properties (%)")
    y += 16
    row1 = ["C", "Mn", "P", "S", "Si", "Cu", "Ni", "Cr"]
    pdf.set_xy(40, y)
    pdf.set_font("Helvetica", "B", 8.5)
    for el in row1:
        pdf.cell(48, 16, el, border=1, align="C")
    pdf.set_xy(448, y)
    pdf.cell(124, 16, "C Eq. Long", border=1, align="C")
    y += 16
    pdf.set_xy(40, y)
    pdf.set_font("Helvetica", "", 8.5)
    for el in row1:
        pdf.cell(48, 16, f"{it.chem[el]:.4f}", border=1, align="C")
    pdf.set_xy(448, y)
    pdf.cell(124, 16, f"{it.ce_long:.4f}", border=1, align="C")

    y += 22
    row2 = ["Mo", "V", "Co", "Al", "Nb", "N", "Pb", "Sn"]
    pdf.set_xy(40, y)
    pdf.set_font("Helvetica", "B", 8.5)
    for el in row2:
        pdf.cell(48, 16, el, border=1, align="C")
    y += 16
    pdf.set_xy(40, y)
    pdf.set_font("Helvetica", "", 8.5)
    for el in row2:
        val = f"{it.chem[el]:.4f}" if el in it.chem else ""
        pdf.cell(48, 16, val, border=1, align="C")

    # Mechanical Properties
    y += 26
    pdf.set_font("Helvetica", "B", 9.5)
    pdf.set_xy(40, y)
    pdf.cell(260, 14, "Mechanical Properties")
    y += 16
    mech_cols = [
        ("Tensile (PSI)", f"{it.ts_psi}", 88),
        ("Yield (PSI)", f"{it.ys_psi}", 88),
        ("Elong. % (2in)", f"{it.el_pct:.1f}", 88),
        ("R of A %", f"{it.ra_pct:.1f}", 72),
        ("HBW", f"{it.hbw}", 64),
        ("Result", it.test_results.upper(), 132),
    ]
    pdf.set_xy(40, y)
    pdf.set_font("Helvetica", "B", 8.5)
    for lbl, _v, cw in mech_cols:
        pdf.cell(cw, 16, lbl, border=1, align="C")
    y += 16
    pdf.set_xy(40, y)
    pdf.set_font("Helvetica", "", 9)
    for _lbl, v, cw in mech_cols:
        pdf.cell(cw, 17, v, border=1, align="C")

    # Intentionally blank Charpy table (classic real-world zero-hallucination test!)
    y += 28
    pdf.set_font("Helvetica", "B", 9)
    pdf.set_xy(40, y)
    pdf.cell(260, 13, "Charpy Minimum Impact - ft/lbs (If Required)")
    y += 15
    pdf.set_xy(40, y)
    pdf.set_font("Helvetica", "B", 8)
    for lbl in ("Test 1", "Test 2", "Test 3", "Average", "Test Temp.", "Test Size"):
        pdf.cell(88, 15, lbl, border=1, align="C")
    y += 15
    pdf.set_xy(40, y)
    for _ in range(6):
        pdf.cell(88, 16, "", border=1)

    # Certification & disclaimers prose
    y += 32
    pdf.set_font("Helvetica", "", 8.8)
    pdf.set_xy(40, y)
    pdf.multi_cell(
        532, 13,
        _safe(
            f"Tests Performed: {it.tests_performed}. Heat Treatment: {spec.heat_treatment}.\n"
            f"Acceptance Criteria: {t['acceptance_criteria']}.\n"
            f"Certification: {t['certification_information']}.\n"
            f"Country of Origin: {t['country_of_origin']}.\n"
            f"Disclaimer: {t['disclaimers']}"
        ),
    )

    y = 690
    pdf.line(40, y, 270, y)
    pdf.set_font("Helvetica", "B", 9)
    pdf.set_xy(40, y + 6)
    pdf.cell(230, 13, _safe(f"Quality Inspector: {t['inspector_name']}"))
    pdf.set_xy(340, y + 6)
    pdf.cell(232, 13, _safe(f"Cert #: {spec.cert_number}"), align="R")

    pdf.output(str(out_pdf))


def _render_two_col_vertical(spec: MtrSpec, out_pdf: Path) -> None:
    t = spec.truth
    it = spec.items[0]
    test_disp = _format_date(date.fromisoformat(t["test_date"]), spec.date_style)

    pdf = FPDF(unit="pt", format="letter")
    pdf.set_auto_page_break(False)
    pdf.add_page()
    pdf.set_text_color(18, 22, 28)
    pdf.set_draw_color(40, 44, 52)

    pdf.set_font("Helvetica", "B", 15)
    pdf.set_xy(42, 34)
    pdf.cell(250, 18, _safe(t["manufacturer_name"]))
    pdf.set_font("Helvetica", "", 8.5)
    pdf.set_xy(42, 54)
    pdf.cell(250, 12, _safe(spec.mill_city))

    pdf.set_font("Times", "B", 17)
    pdf.set_xy(190, 74)
    pdf.cell(230, 20, "MILL TEST REPORT" if t["is_certified"] else "MILL DATA SHEET", align="C")

    pdf.set_font("Helvetica", "", 8.5)
    pdf.set_xy(410, 34)
    pdf.cell(160, 12, f"CERT ID: {spec.cert_number}", align="R")
    pdf.set_xy(410, 48)
    pdf.cell(160, 12, f"ORDER / RLS: {spec.order_number}", align="R")

    # Sold-to left, barcode right
    pdf.set_font("Helvetica", "B", 8.5)
    pdf.set_xy(42, 108)
    pdf.cell(200, 12, "SOLD TO:")
    pdf.set_font("Helvetica", "", 8.5)
    pdf.set_xy(42, 121)
    pdf.cell(220, 12, _safe(spec.customer_name))
    _draw_barcode(pdf, 345, 106, 225, 28, spec.seed)

    # Boxed PO / Grade / Heat No / Description / Engineering bands
    y = 148
    pdf.rect(42, y, 528, 86)
    pdf.line(210, y, 210, y + 26)
    pdf.line(385, y, 385, y + 26)
    pdf.line(42, y + 26, 570, y + 26)
    pdf.line(42, y + 52, 570, y + 52)

    pdf.set_font("Helvetica", "B", 7.5)
    pdf.set_xy(46, y + 2)
    pdf.cell(160, 10, "CUSTOMER P.O.")
    pdf.set_xy(214, y + 2)
    pdf.cell(165, 10, "MATERIAL TYPE / GRADE")
    pdf.set_xy(389, y + 2)
    pdf.cell(170, 10, "HEAT NO.")
    pdf.set_font("Helvetica", "", 9.5)
    pdf.set_xy(46, y + 13)
    pdf.cell(160, 12, spec.po_number)
    pdf.set_xy(214, y + 13)
    pdf.cell(165, 12, _safe(f"{it.material_type} - {it.material_grade}"))
    pdf.set_xy(389, y + 13)
    pdf.cell(170, 12, it.heat_number)

    pdf.set_font("Helvetica", "", 9)
    pdf.set_xy(46, y + 32)
    pdf.cell(520, 14, _safe(f"DESCRIPTION: {it.material_description}  (QTY: {it.qty})"))
    pdf.set_xy(46, y + 56)
    pdf.cell(520, 12, _safe(f"ENGINEERING / CODE: {t['governing_code_spec_standard']}   |   ACCEPTANCE: {t['acceptance_criteria']}"))
    pdf.set_xy(46, y + 70)
    pdf.cell(520, 12, _safe(f"HEAT TREAT: {spec.heat_treatment}"))

    # Two-column vertical Chemical (full English element names + Country of Origin) vs Mechanical
    y = 248
    pdf.rect(42, y, 528, 224)
    pdf.line(306, y, 306, y + 224)
    pdf.line(42, y + 20, 570, y + 20)
    pdf.set_font("Times", "B", 10.5)
    pdf.set_xy(42, y + 4)
    pdf.cell(264, 14, "Chemical", align="C")
    pdf.set_xy(306, y + 4)
    pdf.cell(264, 14, "Mechanical", align="C")

    full_names = [
        ("Carbon", f"{it.chem['C']:.3f}"),
        ("Manganese", f"{it.chem['Mn']:.2f}"),
        ("Phosphorus", f"{it.chem['P']:.3f}"),
        ("Sulfur", f"{it.chem['S']:.3f}"),
        ("Silicon", f"{it.chem['Si']:.2f}"),
        ("Nickel", f"{it.chem['Ni']:.2f}"),
        ("Chromium", f"{it.chem['Cr']:.2f}"),
        ("Molybdenum", f"{it.chem['Mo']:.2f}"),
        ("Copper", f"{it.chem['Cu']:.2f}"),
        ("Country of Origin", t["country_of_origin"]),
    ]
    mech_rows = [
        ("Tensile (PSI)", str(it.ts_psi)),
        ("Yield (PSI)", str(it.ys_psi)),
        ("Elongation (%)", f"{it.el_pct:.1f}"),
        ("Reduction of Area (%)", f"{it.ra_pct:.1f}"),
        ("Hardness (HBW)", str(it.hbw)),
        ("Carbon Equivalent", f"{it.ce_long:.4f}"),
        ("Tests Performed", it.tests_performed[:30]),
        ("Overall Test Result", it.test_results),
    ]
    yy = y + 26
    pdf.set_font("Times", "", 9.5)
    for idx in range(len(full_names)):
        lbl, val = full_names[idx]
        pdf.set_xy(52, yy)
        pdf.cell(135, 16, lbl)
        pdf.cell(110, 16, _safe(val))
        if idx < len(mech_rows):
            ml, mv = mech_rows[idx]
            pdf.set_xy(316, yy)
            pdf.cell(145, 16, ml)
            pdf.cell(100, 16, _safe(mv))
        yy += 18

    # Dense disclaimer & certification box
    y = 482
    pdf.rect(42, y, 528, 224)
    pdf.set_font("Times", "", 8.5)
    pdf.set_xy(50, y + 10)
    pdf.multi_cell(
        512, 12.5,
        _safe(
            f"{t['disclaimers']}\n"
            f"Certification: {t['certification_information']}.\n"
            f"Tests Performed: {it.tests_performed} — Result: {it.test_results}.\n"
            f"Governing Standard: {t['governing_code_spec_standard']}. Acceptance Criteria: {t['acceptance_criteria']}.\n"
            f"Country of Origin: {t['country_of_origin']} (Melted & Manufactured)."
        ),
    )

    pdf.set_font("Times", "B", 9.5)
    pdf.set_xy(340, y + 148)
    pdf.cell(220, 14, f"Test / Certification Date: {test_disp}", align="R")
    pdf.line(370, y + 190, 558, y + 190)
    pdf.set_font("Times", "", 9.5)
    pdf.set_xy(370, y + 194)
    pdf.cell(188, 14, _safe(f"{t['inspector_name']} - QA Manager"), align="C")

    pdf.output(str(out_pdf))


def _render_compact_forged(spec: MtrSpec, out_pdf: Path) -> None:
    t = spec.truth
    test_disp = _format_date(date.fromisoformat(t["test_date"]), spec.date_style)

    pdf = FPDF(unit="pt", format="letter")
    pdf.set_auto_page_break(False)
    pdf.add_page()
    pdf.set_text_color(24, 28, 34)
    pdf.set_draw_color(45, 50, 58)

    pdf.set_font("Helvetica", "B", 16)
    pdf.set_xy(40, 34)
    pdf.cell(532, 20, "MILL TEST REPORTS", align="C")
    pdf.set_font("Helvetica", "", 9.5)
    pdf.set_xy(40, 56)
    pdf.cell(532, 14, _safe(f"{t['manufacturer_name']}  -  {spec.mill_city} ({t['country_of_origin']})"), align="C")

    # Faint gray subheader mimicking real-world faded lab forms
    pdf.set_text_color(140, 145, 152)
    pdf.set_font("Helvetica", "B", 9)
    pdf.set_xy(40, 76)
    pdf.cell(532, 12, "CERTIFIED MILL TEST REPORT" if t["is_certified"] else "UNCERTIFIED MILL DATA SUMMARY", align="C")
    pdf.set_text_color(24, 28, 34)

    pdf.set_font("Helvetica", "", 9.5)
    pdf.set_xy(42, 98)
    pdf.cell(340, 14, _safe(f"Customer: {spec.customer_name}   PO: {spec.po_number}"))
    pdf.set_xy(400, 98)
    pdf.cell(170, 14, f"Test Date: {test_disp}", align="R")

    y = 124
    for it in spec.items:
        if spec.use_highlighter:
            draw_highlighter_swipe(pdf, 42, y, 92, 16, spec.highlight_color)
        pdf.set_font("Helvetica", "B", 9.5)
        pdf.set_xy(44, y + 1)
        pdf.cell(100, 14, f"HEAT: {it.heat_number}")
        pdf.set_xy(150, y + 1)
        pdf.cell(420, 14, _safe(f"{it.material_type} | {it.material_grade} | {it.material_description}"))
        y += 18

        # Compact alternating [EL | VAL] boxed rows
        pairs1 = [("C", it.chem["C"]), ("MN", it.chem["Mn"]), ("P", it.chem["P"]), ("S", it.chem["S"]), ("SI", it.chem["Si"])]
        pairs2 = [("NI", it.chem["Ni"]), ("CR", it.chem["Cr"]), ("MO", it.chem["Mo"]), ("CU", it.chem["Cu"]), ("V", it.chem["V"])]
        for row_pairs in (pairs1, pairs2):
            pdf.set_xy(44, y)
            for el, val in row_pairs:
                pdf.set_font("Helvetica", "B", 8.5)
                pdf.cell(28, 16, el, border=1, align="C")
                pdf.set_font("Helvetica", "", 8.5)
                pdf.cell(77, 16, f"{val:.3f}", border=1, align="C")
            y += 16

        pdf.set_xy(44, y)
        pdf.set_font("Helvetica", "", 8.5)
        pdf.cell(
            525, 16,
            f"CE(LONG)={it.ce_long:.3f}   T/S(PSI) {it.ts_psi}   Y/S(PSI) {it.ys_psi}   EL(%) {it.el_pct:.1f}   RA(%) {it.ra_pct:.1f}   HBW {it.hbw}",
            border=1,
        )
        y += 16
        pdf.set_xy(44, y)
        pdf.cell(525, 16, _safe(f"TESTS: {it.tests_performed}   |   RESULT: {it.test_results.upper()}"), border=1)
        y += 26

    # Numbered clauses
    y = max(y + 10, 480)
    clauses = [
        f"1. GOVERNING SPEC: {t['governing_code_spec_standard']}.",
        f"2. HEAT TREATMENT: {spec.heat_treatment}. COUNTRY OF ORIGIN: {t['country_of_origin'].upper()}.",
        f"3. CERTIFICATION: {t['certification_information']}.",
        f"4. ACCEPTANCE CRITERIA: {t['acceptance_criteria']}.",
        f"5. DISCLAIMER: {t['disclaimers']}",
    ]
    pdf.set_font("Helvetica", "", 8.8)
    pdf.set_xy(44, y)
    pdf.multi_cell(524, 13.5, _safe("\n".join(clauses)))

    pdf.set_font("Helvetica", "B", 9)
    pdf.set_xy(44, 715)
    pdf.cell(300, 14, _safe(f"INSPECTOR / QA: {t['inspector_name']}"))
    pdf.set_xy(350, 715)
    pdf.cell(218, 14, "ELECTRONICALLY SUBMITTED.", align="R")

    pdf.output(str(out_pdf))


def _render_monospace_cmtr(spec: MtrSpec, out_pdf: Path) -> None:
    t = spec.truth
    test_disp = _format_date(date.fromisoformat(t["test_date"]), spec.date_style)

    pdf = FPDF(unit="pt", format="letter")
    pdf.set_auto_page_break(False)
    pdf.add_page()
    pdf.set_text_color(18, 18, 18)

    pdf.set_font("Courier", "B", 13)
    pdf.set_xy(40, 36)
    pdf.cell(532, 16, _safe(t["manufacturer_name"].upper()), align="C")
    pdf.set_font("Courier", "", 9)
    pdf.set_xy(40, 54)
    pdf.cell(532, 12, _safe(spec.mill_city), align="C")
    pdf.set_font("Courier", "B", 11)
    pdf.set_xy(40, 74)
    title = "C E R T I F I E D   M A T E R I A L   T E S T   R E P O R T" if t["is_certified"] else "M A T E R I A L   T E S T   R E P O R T"
    pdf.cell(532, 14, title, border="B", align="C")

    pdf.set_font("Courier", "", 9.5)
    pdf.set_xy(40, 100)
    pdf.cell(310, 14, _safe(f"SOLD TO: {spec.customer_name}"))
    pdf.set_xy(360, 100)
    pdf.cell(212, 14, f"P.O. {spec.po_number}")
    pdf.set_xy(40, 114)
    pdf.cell(310, 14, _safe(f"SPEC: {t['governing_code_spec_standard']}"))
    pdf.set_xy(360, 114)
    pdf.cell(212, 14, f"TEST DATE: {test_disp}")

    y = 140
    for it in spec.items:
        pdf.set_font("Courier", "B", 9.5)
        if spec.use_highlighter:
            draw_highlighter_swipe(pdf, 40, y, 130, 14, spec.highlight_color)
        pdf.set_xy(40, y)
        pdf.cell(165, 14, f"HEAT CODE: {it.heat_number}")
        pdf.cell(185, 14, _safe(f"MATERIAL: {it.material_grade}"))
        pdf.cell(182, 14, f"TYPE: {it.material_type}  QTY: {it.qty}")
        y += 15
        pdf.set_font("Courier", "", 9)
        pdf.set_xy(40, y)
        pdf.cell(532, 13, _safe(f"ITEM: {it.material_description}"))
        y += 16
        pdf.set_font("Courier", "B", 8.5)
        pdf.set_xy(40, y)
        pdf.cell(532, 12, "CHEMICAL ANALYSIS", align="C")
        y += 13
        els = ["C", "Mn", "P", "S", "Si", "Ni", "Cr", "Mo", "Cu", "V"]
        pdf.set_xy(40, y)
        pdf.cell(532, 12, "  ".join(f"{e:>5}" for e in els))
        y += 12
        pdf.set_font("Courier", "", 8.5)
        pdf.set_xy(40, y)
        pdf.cell(532, 12, "  ".join(f"{it.chem[e]:5.3f}" for e in els))
        y += 16
        pdf.set_font("Courier", "B", 8.5)
        pdf.set_xy(40, y)
        pdf.cell(532, 12, "PHYSICAL ANALYSIS", align="C")
        y += 13
        pdf.set_font("Courier", "", 8.5)
        pdf.set_xy(40, y)
        pdf.cell(
            532, 12,
            f"YS(PSI): {it.ys_psi}   TS(PSI): {it.ts_psi}   %EL: {it.el_pct:.1f}   %RA: {it.ra_pct:.1f}   HBW: {it.hbw}   RESULT: {it.test_results.upper()}",
        )
        y += 13
        pdf.set_xy(40, y)
        pdf.cell(532, 12, _safe(f"TESTS PERFORMED: {it.tests_performed}"))
        y += 20

    y = max(y + 12, 460)
    pdf.set_font("Courier", "", 8.5)
    pdf.set_xy(40, y)
    pdf.multi_cell(
        532, 12.5,
        _safe(
            f"HEAT TREATMENT: {spec.heat_treatment}\n"
            f"Country of Origin: {t['country_of_origin']}. Country of Origin is Country of Melt.\n"
            f"ACCEPTANCE CRITERIA: {t['acceptance_criteria']}\n"
            f"CERTIFICATION: {t['certification_information']}\n"
            f"DISCLAIMER: {t['disclaimers'].upper()}"
        ),
    )

    pdf.set_font("Courier", "B", 9)
    pdf.set_xy(40, 680)
    pdf.cell(532, 14, "WE HEREBY CERTIFY THAT THE REPORTED FIGURES ARE CORRECT AS CONTAINED IN OUR RECORDS.")
    pdf.set_xy(40, 706)
    pdf.cell(320, 14, _safe(f"(ES-ELECTRONIC SIGNATURE)  {t['inspector_name'].upper()}"))
    pdf.set_xy(40, 720)
    pdf.cell(320, 14, "QUALITY MANAGER")

    pdf.output(str(out_pdf))


RENDERERS = {
    "boxed_grid_cmtr": _render_boxed_grid_cmtr,
    "two_col_vertical": _render_two_col_vertical,
    "compact_forged": _render_compact_forged,
    "monospace_cmtr": _render_monospace_cmtr,
}


def generate_mtr_document(
    seed: str,
    out_dir: Path | str,
    *,
    level: int | str = 0,
    template: str | None = None,
    num_items: int | None = None,
    save_png: bool = True,
) -> dict[str, Any]:
    lvl = parse_level(level)
    level_name = LEVEL_NAMES[lvl]
    out_root = Path(out_dir)
    out_root.mkdir(parents=True, exist_ok=True)

    spec = synthesize_mtr(seed, template=template, num_items=num_items)
    safe_seed = "".join(c if c.isalnum() or c in "-_" else "_" for c in seed)
    clean_pdf = out_root / f"{safe_seed}_L0_clean.pdf"
    RENDERERS[spec.template](spec, clean_pdf)

    final_pdf = out_root / f"{safe_seed}_L{lvl}_{level_name}.pdf"
    png_dir = out_root / "png" if save_png else None
    deg = degrade_pdf(clean_pdf, final_pdf, seed=seed, level=lvl, png_dir=png_dir)
    if lvl > 0 and clean_pdf.exists():
        clean_pdf.unlink()

    truth_path = out_root / f"{safe_seed}_L{lvl}_{level_name}.truth.json"
    truth_path.write_text(json.dumps(spec.truth, indent=2) + "\n", encoding="utf-8")

    meta = {
        "schema_id": "weldpoint.mtr.v1",
        "track": "mtr-extract",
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
    p.add_argument("--seed", required=True, help="Deterministic seed (e.g. practice-mtr-0001)")
    p.add_argument("--out-dir", type=Path, required=True, help="Output directory")
    p.add_argument("--level", default="0", help="0/digital-clean, 1/raster-clean, 2/scan-light, 3/scan-bad")
    p.add_argument("--template", default=None, choices=TEMPLATES)
    p.add_argument("--num-items", type=int, default=None, help="Override tested_items row count (1..4)")
    p.add_argument("--no-png", action="store_true")
    args = p.parse_args()
    meta = generate_mtr_document(
        args.seed,
        args.out_dir,
        level=args.level,
        template=args.template,
        num_items=args.num_items,
        save_png=not args.no_png,
    )
    print(json.dumps({"pdf": meta["pdf_path"], "truth": meta["truth_path"], "template": meta["template"]}))


if __name__ == "__main__":
    main()
