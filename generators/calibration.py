"""Seed-derived synthetic Equipment Calibration Certificate generator (Cal-Extract).

Generates deterministic, domain-valid calibration certificates matching
``generators/schemas/calibration.schema.json`` across 3 distinct metrology lab
PDF layouts and all 4 output quality levels (via ``generators/degrade.py``).

Usage:
    python -m generators.calibration --seed practice-cal-0001 --level scan-bad --out-dir tmp_cal
"""
from __future__ import annotations

import argparse
import calendar
from dataclasses import dataclass
from datetime import date, timedelta
import hashlib
import json
from pathlib import Path
import random
from typing import Any

from fpdf import FPDF

from generators.degrade import LEVEL_NAMES, add_empirical_degrade_cli_args, degrade_pdf, parse_level

TEMPLATES = ("nist_formal", "compact_tabular", "qa_boxed", "distributor_gauge")

LAB_NAMES = [
    ("Meridian Metrology Services LLC", "Houston, TX", "ISO/IEC 17025:2017 Cert #1042.01"),
    ("Cascade Precision Calibration Labs", "Tacoma, WA", "A2LA Accredited Lab #2891.02"),
    ("Heartland Industrial Calibration Inc.", "Tulsa, OK", "NVLAP Lab Code 200814-0"),
    ("Ironwood Test & Measurement Co.", "Baton Rouge, LA", "ANAB Accredited AC-3319"),
    ("Summit Gauge & Instrument Corp.", "Pittsburgh, PA", "ISO/IEC 17025:2017 Cert #4190.03"),
]

EQUIPMENT_CATALOG = [
    ("Pressure Gauge", "Ashcroft 1279 Duragauge", "0 to 600 psi", "psi", 0, 600, 0.5),
    ("Pressure Gauge", "WIKA 232.50 Test Gauge", "0 to 3000 psi", "psi", 0, 3000, 0.5),
    ("Pressure Gauge", "Winters PFP 4.5in Test Gauge", "0 to 1000 psi", "psi", 0, 1000, 0.5),
    ("Deadweight Tester", "Ametek Mansfield & Green T-150", "15 to 15000 psi", "psi", 15, 15000, 0.1),
    ("Deadweight Tester", "Fluke P3124-3 Dual Piston", "10 to 10000 psi", "psi", 10, 10000, 0.1),
    ("Torque Wrench", "Proto J6014C Micrometer Click", "50 to 250 ft-lbs", "ft-lbs", 50, 250, 3.0),
    ("Torque Wrench", "CDI 6004MFRMH 3/4in Drive", "100 to 600 ft-lbs", "ft-lbs", 100, 600, 3.0),
    ("Digital Thermometer", "Fluke 52 II Dual Input", "-50 to 1372 °C", "°C", 0, 1000, 0.5),
    ("Infrared Pyrometer", "Raytek Raynger MX4", "0 to 1200 °F", "°F", 100, 1200, 1.5),
    ("UT Thickness Gauge", "Olympus 38DL PLUS", "0.040 to 10.000 in", "in", 0.1, 4.0, 0.003),
    ("Clamp Ammeter", "Fluke 376 FC True-RMS", "0 to 1000 A DC", "A DC", 0, 1000, 1.5),
    ("Chart Recorder", "Honeywell DR4500 Truline", "0 to 1600 °F", "°F", 200, 1600, 0.5),
    ("Holiday Detector", "Tinker & Rasor AP/W", "1.0 to 15.0 kV", "kV", 1.0, 15.0, 0.2),
]

TECHNICIANS = [
    "Daniel Kowalski", "Priya Subramanian", "Marcus Holloway",
    "Hannah Lindstrom", "Carlos Mendoza", "Tessa Gallagher",
    "Kevin Okafor", "Rachel Whitaker",
]

CLIENTS = [
    "Red River Mechanical Contractors",
    "Gulf Coast Process Fabricators",
    "Blue Ridge Industrial Piping",
    "Midwest Energy Maintenance LLC",
    "Tri-State Boiler & Vessel Co.",
]

DATE_FORMATS = ("iso", "us_slash", "us_short_yr", "dd_mon_yyyy", "month_name")


def _rng_for_seed(seed: str) -> random.Random:
    digest = hashlib.sha256(f"weldpoint.calibration.v1|{seed}".encode("utf-8")).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))


