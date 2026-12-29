"""Seed-derived synthetic Welder Performance Qualification (WPQ) generator (WPQ-Extract).

Generates deterministic, ASME BPVC Section IX Form QW-484A domain-valid WPQ
documents matching ``generators/schemas/wpq.schema.json`` across 3 realistic
visual templates:

- ``asme_qw484a_classic``: Official ASME Section IX Form QW-484A two-column
  Actual Values vs. Range Qualified layout with guided bend / RT exam block and
  certification signatures.
- ``contractor_two_process``: Industrial mechanical contractor WPQ sheet
  highlighting dual-process ``GTAW`` root + ``SMAW`` fill/cap qualification
  (with bold top-right stamp badge and side-by-side process columns).
- ``ua_union_card_cert``: Third-party testing lab / union training center
  qualification certificate with vector lab seal, high-contrast stamp badge,
  tabular essential variables, and wallet-card continuity strip.

Supports all 4 output quality levels and composable empirical degradation flags
via ``generators/degrade.py``, plus programmatic overrides (``welder_name``,
``stamp_symbol``, ``wps_number``, ``processes``, ``company_name``,
``project_name``, etc.) for project-linked pipelines.

Usage:
    python -m generators.wpq --seed practice-wpq-0001 --level scan-light --out-dir tmp/wpq_demo
"""
from __future__ import annotations

import argparse
import calendar
from copy import deepcopy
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

from generators.degrade import (
    LEVEL_NAMES,
    add_empirical_degrade_cli_args,
    degrade_pdf,
    parse_level,
)

TEMPLATES = (
    "asme_qw484a_classic",
    "contractor_two_process",
    "ua_union_card_cert",
)

CONTRACTORS = [
    ("Keystone Mechanical & Piping LLC", "Tulsa, OK", "KMP"),
    ("Gulf Coast Process Fabricators Inc.", "Baton Rouge, LA", "GCF"),
    ("Red River Industrial Contractors LLC", "Pasadena, TX", "RRI"),
    ("Great Lakes Piping & Boiler Corp.", "Toledo, OH", "GLP"),
    ("Blue Ridge Process Mechanical Co.", "Roanoke, VA", "BRM"),
    ("Cascade Industrial Welding Services", "Tacoma, WA", "CIW"),
]

PROJECTS = [
    "Hydrotreater Unit Revamp - Job #4410",
    "Alkylation Unit Piping Upgrade - Job #5208",
    "Main Steam Header Replacement - Job #3892",
    "Sulfur Recovery Turnaround - Job #6174",
    "Amine Treating Expansion - Job #7045",
    "Compressor Station Tie-Ins - Job #2931",
]

CODE_EDITIONS = [
    "ASME BPVC Section IX (2023 Edition)",
    "ASME BPVC Section IX (2025 Edition)",
]

# 100% synthetic welder roster (name, initials_prefix, default_stamp)
SYNTHETIC_WELDERS = [
    ("Marcus D. Vance", "MV", "MV-14"),
    ("Elena R. Castillo", "EC", "EC-22"),
    ("Trevor J. Lindholm", "TL", "TL-08"),
    ("Derrick K. Holloway", "DH", "DH-31"),
    ("Nadia S. Haddad", "NH", "NH-19"),
    ("Carlos A. Morales", "CM", "CM-45"),
    ("Hannah M. Kowalski", "HK", "HK-07"),
    ("Devon R. Okafor", "DO", "DO-53"),
    ("Garrett P. Callahan", "GC", "GC-29"),
    ("Tessa L. Whitaker", "TW", "TW-16"),
    ("Raymond B. Takahashi", "RT", "RT-38"),
    ("Brianna C. Alvarez", "BA", "BA-64"),
]

# Synthetic CWI witnesses & certifying QA managers
CWI_PERSONNEL = [
    ("Gregory H. Halvorsen", "AWS CWI #18042219", "QA/QC Manager"),
    ("Patricia N. Lindstrom", "AWS CWI #20091455", "Chief Welding Inspector"),
    ("Kenneth W. Osei", "AWS CWI #19053108", "Welding Engineering Lead"),
    ("Laura E. Jennings", "AWS CWI #21078340", "Corporate QA Director"),
    ("Robert T. Mendoza", "AWS CWI #17066291", "Testing & Training Coordinator"),
    ("Sandra L. Kowalczyk", "AWS CWI #22031984", "Senior Welding Examiner"),
]

TESTING_LABS = [
    ("Meridian Metallurgical & Weld Testing Labs", "Houston, TX", "MMWTL"),
    ("Heartland Nondestructive & Mechanical Testing LLC", "Toledo, OH", "HNMT"),
    ("Brazos Valley Industrial Testing Services", "Pasadena, TX", "BVITS"),
    ("United Pipefitters Training & Qualification Center (Local 814)", "Baton Rouge, LA", "UA-814"),
    ("Great Lakes Accredited Weld Testing Laboratory", "Cleveland, OH", "GLWTL"),
]

DATE_FORMATS = ("iso", "us_slash", "dd_mon_yyyy")

# ASME IX Table QW-423.1 qualified P-number range for P-1..P-15F coupons
_PNO_RANGE_STD = "P-1 through P-15F, P-34, P-41 through P-49"


