"""Seed-derived synthetic Welding Procedure Specification (WPS) generator (WPS-Extract).

Generates deterministic, ASME Section IX / AWS D1.1 domain-valid WPS documents
matching ``generators/schemas/wps.schema.json`` across 2 realistic layouts
(2-page ProWrite/ASME IX tabular form with joint sketch, and 1-page compact
contractor WPS) and all 4 output quality levels (via ``generators/degrade.py``).

Usage:
    python -m generators.wps --seed practice-wps-0001 --level scan-bad --out-dir tmp/wps_demo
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

TEMPLATES = ("asme_ix_prowrite", "aws_compact_single")

CONTRACTORS = [
    ("Keystone Mechanical & Piping LLC", "Tulsa, OK"),
    ("Gulf Coast Process Fabricators Inc.", "Baton Rouge, LA"),
    ("Great Lakes Industrial Welding Corp.", "Toledo, OH"),
    ("Blue Ridge Boiler & Piping Co.", "Roanoke, VA"),
    ("Red River Fabrication Services LLC", "Houston, TX"),
]

# Realistic ASME IX / AWS D1.1 WPS profiles
WPS_PROFILES = [
    {
        "code_prefix": "WPS-CS-SMAW",
        "governing_code": "ASME Section IX / ASME B31.3",
        "base_materials": ["SA-106 Gr. B", "SA-53 Gr. B", "SA-234 WPB", "SA-105"],
        "filler_materials": ["AWS A5.1 E7018"],
        "joint_type": "Groove and Fillet Welds",
        "joint_limits": {
            "maximum_thickness": "1.500 in",
            "minimum_thickness": "0.1875 in",
            "gap_range": "1/16 to 3/16 in",
            "angle_range": "60 to 75 deg",
        },
        "dimensional_limits": {
            "leg_length_range": "3/16 to 1/2 in",
            "weld_size_range": "0.1875 to 1.500 in",
            "other_dimensions": "Max 1/8 in reinforcement",
        },
        "number_of_passes": "Multipass (3 to 8 passes)",
        "welding_positions": ["Flat", "Horizontal", "Vertical Up", "Overhead"],
        "electrode_groupings": {
            "p_numbers": ["P-1 Group 1", "P-1 Group 2"],
            "f_numbers": ["F-4"],
            "other_groupings": ["A-1"],
        },
        "preheat": {"minimum_preheat": "60", "maximum_interpass": "500", "units": "°F"},
        "welding_process": "SMAW",
        "shielding_gas": [],
        "pwht": "None required unless wall thickness exceeds 0.750 in",
        "electrical": [("1/8 in", "90-140 A", "20-26 V", "3-7 ipm"), ("5/32 in", "130-190 A", "21-27 V", "4-8 ipm"), ("3/16 in", "180-250 A", "22-28 V", "5-9 ipm")],
        "polarity": "DCEP (Reverse)",
    },
    {
        "code_prefix": "WPS-CS-GT-SM",
        "governing_code": "ASME Section IX / ASME B31.3",
        "base_materials": ["SA-106 Gr. B", "SA-234 WPB", "SA-105N"],
        "filler_materials": ["AWS A5.18 ER70S-2", "AWS A5.1 E7018"],
        "joint_type": "Single-V Butt Groove",
        "joint_limits": {
            "maximum_thickness": "1.250 in",
            "minimum_thickness": "0.125 in",
            "gap_range": "3/32 to 5/32 in",
            "angle_range": "60 to 70 deg",
        },
        "dimensional_limits": {
            "leg_length_range": "1/8 to 3/8 in",
            "weld_size_range": "0.125 to 1.250 in",
            "other_dimensions": "Root face 1/16 in +/- 1/32 in",
        },
        "number_of_passes": "Multipass (Root GTAW, Fill/Cap SMAW)",
        "welding_positions": ["All Positions (6G Qualified)"],
        "electrode_groupings": {
            "p_numbers": ["P-1 Group 1"],
            "f_numbers": ["F-6", "F-4"],
            "other_groupings": ["A-1"],
        },
        "preheat": {"minimum_preheat": "50", "maximum_interpass": "450", "units": "°F"},
        "welding_process": "GTAW / SMAW",
        "shielding_gas": ["100% Argon (20-35 CFH)"],
        "pwht": "No PWHT will be performed",
        "electrical": [("3/32 in (GTAW)", "80-130 A", "10-15 V", "2-5 ipm"), ("1/8 in (SMAW)", "95-145 A", "21-26 V", "3-7 ipm"), ("5/32 in (SMAW)", "135-195 A", "22-27 V", "4-8 ipm")],
        "polarity": "DCEN (GTAW) / DCEP (SMAW)",
    },
    {
        "code_prefix": "WPS-SS-GTAW",
        "governing_code": "ASME Section IX / ASME B31.3",
        "base_materials": ["SA-312 TP304/304L", "SA-312 TP316/316L", "SA-182 F316L"],
        "filler_materials": ["AWS A5.9 ER308L", "AWS A5.9 ER316L"],
        "joint_type": "Butt Groove and Socket Fillet",
        "joint_limits": {
            "maximum_thickness": "0.750 in",
            "minimum_thickness": "0.065 in",
            "gap_range": "1/16 to 1/8 in",
            "angle_range": "65 to 75 deg",
        },
        "dimensional_limits": {
            "leg_length_range": "1/8 to 3/8 in",
            "weld_size_range": "0.065 to 0.750 in",
            "other_dimensions": "Purge oxygen < 0.5% prior to root pass",
        },
        "number_of_passes": "Multipass (2 to 6 passes)",
        "welding_positions": ["Flat", "Horizontal", "Vertical Up", "Overhead"],
        "electrode_groupings": {
            "p_numbers": ["P-8 Group 1"],
            "f_numbers": ["F-6"],
            "other_groupings": ["A-8"],
        },
        "preheat": {"minimum_preheat": "50", "maximum_interpass": "350", "units": "°F"},
        "welding_process": "GTAW",
        "shielding_gas": ["100% Argon (Torch 20-30 CFH)", "100% Argon Backing Purge"],
        "pwht": "None (PWHT prohibited on austenitic stainless)",
        "electrical": [("1/16 in", "50-90 A", "9-13 V", "2-5 ipm"), ("3/32 in", "85-135 A", "10-14 V", "3-6 ipm"), ("1/8 in", "115-170 A", "11-15 V", "3-7 ipm")],
        "polarity": "DCEN (Straight)",
    },
    {
        "code_prefix": "WPS-CRMO-P11",
        "governing_code": "ASME Section IX / ASME B31.1",
        "base_materials": ["SA-335 P11", "SA-234 WP11", "SA-182 F11"],
        "filler_materials": ["AWS A5.28 ER80S-B2", "AWS A5.5 E8018-B2"],
        "joint_type": "Single-V Butt Groove",
        "joint_limits": {
            "maximum_thickness": "1.500 in",
            "minimum_thickness": "0.1875 in",
            "gap_range": "3/32 to 5/32 in",
            "angle_range": "60 to 75 deg",
        },
        "dimensional_limits": {
            "leg_length_range": "1/4 to 1/2 in",
            "weld_size_range": "0.1875 to 1.500 in",
            "other_dimensions": "Maintain preheat until PWHT or post-heat bakeout",
        },
        "number_of_passes": "Multipass (4 to 10 passes)",
        "welding_positions": ["All Positions"],
        "electrode_groupings": {
            "p_numbers": ["P-4 Group 1"],
            "f_numbers": ["F-6", "F-4"],
            "other_groupings": ["A-3"],
        },
        "preheat": {"minimum_preheat": "300", "maximum_interpass": "600", "units": "°F"},
        "welding_process": "GTAW / SMAW",
        "shielding_gas": ["100% Argon (25-35 CFH)", "100% Argon Backing Purge"],
        "pwht": "1300-1375 °F hold 1 hr/in thickness (2 hr min); max 250 °F/hr ramp/cool",
        "electrical": [("3/32 in (GTAW)", "85-135 A", "10-15 V", "2-5 ipm"), ("1/8 in (SMAW)", "95-140 A", "21-26 V", "3-6 ipm"), ("5/32 in (SMAW)", "130-185 A", "22-27 V", "4-7 ipm")],
        "polarity": "DCEN (GTAW) / DCEP (SMAW)",
    },
    {
        "code_prefix": "WPS-STR-FCAW",
        "governing_code": "AWS D1.1 Structural Welding Code",
        "base_materials": ["ASTM A36", "ASTM A992", "ASTM A572 Gr. 50"],
        "filler_materials": ["AWS A5.20 E71T-1C"],
        "joint_type": "Fillet and CJP Groove Welds",
        "joint_limits": {
            "maximum_thickness": "2.000 in",
            "minimum_thickness": "0.250 in",
            "gap_range": "0 to 1/8 in",
            "angle_range": "45 to 60 deg",
        },
        "dimensional_limits": {
            "leg_length_range": "1/4 to 3/4 in",
            "weld_size_range": "0.250 to 2.000 in",
            "other_dimensions": "Stringer beads required for vertical up",
        },
        "number_of_passes": "Single or Multipass (1 to 12 passes)",
        "welding_positions": ["Flat", "Horizontal", "Vertical Up"],
        "electrode_groupings": {
            "p_numbers": ["Group I", "Group II"],
            "f_numbers": ["F-6"],
            "other_groupings": ["AWS D1.1 Table 5.3"],
        },
        "preheat": {"minimum_preheat": "70", "maximum_interpass": "450", "units": "°F"},
        "welding_process": "FCAW-G",
        "shielding_gas": ["75% Argon / 25% CO2 (35-45 CFH)"],
        "pwht": "None required",
        "electrical": [("0.045 in", "160-240 A", "24-28 V", "6-12 ipm"), ("1/16 in", "220-320 A", "26-30 V", "7-14 ipm")],
        "polarity": "DCEP (Reverse)",
    },
]

NOTES_POOL = [
    "Clean interpass slag thoroughly with power wire brush; no peening permitted.",
    "Maintain dry low-hydrogen electrodes in holding oven at 250 F minimum.",
    "Visual inspection required on root and final cap passes prior to NDE.",
]


def _rng_for_seed(seed: str) -> random.Random:
    digest = hashlib.sha256(f"weldpoint.wps.v1|{seed}".encode("utf-8")).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))


def _safe(text: str) -> str:
    return text.replace("\u2014", "-").replace("\u2013", "-").replace("\u00b0", " deg ")


def _draw_groove_sketch(pdf: FPDF, x: float, y: float, angle: str, gap: str) -> None:
    """Draw a clean vector single-V groove joint cross-section sketch."""
    pdf.set_draw_color(35, 42, 54)
    # Left plate
    pdf.line(x, y + 10, x + 55, y + 10)
    pdf.line(x + 55, y + 10, x + 78, y + 48)
    pdf.line(x + 78, y + 48, x + 78, y + 58)
    pdf.line(x, y + 58, x + 78, y + 58)
    # Right plate
    pdf.line(x + 170, y + 10, x + 115, y + 10)
    pdf.line(x + 115, y + 10, x + 92, y + 48)
    pdf.line(x + 92, y + 48, x + 92, y + 58)
    pdf.line(x + 92, y + 58, x + 170, y + 58)
    # Dimension annotations
    pdf.set_font("Helvetica", "", 7.5)
    pdf.set_xy(x + 52, y - 2)
    pdf.cell(66, 10, _safe(angle), align="C")
    pdf.set_xy(x + 62, y + 60)
    pdf.cell(48, 10, _safe(f"Gap: {gap}"), align="C")


@dataclass
class WpsSpec:
    seed: str
    template: str
    contractor_name: str
    contractor_city: str
    rev_no: str
    wps_date: str
    pqr_number: str
    electrical: list[tuple[str, str, str, str]]
    polarity: str
    truth: dict[str, Any]


def synthesize_wps(seed: str, *, template: str | None = None) -> WpsSpec:
    rng = _rng_for_seed(seed)
    chosen_template = template if template in TEMPLATES else rng.choice(TEMPLATES)
    if template is not None and template not in TEMPLATES:
        raise ValueError(f"Unknown template {template!r}; expected one of {TEMPLATES}")

    prof = rng.choice(WPS_PROFILES)
    contractor, city = rng.choice(CONTRACTORS)
    num = rng.randint(1, 99)
    rev = f"Rev. {rng.randint(0, 6)}"
    proc_name = f"{prof['code_prefix']}-{num:02d}"
    pqr_num = f"PQR-{rng.randint(100, 999)}"
    d = date(2021, 1, 10) + timedelta(days=rng.randint(0, 1800))

    truth = {
        "procedure_name": proc_name,
        "governing_code": prof["governing_code"],
        "base_materials": list(prof["base_materials"]),
        "filler_materials": list(prof["filler_materials"]),
        "joint_type": prof["joint_type"],
        "joint_limits": dict(prof["joint_limits"]),
        "dimensional_limits": dict(prof["dimensional_limits"]),
        "number_of_passes": prof["number_of_passes"],
        "welding_positions": list(prof["welding_positions"]),
        "electrode_groupings": {
            "p_numbers": list(prof["electrode_groupings"]["p_numbers"]),
            "f_numbers": list(prof["electrode_groupings"]["f_numbers"]),
            "other_groupings": list(prof["electrode_groupings"]["other_groupings"]),
        },
        "preheat_and_interpass_temperatures": dict(prof["preheat"]),
        "welding_process": prof["welding_process"],
        "shielding_gas": list(prof["shielding_gas"]),
        "post_weld_heat_treatment": prof["pwht"],
        "additional_notes": rng.choice(NOTES_POOL),
    }

    return WpsSpec(
        seed=seed,
        template=chosen_template,
        contractor_name=contractor,
        contractor_city=city,
        rev_no=rev,
        wps_date=d.strftime("%m/%d/%Y"),
        pqr_number=pqr_num,
        electrical=list(prof["electrical"]),
        polarity=prof["polarity"],
        truth=truth,
    )


def _render_asme_ix_prowrite(spec: WpsSpec, out_pdf: Path) -> None:
    """2-page ASME Section IX / ProWrite tabular WPS form."""
    t = spec.truth
    jl = t["joint_limits"]
    dl = t["dimensional_limits"]
    eg = t["electrode_groupings"]
    ph = t["preheat_and_interpass_temperatures"]

    pdf = FPDF(unit="pt", format="letter")
    pdf.set_auto_page_break(False)

    # --- PAGE 1 ---
    pdf.add_page()
    pdf.set_text_color(18, 20, 24)
    pdf.set_draw_color(35, 38, 44)

    pdf.set_font("Times", "B", 11)
    pdf.set_xy(40, 28)
    pdf.cell(532, 14, _safe(spec.contractor_name), align="C")
    pdf.set_font("Times", "", 9.5)
    pdf.set_xy(40, 42)
    pdf.cell(532, 12, _safe(spec.contractor_city), align="C")
    pdf.set_font("Times", "B", 12)
    pdf.set_xy(40, 58)
    pdf.cell(532, 16, "Welding Procedure Specification (WPS)", align="C")

    pdf.set_font("Times", "", 9.5)
    pdf.set_xy(40, 82)
    pdf.cell(165, 14, _safe(f"WPS No.: {t['procedure_name']}"))
    pdf.cell(120, 14, f"Date: {spec.wps_date}")
    pdf.cell(100, 14, spec.rev_no)
    pdf.cell(147, 14, "Page 1 of 2", align="R")
    pdf.set_xy(40, 97)
    pdf.cell(260, 14, _safe(f"Governing Code: {t['governing_code']}"))
    pdf.cell(272, 14, _safe(f"Supporting PQR(s): {spec.pqr_number}"), align="R")
    pdf.set_xy(40, 112)
    pdf.cell(532, 14, _safe(f"Joint Type: {t['joint_type']}"))

    # BASE METALS box
    y = 132
    pdf.rect(40, y, 532, 54)
    pdf.set_font("Times", "B", 9.5)
    pdf.set_xy(46, y + 4)
    pdf.cell(200, 13, "BASE METALS (QW-403)")
    pdf.set_font("Times", "", 9)
    pdf.set_xy(46, y + 19)
    pdf.cell(520, 13, _safe(f"Materials: {', '.join(t['base_materials'])}"))
    pdf.set_xy(46, y + 34)
    pdf.cell(260, 13, _safe(f"P-Numbers: {', '.join(eg['p_numbers'])}"))
    pdf.cell(260, 13, _safe(f"Thickness Range: {jl['minimum_thickness']} to {jl['maximum_thickness']}"))

    # PREHEAT + PWHT side-by-side boxes
    y += 54
    pdf.rect(40, y, 266, 62)
    pdf.rect(306, y, 266, 62)
    pdf.set_font("Times", "B", 9.5)
    pdf.set_xy(46, y + 4)
    pdf.cell(250, 13, "PREHEAT & INTERPASS (QW-406)")
    pdf.set_xy(312, y + 4)
    pdf.cell(250, 13, "POSTWELD HEAT TREATMENT (QW-407)")
    pdf.set_font("Times", "", 9)
    pdf.set_xy(46, y + 19)
    pdf.cell(250, 13, _safe(f"Minimum Preheat: {ph['minimum_preheat']} {ph['units']}"))
    pdf.set_xy(46, y + 34)
    pdf.cell(250, 13, _safe(f"Maximum Interpass: {ph['maximum_interpass']} {ph['units']}"))
    pdf.set_xy(312, y + 19)
    pdf.multi_cell(254, 13, _safe(t["post_weld_heat_treatment"]))

    # PROCESS / FILLER / POSITIONS / ELECTRICAL table
    y += 62
    rows_kv = [
        ("Welding Process (QW-401)", t["welding_process"]),
        ("Filler Materials (QW-404)", ", ".join(t["filler_materials"])),
        ("F-Numbers / Other Groupings", f"F-No.: {', '.join(eg['f_numbers'])}  |  Other: {', '.join(eg['other_groupings'])}"),
        ("Welding Positions (QW-405)", ", ".join(t["welding_positions"])),
        ("Shielding Gas (QW-408)", ", ".join(t["shielding_gas"]) if t["shielding_gas"] else "None"),
        ("Current Type & Polarity", spec.polarity),
        ("Number of Passes (QW-410)", t["number_of_passes"]),
    ]
    for lbl, val in rows_kv:
        pdf.set_xy(40, y)
        pdf.set_font("Times", "B", 9)
        pdf.cell(185, 22, f"  {lbl}", border=1)
        pdf.set_font("Times", "", 9.5)
        pdf.cell(347, 22, _safe(f"  {val}"), border=1)
        y += 22

    # Multi-column electrical table
    y += 12
    pdf.set_font("Times", "B", 9.5)
    pdf.set_xy(40, y)
    pdf.cell(532, 15, "ELECTRICAL CHARACTERISTICS (QW-409)")
    y += 16
    pdf.set_xy(40, y)
    pdf.set_font("Times", "B", 8.5)
    for h_txt, cw in (("Filler Diameter", 133), ("Amperage Range", 133), ("Voltage Range", 133), ("Travel Speed", 133)):
        pdf.cell(cw, 18, h_txt, border=1, align="C")
    y += 18
    pdf.set_font("Times", "", 9)
    for dia, amps, volts, spd in spec.electrical:
        pdf.set_xy(40, y)
        pdf.cell(133, 18, dia, border=1, align="C")
        pdf.cell(133, 18, amps, border=1, align="C")
        pdf.cell(133, 18, volts, border=1, align="C")
        pdf.cell(133, 18, spd, border=1, align="C")
        y += 18

    # --- PAGE 2 ---
    pdf.add_page()
    pdf.set_font("Times", "B", 11)
    pdf.set_xy(40, 30)
    pdf.cell(360, 14, _safe(f"WPS No.: {t['procedure_name']}  ({spec.rev_no})"))
    pdf.set_font("Times", "", 9.5)
    pdf.set_xy(400, 30)
    pdf.cell(172, 14, "Page 2 of 2", align="R")
    pdf.line(40, 48, 572, 48)

    y = 62
    pdf.rect(40, y, 532, 128)
    pdf.set_font("Times", "B", 9.5)
    pdf.set_xy(46, y + 6)
    pdf.cell(260, 14, "JOINT DESIGN & LIMITS (QW-402)")
    pdf.set_font("Times", "", 9)
    pdf.set_xy(46, y + 24)
    pdf.cell(260, 14, _safe(f"Joint Type: {t['joint_type']}"))
    pdf.set_xy(46, y + 40)
    pdf.cell(260, 14, _safe(f"Minimum Thickness: {jl['minimum_thickness']}"))
    pdf.set_xy(46, y + 56)
    pdf.cell(260, 14, _safe(f"Maximum Thickness: {jl['maximum_thickness']}"))
    pdf.set_xy(46, y + 72)
    pdf.cell(260, 14, _safe(f"Root Gap Range: {jl['gap_range']}"))
    pdf.set_xy(46, y + 88)
    pdf.cell(260, 14, _safe(f"Bevel / Included Angle Range: {jl['angle_range']}"))
    _draw_groove_sketch(pdf, 360, y + 32, jl["angle_range"], jl["gap_range"])

    y += 140
    pdf.rect(40, y, 532, 74)
    pdf.set_font("Times", "B", 9.5)
    pdf.set_xy(46, y + 6)
    pdf.cell(300, 14, "DIMENSIONAL LIMITS")
    pdf.set_font("Times", "", 9)
    pdf.set_xy(46, y + 24)
    pdf.cell(520, 14, _safe(f"Fillet Leg Length Range: {dl['leg_length_range']}"))
    pdf.set_xy(46, y + 40)
    pdf.cell(520, 14, _safe(f"Weld Size / Throat Range: {dl['weld_size_range']}"))
    pdf.set_xy(46, y + 56)
    pdf.cell(520, 14, _safe(f"Other Dimensions: {dl['other_dimensions']}"))

    y += 88
    pdf.rect(40, y, 532, 92)
    pdf.set_font("Times", "B", 9.5)
    pdf.set_xy(46, y + 6)
    pdf.cell(300, 14, "ADDITIONAL NOTES & TECHNIQUE")
    pdf.set_font("Times", "", 9.5)
    pdf.set_xy(46, y + 24)
    pdf.multi_cell(520, 14, _safe(t["additional_notes"]))

    pdf.output(str(out_pdf))


def _render_aws_compact_single(spec: WpsSpec, out_pdf: Path) -> None:
    """Single-page compact contractor WPS sheet."""
    t = spec.truth
    jl = t["joint_limits"]
    dl = t["dimensional_limits"]
    eg = t["electrode_groupings"]
    ph = t["preheat_and_interpass_temperatures"]

    pdf = FPDF(unit="pt", format="letter")
    pdf.set_auto_page_break(False)
    pdf.add_page()
    pdf.set_text_color(20, 24, 30)
    pdf.set_draw_color(50, 56, 66)

    pdf.set_fill_color(26, 44, 72)
    pdf.rect(36, 26, 540, 44, style="F")
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 13)
    pdf.set_xy(46, 33)
    pdf.cell(340, 16, _safe(f"WELDING PROCEDURE SPECIFICATION: {t['procedure_name']}"))
    pdf.set_font("Helvetica", "", 8.5)
    pdf.set_xy(46, 51)
    pdf.cell(340, 12, _safe(f"{spec.contractor_name} ({spec.contractor_city})  |  {t['governing_code']}"))
    pdf.set_xy(410, 36)
    pdf.cell(156, 14, f"{spec.rev_no}  |  {spec.wps_date}", align="R")

    pdf.set_text_color(20, 24, 30)
    y = 78
    blocks = [
        ("Welding Process", t["welding_process"], "Joint Type", t["joint_type"]),
        ("Base Materials", ", ".join(t["base_materials"]), "P-Numbers", ", ".join(eg["p_numbers"])),
        ("Filler Materials", ", ".join(t["filler_materials"]), "F-No / Other", f"{', '.join(eg['f_numbers'])} / {', '.join(eg['other_groupings'])}"),
        ("Thickness Range", f"{jl['minimum_thickness']} to {jl['maximum_thickness']}", "Root Gap / Angle", f"{jl['gap_range']}  |  {jl['angle_range']}"),
        ("Leg Length Range", dl["leg_length_range"], "Weld Size Range", dl["weld_size_range"]),
        ("Other Dimensions", dl["other_dimensions"], "Number of Passes", t["number_of_passes"]),
        ("Welding Positions", ", ".join(t["welding_positions"]), "Shielding Gas", ", ".join(t["shielding_gas"]) if t["shielding_gas"] else "None"),
        ("Preheat / Interpass", f"Min {ph['minimum_preheat']} / Max {ph['maximum_interpass']} {ph['units']}", "Polarity", spec.polarity),
    ]
    for l1, v1, l2, v2 in blocks:
        pdf.set_xy(36, y)
        pdf.set_fill_color(242, 245, 249)
        pdf.set_font("Helvetica", "B", 7.5)
        pdf.cell(92, 24, f" {l1}", border=1, fill=True)
        pdf.set_font("Helvetica", "", 8)
        pdf.cell(178, 24, _safe(f" {v1}"), border=1)
        pdf.set_font("Helvetica", "B", 7.5)
        pdf.cell(92, 24, f" {l2}", border=1, fill=True)
        pdf.set_font("Helvetica", "", 8)
        pdf.cell(178, 24, _safe(f" {v2}"), border=1)
        y += 24

    y += 8
    pdf.rect(36, y, 540, 40)
    pdf.set_font("Helvetica", "B", 8)
    pdf.set_xy(42, y + 4)
    pdf.cell(160, 12, "POST-WELD HEAT TREATMENT (PWHT):")
    pdf.set_font("Helvetica", "", 8.5)
    pdf.set_xy(42, y + 18)
    pdf.cell(528, 14, _safe(t["post_weld_heat_treatment"]))

    y += 50
    pdf.rect(36, y, 220, 88)
    _draw_groove_sketch(pdf, 58, y + 12, jl["angle_range"], jl["gap_range"])

    # Electrical table on right of sketch
    pdf.set_xy(264, y)
    pdf.set_fill_color(235, 239, 246)
    pdf.set_font("Helvetica", "B", 7.5)
    for txt, cw in (("Filler", 86), ("Amps", 76), ("Volts", 76), ("Speed", 74)):
        pdf.cell(cw, 17, txt, border=1, align="C", fill=True)
    ey = y + 17
    pdf.set_font("Helvetica", "", 8)
    for dia, amps, volts, spd in spec.electrical:
        pdf.set_xy(264, ey)
        pdf.cell(86, 17, dia, border=1, align="C")
        pdf.cell(76, 17, amps, border=1, align="C")
        pdf.cell(76, 17, volts, border=1, align="C")
        pdf.cell(74, 17, spd, border=1, align="C")
        ey += 17

    y += 100
    pdf.rect(36, y, 540, 56)
    pdf.set_font("Helvetica", "B", 8)
    pdf.set_xy(42, y + 5)
    pdf.cell(200, 12, "ADDITIONAL NOTES:")
    pdf.set_font("Helvetica", "", 8.5)
    pdf.set_xy(42, y + 19)
    pdf.multi_cell(528, 13, _safe(t["additional_notes"]))

    pdf.output(str(out_pdf))


RENDERERS = {
    "asme_ix_prowrite": _render_asme_ix_prowrite,
    "aws_compact_single": _render_aws_compact_single,
}


def generate_wps_document(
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
    lvl = parse_level(level)
    level_name = LEVEL_NAMES[lvl]
    out_root = Path(out_dir)
    out_root.mkdir(parents=True, exist_ok=True)

    spec = synthesize_wps(seed, template=template)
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
        "schema_id": "weldpoint.wps.v1",
        "track": "wps-extract",
        "seed": seed,
        "template": spec.template,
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
    p.add_argument("--seed", required=True, help="Deterministic seed (e.g. practice-wps-0001)")
    p.add_argument("--out-dir", type=Path, required=True)
    p.add_argument("--level", default="0")
    p.add_argument("--template", default=None, choices=TEMPLATES)
    p.add_argument("--no-png", action="store_true")
    add_empirical_degrade_cli_args(p)
    args = p.parse_args()
    meta = generate_wps_document(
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