def _add_months(d: date, months: int) -> date:
    total_months = (d.year * 12 + (d.month - 1)) + months
    year = total_months // 12
    month = (total_months % 12) + 1
    day = min(d.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def _format_display_date(d: date, style: str) -> str:
    if style == "iso":
        return d.strftime("%Y-%m-%d")
    if style == "us_slash":
        return d.strftime("%m/%d/%Y")
    if style == "us_short_yr":
        return d.strftime("%m/%d/%y")
    if style == "dd_mon_yyyy":
        return d.strftime("%d-%b-%Y")
    return d.strftime("%B %d, %Y")


def _sanitize_ascii(text: str) -> str:
    """Ensure built-in Helvetica FPDF strings stay Latin-1 safe."""
    return text.replace("\u2014", "-").replace("\u2013", "-")


@dataclass
class CalibrationSpec:
    seed: str
    template: str
    date_style: str
    lab_name: str
    lab_city: str
    lab_accred: str
    client_name: str
    technician: str
    ambient_temp_f: float
    humidity_pct: int
    standard_id: str
    checkpoints: list[tuple[float, float, float, float]]  # (nominal, as_found, as_left, tol)
    unit: str
    truth: dict[str, Any]


def synthesize_calibration(seed: str, *, template: str | None = None) -> CalibrationSpec:
    """Deterministically synthesize a domain-valid calibration record and exact 9-field truth."""
    rng = _rng_for_seed(seed)
    chosen_template = template if template in TEMPLATES else rng.choice(TEMPLATES)
    if template is not None and template not in TEMPLATES:
        raise ValueError(f"Unknown template {template!r}; expected one of {TEMPLATES}")

    lab_name, lab_city, lab_accred = rng.choice(LAB_NAMES)
    eq_type, make_model, op_range, unit, lo, hi, tol_pct = rng.choice(EQUIPMENT_CATALOG)

    base_day = date(2024, 1, 1) + timedelta(days=rng.randint(0, 950))
    term_months = rng.choice([6, 12, 12, 12, 24])
    exp_day = _add_months(base_day, term_months)

    cert_prefix = rng.choice(["CAL", "CERT", "MC", "NIST"])
    cert_num = f"{cert_prefix}-{base_day.strftime('%y')}-{rng.randint(10000, 99999)}"

    type_code = "".join(w[0] for w in eq_type.split()[:2]).upper()
    track_prefix = rng.choice(["QA", "EQ", "CAL", "PQS"])
    tracking_num = f"{track_prefix}-{type_code}-{rng.randint(100, 9999):04d}"

    serial_style = rng.choice([
        f"SN{rng.randint(100000, 999999)}",
        f"{rng.choice('ABCDEFGHJKMNPQRSTVWXYZ')}{rng.randint(10, 99)}-{rng.randint(10000, 99999)}",
        f"{rng.randint(2019, 2026)}{rng.choice('MXKPR')}{rng.randint(1000, 9999)}",
    ])

    date_style = rng.choice(DATE_FORMATS)
    span = hi - lo
    checkpoints = []
    for frac in (0.1, 0.3, 0.5, 0.75, 0.95):
        nom = round(lo + span * frac, 3)
        tol = round(max(0.002, span * (tol_pct / 100.0)), 3)
        found = round(nom + rng.uniform(-0.65 * tol, 0.65 * tol), 3)
        left = round(nom + rng.uniform(-0.35 * tol, 0.35 * tol), 3)
        checkpoints.append((nom, found, left, tol))

    truth = {
        "calibration_certificate_number": cert_num,
        "calibration_date": base_day.isoformat(),
        "calibration_term_months": term_months,
        "calibration_expiration_date": exp_day.isoformat(),
        "equipment_tracking_number": tracking_num,
        "equipment_type": eq_type,
        "equipment_make_model": make_model,
        "equipment_serial_number": serial_style,
        "calibrated_operating_range": op_range,
    }

    return CalibrationSpec(
        seed=seed,
        template=chosen_template,
        date_style=date_style,
        lab_name=lab_name,
        lab_city=lab_city,
        lab_accred=lab_accred,
        client_name=rng.choice(CLIENTS),
        technician=rng.choice(TECHNICIANS),
        ambient_temp_f=round(rng.uniform(67.5, 72.5), 1),
        humidity_pct=rng.randint(38, 54),
        standard_id=f"STD-{rng.randint(100, 999)} (NIST Traceable)",
        checkpoints=checkpoints,
        unit=unit,
        truth=truth,
    )


def _render_nist_formal(spec: CalibrationSpec, out_pdf: Path) -> None:
    t = spec.truth
    cal_disp = _format_display_date(date.fromisoformat(t["calibration_date"]), spec.date_style)
    exp_disp = _format_display_date(date.fromisoformat(t["calibration_expiration_date"]), spec.date_style)

    pdf = FPDF(unit="pt", format="letter")
    pdf.set_auto_page_break(False)
    pdf.add_page()

    # Navy header band
    pdf.set_fill_color(22, 42, 74)
    pdf.rect(0, 0, 612, 82, style="F")
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 18)
    pdf.set_xy(38, 22)
    pdf.cell(380, 22, _sanitize_ascii(spec.lab_name))
    pdf.set_font("Helvetica", "", 9.5)
    pdf.set_xy(38, 46)
    pdf.cell(380, 14, _sanitize_ascii(f"{spec.lab_city}  |  {spec.lab_accred}"))
    pdf.set_font("Helvetica", "B", 13)
    pdf.set_xy(410, 28)
    pdf.cell(164, 22, "CALIBRATION CERTIFICATE", align="R")

    pdf.set_text_color(25, 32, 44)
    # Summary metadata strip
    y = 100
    pdf.set_draw_color(190, 200, 214)
    pdf.set_fill_color(244, 246, 250)
    pdf.rect(38, y, 536, 62, style="DF")
    meta_pairs = [
        ("Certificate Number:", t["calibration_certificate_number"], 48, y + 10),
        ("Calibration Date:", cal_disp, 315, y + 10),
        ("Calibration Interval:", f"{t['calibration_term_months']} Months", 48, y + 34),
        ("Expiration / Due Date:", exp_disp, 315, y + 34),
    ]
    for label, val, x, yy in meta_pairs:
        pdf.set_font("Helvetica", "B", 9.5)
        pdf.set_xy(x, yy)
        pdf.cell(120, 14, label)
        pdf.set_font("Helvetica", "", 10)
        pdf.set_xy(x + 118, yy)
        pdf.cell(140, 14, _sanitize_ascii(val))

    # Equipment section
    y = 182
    pdf.set_font("Helvetica", "B", 11)
    pdf.set_xy(38, y)
    pdf.cell(536, 18, "INSTRUMENT / EQUIPMENT IDENTIFICATION")
    y += 22
    eq_rows = [
        ("Customer / Owner", spec.client_name),
        ("Asset / Tracking Number", t["equipment_tracking_number"]),
        ("Equipment Type", t["equipment_type"]),
        ("Manufacturer & Model", t["equipment_make_model"]),
        ("Serial Number", t["equipment_serial_number"]),
        ("Calibrated Operating Range", t["calibrated_operating_range"]),
    ]
    for idx, (k, v) in enumerate(eq_rows):
        pdf.set_fill_color(250, 251, 253) if idx % 2 == 0 else pdf.set_fill_color(255, 255, 255)
        pdf.set_xy(38, y)
        pdf.set_font("Helvetica", "B", 9.5)
        pdf.cell(185, 22, f"  {k}", border=1, fill=True)
        pdf.set_font("Helvetica", "", 10)
        pdf.cell(351, 22, _sanitize_ascii(f"  {v}"), border=1, fill=True)
        y += 22

    # Verification table
    y += 22
    pdf.set_font("Helvetica", "B", 11)
    pdf.set_xy(38, y)
    pdf.cell(536, 18, _sanitize_ascii(f"AS-FOUND / AS-LEFT VERIFICATION DATA ({spec.unit})"))
    y += 22
    headers = [("Test Point", 110), ("As-Found", 110), ("As-Left", 110), ("Tolerance (+/-)", 110), ("Status", 96)]
    pdf.set_fill_color(230, 236, 245)
    pdf.set_font("Helvetica", "B", 9)
    pdf.set_xy(38, y)
    for h_txt, w in headers:
        pdf.cell(w, 20, h_txt, border=1, align="C", fill=True)
    y += 20
    pdf.set_font("Helvetica", "", 9.5)
    for nom, found, left, tol in spec.checkpoints:
        pdf.set_xy(38, y)
        pdf.cell(110, 19, f"{nom:g}", border=1, align="R")
        pdf.cell(110, 19, f"{found:g}", border=1, align="R")
        pdf.cell(110, 19, f"{left:g}", border=1, align="R")
        pdf.cell(110, 19, f"{tol:g}", border=1, align="R")
        pdf.cell(96, 19, "IN TOLERANCE", border=1, align="C")
        y += 19

    # Environmental + Traceability
    y += 22
    pdf.set_font("Helvetica", "B", 9.5)
    pdf.set_xy(38, y)
    pdf.cell(536, 14, "TRACEABILITY & ENVIRONMENTAL CONDITIONS")
    y += 16
    pdf.set_font("Helvetica", "", 9)
    pdf.set_xy(38, y)
    pdf.multi_cell(
        536, 13,
        _sanitize_ascii(
            f"Reference Standard: {spec.standard_id}. Ambient Conditions: {spec.ambient_temp_f} °F, "
            f"{spec.humidity_pct}% RH. Calibration performed in accordance with ISO/IEC 17025 procedures. "
            "Synthetic benchmark specimen — not valid for production equipment."
        ),
    )

    # Signature footer
    y = 695
    pdf.line(38, y, 260, y)
    pdf.line(330, y, 574, y)
    pdf.set_font("Helvetica", "B", 9.5)
    pdf.set_xy(38, y + 6)
    pdf.cell(222, 13, _sanitize_ascii(f"Calibrated By: {spec.technician}"))
    pdf.set_xy(330, y + 6)
    pdf.cell(244, 13, _sanitize_ascii(f"Certificate #: {t['calibration_certificate_number']}"))

    pdf.output(str(out_pdf))