def _build_profiles() -> list[dict[str, Any]]:
    """Return realistic ASME Section IX single- and dual-process WPQ profiles."""
    return [
        # 0: Dual-process CS 2" Sch 160 6G (Classic Refinery Monster Combo: GTAW Root + SMAW Fill/Cap)
        {
            "key": "cs_gtaw_smaw_2in",
            "wps_prefix": "WPS-CS-GT-SM",
            "dual": True,
            "p_no": "P-1",
            "process_tags": ("GTAW", "SMAW"),
            "test_coupon": {
                "base_metal_spec": "SA-106 Gr. B",
                "base_metal_p_no": "P-1",
                "form": "Pipe",
                "diameter_nps": '2" NPS',
                "actual_od_in": 2.375,
                "wall_thickness_in": 0.344,
                "groove_or_fillet": "Groove",
                "backing_used": False,
            },
            "processes": [
                {
                    "process": "GTAW",
                    "process_type": "Manual",
                    "pass_role": "Root",
                    "backing_actual": "Without Backing (Open Root)",
                    "backing_qualified": "With or Without Backing",
                    "filler_spec_sfa": "SFA-5.18",
                    "filler_aws_class": "ER70S-2",
                    "f_number_actual": "F-6",
                    "f_number_qualified": "F-6",
                    "deposit_thickness_actual_in": 0.156,
                    "deposit_thickness_qualified_max_in": 0.312,
                    "position_actual": "6G",
                    "positions_qualified": "All Positions (Groove & Fillet)",
                    "progression_actual": "Uphill",
                    "progression_qualified": "Uphill",
                    "gas_backing_actual": "Without Backing Gas",
                    "gas_backing_qualified": "With or Without Backing Gas",
                    "current_polarity_actual": "DCEN",
                    "current_polarity_qualified": "DCEN",
                    "diameter_qualified_min_in": 1.0,
                    "diameter_qualified_max_in": "Unlimited",
                    "p_number_qualified": _PNO_RANGE_STD,
                },
                {
                    "process": "SMAW",
                    "process_type": "Manual",
                    "pass_role": "Fill & Cap",
                    "backing_actual": "Weld Metal Backing (GTAW Root)",
                    "backing_qualified": "With Backing Only",
                    "filler_spec_sfa": "SFA-5.1",
                    "filler_aws_class": "E7018",
                    "f_number_actual": "F-4",
                    "f_number_qualified": "F-1 through F-4 (With Backing)",
                    "deposit_thickness_actual_in": 0.188,
                    "deposit_thickness_qualified_max_in": 0.376,
                    "position_actual": "6G",
                    "positions_qualified": "All Positions (Groove & Fillet)",
                    "progression_actual": "Uphill",
                    "progression_qualified": "Uphill",
                    "gas_backing_actual": "N/A (SMAW)",
                    "gas_backing_qualified": "N/A",
                    "current_polarity_actual": "DCEP",
                    "current_polarity_qualified": "DCEP",
                    "diameter_qualified_min_in": 1.0,
                    "diameter_qualified_max_in": "Unlimited",
                    "p_number_qualified": _PNO_RANGE_STD,
                },
            ],
        },
        # 1: Dual-process CS 6" Sch 80 6G (GTAW Root + SMAW Fill/Cap)
        {
            "key": "cs_gtaw_smaw_6in",
            "wps_prefix": "WPS-CS-GT-SM",
            "dual": True,
            "p_no": "P-1",
            "process_tags": ("GTAW", "SMAW"),
            "test_coupon": {
                "base_metal_spec": "SA-106 Gr. B",
                "base_metal_p_no": "P-1",
                "form": "Pipe",
                "diameter_nps": '6" NPS',
                "actual_od_in": 6.625,
                "wall_thickness_in": 0.432,
                "groove_or_fillet": "Groove",
                "backing_used": False,
            },
            "processes": [
                {
                    "process": "GTAW",
                    "process_type": "Manual",
                    "pass_role": "Root",
                    "backing_actual": "Without Backing (Open Root)",
                    "backing_qualified": "With or Without Backing",
                    "filler_spec_sfa": "SFA-5.18",
                    "filler_aws_class": "ER70S-2",
                    "f_number_actual": "F-6",
                    "f_number_qualified": "F-6",
                    "deposit_thickness_actual_in": 0.156,
                    "deposit_thickness_qualified_max_in": 0.312,
                    "position_actual": "6G",
                    "positions_qualified": "All Positions (Groove & Fillet)",
                    "progression_actual": "Uphill",
                    "progression_qualified": "Uphill",
                    "gas_backing_actual": "Without Backing Gas",
                    "gas_backing_qualified": "With or Without Backing Gas",
                    "current_polarity_actual": "DCEN",
                    "current_polarity_qualified": "DCEN",
                    "diameter_qualified_min_in": 2.875,
                    "diameter_qualified_max_in": "Unlimited",
                    "p_number_qualified": _PNO_RANGE_STD,
                },
                {
                    "process": "SMAW",
                    "process_type": "Manual",
                    "pass_role": "Fill & Cap",
                    "backing_actual": "Weld Metal Backing (GTAW Root)",
                    "backing_qualified": "With Backing Only",
                    "filler_spec_sfa": "SFA-5.1",
                    "filler_aws_class": "E7018",
                    "f_number_actual": "F-4",
                    "f_number_qualified": "F-1 through F-4 (With Backing)",
                    "deposit_thickness_actual_in": 0.276,
                    "deposit_thickness_qualified_max_in": 0.552,
                    "position_actual": "6G",
                    "positions_qualified": "All Positions (Groove & Fillet)",
                    "progression_actual": "Uphill",
                    "progression_qualified": "Uphill",
                    "gas_backing_actual": "N/A (SMAW)",
                    "gas_backing_qualified": "N/A",
                    "current_polarity_actual": "DCEP",
                    "current_polarity_qualified": "DCEP",
                    "diameter_qualified_min_in": 2.875,
                    "diameter_qualified_max_in": "Unlimited",
                    "p_number_qualified": _PNO_RANGE_STD,
                },
            ],
        },
        # 2: Dual-process Chrome-Moly P-4 6" Sch 80 6G (GTAW Root w/ Argon Purge + SMAW Fill/Cap)
        {
            "key": "crmo_gtaw_smaw_6in",
            "wps_prefix": "WPS-CRMO-P11",
            "dual": True,
            "p_no": "P-4",
            "process_tags": ("GTAW", "SMAW"),
            "test_coupon": {
                "base_metal_spec": "SA-335 P11",
                "base_metal_p_no": "P-4",
                "form": "Pipe",
                "diameter_nps": '6" NPS',
                "actual_od_in": 6.625,
                "wall_thickness_in": 0.432,
                "groove_or_fillet": "Groove",
                "backing_used": False,
            },
            "processes": [
                {
                    "process": "GTAW",
                    "process_type": "Manual",
                    "pass_role": "Root",
                    "backing_actual": "Without Backing (Open Root)",
                    "backing_qualified": "With or Without Backing",
                    "filler_spec_sfa": "SFA-5.28",
                    "filler_aws_class": "ER80S-B2",
                    "f_number_actual": "F-6",
                    "f_number_qualified": "F-6",
                    "deposit_thickness_actual_in": 0.156,
                    "deposit_thickness_qualified_max_in": 0.312,
                    "position_actual": "6G",
                    "positions_qualified": "All Positions (Groove & Fillet)",
                    "progression_actual": "Uphill",
                    "progression_qualified": "Uphill",
                    "gas_backing_actual": "With Inert Backing Gas (100% Argon)",
                    "gas_backing_qualified": "With Inert Backing Gas Only",
                    "current_polarity_actual": "DCEN",
                    "current_polarity_qualified": "DCEN",
                    "diameter_qualified_min_in": 2.875,
                    "diameter_qualified_max_in": "Unlimited",
                    "p_number_qualified": _PNO_RANGE_STD,
                },
                {
                    "process": "SMAW",
                    "process_type": "Manual",
                    "pass_role": "Fill & Cap",
                    "backing_actual": "Weld Metal Backing (GTAW Root)",
                    "backing_qualified": "With Backing Only",
                    "filler_spec_sfa": "SFA-5.5",
                    "filler_aws_class": "E8018-B2",
                    "f_number_actual": "F-4",
                    "f_number_qualified": "F-1 through F-4 (With Backing)",
                    "deposit_thickness_actual_in": 0.276,
                    "deposit_thickness_qualified_max_in": 0.552,
                    "position_actual": "6G",
                    "positions_qualified": "All Positions (Groove & Fillet)",
                    "progression_actual": "Uphill",
                    "progression_qualified": "Uphill",
                    "gas_backing_actual": "N/A (SMAW)",
                    "gas_backing_qualified": "N/A",
                    "current_polarity_actual": "DCEP",
                    "current_polarity_qualified": "DCEP",
                    "diameter_qualified_min_in": 2.875,
                    "diameter_qualified_max_in": "Unlimited",
                    "p_number_qualified": _PNO_RANGE_STD,
                },
            ],
        },
        # 3: Single-process Stainless P-8 2" Sch 80S 6G (GTAW Full Weld w/ Argon Purge)
        {
            "key": "ss_gtaw_2in",
            "wps_prefix": "WPS-SS-GTAW",
            "dual": False,
            "p_no": "P-8",
            "process_tags": ("GTAW",),
            "test_coupon": {
                "base_metal_spec": "SA-312 TP316L",
                "base_metal_p_no": "P-8",
                "form": "Pipe",
                "diameter_nps": '2" NPS',
                "actual_od_in": 2.375,
                "wall_thickness_in": 0.218,
                "groove_or_fillet": "Groove",
                "backing_used": False,
            },
            "processes": [
                {
                    "process": "GTAW",
                    "process_type": "Manual",
                    "pass_role": "Full Weld",
                    "backing_actual": "Without Backing (Open Root)",
                    "backing_qualified": "With or Without Backing",
                    "filler_spec_sfa": "SFA-5.9",
                    "filler_aws_class": "ER316L",
                    "f_number_actual": "F-6",
                    "f_number_qualified": "F-6",
                    "deposit_thickness_actual_in": 0.218,
                    "deposit_thickness_qualified_max_in": 0.436,
                    "position_actual": "6G",
                    "positions_qualified": "All Positions (Groove & Fillet)",
                    "progression_actual": "Uphill",
                    "progression_qualified": "Uphill",
                    "gas_backing_actual": "With Inert Backing Gas (100% Argon)",
                    "gas_backing_qualified": "With Inert Backing Gas Only",
                    "current_polarity_actual": "DCEN",
                    "current_polarity_qualified": "DCEN",
                    "diameter_qualified_min_in": 1.0,
                    "diameter_qualified_max_in": "Unlimited",
                    "p_number_qualified": _PNO_RANGE_STD,
                },
            ],
        },
        # 4: Single-process CS 6" Sch 80 2G+5G (SMAW Full Weld)
        {
            "key": "cs_smaw_6in",
            "wps_prefix": "WPS-CS-SMAW",
            "dual": False,
            "p_no": "P-1",
            "process_tags": ("SMAW",),
            "test_coupon": {
                "base_metal_spec": "SA-106 Gr. B",
                "base_metal_p_no": "P-1",
                "form": "Pipe",
                "diameter_nps": '6" NPS',
                "actual_od_in": 6.625,
                "wall_thickness_in": 0.432,
                "groove_or_fillet": "Groove",
                "backing_used": False,
            },
            "processes": [
                {
                    "process": "SMAW",
                    "process_type": "Manual",
                    "pass_role": "Full Weld",
                    "backing_actual": "Without Backing (Open Root)",
                    "backing_qualified": "With or Without Backing",
                    "filler_spec_sfa": "SFA-5.1",
                    "filler_aws_class": "E7018",
                    "f_number_actual": "F-4",
                    "f_number_qualified": "F-1 through F-4 (With Backing); F-4 (Without Backing)",
                    "deposit_thickness_actual_in": 0.432,
                    "deposit_thickness_qualified_max_in": 0.864,
                    "position_actual": "2G+5G",
                    "positions_qualified": "All Positions (Groove & Fillet)",
                    "progression_actual": "Uphill",
                    "progression_qualified": "Uphill",
                    "gas_backing_actual": "N/A (SMAW)",
                    "gas_backing_qualified": "N/A",
                    "current_polarity_actual": "DCEP",
                    "current_polarity_qualified": "DCEP",
                    "diameter_qualified_min_in": 2.875,
                    "diameter_qualified_max_in": "Unlimited",
                    "p_number_qualified": _PNO_RANGE_STD,
                },
            ],
        },
        # 5: Single-process Plate 3G+4G (FCAW Semi-Automatic)
        {
            "key": "cs_fcaw_plate",
            "wps_prefix": "WPS-STR-FCAW",
            "dual": False,
            "p_no": "P-1",
            "process_tags": ("FCAW",),
            "test_coupon": {
                "base_metal_spec": "SA-516 Gr. 70",
                "base_metal_p_no": "P-1",
                "form": "Plate",
                "diameter_nps": None,
                "actual_od_in": None,
                "wall_thickness_in": 0.750,
                "groove_or_fillet": "Groove",
                "backing_used": True,
            },
            "processes": [
                {
                    "process": "FCAW",
                    "process_type": "Semi-Automatic",
                    "pass_role": "Full Weld",
                    "backing_actual": "With Steel Backing Strip",
                    "backing_qualified": "With Backing Only",
                    "filler_spec_sfa": "SFA-5.20",
                    "filler_aws_class": "E71T-1C",
                    "f_number_actual": "F-6",
                    "f_number_qualified": "F-6",
                    "deposit_thickness_actual_in": 0.750,
                    "deposit_thickness_qualified_max_in": "Maximum to be welded",
                    "position_actual": "3G+4G",
                    "positions_qualified": "Flat, Vertical, Overhead (Groove); All (Fillet)",
                    "progression_actual": "Uphill",
                    "progression_qualified": "Uphill",
                    "gas_backing_actual": "N/A (With Backing)",
                    "gas_backing_qualified": "N/A",
                    "current_polarity_actual": "DCEP",
                    "current_polarity_qualified": "DCEP",
                    "diameter_qualified_min_in": 2.875,
                    "diameter_qualified_max_in": "Unlimited",
                    "p_number_qualified": _PNO_RANGE_STD,
                },
            ],
        },
        # 6: Single-process Shop Roll 1G Pipe (GMAW Semi-Automatic)
        {
            "key": "cs_gmaw_4in",
            "wps_prefix": "WPS-CS-GMAW",
            "dual": False,
            "p_no": "P-1",
            "process_tags": ("GMAW",),
            "test_coupon": {
                "base_metal_spec": "SA-106 Gr. B",
                "base_metal_p_no": "P-1",
                "form": "Pipe",
                "diameter_nps": '4" NPS',
                "actual_od_in": 4.500,
                "wall_thickness_in": 0.237,
                "groove_or_fillet": "Groove",
                "backing_used": True,
            },
            "processes": [
                {
                    "process": "GMAW",
                    "process_type": "Semi-Automatic",
                    "pass_role": "Full Weld",
                    "backing_actual": "With Steel Backing Ring",
                    "backing_qualified": "With Backing Only",
                    "filler_spec_sfa": "SFA-5.18",
                    "filler_aws_class": "ER70S-6",
                    "f_number_actual": "F-6",
                    "f_number_qualified": "F-6",
                    "deposit_thickness_actual_in": 0.237,
                    "deposit_thickness_qualified_max_in": 0.474,
                    "position_actual": "1G",
                    "positions_qualified": "Flat (Groove & Fillet)",
                    "progression_actual": "N/A (Flat)",
                    "progression_qualified": "N/A",
                    "gas_backing_actual": "N/A (With Backing)",
                    "gas_backing_qualified": "N/A",
                    "current_polarity_actual": "DCEP (Spray Transfer)",
                    "current_polarity_qualified": "DCEP (Spray/Globular)",
                    "diameter_qualified_min_in": 2.875,
                    "diameter_qualified_max_in": "Unlimited",
                    "p_number_qualified": _PNO_RANGE_STD,
                },
            ],
        },
    ]


WPQ_PROFILES = _build_profiles()


def _validate_seed(seed: str) -> str:
    if not isinstance(seed, str) or not seed.strip():
        raise ValueError("seed must be a non-empty string")
    return seed


def _rng_for_seed(seed: str) -> random.Random:
    digest = hashlib.sha256(f"weldpoint.wpq.v1|{seed}".encode("utf-8")).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))


def _add_months(d: date, months: int) -> date:
    total = (d.year * 12 + (d.month - 1)) + months
    year = total // 12
    month = (total % 12) + 1
    day = min(d.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def _format_date(iso_date: str, style: str) -> str:
    d = date.fromisoformat(iso_date)
    if style == "iso":
        return d.strftime("%Y-%m-%d")
    if style == "us_slash":
        return d.strftime("%m/%d/%Y")
    return d.strftime("%d-%b-%Y")


def _safe(text: Any) -> str:
    cleaned = (
        str(text if text is not None else "")
        .replace("\u2014", "-")
        .replace("\u2013", "-")
        .replace("\u2018", "'")
        .replace("\u2019", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u00b0", " deg")
        .replace("\u00d7", "x")
        .replace("\u2264", "<=")
        .replace("\u2265", ">=")
    )
    return cleaned.encode("latin-1", "replace").decode("latin-1")


def _fit_text(pdf: FPDF, text: Any, max_w: float) -> str:
    """Truncate text cleanly with '...' only if it would exceed cell width."""
    s = _safe(text)
    if pdf.get_string_width(s) <= max_w:
        return s
    ell = "..."
    lo, hi = 0, len(s)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if pdf.get_string_width(s[:mid] + ell) <= max_w:
            lo = mid
        else:
            hi = mid - 1
    return s[:lo].rstrip() + ell


def _fmt_dep_max(val: float | int | str) -> str:
    if isinstance(val, (int, float)):
        return f"{val:.3f} in (2t)"
    return str(val)


def _fmt_od_range(min_in: float | int, max_in: str | float | int) -> str:
    max_s = str(max_in) if isinstance(max_in, str) else f"{max_in:.3f} in"
    return f"{float(min_in):.3f} in OD to {max_s}"


def _filter_degrade_kwargs(kwargs: dict[str, Any]) -> dict[str, Any]:
    sig = inspect.signature(degrade_pdf)
    if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()):
        return dict(kwargs)
    allowed = set(sig.parameters.keys())
    return {k: v for k, v in kwargs.items() if k in allowed}


def _draw_signature_stroke(
    pdf: FPDF,
    x: float,
    y: float,
    w: float,
    h: float,
    seed_tag: str,
    color: tuple[int, int, int] = (20, 48, 122),
) -> None:
    """Draw a smooth, realistic deterministic vector cursive signature."""
    rng = random.Random(int.from_bytes(hashlib.sha256(seed_tag.encode("utf-8")).digest()[:6], "big"))
    pdf.set_draw_color(*color)
    pdf.set_line_width(0.75)

    # Smooth parametric cursive stroke with initial capital loop + flowing baseline tail
    n_pts = 56
    f1 = rng.uniform(5.5, 7.8)
    f2 = rng.uniform(11.0, 15.0)
    ph1 = rng.uniform(0, math.pi * 2)
    ph2 = rng.uniform(0, math.pi * 2)
    pts: list[tuple[float, float]] = []
    for i in range(n_pts):
        t = i / (n_pts - 1)
        if t < 0.16:
            # Initial capital flourish loop
            u = t / 0.16
            px = x + w * (0.04 + 0.11 * u - 0.045 * math.sin(u * math.pi * 2))
            py = y + h * (0.72 - 0.56 * math.sin(u * math.pi))
        else:
            u = (t - 0.16) / 0.84
            px = x + w * (0.14 + 0.84 * u + 0.018 * math.cos(u * f1 * math.pi))
            env = (1.0 - 0.65 * u) * (math.sin(u * math.pi) ** 0.35 + 0.25)
            wave = 0.26 * math.sin(u * f1 * math.pi + ph1) + 0.11 * math.sin(u * f2 * math.pi + ph2)
            py = y + h * (0.64 - wave * env)
        pts.append((px, py))

    for i in range(len(pts) - 1):
        pdf.line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1])
    pdf.set_line_width(0.5)
    pdf.set_draw_color(40, 45, 55)


def _draw_lab_seal(
    pdf: FPDF,
    cx: float,
    cy: float,
    r: float,
    short_code: str,
    accent: tuple[int, int, int] = (122, 32, 33),
) -> None:
    """Draw a crisp circular vector testing-lab / union certification seal."""
    pdf.set_draw_color(*accent)
    pdf.set_line_width(1.35)
    pdf.ellipse(cx - r, cy - r, 2 * r, 2 * r)
    pdf.set_line_width(0.6)
    pdf.ellipse(cx - r + 3.2, cy - r + 3.2, 2 * (r - 3.2), 2 * (r - 3.2))
    # Horizontal inner banner band clipped neatly inside inner ring
    half_chord = math.sqrt(max(1.0, (r - 3.8) ** 2 - 5.5 ** 2))
    pdf.set_fill_color(*accent)
    pdf.rect(cx - half_chord, cy - 5.8, 2 * half_chord, 11.6, style="F")
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 6.8)
    pdf.set_xy(cx - half_chord, cy - 4.8)
    pdf.cell(2 * half_chord, 9.6, _safe(short_code), align="C")

    pdf.set_text_color(*accent)
    pdf.set_font("Helvetica", "B", 4.6)
    pdf.set_xy(cx - r + 6, cy - r + 8.5)
    pdf.cell(2 * (r - 6), 6.5, "ASME SEC. IX", align="C")
    pdf.set_xy(cx - r + 6, cy + r - 14.5)
    pdf.cell(2 * (r - 6), 6.5, "CERTIFIED", align="C")
    pdf.set_line_width(0.5)
    pdf.set_draw_color(40, 45, 55)
    pdf.set_text_color(20, 24, 30)


@dataclass
class WpqSpec:
    seed: str
    template: str
    date_style: str
    company_city: str
    lab_city: str
    lab_short: str
    truth: dict[str, Any]