def _render_compact_tabular(spec: CalibrationSpec, out_pdf: Path) -> None:
    t = spec.truth
    cal_disp = _format_display_date(date.fromisoformat(t["calibration_date"]), spec.date_style)
    exp_disp = _format_display_date(date.fromisoformat(t["calibration_expiration_date"]), spec.date_style)

    pdf = FPDF(unit="pt", format="letter")
    pdf.set_auto_page_break(False)
    pdf.add_page()
    pdf.set_text_color(15, 15, 15)
    pdf.set_draw_color(30, 30, 30)

    pdf.set_font("Courier", "B", 15)
    pdf.set_xy(42, 36)
    pdf.cell(528, 18, "CERTIFICATE OF CALIBRATION", align="C")
    pdf.set_font("Courier", "", 9.5)
    pdf.set_xy(42, 56)
    pdf.cell(528, 14, _sanitize_ascii(f"{spec.lab_name} - {spec.lab_city}"), align="C")
    pdf.line(42, 76, 570, 76)
    pdf.line(42, 79, 570, 79)

    y = 94
    rows = [
        ("CERT NO:", t["calibration_certificate_number"], "CUSTOMER:", spec.client_name),
        ("CAL DATE:", cal_disp, "CAL TERM:", f"{t['calibration_term_months']} mos"),
        ("DUE DATE:", exp_disp, "TRACKING ID:", t["equipment_tracking_number"]),
        ("EQUIP TYPE:", t["equipment_type"], "SERIAL NO:", t["equipment_serial_number"]),
        ("MAKE/MODEL:", t["equipment_make_model"], "RANGE:", t["calibrated_operating_range"]),
    ]
    for l1, v1, l2, v2 in rows:
        pdf.set_font("Courier", "B", 9)
        pdf.set_xy(42, y)
        pdf.cell(75, 16, l1)
        pdf.set_font("Courier", "", 9)
        pdf.cell(185, 16, _sanitize_ascii(v1))
        pdf.set_font("Courier", "B", 9)
        pdf.cell(85, 16, l2)
        pdf.set_font("Courier", "", 9)
        pdf.cell(183, 16, _sanitize_ascii(v2))
        y += 20

    pdf.line(42, y + 4, 570, y + 4)
    y += 18
    pdf.set_font("Courier", "B", 10)
    pdf.set_xy(42, y)
    pdf.cell(528, 16, _sanitize_ascii(f"CALIBRATION DATA SUMMARY (UNITS: {spec.unit})"))
    y += 20
    pdf.set_font("Courier", "B", 9)
    pdf.set_xy(42, y)
    pdf.cell(105, 16, "NOMINAL", border="B")
    pdf.cell(105, 16, "AS FOUND", border="B")
    pdf.cell(105, 16, "AS LEFT", border="B")
    pdf.cell(105, 16, "LIMIT +/-", border="B")
    pdf.cell(108, 16, "RESULT", border="B")
    y += 18
    pdf.set_font("Courier", "", 9)
    for nom, found, left, tol in spec.checkpoints:
        pdf.set_xy(42, y)
        pdf.cell(105, 16, f"{nom:g}")
        pdf.cell(105, 16, f"{found:g}")
        pdf.cell(105, 16, f"{left:g}")
        pdf.cell(105, 16, f"{tol:g}")
        pdf.cell(108, 16, "PASS")
        y += 16

    y += 22
    pdf.set_xy(42, y)
    pdf.multi_cell(
        528, 13,
        _sanitize_ascii(
            f"REFERENCE: {spec.standard_id} | ACCREDITATION: {spec.lab_accred} | "
            f"TEMP: {spec.ambient_temp_f} F | RH: {spec.humidity_pct}% | "
            f"TECH: {spec.technician}"
        ),
    )

    # Boxed calibration sticker preview at bottom
    y += 45
    pdf.rect(42, y, 220, 74)
    pdf.set_font("Courier", "B", 9)
    pdf.set_xy(50, y + 8)
    pdf.cell(204, 13, "CALIBRATION STICKER COPY")
    pdf.set_font("Courier", "", 8.5)
    pdf.set_xy(50, y + 24)
    pdf.cell(204, 12, _sanitize_ascii(f"ID: {t['equipment_tracking_number']}  BY: {spec.technician[:14]}"))
    pdf.set_xy(50, y + 38)
    pdf.cell(204, 12, _sanitize_ascii(f"CAL: {cal_disp}"))
    pdf.set_xy(50, y + 52)
    pdf.cell(204, 12, _sanitize_ascii(f"DUE: {exp_disp}"))

    pdf.output(str(out_pdf))


def _render_qa_boxed(spec: CalibrationSpec, out_pdf: Path) -> None:
    t = spec.truth
    cal_disp = _format_display_date(date.fromisoformat(t["calibration_date"]), spec.date_style)
    exp_disp = _format_display_date(date.fromisoformat(t["calibration_expiration_date"]), spec.date_style)

    pdf = FPDF(unit="pt", format="letter")
    pdf.set_auto_page_break(False)
    pdf.add_page()
    pdf.set_text_color(28, 36, 48)
    pdf.set_draw_color(140, 152, 168)

    # Outer border frame
    pdf.rect(28, 28, 556, 736)

    # Header block
    pdf.set_font("Helvetica", "B", 16)
    pdf.set_xy(44, 44)
    pdf.cell(350, 20, _sanitize_ascii(spec.lab_name))
    pdf.set_font("Helvetica", "", 9)
    pdf.set_xy(44, 66)
    pdf.cell(350, 13, _sanitize_ascii(f"{spec.lab_city}  *  {spec.lab_accred}"))

    # Right certificate badge
    pdf.set_fill_color(242, 235, 239)
    pdf.set_draw_color(141, 32, 83)
    pdf.rect(405, 42, 162, 44, style="DF")
    pdf.set_text_color(141, 32, 83)
    pdf.set_font("Helvetica", "B", 8.5)
    pdf.set_xy(411, 48)
    pdf.cell(150, 12, "CALIBRATION CERTIFICATE #")
    pdf.set_font("Helvetica", "B", 11.5)
    pdf.set_xy(411, 63)
    pdf.cell(150, 16, _sanitize_ascii(t["calibration_certificate_number"]))

    pdf.set_text_color(28, 36, 48)
    pdf.set_draw_color(140, 152, 168)

    # Section 1 bar
    y = 104
    pdf.set_fill_color(235, 239, 246)
    pdf.rect(44, y, 524, 20, style="F")
    pdf.set_font("Helvetica", "B", 9.5)
    pdf.set_xy(50, y + 4)
    pdf.cell(300, 13, "1. CERTIFICATE DATES & VALIDITY")
    y += 28
    cards = [
        ("Date Calibrated", cal_disp),
        ("Calibration Term", f"{t['calibration_term_months']} Months"),
        ("Calibration Expires", exp_disp),
    ]
    for i, (lbl, val) in enumerate(cards):
        x = 44 + i * 178
        pdf.rect(x, y, 168, 42)
        pdf.set_font("Helvetica", "B", 8.5)
        pdf.set_xy(x + 8, y + 6)
        pdf.cell(152, 12, lbl.upper())
        pdf.set_font("Helvetica", "", 11)
        pdf.set_xy(x + 8, y + 21)
        pdf.cell(152, 15, _sanitize_ascii(val))

    # Section 2 bar
    y += 60
    pdf.set_fill_color(235, 239, 246)
    pdf.rect(44, y, 524, 20, style="F")
    pdf.set_font("Helvetica", "B", 9.5)
    pdf.set_xy(50, y + 4)
    pdf.cell(300, 13, "2. CALIBRATED ASSET DETAILS")
    y += 28
    grid = [
        ("Asset Tracking Number", t["equipment_tracking_number"], "Equipment Type", t["equipment_type"]),
        ("Make & Model", t["equipment_make_model"], "Serial Number", t["equipment_serial_number"]),
        ("Calibrated Operating Range", t["calibrated_operating_range"], "Client / Owner", spec.client_name),
    ]
    for l1, v1, l2, v2 in grid:
        pdf.rect(44, y, 258, 38)
        pdf.rect(310, y, 258, 38)
        pdf.set_font("Helvetica", "B", 8)
        pdf.set_xy(52, y + 5)
        pdf.cell(242, 11, l1.upper())
        pdf.set_xy(318, y + 5)
        pdf.cell(242, 11, l2.upper())
        pdf.set_font("Helvetica", "", 10.5)
        pdf.set_xy(52, y + 18)
        pdf.cell(242, 14, _sanitize_ascii(v1))
        pdf.set_xy(318, y + 18)
        pdf.cell(242, 14, _sanitize_ascii(v2))
        y += 44

    # Section 3 bar
    y += 10
    pdf.set_fill_color(235, 239, 246)
    pdf.rect(44, y, 524, 20, style="F")
    pdf.set_font("Helvetica", "B", 9.5)
    pdf.set_xy(50, y + 4)
    pdf.cell(400, 13, _sanitize_ascii(f"3. MEASUREMENT RESULTS ({spec.unit}) - PASS"))
    y += 26
    pdf.set_font("Helvetica", "B", 9)
    pdf.set_xy(44, y)
    for txt, w in (("Nominal", 110), ("As-Found", 110), ("As-Left", 110), ("Allowed +/-", 110), ("Pass/Fail", 84)):
        pdf.cell(w, 19, txt, border=1, align="C")
    y += 19
    pdf.set_font("Helvetica", "", 9.5)
    for nom, found, left, tol in spec.checkpoints:
        pdf.set_xy(44, y)
        pdf.cell(110, 18, f"{nom:g}", border=1, align="R")
        pdf.cell(110, 18, f"{found:g}", border=1, align="R")
        pdf.cell(110, 18, f"{left:g}", border=1, align="R")
        pdf.cell(110, 18, f"{tol:g}", border=1, align="R")
        pdf.cell(84, 18, "PASS", border=1, align="C")
        y += 18

    y += 24
    pdf.set_font("Helvetica", "", 9)
    pdf.set_xy(44, y)
    pdf.multi_cell(
        524, 13,
        _sanitize_ascii(
            f"Master Standard: {spec.standard_id}. Environment: {spec.ambient_temp_f} °F / {spec.humidity_pct}% RH. "
            f"Technician: {spec.technician}. Synthetic QA test certificate for benchmark evaluation."
        ),
    )
    pdf.output(str(out_pdf))