def _normalize_process_override(
    processes_override: str | list[str] | list[dict[str, Any]],
    base_profile: dict[str, Any],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Resolve user-supplied ``processes`` override into a matched coupon + ASME IX process list."""
    # Case 1: List of dicts (partial or complete process objects)
    if isinstance(processes_override, list) and processes_override and isinstance(processes_override[0], dict):
        if len(processes_override) > 2:
            raise ValueError("ASME IX WPQ supports 1 or 2 processes")
        out: list[dict[str, Any]] = []
        for idx, raw in enumerate(processes_override):
            proc_code = str(raw.get("process", "GTAW" if idx == 0 else "SMAW")).upper()
            template_proc = _default_process_entry(proc_code, is_dual=len(processes_override) == 2, idx=idx)
            merged = dict(template_proc)
            merged.update(raw)
            out.append(merged)
        return deepcopy(base_profile["test_coupon"]), out

    # Case 2: String like "GTAW+SMAW", "GTAW/SMAW", "GTAW" or list of strings like ["GTAW", "SMAW"]
    if isinstance(processes_override, str):
        tokens = [
            tok.strip().upper()
            for tok in processes_override.replace("/", "+").replace(",", "+").split("+")
            if tok.strip()
        ]
    elif isinstance(processes_override, list):
        tokens = [str(tok).strip().upper() for tok in processes_override if str(tok).strip()]
    else:
        raise ValueError(f"Unsupported processes override: {processes_override!r}")

    if not tokens or len(tokens) > 2:
        raise ValueError(f"processes must specify 1 or 2 processes, got {tokens!r}")
    valid = {"GTAW", "SMAW", "FCAW", "GMAW"}
    for tok in tokens:
        if tok not in valid:
            raise ValueError(f"Unsupported process {tok!r}; expected one of {sorted(valid)}")

    # Find best matching built-in profile first
    for prof in WPQ_PROFILES:
        if list(prof["process_tags"]) == tokens:
            return deepcopy(prof["test_coupon"]), deepcopy(prof["processes"])

    # Otherwise construct ASME IX consistent entries for the requested combination
    coupon = deepcopy(base_profile["test_coupon"])
    built = [
        _default_process_entry(tok, is_dual=len(tokens) == 2, idx=i)
        for i, tok in enumerate(tokens)
    ]
    return coupon, built


def _default_process_entry(proc: str, *, is_dual: bool, idx: int) -> dict[str, Any]:
    """Return an ASME IX valid default process dict for GTAW/SMAW/FCAW/GMAW."""
    if proc == "GTAW":
        return {
            "process": "GTAW",
            "process_type": "Manual",
            "pass_role": "Root" if (is_dual and idx == 0) else "Full Weld",
            "backing_actual": "Without Backing (Open Root)",
            "backing_qualified": "With or Without Backing",
            "filler_spec_sfa": "SFA-5.18",
            "filler_aws_class": "ER70S-2",
            "f_number_actual": "F-6",
            "f_number_qualified": "F-6",
            "deposit_thickness_actual_in": 0.156 if is_dual else 0.250,
            "deposit_thickness_qualified_max_in": 0.312 if is_dual else 0.500,
            "position_actual": "6G",
            "positions_qualified": "All Positions (Groove & Fillet)",
            "progression_actual": "Uphill",
            "progression_qualified": "Uphill",
            "gas_backing_actual": "Without Backing Gas",
            "gas_backing_qualified": "With or Without Backing Gas",
            "current_polarity_actual": "DCEN",
            "current_polarity_qualified": "DCEN",
            "diameter_qualified_min_in": 1.0,
            "diameter_qualified_max_in": "Unlimited",
            "p_number_qualified": _PNO_RANGE_STD,
        }
    if proc == "SMAW":
        return {
            "process": "SMAW",
            "process_type": "Manual",
            "pass_role": "Fill & Cap" if (is_dual and idx == 1) else "Full Weld",
            "backing_actual": "Weld Metal Backing (GTAW Root)" if (is_dual and idx == 1) else "Without Backing (Open Root)",
            "backing_qualified": "With Backing Only" if (is_dual and idx == 1) else "With or Without Backing",
            "filler_spec_sfa": "SFA-5.1",
            "filler_aws_class": "E7018",
            "f_number_actual": "F-4",
            "f_number_qualified": "F-1 through F-4 (With Backing)" if (is_dual and idx == 1) else "F-1 through F-4",
            "deposit_thickness_actual_in": 0.276 if is_dual else 0.432,
            "deposit_thickness_qualified_max_in": 0.552 if is_dual else 0.864,
            "position_actual": "6G",
            "positions_qualified": "All Positions (Groove & Fillet)",
            "progression_actual": "Uphill",
            "progression_qualified": "Uphill",
            "gas_backing_actual": "N/A (SMAW)",
            "gas_backing_qualified": "N/A",
            "current_polarity_actual": "DCEP",
            "current_polarity_qualified": "DCEP",
            "diameter_qualified_min_in": 1.0 if is_dual else 2.875,
            "diameter_qualified_max_in": "Unlimited",
            "p_number_qualified": _PNO_RANGE_STD,
        }
    if proc == "FCAW":
        return {
            "process": "FCAW",
            "process_type": "Semi-Automatic",
            "pass_role": "Fill & Cap" if (is_dual and idx == 1) else "Full Weld",
            "backing_actual": "Weld Metal Backing" if (is_dual and idx == 1) else "With Steel Backing Strip",
            "backing_qualified": "With Backing Only",
            "filler_spec_sfa": "SFA-5.20",
            "filler_aws_class": "E71T-1C",
            "f_number_actual": "F-6",
            "f_number_qualified": "F-6",
            "deposit_thickness_actual_in": 0.312 if is_dual else 0.750,
            "deposit_thickness_qualified_max_in": 0.624 if is_dual else "Maximum to be welded",
            "position_actual": "6G" if is_dual else "3G+4G",
            "positions_qualified": "All Positions (Groove & Fillet)" if is_dual else "Flat, Vertical, Overhead (Groove); All (Fillet)",
            "progression_actual": "Uphill",
            "progression_qualified": "Uphill",
            "gas_backing_actual": "N/A (With Backing)",
            "gas_backing_qualified": "N/A",
            "current_polarity_actual": "DCEP",
            "current_polarity_qualified": "DCEP",
            "diameter_qualified_min_in": 2.875,
            "diameter_qualified_max_in": "Unlimited",
            "p_number_qualified": _PNO_RANGE_STD,
        }
    return {
        "process": "GMAW",
        "process_type": "Semi-Automatic",
        "pass_role": "Fill & Cap" if (is_dual and idx == 1) else "Full Weld",
        "backing_actual": "Weld Metal Backing" if (is_dual and idx == 1) else "With Steel Backing Ring",
        "backing_qualified": "With Backing Only",
        "filler_spec_sfa": "SFA-5.18",
        "filler_aws_class": "ER70S-6",
        "f_number_actual": "F-6",
        "f_number_qualified": "F-6",
        "deposit_thickness_actual_in": 0.250,
        "deposit_thickness_qualified_max_in": 0.500,
        "position_actual": "1G",
        "positions_qualified": "Flat (Groove & Fillet)",
        "progression_actual": "N/A (Flat)",
        "progression_qualified": "N/A",
        "gas_backing_actual": "N/A (With Backing)",
        "gas_backing_qualified": "N/A",
        "current_polarity_actual": "DCEP (Spray Transfer)",
        "current_polarity_qualified": "DCEP (Spray/Globular)",
        "diameter_qualified_min_in": 2.875,
        "diameter_qualified_max_in": "Unlimited",
        "p_number_qualified": _PNO_RANGE_STD,
    }


def synthesize_wpq(
    seed: str,
    *,
    template: str | None = None,
    welder_name: str | None = None,
    stamp_symbol: str | None = None,
    welder_id: str | None = None,
    badge_number: str | None = None,
    wps_number: str | None = None,
    processes: str | list[str] | list[dict[str, Any]] | None = None,
    company_name: str | None = None,
    project_name: str | None = None,
    wpq_number: str | None = None,
    test_date: str | None = None,
    base_metal_p_no: str | None = None,
    test_type: str | None = None,
) -> WpqSpec:
    """Deterministically synthesize a schema-valid ASME IX Form QW-484A WPQ record."""
    _validate_seed(seed)
    rng = _rng_for_seed(seed)

    if template is not None and template not in TEMPLATES:
        raise ValueError(f"Unknown template {template!r}; expected one of {TEMPLATES}")
    chosen_template = template if template is not None else rng.choice(TEMPLATES)
    date_style = rng.choice(DATE_FORMATS)

    # Pick base profile; contractor_two_process favors dual-process unless overridden
    candidate_profiles = list(WPQ_PROFILES)
    if base_metal_p_no is not None:
        p_norm = base_metal_p_no.strip().upper()
        matched_p = [p for p in candidate_profiles if p["p_no"].upper() == p_norm]
        if matched_p:
            candidate_profiles = matched_p
    if chosen_template == "contractor_two_process" and processes is None:
        dual_only = [p for p in candidate_profiles if p["dual"]]
        if dual_only:
            candidate_profiles = dual_only

    prof = rng.choice(candidate_profiles)
    contractor_default, contractor_city, contractor_abbr = rng.choice(CONTRACTORS)
    project_default = rng.choice(PROJECTS)
    code_edition = rng.choice(CODE_EDITIONS)

    w_name_def, _w_init, w_stamp_def = rng.choice(SYNTHETIC_WELDERS)
    cwi_witness = rng.choice(CWI_PERSONNEL)
    cwi_certifier = rng.choice([c for c in CWI_PERSONNEL if c[0] != cwi_witness[0]])
    lab_name, lab_city, lab_short = rng.choice(TESTING_LABS)
    if chosen_template == "ua_union_card_cert":
        # Prefer union/third-party testing centers for this template
        lab_name, lab_city, lab_short = rng.choice([TESTING_LABS[0], TESTING_LABS[3], TESTING_LABS[4]])

    # Dates
    if test_date is not None:
        t_date = date.fromisoformat(test_date)
    else:
        t_date = date(2023, 1, 15) + timedelta(days=rng.randint(0, 950))
    exp_date = _add_months(t_date, 6)
    cert_date = t_date + timedelta(days=rng.randint(0, 2))

    # Coupon & processes (resolved before default WPS prefix so WPS matches coupon & processes)
    if processes is not None:
        coupon_obj, proc_list = _normalize_process_override(processes, prof)
        if base_metal_p_no is not None:
            coupon_obj["base_metal_p_no"] = base_metal_p_no.strip().upper()
        p_code = coupon_obj["base_metal_p_no"].upper()
        proc_codes = [p["process"] for p in proc_list]
        if p_code == "P-8":
            wps_prefix = "WPS-SS-" + ("GT-SM" if len(proc_codes) == 2 else proc_codes[0])
        elif p_code == "P-4":
            wps_prefix = "WPS-CRMO-P11"
        elif len(proc_codes) == 2:
            wps_prefix = f"WPS-CS-{proc_codes[0][:2]}-{proc_codes[1][:2]}"
        else:
            wps_prefix = f"WPS-CS-{proc_codes[0]}"
    else:
        coupon_obj = deepcopy(prof["test_coupon"])
        proc_list = deepcopy(prof["processes"])
        wps_prefix = prof["wps_prefix"]

    # IDs & overrides
    final_company = company_name or contractor_default
    final_project = project_name or project_default
    final_welder_name = welder_name or w_name_def
    final_stamp = stamp_symbol or w_stamp_def
    final_welder_id = welder_id or f"WLD-{rng.randint(1000, 9999)}"
    final_badge = badge_number or (
        f"UA-{rng.randint(40000, 89999)}" if chosen_template == "ua_union_card_cert" else f"B-{rng.randint(2000, 9899)}"
    )
    final_wpq_no = wpq_number or f"WPQ-{contractor_abbr}-{t_date.year}-{rng.randint(100, 999)}"
    final_wps = wps_number or f"{wps_prefix}-{rng.randint(1, 35):02d} Rev. {rng.randint(0, 4)}"

    # Examination block (Guided Bend, Radiography (RT), or Both)
    valid_test_types = ("Guided Bend", "Radiography (RT)", "Both")
    if test_type is not None:
        if test_type not in valid_test_types:
            raise ValueError(f"Unknown test_type {test_type!r}; expected one of {valid_test_types}")
        chosen_test_type = test_type
    else:
        chosen_test_type = rng.choices(valid_test_types, weights=[0.48, 0.37, 0.15], k=1)[0]

    rt_report_no: str | None = None
    bend_tests: list[dict[str, str]] = []
    if chosen_test_type in ("Radiography (RT)", "Both"):
        rt_report_no = f"RT-WPQ-{t_date.year}-{rng.randint(1000, 9999)}"
    if chosen_test_type in ("Guided Bend", "Both"):
        wall = float(coupon_obj["wall_thickness_in"])
        if wall >= 0.375:
            # Side bends for >= 3/8" wall per ASME IX QW-452.1(a)
            bend_tests = [
                {"type": "Side Bend #1", "result": "Acceptable"},
                {"type": "Side Bend #2", "result": "Acceptable"},
                {"type": "Side Bend #3", "result": "Acceptable"},
                {"type": "Side Bend #4", "result": "Acceptable"},
            ]
        elif coupon_obj["form"] == "Pipe" and proc_list[0]["position_actual"] in ("6G", "2G+5G"):
            bend_tests = [
                {"type": "Root Bend #1 (Top/Bottom)", "result": "Acceptable"},
                {"type": "Face Bend #1 (Top/Bottom)", "result": "Acceptable"},
                {"type": "Root Bend #2 (Left/Right)", "result": "Acceptable"},
                {"type": "Face Bend #2 (Left/Right)", "result": "Acceptable"},
            ]
        else:
            bend_tests = [
                {"type": "Transverse Root Bend #1", "result": "Acceptable"},
                {"type": "Transverse Face Bend #1", "result": "Acceptable"},
            ]

    truth: dict[str, Any] = {
        "schema_version": "1.0",
        "doc_type": "WPQ",
        "template_id": chosen_template,
        "seed": seed,
        "wpq_number": final_wpq_no,
        "test_date": t_date.isoformat(),
        "expiration_date": exp_date.isoformat(),
        "company_name": final_company,
        "project_name": final_project,
        "code_edition": code_edition,
        "welder": {
            "full_name": final_welder_name,
            "welder_id": final_welder_id,
            "stamp_symbol": final_stamp,
            "employer": final_company,
            "badge_number": final_badge,
        },
        "wps_followed": final_wps,
        "test_coupon": coupon_obj,
        "processes": proc_list,
        "examination": {
            "visual_result": "Acceptable",
            "visual_inspector": f"{cwi_witness[0]} ({cwi_witness[1]})",
            "test_type": chosen_test_type,
            "rt_report_no": rt_report_no,
            "bend_tests": bend_tests,
        },
        "certification": {
            "welding_witnessed_by": f"{cwi_witness[0]} ({cwi_witness[1]})",
            "witness_date": t_date.isoformat(),
            "test_conducted_by": cwi_witness[0],
            "lab_name": f"{lab_name} - {lab_city}",
            "certified_by": cwi_certifier[0],
            "certifier_title": f"{cwi_certifier[2]}, {cwi_certifier[1]}",
            "certification_date": cert_date.isoformat(),
        },
        "degradation": {
            "quality_level": 0,
            "quality_level_name": "digital-clean",
            "applied_artifacts": [],
        },
    }

    return WpqSpec(
        seed=seed,
        template=chosen_template,
        date_style=date_style,
        company_city=contractor_city,
        lab_city=lab_city,
        lab_short=lab_short,
        truth=truth,
    )


generate_wpq_record = synthesize_wpq


# ---------------------------------------------------------------------------
# Template 1: Official ASME Section IX Form QW-484A Classic
# ---------------------------------------------------------------------------

def _render_asme_qw484a_classic(spec: WpqSpec, out_pdf: Path) -> None:
    """Authentic ASME BPVC Section IX Form QW-484A portrait sheet."""
    t = spec.truth
    w = t["welder"]
    tc = t["test_coupon"]
    procs = t["processes"]
    ex = t["examination"]
    cert = t["certification"]
    ds = spec.date_style

    pdf = FPDF(orientation="P", unit="pt", format="letter")
    pdf.set_auto_page_break(False)
    pdf.add_page()
    pdf.set_text_color(18, 20, 24)
    pdf.set_draw_color(38, 42, 48)
    pdf.set_line_width(0.55)

    left = 36.0
    width = 540.0

    # Top ASME Form Title Block
    pdf.set_font("Times", "B", 11.5)
    pdf.set_xy(left, 24)
    pdf.cell(width, 14, "QW-484A  SUGGESTED FORMAT FOR WELDER PERFORMANCE QUALIFICATIONS (WPQ)", align="C")
    pdf.set_font("Times", "I", 8.5)
    pdf.set_xy(left, 38)
    pdf.cell(width, 11, _safe(f"(See QW-301, {t['code_edition']})"), align="C")
    pdf.line(left, 52, left + width, 52)

    # Identification Grid
    y = 57.0
    rh = 17.5
    id_rows = [
        ("Welder's Name:", w["full_name"], "Stamp Symbol:", w["stamp_symbol"]),
        ("Welder ID / Badge:", f"{w['welder_id']}  |  Badge: {w['badge_number']}", "WPQ Record No.:", t["wpq_number"]),
        ("Employer / Company:", t["company_name"], "Test Date:", _format_date(t["test_date"], ds)),
        ("Project / Job:", t["project_name"], "Continuity Due:", _format_date(t["expiration_date"], ds)),
        ("WPS Followed:", t["wps_followed"], "Governing Code:", t["code_edition"]),
    ]
    for l1, v1, l2, v2 in id_rows:
        pdf.set_xy(left, y)
        pdf.set_fill_color(244, 245, 247)
        pdf.set_font("Times", "B", 8.2)
        pdf.cell(96, rh, f" {l1}", border=1, fill=True)
        pdf.set_font("Times", "", 8.5)
        pdf.cell(188, rh, " " + _fit_text(pdf, v1, 182), border=1)
        pdf.set_font("Times", "B", 8.2)
        pdf.cell(92, rh, f" {l2}", border=1, fill=True)
        is_stamp = "Stamp" in l2
        pdf.set_font("Times", "B" if is_stamp else "", 9.5 if is_stamp else 8.5)
        pdf.cell(164, rh, " " + _fit_text(pdf, v2, 158), border=1)
        y += rh

    # Test Coupon Summary Strip
    y += 5.0
    pdf.set_fill_color(232, 235, 240)
    pdf.set_font("Times", "B", 8.5)
    pdf.set_xy(left, y)
    pdf.cell(width, 15, " TEST COUPON DESCRIPTION (ASME IX QW-403 / QW-452)", border=1, fill=True)
    y += 15.0
    size_str = (
        f"{tc['diameter_nps']} ({tc['actual_od_in']:.3f} in OD)"
        if tc["form"] == "Pipe" and tc["diameter_nps"]
        else "Plate Coupon"
    )
    backing_str = "With Backing" if tc["backing_used"] else "Without Backing (Open Root)"
    pdf.set_font("Times", "", 8.2)
    pdf.set_xy(left, y)
    pdf.cell(145, 16, " " + _fit_text(pdf, f"Base Metal: {tc['base_metal_spec']}", 140), border=1)
    pdf.cell(75, 16, " " + _fit_text(pdf, f"P-No.: {tc['base_metal_p_no']}", 70), border=1)
    pdf.cell(142, 16, " " + _fit_text(pdf, f"Form/Size: {tc['form']} - {size_str}", 137), border=1)
    pdf.cell(80, 16, f" Wall: {tc['wall_thickness_in']:.3f} in", border=1)
    pdf.cell(98, 16, " " + _fit_text(pdf, f"{tc['groove_or_fillet']} / {'Backed' if tc['backing_used'] else 'Open'}", 93), border=1)
    y += 21.0

    # Essential Variables Table (Actual Values vs Range Qualified)
    col_var = 166.0
    col_act = 187.0
    col_qual = 187.0

    pdf.set_fill_color(38, 46, 58)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Times", "B", 8.8)
    pdf.set_xy(left, y)
    pdf.cell(col_var, 18, " Testing Variables (QW-350)", border=1, fill=True)
    pdf.cell(col_act, 18, " Actual Values", border=1, fill=True, align="C")
    pdf.cell(col_qual, 18, " Range Qualified", border=1, fill=True, align="C")
    pdf.set_text_color(18, 20, 24)
    y += 18.0

    def _join_procs(fn_actual, fn_qual) -> tuple[str, str]:
        if len(procs) == 1:
            return fn_actual(procs[0]), fn_qual(procs[0])
        a_str = f"{procs[0]['process']}: {fn_actual(procs[0])}  |  {procs[1]['process']}: {fn_actual(procs[1])}"
        q_str = f"{procs[0]['process']}: {fn_qual(procs[0])}  |  {procs[1]['process']}: {fn_qual(procs[1])}"
        return a_str, q_str

    p0 = procs[0]
    var_rows = [
        (
            "Welding Process(es) & Type",
            " + ".join(f"{p['process']} ({p['process_type']} - {p['pass_role']})" for p in procs),
            " + ".join(f"{p['process']} ({p['process_type']})" for p in procs),
        ),
        (
            "Backing (With / Without) (QW-402)",
            *_join_procs(lambda p: p["backing_actual"], lambda p: p["backing_qualified"]),
        ),
        (
            "Base Metal P-Number (QW-403)",
            f"{tc['base_metal_spec']} ({tc['base_metal_p_no']})",
            p0["p_number_qualified"],
        ),
        (
            "Filler Spec (SFA) & AWS Class",
            *_join_procs(
                lambda p: f"{p['filler_spec_sfa']} {p['filler_aws_class']}",
                lambda p: f"{p['f_number_qualified']}",
            ),
        ),
        (
            "Filler Metal F-Number (QW-404)",
            *_join_procs(lambda p: p["f_number_actual"], lambda p: p["f_number_qualified"]),
        ),
        (
            "Deposited Weld Thickness (QW-452)",
            *_join_procs(
                lambda p: f"{p['deposit_thickness_actual_in']:.3f} in",
                lambda p: _fmt_dep_max(p["deposit_thickness_qualified_max_in"]),
            ),
        ),
        (
            "Pipe Diameter (OD) (QW-452.3)",
            size_str,
            _fmt_od_range(p0["diameter_qualified_min_in"], p0["diameter_qualified_max_in"]),
        ),
        (
            "Welding Position(s) (QW-405)",
            *_join_procs(lambda p: p["position_actual"], lambda p: p["positions_qualified"]),
        ),
        (
            "Vertical Progression (QW-405.3)",
            *_join_procs(lambda p: p["progression_actual"], lambda p: p["progression_qualified"]),
        ),
        (
            "Inert Backing Gas (QW-408)",
            *_join_procs(lambda p: p["gas_backing_actual"], lambda p: p["gas_backing_qualified"]),
        ),
        (
            "Current Type & Polarity (QW-409)",
            *_join_procs(lambda p: p["current_polarity_actual"], lambda p: p["current_polarity_qualified"]),
        ),
    ]

    row_h = 22.0 if len(procs) == 2 else 19.0
    for idx, (label, act_val, qual_val) in enumerate(var_rows):
        fill = idx % 2 == 1
        pdf.set_fill_color(248, 249, 251)
        pdf.rect(left, y, col_var, row_h, style="DF" if fill else "D")
        pdf.rect(left + col_var, y, col_act, row_h, style="DF" if fill else "D")
        pdf.rect(left + col_var + col_act, y, col_qual, row_h, style="DF" if fill else "D")

        pdf.set_font("Times", "B", 7.8)
        pdf.set_xy(left + 3, y + 3)
        pdf.multi_cell(col_var - 6, 8.2, _safe(label), align="L")

        pdf.set_font("Times", "", 7.5 if len(procs) == 2 else 8.0)
        pdf.set_xy(left + col_var + 3, y + 2.5)
        pdf.multi_cell(col_act - 6, 8.2, _safe(act_val), align="L")

        pdf.set_xy(left + col_var + col_act + 3, y + 2.5)
        pdf.multi_cell(col_qual - 6, 8.2, _safe(qual_val), align="L")
        y += row_h

    # RESULTS Section
    y += 7.0
    pdf.set_fill_color(232, 235, 240)
    pdf.set_font("Times", "B", 8.8)
    pdf.set_xy(left, y)
    pdf.cell(width, 16, " RESULTS - VISUAL, GUIDED BEND & RADIOGRAPHIC EXAMINATION (QW-302)", border=1, fill=True)
    y += 16.0

    # Visual + Test Method summary row
    pdf.set_font("Times", "B", 8.0)
    pdf.set_xy(left, y)
    pdf.cell(155, 16, f" Visual Exam (QW-302.4): {ex['visual_result']}", border=1)
    pdf.set_font("Times", "", 8.0)
    pdf.cell(205, 16, " " + _fit_text(pdf, f"Inspector: {ex['visual_inspector']}", 199), border=1)
    pdf.set_font("Times", "B", 8.0)
    pdf.cell(180, 16, " " + _fit_text(pdf, f"Qualification Method: {ex['test_type']}", 174), border=1)
    y += 16.0

    # Side-by-side Bend Tests (left) and RT Results (right)
    bend_w = 318.0
    rt_w = width - bend_w
    box_h = 74.0
    pdf.rect(left, y, bend_w, box_h)
    pdf.rect(left + bend_w, y, rt_w, box_h)

    pdf.set_fill_color(244, 245, 247)
    pdf.set_font("Times", "B", 7.8)
    pdf.set_xy(left, y)
    pdf.cell(218, 14, " Guided Bend Specimen Type (QW-462.2 / QW-462.3)", border=1, fill=True)
    pdf.cell(100, 14, " Result", border=1, fill=True, align="C")
    by = y + 14.0
    pdf.set_font("Times", "", 7.8)
    if ex["bend_tests"]:
        for bt in ex["bend_tests"][:4]:
            pdf.set_xy(left, by)
            pdf.cell(218, 14.5, " " + _fit_text(pdf, bt["type"], 212), border=1)
            pdf.cell(100, 14.5, bt["result"], border=1, align="C")
            by += 14.5
    else:
        pdf.set_xy(left + 6, by + 18)
        pdf.set_font("Times", "I", 8.2)
        pdf.cell(bend_w - 12, 14, "N/A - Qualified by Radiographic Examination per QW-304", align="C")

    # Right box: Radiography
    pdf.set_fill_color(244, 245, 247)
    pdf.set_font("Times", "B", 7.8)
    pdf.set_xy(left + bend_w, y)
    pdf.cell(rt_w, 14, " Alternative Radiographic Examination (QW-191)", border=1, fill=True)
    pdf.set_font("Times", "", 8.0)
    if ex["rt_report_no"]:
        pdf.set_xy(left + bend_w + 6, y + 20)
        pdf.cell(rt_w - 12, 13, _fit_text(pdf, f"RT Report No.: {ex['rt_report_no']}", rt_w - 12))
        pdf.set_xy(left + bend_w + 6, y + 35)
        pdf.cell(rt_w - 12, 13, "Code Acceptance: ASME Sec. IX QW-191.1.2")
        pdf.set_font("Times", "B", 8.5)
        pdf.set_xy(left + bend_w + 6, y + 51)
        pdf.cell(rt_w - 12, 13, "RT Evaluation Result: ACCEPTABLE")
    else:
        pdf.set_font("Times", "I", 8.2)
        pdf.set_xy(left + bend_w + 6, y + 34)
        pdf.cell(rt_w - 12, 14, "N/A - Qualified by Mechanical Guided Bend Tests", align="C")
    y += box_h + 7.0

    # Official ASME Section IX Certification Statement
    pdf.set_font("Times", "I", 7.8)
    pdf.set_xy(left, y)
    pdf.multi_cell(
        width,
        10.5,
        _safe(
            "We certify that the statements in this record are correct and that the test coupons were prepared, "
            "welded, and tested in accordance with the requirements of Section IX of the ASME Boiler and Pressure Vessel Code."
        ),
    )
    y = pdf.get_y() + 6.0

    # Signature & Witness Grid
    sig_h = 28.0
    cert_rows = [
        ("Welding Witnessed By:", cert["welding_witnessed_by"], "", "Date:", _format_date(cert["witness_date"], ds), True),
        ("Tests Conducted By / Lab:", cert["test_conducted_by"], cert["lab_name"], "Test Type:", ex["test_type"], False),
        ("Certified By (Organization):", cert["certified_by"], cert["certifier_title"], "Date:", _format_date(cert["certification_date"], ds), True),
    ]
    for idx, (lbl, line1, line2, dlbl, dval, draw_sig) in enumerate(cert_rows):
        pdf.set_xy(left, y)
        pdf.set_fill_color(244, 245, 247)
        pdf.set_font("Times", "B", 7.8)
        pdf.cell(112, sig_h, f" {lbl}", border=1, fill=True)
        pdf.rect(left + 112, y, 294, sig_h)
        max_txt_w = 210 if draw_sig else 284
        if line2:
            pdf.set_font("Times", "B", 7.8)
            pdf.set_xy(left + 115, y + 3.5)
            pdf.cell(max_txt_w, 10, _fit_text(pdf, line1, max_txt_w))
            pdf.set_font("Times", "", 7.4)
            pdf.set_xy(left + 115, y + 14.5)
            pdf.cell(max_txt_w, 10, _fit_text(pdf, line2, max_txt_w))
        else:
            pdf.set_font("Times", "", 8.0)
            pdf.set_xy(left + 115, y + 8.5)
            pdf.cell(max_txt_w, 11, _fit_text(pdf, line1, max_txt_w))
        pdf.set_xy(left + 406, y)
        pdf.set_font("Times", "B", 7.8)
        pdf.cell(48, sig_h, f" {dlbl}", border=1, fill=True)
        pdf.set_font("Times", "", 8.0)
        pdf.cell(86, sig_h, " " + _fit_text(pdf, dval, 80), border=1)
        if draw_sig:
            _draw_signature_stroke(pdf, left + 332, y + 4, 68, 19, f"{spec.seed}|classic_sig|{idx}")
        y += sig_h

    # Footer
    pdf.set_font("Times", "", 7.2)
    pdf.set_text_color(95, 102, 112)
    pdf.set_xy(left, 760)
    pdf.cell(width / 2, 10, _safe(f"Form QW-484A  |  {t['company_name']} ({spec.company_city})"))
    pdf.cell(width / 2, 10, _safe(f"Record: {t['wpq_number']}  |  Page 1 of 1"), align="R")

    pdf.output(str(out_pdf))


# ---------------------------------------------------------------------------
# Template 2: Industrial Mechanical Contractor Dual-Process WPQ Sheet
# ---------------------------------------------------------------------------

def _render_contractor_two_process(spec: WpqSpec, out_pdf: Path) -> None:
    """Industrial contractor WPQ sheet highlighting dual-process GTAW root + SMAW fill/cap."""
    t = spec.truth
    w = t["welder"]
    tc = t["test_coupon"]
    procs = t["processes"]
    ex = t["examination"]
    cert = t["certification"]
    ds = spec.date_style

    pdf = FPDF(orientation="P", unit="pt", format="letter")
    pdf.set_auto_page_break(False)
    pdf.add_page()
    pdf.set_draw_color(52, 62, 76)
    pdf.set_line_width(0.55)

    left = 32.0
    width = 548.0

    # Deep Navy Contractor Banner + Top-Right Stamp Badge Box
    navy = (24, 50, 84)
    slate = (46, 78, 116)
    pdf.set_fill_color(*navy)
    pdf.rect(left, 22, width, 54, style="F")

    # Left banner text
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 12.5)
    pdf.set_xy(left + 10, 29)
    pdf.cell(410, 15, _fit_text(pdf, t["company_name"].upper(), 405))
    pdf.set_font("Helvetica", "B", 9.2)
    pdf.set_xy(left + 10, 45)
    proc_banner = " + ".join(f"{p['process']} ({p['pass_role']})" for p in procs)
    pdf.cell(410, 12, _fit_text(pdf, f"WELDER PERFORMANCE QUALIFICATION (WPQ)  |  {proc_banner}", 405))
    pdf.set_font("Helvetica", "", 7.8)
    pdf.set_xy(left + 10, 59)
    pdf.cell(410, 11, _fit_text(pdf, f"{spec.company_city}  |  {t['code_edition']} Form QW-484A", 405))

    # Top-Right Bold Stamp Box
    stamp_x = left + width - 116
    pdf.set_fill_color(255, 255, 255)
    pdf.set_draw_color(255, 255, 255)
    pdf.rect(stamp_x, 27, 108, 44, style="F")
    pdf.set_draw_color(*navy)
    pdf.set_line_width(1.2)
    pdf.rect(stamp_x + 2, 29, 104, 40)
    pdf.set_line_width(0.55)
    pdf.set_text_color(*navy)
    pdf.set_font("Helvetica", "B", 6.8)
    pdf.set_xy(stamp_x + 4, 31)
    pdf.cell(100, 9, "WELDER STAMP SYMBOL", align="C")
    pdf.set_font("Helvetica", "B", 15.5)
    pdf.set_xy(stamp_x + 4, 40)
    pdf.cell(100, 18, _fit_text(pdf, w["stamp_symbol"], 96), align="C")
    pdf.set_font("Helvetica", "", 6.8)
    pdf.set_xy(stamp_x + 4, 59)
    pdf.cell(100, 9, _fit_text(pdf, t["wpq_number"], 96), align="C")

    # Welder & Project Metadata Grid
    pdf.set_text_color(20, 24, 30)
    pdf.set_draw_color(52, 62, 76)
    y = 82.0
    rh = 16.5
    size_str = (
        f"{tc['diameter_nps']} ({tc['actual_od_in']:.3f}\" OD x {tc['wall_thickness_in']:.3f}\")"
        if tc["form"] == "Pipe" and tc["diameter_nps"]
        else f"Plate x {tc['wall_thickness_in']:.3f}\" Thick"
    )
    meta_rows = [
        ("Welder Name", w["full_name"], "Welder ID / Badge", f"{w['welder_id']} / {w['badge_number']}"),
        ("Employer", w["employer"], "Qualification Date", _format_date(t["test_date"], ds)),
        ("Project / Job", t["project_name"], "6-Mo Continuity Due", _format_date(t["expiration_date"], ds)),
        ("WPS Followed", t["wps_followed"], "Test Coupon", f"{tc['base_metal_spec']} ({tc['base_metal_p_no']}) | {size_str}"),
    ]
    for l1, v1, l2, v2 in meta_rows:
        pdf.set_xy(left, y)
        pdf.set_fill_color(238, 243, 249)
        pdf.set_font("Helvetica", "B", 7.6)
        pdf.cell(78, rh, f" {l1}", border=1, fill=True)
        pdf.set_font("Helvetica", "B" if l1 == "Welder Name" else "", 8.0)
        pdf.cell(180, rh, " " + _fit_text(pdf, v1, 174), border=1)
        pdf.set_font("Helvetica", "B", 7.6)
        pdf.cell(84, rh, f" {l2}", border=1, fill=True)
        pdf.set_font("Helvetica", "", 7.3 if l2 == "Test Coupon" else 7.9)
        pdf.cell(206, rh, " " + _fit_text(pdf, v2, 200), border=1)
        y += rh

    # Essential Variables Matrix
    y += 7.0
    if len(procs) == 2:
        p1, p2 = procs[0], procs[1]
        c_lbl = 104.0
        c_p1a = 106.0
        c_p1q = 116.0
        c_p2a = 106.0
        c_p2q = 116.0

        # Group header row
        pdf.set_fill_color(*navy)
        pdf.set_text_color(255, 255, 255)
        pdf.set_font("Helvetica", "B", 8.0)
        pdf.set_xy(left, y)
        pdf.cell(c_lbl, 16, " ESSENTIAL VARIABLE", border=1, fill=True)
        pdf.set_fill_color(*slate)
        pdf.cell(c_p1a + c_p1q, 16, f"PROCESS 1: {p1['process']} ({p1['pass_role'].upper()})", border=1, fill=True, align="C")
        pdf.set_fill_color(34, 64, 98)
        pdf.cell(c_p2a + c_p2q, 16, f"PROCESS 2: {p2['process']} ({p2['pass_role'].upper()})", border=1, fill=True, align="C")
        y += 16.0

        # Sub-header row
        pdf.set_fill_color(228, 236, 245)
        pdf.set_text_color(20, 28, 38)
        pdf.set_font("Helvetica", "B", 7.4)
        pdf.set_xy(left, y)
        pdf.cell(c_lbl, 14, " ASME IX QW-350", border=1, fill=True)
        pdf.cell(c_p1a, 14, "Actual Test Value", border=1, fill=True, align="C")
        pdf.cell(c_p1q, 14, "Range Qualified", border=1, fill=True, align="C")
        pdf.cell(c_p2a, 14, "Actual Test Value", border=1, fill=True, align="C")
        pdf.cell(c_p2q, 14, "Range Qualified", border=1, fill=True, align="C")
        y += 14.0

        matrix_rows = [
            ("Process / Type", f"{p1['process']} ({p1['process_type']})", f"{p1['process']} ({p1['process_type']})", f"{p2['process']} ({p2['process_type']})", f"{p2['process']} ({p2['process_type']})"),
            ("Backing (QW-402)", p1["backing_actual"], p1["backing_qualified"], p2["backing_actual"], p2["backing_qualified"]),
            ("Base Metal P-No.", f"{tc['base_metal_p_no']} ({tc['base_metal_spec']})", p1["p_number_qualified"], f"{tc['base_metal_p_no']} ({tc['base_metal_spec']})", p2["p_number_qualified"]),
            ("Filler SFA / AWS", f"{p1['filler_spec_sfa']} {p1['filler_aws_class']}", f"{p1['f_number_qualified']}", f"{p2['filler_spec_sfa']} {p2['filler_aws_class']}", f"{p2['f_number_qualified']}"),
            ("Filler F-Number", p1["f_number_actual"], p1["f_number_qualified"], p2["f_number_actual"], p2["f_number_qualified"]),
            ("Deposit Thickness", f"{p1['deposit_thickness_actual_in']:.3f} in", _fmt_dep_max(p1["deposit_thickness_qualified_max_in"]), f"{p2['deposit_thickness_actual_in']:.3f} in", _fmt_dep_max(p2["deposit_thickness_qualified_max_in"])),
            ("Pipe Diameter OD", f"{tc['diameter_nps']} ({tc['actual_od_in']:.3f}\")" if tc["actual_od_in"] else "Plate", _fmt_od_range(p1["diameter_qualified_min_in"], p1["diameter_qualified_max_in"]), f"{tc['diameter_nps']} ({tc['actual_od_in']:.3f}\")" if tc["actual_od_in"] else "Plate", _fmt_od_range(p2["diameter_qualified_min_in"], p2["diameter_qualified_max_in"])),
            ("Position (QW-405)", p1["position_actual"], p1["positions_qualified"], p2["position_actual"], p2["positions_qualified"]),
            ("Progression", p1["progression_actual"], p1["progression_qualified"], p2["progression_actual"], p2["progression_qualified"]),
            ("Backing Gas", p1["gas_backing_actual"], p1["gas_backing_qualified"], p2["gas_backing_actual"], p2["gas_backing_qualified"]),
            ("Current & Polarity", p1["current_polarity_actual"], p1["current_polarity_qualified"], p2["current_polarity_actual"], p2["current_polarity_qualified"]),
        ]
        m_rh = 23.0
        for idx, (lbl, a1, q1, a2, q2) in enumerate(matrix_rows):
            fill = idx % 2 == 1
            pdf.set_fill_color(247, 249, 252)
            xs = [left, left + c_lbl, left + c_lbl + c_p1a, left + c_lbl + c_p1a + c_p1q, left + c_lbl + c_p1a + c_p1q + c_p2a]
            ws = [c_lbl, c_p1a, c_p1q, c_p2a, c_p2q]
            vals = [lbl, a1, q1, a2, q2]
            for c_i, (cx, cw, val) in enumerate(zip(xs, ws, vals)):
                pdf.rect(cx, y, cw, m_rh, style="DF" if fill else "D")
                pdf.set_font("Helvetica", "B" if c_i == 0 else "", 7.1 if c_i == 0 else 6.8)
                pdf.set_xy(cx + 2.5, y + 2.5)
                pdf.multi_cell(cw - 5, 7.8, _safe(val), align="L")
            y += m_rh
    else:
        p1 = procs[0]
        c_lbl, c_act, c_qual = 158.0, 195.0, 195.0
        pdf.set_fill_color(*navy)
        pdf.set_text_color(255, 255, 255)
        pdf.set_font("Helvetica", "B", 8.2)
        pdf.set_xy(left, y)
        pdf.cell(c_lbl, 18, f" ESSENTIAL VARIABLE ({p1['process']})", border=1, fill=True)
        pdf.cell(c_act, 18, "ACTUAL TEST COUPON VALUE", border=1, fill=True, align="C")
        pdf.cell(c_qual, 18, "QUALIFIED PRODUCTION RANGE", border=1, fill=True, align="C")
        pdf.set_text_color(20, 24, 30)
        y += 18.0

        single_rows = [
            ("Process & Type", f"{p1['process']} ({p1['process_type']} - {p1['pass_role']})", f"{p1['process']} ({p1['process_type']})"),
            ("Backing (QW-402)", p1["backing_actual"], p1["backing_qualified"]),
            ("Base Metal P-Number", f"{tc['base_metal_spec']} ({tc['base_metal_p_no']})", p1["p_number_qualified"]),
            ("Filler Spec & Class", f"{p1['filler_spec_sfa']} {p1['filler_aws_class']}", p1["f_number_qualified"]),
            ("Filler F-Number", p1["f_number_actual"], p1["f_number_qualified"]),
            ("Deposited Thickness", f"{p1['deposit_thickness_actual_in']:.3f} in", _fmt_dep_max(p1["deposit_thickness_qualified_max_in"])),
            ("Pipe Diameter OD", f"{tc['diameter_nps']} ({tc['actual_od_in']:.3f} in OD)" if tc["actual_od_in"] else "Plate Coupon", _fmt_od_range(p1["diameter_qualified_min_in"], p1["diameter_qualified_max_in"])),
            ("Welding Position", p1["position_actual"], p1["positions_qualified"]),
            ("Vertical Progression", p1["progression_actual"], p1["progression_qualified"]),
            ("Inert Backing Gas", p1["gas_backing_actual"], p1["gas_backing_qualified"]),
            ("Current & Polarity", p1["current_polarity_actual"], p1["current_polarity_qualified"]),
        ]
        s_rh = 22.0
        for idx, (lbl, act, qual) in enumerate(single_rows):
            fill = idx % 2 == 1
            pdf.set_fill_color(247, 249, 252)
            for c_i, (cx, cw, val) in enumerate([(left, c_lbl, lbl), (left + c_lbl, c_act, act), (left + c_lbl + c_act, c_qual, qual)]):
                pdf.rect(cx, y, cw, s_rh, style="DF" if fill else "D")
                pdf.set_font("Helvetica", "B" if c_i == 0 else "", 7.6)
                pdf.set_xy(cx + 3, y + 3)
                pdf.multi_cell(cw - 6, 8.2, _safe(val), align="L")
            y += s_rh

    # Examination Results Section
    y += 7.0
    pdf.set_fill_color(*navy)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 8.2)
    pdf.set_xy(left, y)
    pdf.cell(width, 16, " EXAMINATION & MECHANICAL / NDE TEST RESULTS (QW-302)", border=1, fill=True)
    pdf.set_text_color(20, 24, 30)
    y += 16.0

    # Visual + Method row
    pdf.set_fill_color(238, 243, 249)
    pdf.set_font("Helvetica", "B", 7.5)
    pdf.set_xy(left, y)
    pdf.cell(68, 16, " Visual Exam:", border=1, fill=True)
    pdf.set_font("Helvetica", "B", 7.8)
    pdf.set_text_color(20, 108, 52)
    pdf.cell(68, 16, f" {ex['visual_result'].upper()}", border=1)
    pdf.set_text_color(20, 24, 30)
    pdf.set_font("Helvetica", "B", 7.5)
    pdf.cell(72, 16, " Visual Inspector:", border=1, fill=True)
    pdf.set_font("Helvetica", "", 7.4)
    pdf.cell(204, 16, " " + _fit_text(pdf, ex["visual_inspector"], 198), border=1)
    pdf.set_font("Helvetica", "B", 7.5)
    pdf.cell(136, 16, " " + _fit_text(pdf, f"Method: {ex['test_type']}", 130), border=1)
    y += 16.0

    # Bend & RT Split Panels
    left_w = 326.0
    right_w = width - left_w
    panel_h = 68.0
    pdf.rect(left, y, left_w, panel_h)
    pdf.rect(left + left_w, y, right_w, panel_h)

    pdf.set_fill_color(242, 245, 249)
    pdf.set_font("Helvetica", "B", 7.4)
    pdf.set_xy(left, y)
    pdf.cell(226, 13.5, " Guided Bend Specimen", border=1, fill=True)
    pdf.cell(100, 13.5, "Evaluation", border=1, fill=True, align="C")
    by = y + 13.5
    pdf.set_font("Helvetica", "", 7.5)
    if ex["bend_tests"]:
        for bt in ex["bend_tests"][:4]:
            pdf.set_xy(left, by)
            pdf.cell(226, 13.5, " " + _fit_text(pdf, bt["type"], 220), border=1)
            pdf.cell(100, 13.5, bt["result"], border=1, align="C")
            by += 13.5
    else:
        pdf.set_font("Helvetica", "I", 7.8)
        pdf.set_xy(left + 6, by + 17)
        pdf.cell(left_w - 12, 13, "Qualified via Radiographic Examination (QW-304)", align="C")

    pdf.set_fill_color(242, 245, 249)
    pdf.set_font("Helvetica", "B", 7.4)
    pdf.set_xy(left + left_w, y)
    pdf.cell(right_w, 13.5, " Radiography (RT) Verification", border=1, fill=True)
    pdf.set_font("Helvetica", "", 7.6)
    if ex["rt_report_no"]:
        pdf.set_xy(left + left_w + 6, y + 19)
        pdf.cell(right_w - 12, 12, _fit_text(pdf, f"RT Report #: {ex['rt_report_no']}", right_w - 12))
        pdf.set_xy(left + left_w + 6, y + 33)
        pdf.cell(right_w - 12, 12, "Acceptance: ASME IX QW-191")
        pdf.set_font("Helvetica", "B", 8.0)
        pdf.set_text_color(20, 108, 52)
        pdf.set_xy(left + left_w + 6, y + 48)
        pdf.cell(right_w - 12, 12, "RT Result: ACCEPTABLE")
        pdf.set_text_color(20, 24, 30)
    else:
        pdf.set_font("Helvetica", "I", 7.8)
        pdf.set_xy(left + left_w + 6, y + 31)
        pdf.cell(right_w - 12, 13, "N/A (Mechanical Bend Test)", align="C")
    y += panel_h + 7.0

    # Contractor QA Certification Block
    pdf.set_font("Helvetica", "", 7.4)
    pdf.set_xy(left, y)
    pdf.multi_cell(
        width,
        9.8,
        _safe(
            "CERTIFICATION: We certify that the statements in this record are correct and that the test coupons were prepared, "
            "welded, and tested in accordance with the requirements of ASME BPVC Section IX."
        ),
    )
    y = pdf.get_y() + 5.0

    sig_box_w = width / 2
    pdf.rect(left, y, sig_box_w, 56)
    pdf.rect(left + sig_box_w, y, sig_box_w, 56)
    pdf.set_fill_color(238, 243, 249)
    pdf.set_font("Helvetica", "B", 7.4)
    pdf.set_xy(left, y)
    pdf.cell(sig_box_w, 13, " WELDING WITNESSED & TESTED BY", border=1, fill=True)
    pdf.cell(sig_box_w, 13, " CONTRACTOR QA CERTIFICATION", border=1, fill=True)

    pdf.set_font("Helvetica", "", 7.5)
    pdf.set_xy(left + 5, y + 16)
    pdf.cell(sig_box_w - 10, 11, _fit_text(pdf, f"Witness: {cert['welding_witnessed_by']}", sig_box_w - 10))
    pdf.set_xy(left + 5, y + 28)
    pdf.cell(sig_box_w - 10, 11, _fit_text(pdf, f"Lab: {cert['lab_name']}", sig_box_w - 10))
    pdf.set_xy(left + 5, y + 41)
    pdf.cell(sig_box_w - 10, 11, f"Witness Date: {_format_date(cert['witness_date'], ds)}")
    _draw_signature_stroke(pdf, left + sig_box_w - 78, y + 34, 68, 17, f"{spec.seed}|ctr_sig_1")

    rx = left + sig_box_w
    pdf.set_xy(rx + 5, y + 16)
    pdf.cell(sig_box_w - 10, 11, _fit_text(pdf, f"Certified By: {cert['certified_by']}", sig_box_w - 10))
    pdf.set_xy(rx + 5, y + 28)
    pdf.cell(sig_box_w - 10, 11, _fit_text(pdf, f"Title: {cert['certifier_title']}", sig_box_w - 10))
    pdf.set_xy(rx + 5, y + 41)
    pdf.cell(sig_box_w - 10, 11, f"Cert Date: {_format_date(cert['certification_date'], ds)}")
    _draw_signature_stroke(pdf, rx + sig_box_w - 78, y + 34, 68, 17, f"{spec.seed}|ctr_sig_2")
    y += 62.0

    # 6-Month Continuity Verification Strip
    pdf.set_fill_color(244, 246, 250)
    pdf.set_font("Helvetica", "B", 7.2)
    pdf.set_xy(left, y)
    pdf.cell(width, 13, " CONTINUITY MAINTENANCE (ASME IX QW-322.1 - QUALIFICATION VALID 6 MONTHS FROM LAST WELDING USE)", border=1, fill=True)
    y += 13.0
    pdf.set_font("Helvetica", "", 7.2)
    pdf.set_xy(left, y)
    pdf.cell(100, 14, f" Initial: {_format_date(t['test_date'], ds)}", border=1)
    pdf.cell(125, 14, f" Next Due: {_format_date(t['expiration_date'], ds)}", border=1)
    pdf.cell(158, 14, " " + _fit_text(pdf, f"Processes: {' / '.join(p['process'] for p in procs)}", 152), border=1)
    pdf.cell(165, 14, " Status: ACTIVE / QUALIFIED", border=1)

    pdf.set_font("Helvetica", "", 7.0)
    pdf.set_text_color(100, 108, 118)
    pdf.set_xy(left, 764)
    pdf.cell(width, 10, _safe(f"{t['company_name']}  |  WPQ {t['wpq_number']}  |  Stamp {w['stamp_symbol']}  |  Page 1 of 1"), align="C")

    pdf.output(str(out_pdf))


# ---------------------------------------------------------------------------
# Template 3: Union Training Center / Third-Party Testing Lab Certificate
# ---------------------------------------------------------------------------

def _render_ua_union_card_cert(spec: WpqSpec, out_pdf: Path) -> None:
    """Formal third-party testing lab / union training center WPQ certificate."""
    t = spec.truth
    w = t["welder"]
    tc = t["test_coupon"]
    procs = t["processes"]
    ex = t["examination"]
    cert = t["certification"]
    ds = spec.date_style

    pdf = FPDF(orientation="P", unit="pt", format="letter")
    pdf.set_auto_page_break(False)
    pdf.add_page()

    slate = (38, 52, 68)
    burgundy = (122, 32, 33)

    # Double-line formal certificate frame
    pdf.set_draw_color(*slate)
    pdf.set_line_width(1.6)
    pdf.rect(22, 20, 568, 752)
    pdf.set_draw_color(*burgundy)
    pdf.set_line_width(0.75)
    pdf.rect(26, 24, 560, 744)
    pdf.set_line_width(0.5)
    pdf.set_draw_color(60, 66, 76)

    left = 36.0
    width = 540.0

    # Header: Lab Seal (Left), Certificate Title (Center), Bold Stamp Badge (Right)
    _draw_lab_seal(pdf, left + 31, 61, 27, spec.lab_short, accent=burgundy)

    pdf.set_text_color(*slate)
    pdf.set_font("Helvetica", "B", 12.0)
    pdf.set_xy(left + 68, 35)
    pdf.cell(354, 15, "WELDER PERFORMANCE QUALIFICATION CERTIFICATE", align="C")
    pdf.set_font("Helvetica", "B", 8.8)
    pdf.set_text_color(*burgundy)
    pdf.set_xy(left + 68, 51)
    pdf.cell(354, 12, _fit_text(pdf, cert["lab_name"].upper(), 350), align="C")
    pdf.set_text_color(55, 62, 72)
    pdf.set_font("Helvetica", "", 7.8)
    pdf.set_xy(left + 68, 65)
    pdf.cell(354, 11, _safe(f"{t['code_edition']}  |  Form QW-484A Accredited Record"), align="C")

    # Right Bold Stamp Badge
    bx = left + width - 108
    pdf.set_fill_color(*burgundy)
    pdf.rect(bx, 34, 108, 15, style="F")
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 7.2)
    pdf.set_xy(bx, 36)
    pdf.cell(108, 11, "WELDER STAMP", align="C")
    pdf.set_fill_color(252, 249, 248)
    pdf.set_draw_color(*burgundy)
    pdf.rect(bx, 49, 108, 38, style="DF")
    pdf.set_text_color(*slate)
    pdf.set_font("Helvetica", "B", 16.0)
    pdf.set_xy(bx, 52)
    pdf.cell(108, 19, _fit_text(pdf, w["stamp_symbol"], 100), align="C")
    pdf.set_font("Helvetica", "B", 7.0)
    pdf.set_xy(bx, 73)
    pdf.cell(108, 11, _fit_text(pdf, f"Badge: {w['badge_number']}", 102), align="C")

    pdf.set_draw_color(*burgundy)
    pdf.set_line_width(1.0)
    pdf.line(left, 94, left + width, 94)
    pdf.set_line_width(0.5)
    pdf.set_draw_color(60, 66, 76)
    pdf.set_text_color(20, 24, 30)

    # Welder & Coupon Card
    y = 101.0
    size_txt = (
        f"Pipe {tc['diameter_nps']} ({tc['actual_od_in']:.3f}\" OD x {tc['wall_thickness_in']:.3f}\")"
        if tc["form"] == "Pipe" and tc["diameter_nps"]
        else f"Plate ({tc['groove_or_fillet']}) x {tc['wall_thickness_in']:.3f}\" Thick"
    )
    info_pairs = [
        ("Welder Full Name", w["full_name"], "Certificate / WPQ #", t["wpq_number"]),
        ("Welder Roster ID", w["welder_id"], "Qualification Date", _format_date(t["test_date"], ds)),
        ("Sponsoring Employer", w["employer"], "Continuity Due Date", _format_date(t["expiration_date"], ds)),
        ("Project Reference", t["project_name"], "WPS Followed", t["wps_followed"]),
        ("Coupon Base Metal", f"{tc['base_metal_spec']} ({tc['base_metal_p_no']})", "Coupon Form & Size", f"{size_txt} - {tc['groove_or_fillet']}"),
    ]
    for l1, v1, l2, v2 in info_pairs:
        pdf.set_xy(left, y)
        pdf.set_fill_color(244, 242, 242)
        pdf.set_font("Helvetica", "B", 7.5)
        pdf.cell(88, 16.5, f" {l1}", border=1, fill=True)
        pdf.set_font("Helvetica", "B" if l1 == "Welder Full Name" else "", 8.0)
        pdf.cell(182, 16.5, " " + _fit_text(pdf, v1, 176), border=1)
        pdf.set_font("Helvetica", "B", 7.5)
        pdf.cell(92, 16.5, f" {l2}", border=1, fill=True)
        pdf.set_font("Helvetica", "", 7.9)
        pdf.cell(178, 16.5, " " + _fit_text(pdf, v2, 172), border=1)
        y += 16.5

    # Per-Process Tabular Qualification Bands
    y += 7.0
    for p_idx, p in enumerate(procs):
        pdf.set_fill_color(*slate)
        pdf.set_text_color(255, 255, 255)
        pdf.set_font("Helvetica", "B", 8.0)
        pdf.set_xy(left, y)
        hdr = f" QUALIFIED PROCESS #{p_idx + 1}: {p['process']} ({p['process_type']})  -  {p['pass_role'].upper()}"
        pdf.cell(width, 15.5, hdr, border=1, fill=True)
        pdf.set_text_color(20, 24, 30)
        y += 15.5

        c1, c2, c3 = 148.0, 192.0, 200.0
        pdf.set_fill_color(234, 237, 242)
        pdf.set_font("Helvetica", "B", 7.2)
        pdf.set_xy(left, y)
        pdf.cell(c1, 13, " Essential Variable (QW-350)", border=1, fill=True)
        pdf.cell(c2, 13, " Actual Test Value", border=1, fill=True)
        pdf.cell(c3, 13, " Qualified Production Range", border=1, fill=True)
        y += 13.0

        p_rows = [
            ("Base Metal P-No. / Backing", f"{tc['base_metal_p_no']}  |  {p['backing_actual']}", f"{p['p_number_qualified']}  |  {p['backing_qualified']}"),
            ("Filler Spec / AWS / F-No.", f"{p['filler_spec_sfa']} {p['filler_aws_class']} ({p['f_number_actual']})", f"{p['f_number_qualified']}"),
            ("Deposit Thickness & Pipe OD", f"{p['deposit_thickness_actual_in']:.3f} in  |  {tc['diameter_nps'] or 'Plate'}", f"Max {_fmt_dep_max(p['deposit_thickness_qualified_max_in'])}  |  {_fmt_od_range(p['diameter_qualified_min_in'], p['diameter_qualified_max_in'])}"),
            ("Position & Progression", f"{p['position_actual']}  |  {p['progression_actual']}", f"{p['positions_qualified']}  |  {p['progression_qualified']}"),
            ("Backing Gas & Polarity", f"{p['gas_backing_actual']}  |  {p['current_polarity_actual']}", f"{p['gas_backing_qualified']}  |  {p['current_polarity_qualified']}"),
        ]
        prh = 19.0 if len(procs) == 2 else 23.0
        for r_i, (lbl, act, qual) in enumerate(p_rows):
            fill = r_i % 2 == 1
            pdf.set_fill_color(249, 249, 251)
            for ci, (cx, cw, val) in enumerate([(left, c1, lbl), (left + c1, c2, act), (left + c1 + c2, c3, qual)]):
                pdf.rect(cx, y, cw, prh, style="DF" if fill else "D")
                pdf.set_font("Helvetica", "B" if ci == 0 else "", 7.1 if len(procs) == 2 else 7.6)
                pdf.set_xy(cx + 2.5, y + 2.2)
                pdf.multi_cell(cw - 5, 7.6, _safe(val), align="L")
            y += prh
        y += 5.0

    # Test Results & Lab Verification Section
    pdf.set_fill_color(*burgundy)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 8.0)
    pdf.set_xy(left, y)
    pdf.cell(width, 15.5, f" LABORATORY TESTING & EXAMINATION RESULTS  ({ex['test_type'].upper()})", border=1, fill=True)
    pdf.set_text_color(20, 24, 30)
    y += 15.5

    pdf.set_fill_color(244, 242, 242)
    pdf.set_font("Helvetica", "B", 7.4)
    pdf.set_xy(left, y)
    pdf.cell(155, 15.5, f" Visual Examination: {ex['visual_result'].upper()}", border=1, fill=True)
    pdf.set_font("Helvetica", "", 7.4)
    pdf.cell(215, 15.5, " " + _fit_text(pdf, f"Examiner: {ex['visual_inspector']}", 209), border=1)
    rt_label = f"RT Report: {ex['rt_report_no']} (Acceptable)" if ex["rt_report_no"] else "RT: N/A (Guided Bend)"
    pdf.cell(170, 15.5, " " + _fit_text(pdf, rt_label, 164), border=1)
    y += 15.5

    # Bend specimens compact 2x2 or 1x2 grid
    if ex["bend_tests"]:
        b_col = width / 2
        for i in range(0, len(ex["bend_tests"]), 2):
            pdf.set_xy(left, y)
            bt1 = ex["bend_tests"][i]
            pdf.set_font("Helvetica", "", 7.4)
            pdf.cell(b_col - 65, 14.5, " " + _fit_text(pdf, bt1["type"], b_col - 71), border=1)
            pdf.set_font("Helvetica", "B", 7.4)
            pdf.cell(65, 14.5, bt1["result"], border=1, align="C")
            if i + 1 < len(ex["bend_tests"]):
                bt2 = ex["bend_tests"][i + 1]
                pdf.set_font("Helvetica", "", 7.4)
                pdf.cell(b_col - 65, 14.5, " " + _fit_text(pdf, bt2["type"], b_col - 71), border=1)
                pdf.set_font("Helvetica", "B", 7.4)
                pdf.cell(65, 14.5, bt2["result"], border=1, align="C")
            else:
                pdf.cell(b_col, 14.5, "", border=1)
            y += 14.5
    else:
        pdf.set_font("Helvetica", "I", 7.6)
        pdf.set_xy(left, y)
        pdf.cell(width, 16, " Mechanical Guided Bends: N/A - Coupon Evaluated & Accepted by Radiographic Testing per ASME IX QW-304", border=1, align="C")
        y += 16.0

    # Lab Authorization & Signatures
    y += 6.0
    pdf.set_font("Helvetica", "I", 7.2)
    pdf.set_xy(left, y)
    pdf.multi_cell(
        width,
        9.4,
        _safe(
            "We certify that the statements in this record are correct and that the test coupons were prepared, "
            "welded, and tested in accordance with the requirements of Section IX of the ASME Boiler and Pressure Vessel Code."
        ),
    )
    y = pdf.get_y() + 4.0

    half = width / 2
    pdf.rect(left, y, half, 46)
    pdf.rect(left + half, y, half, 46)
    pdf.set_font("Helvetica", "B", 7.4)
    pdf.set_xy(left + 5, y + 4)
    pdf.cell(half - 10, 10, "WELDING WITNESS / TEST EXAMINER")
    pdf.set_font("Helvetica", "", 7.3)
    pdf.set_xy(left + 5, y + 16)
    pdf.cell(half - 10, 10, _fit_text(pdf, cert["welding_witnessed_by"], half - 10))
    pdf.set_xy(left + 5, y + 29)
    pdf.cell(half - 10, 10, f"Date: {_format_date(cert['witness_date'], ds)}")
    _draw_signature_stroke(pdf, left + half - 76, y + 24, 66, 17, f"{spec.seed}|ua_sig_1")

    pdf.set_font("Helvetica", "B", 7.4)
    pdf.set_xy(left + half + 5, y + 4)
    pdf.cell(half - 10, 10, "CERTIFYING AUTHORITY")
    pdf.set_font("Helvetica", "", 7.3)
    pdf.set_xy(left + half + 5, y + 16)
    pdf.cell(half - 10, 10, _fit_text(pdf, f"{cert['certified_by']} - {cert['certifier_title']}", half - 10))
    pdf.set_xy(left + half + 5, y + 29)
    pdf.cell(half - 10, 10, f"Date: {_format_date(cert['certification_date'], ds)}")
    _draw_signature_stroke(pdf, left + width - 76, y + 24, 66, 17, f"{spec.seed}|ua_sig_2")
    y += 54.0

    # Continuity Log Table (fills space naturally for single-process; compact if dual-process fits)
    avail_h = 682.0 - y
    if avail_h >= 66.0:
        pdf.set_fill_color(*slate)
        pdf.set_text_color(255, 255, 255)
        pdf.set_font("Helvetica", "B", 7.6)
        pdf.set_xy(left, y)
        pdf.cell(width, 14.5, " WELDER CONTINUITY MAINTENANCE RECORD (ASME IX QW-322.1 - 6-MONTH VERIFICATION)", border=1, fill=True)
        pdf.set_text_color(20, 24, 30)
        y += 14.5

        c_cols = [("Date Verified", 76), ("Process(es)", 84), ("Project / Job Ref.", 152), ("Production Weld / Basis", 128), ("Verified By (QC/CWI)", 100)]
        pdf.set_fill_color(234, 237, 242)
        pdf.set_font("Helvetica", "B", 7.0)
        pdf.set_xy(left, y)
        for chdr, cw in c_cols:
            pdf.cell(cw, 13.5, f" {chdr}", border=1, fill=True)
        y += 13.5

        n_blank = 4 if avail_h >= 120 else 2
        cont_rows = [
            (_format_date(t["test_date"], ds), " / ".join(p["process"] for p in procs), t["project_name"], f"Initial Coupon ({t['wpq_number']})", cert["test_conducted_by"]),
        ] + [("", "", "", "", "")] * n_blank
        pdf.set_font("Helvetica", "", 7.1)
        for r_vals in cont_rows:
            if y + 15.0 > 684.0:
                break
            pdf.set_xy(left, y)
            for (_, cw), rv in zip(c_cols, r_vals):
                pdf.cell(cw, 15.0, " " + _fit_text(pdf, rv, cw - 6) if rv else "", border=1)
            y += 15.0

    # Perforated Wallet-Card Summary Strip at Bottom
    card_y = 696.0
    pdf.set_draw_color(120, 126, 136)
    pdf.set_dash_pattern(dash=3, gap=2)
    pdf.line(left, card_y - 6, left + width, card_y - 6)
    pdf.set_dash_pattern()

    pdf.set_draw_color(*slate)
    pdf.set_fill_color(247, 248, 250)
    pdf.rect(left, card_y, width, 56, style="DF")
    pdf.set_fill_color(*slate)
    pdf.rect(left, card_y, width, 14, style="F")
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 7.2)
    pdf.set_xy(left + 6, card_y + 2)
    pdf.cell(width - 12, 10, _safe(f"WELDER WALLET CARD SUMMARY  -  {cert['lab_name']}  |  WPQ {t['wpq_number']}"))

    pdf.set_text_color(20, 24, 30)
    pdf.set_font("Helvetica", "B", 8.0)
    pdf.set_xy(left + 8, card_y + 18)
    pdf.cell(210, 12, _fit_text(pdf, f"Welder: {w['full_name']}  (Stamp: {w['stamp_symbol']})", 206))
    pdf.set_font("Helvetica", "", 7.5)
    pdf.set_xy(left + 224, card_y + 18)
    pdf.cell(170, 12, _fit_text(pdf, f"Process: {' + '.join(p['process'] for p in procs)}", 166))
    pdf.set_xy(left + 398, card_y + 18)
    pdf.cell(136, 12, f"Continuity Due: {_format_date(t['expiration_date'], ds)}", align="R")

    pdf.set_xy(left + 8, card_y + 34)
    pdf.cell(210, 12, _fit_text(pdf, f"WPS: {t['wps_followed']}  |  Base: {tc['base_metal_p_no']}", 206))
    pdf.set_xy(left + 224, card_y + 34)
    pdf.cell(170, 12, _fit_text(pdf, f"Position: {procs[0]['position_actual']} -> {procs[0]['positions_qualified']}", 166))
    pdf.set_xy(left + 398, card_y + 34)
    pdf.cell(136, 12, f"Badge: {w['badge_number']}", align="R")

    pdf.output(str(out_pdf))


RENDERERS = {
    "asme_qw484a_classic": _render_asme_qw484a_classic,
    "contractor_two_process": _render_contractor_two_process,
    "ua_union_card_cert": _render_ua_union_card_cert,
}


def render_wpq_pdf(record: WpqSpec, pdf_path: Path | str) -> Path:
    """Render a synthesized WPQ record to a clean vector PDF."""
    out_path = Path(pdf_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    RENDERERS[record.template](record, out_path)
    return out_path


def generate_wpq_document(
    seed: str,
    out_dir: Path | str,
    *,
    level: int | str = 0,
    template: str | None = None,
    save_png: bool = True,
    welder_name: str | None = None,
    stamp_symbol: str | None = None,
    welder_id: str | None = None,
    badge_number: str | None = None,
    wps_number: str | None = None,
    processes: str | list[str] | list[dict[str, Any]] | None = None,
    company_name: str | None = None,
    project_name: str | None = None,
    wpq_number: str | None = None,
    test_date: str | None = None,
    base_metal_p_no: str | None = None,
    test_type: str | None = None,
    bilevel_fax: bool = False,
    camera_photo: bool = False,
    qc_annotations: bool = False,
    multi_gen_copy: bool = False,
    misoriented_scan: str | None = None,
    **degrade_kwargs: Any,
) -> dict[str, Any]:
    """Synthesize, render, degrade, and save a WPQ PDF + PNG + truth JSON + meta JSON."""
    lvl = parse_level(level)
    level_name = LEVEL_NAMES[lvl]
    out_root = Path(out_dir)
    out_root.mkdir(parents=True, exist_ok=True)

    spec = synthesize_wpq(
        seed,
        template=template,
        welder_name=welder_name,
        stamp_symbol=stamp_symbol,
        welder_id=welder_id,
        badge_number=badge_number,
        wps_number=wps_number,
        processes=processes,
        company_name=company_name,
        project_name=project_name,
        wpq_number=wpq_number,
        test_date=test_date,
        base_metal_p_no=base_metal_p_no,
        test_type=test_type,
    )
    safe_seed = "".join(c if c.isalnum() or c in "-_" else "_" for c in seed)
    clean_pdf = out_root / f"{safe_seed}_L0_clean.pdf"
    render_wpq_pdf(spec, clean_pdf)

    final_pdf = out_root / f"{safe_seed}_L{lvl}_{level_name}.pdf"
    png_dir = out_root / "png" if save_png else None
    merged_deg_kwargs = {
        "bilevel_fax": bilevel_fax,
        "camera_photo": camera_photo,
        "qc_annotations": qc_annotations,
        "multi_gen_copy": multi_gen_copy,
        "misoriented_scan": misoriented_scan,
        **degrade_kwargs,
    }
    deg = degrade_pdf(
        clean_pdf,
        final_pdf,
        seed=seed,
        level=lvl,
        png_dir=png_dir,
        **_filter_degrade_kwargs(merged_deg_kwargs),
    )
    if clean_pdf.exists() and clean_pdf.resolve() != final_pdf.resolve():
        clean_pdf.unlink()

    deg_dict = deg.to_dict()
    truth = deepcopy(spec.truth)
    truth["degradation"] = {
        "quality_level": lvl,
        "quality_level_name": level_name,
        "applied_artifacts": list(deg_dict.get("applied_artifacts", [])),
    }

    truth_path = out_root / f"{safe_seed}_L{lvl}_{level_name}.truth.json"
    truth_path.write_text(json.dumps(truth, indent=2) + "\n", encoding="utf-8")

    png_paths = [p["png_path"] for p in deg_dict.get("pages", []) if p.get("png_path")]

    meta = {
        "schema_id": "weldpoint.wpq.v1",
        "track": "wpq-extract",
        "seed": seed,
        "template": spec.template,
        "date_display_style": spec.date_style,
        "quality_level": lvl,
        "quality_level_name": level_name,
        "pdf_path": str(final_pdf),
        "png_paths": png_paths,
        "truth_path": str(truth_path),
        "truth": truth,
        "degradation": deg_dict,
    }
    meta_path = out_root / f"{safe_seed}_L{lvl}_{level_name}.meta.json"
    meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return meta


generate_wpq = generate_wpq_document


def generate_and_render(
    seed: str,
    out_dir: Path | str,
    level: int | str = 0,
    **kwargs: Any,
) -> dict[str, Any]:
    return generate_wpq_document(seed, out_dir, level=level, **kwargs)


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--seed", required=True, help="Deterministic seed (e.g. practice-wpq-0001)")
    p.add_argument("--out-dir", type=Path, required=True, help="Output directory")
    p.add_argument("--level", default="0", help="0/digital-clean, 1/raster-clean, 2/scan-light, 3/scan-bad")
    p.add_argument("--template", default=None, choices=TEMPLATES)
    p.add_argument("--welder-name", default=None, help="Optional override for welder full name")
    p.add_argument("--stamp-symbol", default=None, help="Optional override for welder stamp symbol")
    p.add_argument("--wps-number", default=None, help="Optional override for WPS followed")
    p.add_argument("--processes", default=None, help="Optional override (e.g. 'GTAW+SMAW' or 'GTAW')")
    p.add_argument("--company-name", default=None, help="Optional override for company/employer name")
    p.add_argument("--project-name", default=None, help="Optional override for project name")
    p.add_argument("--no-png", action="store_true")
    p.add_argument("--add-scan-artifacts", action="store_true")
    p.add_argument("--decrease-contrast", action="store_true")
    p.add_argument("--add-noise", action="store_true")
    p.add_argument("--add-jpeg-artifacts", action="store_true")
    add_empirical_degrade_cli_args(p)
    args = p.parse_args(argv)
    meta = generate_wpq_document(
        args.seed,
        args.out_dir,
        level=args.level,
        template=args.template,
        save_png=not args.no_png,
        welder_name=args.welder_name,
        stamp_symbol=args.stamp_symbol,
        wps_number=args.wps_number,
        processes=args.processes,
        company_name=args.company_name,
        project_name=args.project_name,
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
    print(json.dumps({
        "pdf": meta["pdf_path"],
        "pngs": meta["png_paths"],
        "truth": meta["truth_path"],
        "template": meta["template"],
    }))


if __name__ == "__main__":
    main()