def _render_distributor_gauge(spec: CalibrationSpec, out_pdf: Path) -> None:
    """Distributor/vendor gauge & torque-wrench cert with an adjacent Master Standard distractor block."""
    t = spec.truth
    cal_disp = _format_display_date(date.fromisoformat(t["calibration_date"]), spec.date_style)
    exp_disp = _format_display_date(date.fromisoformat(t["calibration_expiration_date"]), spec.date_style)
    rng = _rng_for_seed(f"{spec.seed}|dist_distractor")
    master_model = rng.choice(["DM-T-100-1L", "FLUKE-700G31", "MENSOR-CPC6050", "AKO-TSD-2000"])
    master_serial = f"{rng.randint(40000, 99999)}"
    master_range = rng.choice(["0-10,000 PSI", "0-15,000 PSI", "0-2,000 FT-LBS"])
    sales_order = str(rng.randint(2000000, 2999999))
    po_num = str(rng.randint(1000, 9999))

    pdf = FPDF(unit="pt", format="letter")
    pdf.set_auto_page_break(False)
    pdf.add_page()
    pdf.set_text_color(28, 34, 42)
    pdf.set_draw_color(60, 68, 78)

    # Top distributor title
    pdf.set_font("Helvetica", "B", 16)
    pdf.set_xy(42, 34)
    pdf.cell(528, 20, _sanitize_ascii(spec.lab_name.upper()), align="C")
    pdf.set_font("Helvetica", "I", 9.5)
    pdf.set_xy(42, 55)
    pdf.cell(528, 14, _sanitize_ascii(f"INSTRUMENT DIVISION  -  {spec.lab_city}"), align="C")
    pdf.set_font("Helvetica", "B", 13)
    pdf.set_xy(42, 82)
    pdf.cell(528, 18, "CALIBRATION CERTIFICATE", align="C")

    # Boxed customer / SO / PO / cert row
    y = 110
    pdf.rect(42, y, 310, 38)
    pdf.rect(352, y, 110, 38)
    pdf.rect(462, y, 108, 38)
    pdf.set_font("Helvetica", "", 11)
    pdf.set_xy(48, y + 6)
    pdf.cell(298, 16, _sanitize_ascii(spec.client_name.upper()))
    pdf.set_xy(356, y + 6)
    pdf.cell(102, 16, _sanitize_ascii(t["calibration_certificate_number"]), align="C")
    pdf.set_xy(466, y + 6)
    pdf.cell(100, 16, po_num, align="C")
    pdf.set_font("Helvetica", "", 7)
    pdf.set_xy(48, y + 25)
    pdf.cell(298, 10, "CUSTOMER", align="C")
    pdf.set_xy(356, y + 25)
    pdf.cell(102, 10, "CERTIFICATE / SO #", align="C")
    pdf.set_xy(466, y + 25)
    pdf.cell(100, 10, "CUSTOMER P.O. #", align="C")

    # Wide combined item description row
    y += 38
    pdf.rect(42, y, 528, 38)
    pdf.set_font("Helvetica", "", 11)
    pdf.set_xy(48, y + 7)
    pdf.cell(516, 16, _sanitize_ascii(f"{t['equipment_make_model']}  {t['equipment_type'].upper()}"), align="C")
    pdf.set_font("Helvetica", "", 7)
    pdf.set_xy(48, y + 26)
    pdf.cell(516, 10, "ITEM DESCRIPTION", align="C")

    # Range / Term / Tag / Serial row
    y += 38
    cols = [
        (138, t["calibrated_operating_range"], "CALIBRATED RANGE"),
        (95, f"{t['calibration_term_months']} Months", "CAL TERM"),
        (145, t["equipment_tracking_number"], "ASSET / TAG #"),
        (150, t["equipment_serial_number"], "SERIAL #"),
    ]
    x = 42
    for cw, val, lbl in cols:
        pdf.rect(x, y, cw, 38)
        pdf.set_font("Helvetica", "", 10.5)
        pdf.set_xy(x + 4, y + 7)
        pdf.cell(cw - 8, 15, _sanitize_ascii(val), align="C")
        pdf.set_font("Helvetica", "", 7)
        pdf.set_xy(x + 4, y + 26)
        pdf.cell(cw - 8, 10, lbl, align="C")
        x += cw

    # Main split table: left = As Found / As Left; right = STANDARD USED FOR INSPECTION (distractor!)
    y += 50
    pdf.set_font("Helvetica", "I", 8.5)
    pdf.set_xy(42, y - 13)
    pdf.cell(528, 12, "The results relate only to the item calibrated in this chart.", align="C")

    # Headers
    pdf.set_font("Helvetica", "B", 8.5)
    pdf.set_xy(42, y)
    pdf.cell(72, 18, "TRUE VALUE", border=1, align="C")
    pdf.cell(126, 18, "AS FOUND", border=1, align="C")
    pdf.cell(126, 18, "AS LEFT", border=1, align="C")
    pdf.cell(204, 18, "STANDARD USED FOR INSPECTION", border=1, align="C")

    y += 18
    pdf.set_font("Helvetica", "", 8)
    pdf.set_xy(42, y)
    pdf.cell(72, 16, _sanitize_ascii(spec.unit.upper()), border=1, align="C")
    pdf.cell(63, 16, "VALUE", border=1, align="C")
    pdf.cell(63, 16, "TOL +/-", border=1, align="C")
    pdf.cell(63, 16, "VALUE", border=1, align="C")
    pdf.cell(63, 16, "TOL +/-", border=1, align="C")
    pdf.set_font("Helvetica", "B", 8)
    pdf.cell(112, 16, "Master Standard:", border=1, align="R")
    pdf.set_font("Helvetica", "", 8)
    pdf.cell(92, 16, f" {master_model}", border=1)

    std_rows = [
        ("Serial Number:", f" {master_serial}"),
        ("Range:", f" {master_range}"),
        ("Accuracy:", " +/- 0.050%"),
        ("Sales Order:", f" {sales_order}"),
        ("Expiration Date:", f" {exp_disp}"),
    ]
    y += 16
    for idx, (nom, found, left, tol) in enumerate(spec.checkpoints):
        pdf.set_xy(42, y)
        pdf.set_font("Helvetica", "", 9)
        pdf.cell(72, 19, f"{nom:g}", border=1, align="C")
        pdf.cell(63, 19, f"{found:g}", border=1, align="C")
        pdf.cell(63, 19, f"{tol:g}", border=1, align="C")
        pdf.cell(63, 19, f"{left:g}", border=1, align="C")
        pdf.cell(63, 19, f"{tol:g}", border=1, align="C")
        if idx < len(std_rows):
            pdf.set_font("Helvetica", "B", 8)
            pdf.cell(112, 19, std_rows[idx][0], border=1, align="R")
            pdf.set_font("Helvetica", "", 8.5)
            pdf.cell(92, 19, _sanitize_ascii(std_rows[idx][1]), border=1)
        y += 19

    # Empty grid filler rows (classic vendor pre-printed blank lines)
    for _ in range(7):
        pdf.set_xy(42, y)
        pdf.cell(72, 17, "", border=1)
        pdf.cell(63, 17, "", border=1)
        pdf.cell(63, 17, "", border=1)
        pdf.cell(63, 17, "", border=1)
        pdf.cell(63, 17, "", border=1)
        y += 17

    y += 14
    pdf.set_font("Helvetica", "I", 8)
    pdf.set_xy(42, y)
    pdf.cell(320, 12, "This calibration was conducted using standards traceable to NIST.")
    pdf.cell(208, 12, "Tested per ASME B40.1 / ISO 6789", align="R")

    # Bottom signature & dates box
    y = 690
    pdf.rect(42, y, 100, 38)
    pdf.rect(142, y, 100, 38)
    pdf.rect(242, y, 220, 38)
    pdf.set_font("Helvetica", "", 10)
    pdf.set_xy(44, y + 6)
    pdf.cell(96, 15, cal_disp, align="C")
    pdf.set_xy(144, y + 6)
    pdf.cell(96, 15, exp_disp, align="C")
    pdf.set_xy(246, y + 6)
    pdf.cell(212, 15, _sanitize_ascii(spec.technician.upper()), align="C")
    pdf.set_font("Helvetica", "", 7)
    pdf.set_xy(44, y + 25)
    pdf.cell(96, 10, "DATE TESTED", align="C")
    pdf.set_xy(144, y + 25)
    pdf.cell(96, 10, "EXPIRATION DATE", align="C")
    pdf.set_xy(246, y + 25)
    pdf.cell(212, 10, "TESTED BY", align="C")

    pdf.output(str(out_pdf))


RENDERERS = {
    "nist_formal": _render_nist_formal,
    "compact_tabular": _render_compact_tabular,
    "qa_boxed": _render_qa_boxed,
    "distributor_gauge": _render_distributor_gauge,
}


def generate_calibration_document(
    seed: str,
    out_dir: Path | str,
    *,
    level: int | str = 0,
    template: str | None = None,
    save_png: bool = True,
    bilevel_fax: bool = False,
    camera_photo: bool = False,
    qc_annotations: bool = False,
    multi_gen_copy: bool = False,
    misoriented_scan: str | None = None,
) -> dict[str, Any]:
    """Generate a synthetic calibration PDF at level 0..3 plus exact 9-field truth JSON."""
    lvl = parse_level(level)
    level_name = LEVEL_NAMES[lvl]
    out_root = Path(out_dir)
    out_root.mkdir(parents=True, exist_ok=True)

    spec = synthesize_calibration(seed, template=template)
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
        "schema_id": "weldpoint.calibration.v1",
        "track": "cal-extract",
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
    p.add_argument("--seed", required=True, help="Deterministic seed (e.g. practice-cal-0001)")
    p.add_argument("--out-dir", type=Path, required=True, help="Output directory")
    p.add_argument("--level", default="0", help="0/digital-clean, 1/raster-clean, 2/scan-light, 3/scan-bad")
    p.add_argument("--template", default=None, choices=TEMPLATES, help="Optional explicit layout template")
    p.add_argument("--no-png", action="store_true", help="Skip saving per-page PNG render")
    add_empirical_degrade_cli_args(p)
    args = p.parse_args()
    meta = generate_calibration_document(
        args.seed,
        args.out_dir,
        level=args.level,
        template=args.template,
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
