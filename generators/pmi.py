"""Seed-derived synthetic Positive Material Identification (PMI / XRF) Report generator.

Generates deterministic, domain-valid XRF alloy chemistry PMI reports matching
``generators/schemas/pmi.schema.json`` across 2 realistic templates
(``xrf_grid``, ``monospace_continuation``) and all output quality levels via
``generators/degrade.py``.

Usage:
    python -m generators.pmi --seed practice-pmi-0001 --level scan-light --out-dir tmp/pmi_demo
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import date, timedelta
import hashlib
import inspect
import json
from pathlib import Path
import random
from typing import Any

from fpdf import FPDF

from generators.degrade import LEVEL_NAMES, degrade_pdf, parse_level

TEMPLATES = ("xrf_grid", "monospace_continuation")
ELEMENTS = ("Cr", "Mo", "Ni", "Mn", "Fe", "Cu", "Nb", "Ti", "V", "W", "Co")

NDE_COMPANIES = [
    ("AlloyVerify Analytical NDE LLC", "Pasadena, TX"),
    ("Heartland PMI & Metallurgy Inc.", "Toledo, OH"),
    ("Brazos XRF Inspection Services", "Lake Charles, LA"),
    ("Cascade Process Materials QA", "Tacoma, WA"),
    ("Keystone Alloy Testing Group", "Pittsburgh, PA"),
]

CLIENTS = [
    ("Gulfstream Refining Partners", "Hydrocracker Turnaround", "Freeport, TX"),
    ("Mid-Continent Petrochemical LLC", "Catalytic Reformer Piping", "Lima, OH"),
    ("Bluewater Process Energy Corp.", "Sulfur Unit Alloy Replacement", "Lake Charles, LA"),
    ("Ironwood Chemical Partners", "Acid Gas Treating Unit", "Joliet, IL"),
    ("Red River Energy Services", "High-Temp Steam Header", "Shreveport, LA"),
]

INSPECTORS = [
    ("Daniel Kowalski", "PMI-CERT-41208"),
    ("Priya Subramanian", "PMI-CERT-52917"),
    ("Kenneth Okafor", "PMI-CERT-38411"),
    ("Hannah Lindstrom", "PMI-CERT-60742"),
    ("Carlos Mendoza", "PMI-CERT-47195"),
]

ANALYZERS = [
    ("Thermo Niton XL3t GOLDD+", "316L Ref Coupon #RC-316-09 (Verified)"),
    ("Olympus Vanta M-Series XRF", "Inconel 625 Ref Coupon #RC-625-04 (Verified)"),
    ("Bruker S1 TITAN 800", "316L / P22 Dual Check Standards (Verified)"),
    ("SciAps X-550 Handheld XRF", "316L Ref Coupon #RC-316-14 (Verified)"),
]

# Alloy nominal chemistry ranges: (grade, predominant_balance, element_ranges, mismatch_grade)
ALLOY_LIBRARY: dict[str, dict[str, Any]] = {
    "316L": {
        "bal": "Fe Bal",
        "ranges": {"Cr": (16.4, 17.8), "Mo": (2.05, 2.65), "Ni": (10.2, 12.1), "Mn": (1.10, 1.85), "Fe": (65.0, 69.5)},
        "mismatch": "304L",
    },
    "304L": {
        "bal": "Fe Bal",
        "ranges": {"Cr": (18.1, 19.6), "Ni": (8.2, 10.1), "Mn": (1.10, 1.85), "Fe": (68.0, 72.0)},
        "mismatch": "Carbon Steel",
    },
    "P11": {
        "bal": "Fe Bal",
        "ranges": {"Cr": (1.08, 1.42), "Mo": (0.46, 0.62), "Mn": (0.35, 0.62), "Fe": (96.8, 97.9)},
        "mismatch": "Carbon Steel",
    },
    "P22": {
        "bal": "Fe Bal",
        "ranges": {"Cr": (2.05, 2.48), "Mo": (0.90, 1.10), "Mn": (0.35, 0.58), "Fe": (95.5, 96.6)},
        "mismatch": "P11",
    },
    "Alloy 20": {
        "bal": "Fe Bal",
        "ranges": {
            "Cr": (19.2, 20.8),
            "Mo": (2.10, 2.85),
            "Ni": (32.8, 36.2),
            "Mn": (0.85, 1.65),
            "Fe": (34.5, 39.0),
            "Cu": (3.10, 3.85),
            "Nb": (0.45, 0.85),
        },
        "mismatch": "316L",
    },
    "Inconel 625": {
        "bal": "Ni Bal",
        "ranges": {
            "Cr": (20.5, 22.8),
            "Mo": (8.2, 9.8),
            "Ni": (58.5, 62.5),
            "Fe": (2.4, 4.6),
            "Nb": (3.25, 4.05),
            "Ti": (0.15, 0.36),
            "Co": (0.15, 0.65),
        },
        "mismatch": "316L",
    },
    "Carbon Steel": {
        "bal": "Fe Bal",
        "ranges": {"Mn": (0.65, 1.15), "Fe": (98.1, 99.1)},
        "mismatch": "304L",
    },
}

PRIMARY_GRADES = ("316L", "304L", "P11", "P22", "Alloy 20", "Inconel 625")
COMPONENT_TYPES = ("Pipe Spool", "90 deg Elbow", "Weld Neck Flange", "Butt Weld", "Tee", "Valve Body", "Reducer")
DATE_FORMATS = ("iso", "us_slash", "dd_mon_yyyy")


def _validate_seed(seed: str) -> str:
    if not isinstance(seed, str) or not seed.strip():
        raise ValueError("seed must be a non-empty string")
    return seed


def _rng_for_seed(seed: str) -> random.Random:
    digest = hashlib.sha256(f"weldpoint.pmi.v1|{seed}".encode("utf-8")).digest()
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
    )
    return cleaned.encode("latin-1", "replace").decode("latin-1")


def _filter_degrade_kwargs(kwargs: dict[str, Any]) -> dict[str, Any]:
    sig = inspect.signature(degrade_pdf)
    if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()):
        return dict(kwargs)
    return {k: v for k, v in kwargs.items() if k in sig.parameters}


def _sample_chemistry(grade: str, rng: random.Random) -> tuple[str, dict[str, float | None]]:
    info = ALLOY_LIBRARY[grade]
    ranges = info["ranges"]
    chem: dict[str, float | None] = {}
    for el in ELEMENTS:
        if el in ranges:
            lo, hi = ranges[el]
            chem[el] = round(rng.uniform(lo, hi), 2)
        else:
            chem[el] = None
    return info["bal"], chem


@dataclass
class PmiRow:
    pmi_id: str
    line_or_dwg: str
    component_or_weld_id: str
    specified_grade: str
    identified_grade: str
    predominant_balance: str
    chemistry_wt_pct: dict[str, float | None]
    pass_fail: str


@dataclass
class PmiSpec:
    seed: str
    template: str
    date_style: str
    nde_company: str
    nde_city: str
    analyzer_cal_due: str
    page_num: int
    page_total: int
    rows: list[PmiRow]
    truth: dict[str, Any]


def synthesize_pmi(
    seed: str,
    *,
    template: str | None = None,
    alloy_grade: str | None = None,
    num_items: int | None = None,
) -> PmiSpec:
    """Deterministically synthesize a domain-valid PMI / XRF alloy report and truth."""
    _validate_seed(seed)
    rng = _rng_for_seed(seed)

    if template is not None and template not in TEMPLATES:
        raise ValueError(f"Unknown template {template!r}; expected one of {TEMPLATES}")
    chosen_template = template if template is not None else rng.choice(TEMPLATES)

    if alloy_grade is not None and alloy_grade not in PRIMARY_GRADES:
        raise ValueError(f"Unknown alloy_grade {alloy_grade!r}; expected one of {PRIMARY_GRADES}")
    spec_grade = alloy_grade if alloy_grade is not None else rng.choice(PRIMARY_GRADES)

    nde_co, nde_city = rng.choice(NDE_COMPANIES)
    client_name, project_name, location = rng.choice(CLIENTS)
    insp_name, insp_cert = rng.choice(INSPECTORS)
    an_model, cal_coupon = rng.choice(ANALYZERS)

    rep_day = date(2024, 1, 20) + timedelta(days=rng.randint(0, 910))
    cal_due = rep_day + timedelta(days=rng.randint(35, 180))
    date_style = rng.choice(DATE_FORMATS)

    report_num = f"PMI-{rep_day.strftime('%y')}-{rng.randint(10000, 99999)}"
    an_sn = f"XRF-{rng.randint(10000, 99999)}"
    analyzer_full = f"{an_model} (S/N {an_sn})"
    proc_std = "PMI-02 Rev. 6 / API RP 578 (3rd Ed.)"
    acc_crit = f"ASME / ASTM Nominal Chemistry Match for {spec_grade}"

    if chosen_template == "xrf_grid":
        n_rows = rng.randint(8, 12) if num_items is None else max(1, min(14, int(num_items)))
        page_num, page_total = 1, 1
        start_idx = 1
    else:
        n_rows = rng.randint(22, 32) if num_items is None else max(1, min(32, int(num_items)))
        page_total = rng.choice((3, 4, 5))
        page_num = rng.randint(2, page_total)
        start_idx = (page_num - 1) * 30 + 1

    line_num = f"{rng.randint(2, 12):02d}-AL-{rng.randint(100, 899)}"
    dwg_num = f"ISO-{line_num}"
    rows: list[PmiRow] = []
    readings_truth: list[dict[str, Any]] = []
    any_fail = False

    fail_idx = n_rows - 2 if rng.random() < 0.45 else -1

    for i in range(n_rows):
        pmi_id = f"PMI-{start_idx + i:03d}"
        comp_kind = rng.choice(COMPONENT_TYPES)
        tag = f"W{100 + i:03d}" if comp_kind == "Butt Weld" else f"C{200 + i:03d}"
        comp_desc = f"{tag} {comp_kind}"

        if i == fail_idx:
            any_fail = True
            found_grade = ALLOY_LIBRARY[spec_grade]["mismatch"]
            pf = "Fail"
        else:
            found_grade = spec_grade
            pf = "Pass"

        bal, chem = _sample_chemistry(found_grade, rng)
        rows.append(PmiRow(
            pmi_id=pmi_id,
            line_or_dwg=dwg_num,
            component_or_weld_id=comp_desc,
            specified_grade=spec_grade,
            identified_grade=found_grade,
            predominant_balance=bal,
            chemistry_wt_pct=chem,
            pass_fail=pf,
        ))
        readings_truth.append({
            "pmi_id": pmi_id,
            "component_or_weld_id": comp_desc,
            "specified_grade": spec_grade,
            "identified_grade": found_grade,
            "predominant_balance": bal,
            "chemistry_wt_pct": chem,
            "pass_fail": pf,
        })

    conclusion = "Reject - Non-Conforming Alloy" if any_fail else "Accept"
    truth = {
        "report_number": report_num,
        "report_date": rep_day.isoformat(),
        "client_name": client_name,
        "project_name": project_name,
        "location": location,
        "inspector_name": insp_name,
        "inspector_certification_number": insp_cert,
        "analyzer_model_serial": analyzer_full,
        "calibration_check_alloy": cal_coupon,
        "test_procedure_standard": proc_std,
        "acceptance_criteria": acc_crit,
        "specified_alloy_grade": spec_grade,
        "readings": readings_truth,
        "conclusion": conclusion,
    }

    return PmiSpec(
        seed=seed,
        template=chosen_template,
        date_style=date_style,
        nde_company=nde_co,
        nde_city=nde_city,
        analyzer_cal_due=_format_date(cal_due, date_style),
        page_num=page_num,
        page_total=page_total,
        rows=rows,
        truth=truth,
    )


generate_pmi_record = synthesize_pmi


def _draw_hatched_na_cell(pdf: FPDF, x: float, y: float, w: float, h: float) -> None:
    """Draw a diagonally hatched N/A cell for non-applicable alloy elements."""
    pdf.set_fill_color(244, 246, 249)
    pdf.set_draw_color(80, 88, 98)
    pdf.rect(x, y, w, h, style="DF")
    pdf.set_draw_color(178, 185, 196)
    pdf.set_line_width(0.35)
    step = 6.0
    # Diagonal hatches from bottom-left to top-right clipped to rect
    d = step
    while d < w + h:
        x1 = x + max(0.0, d - h)
        y1 = y + min(h, d)
        x2 = x + min(w, d)
        y2 = y + max(0.0, d - w)
        pdf.line(x1, y1, x2, y2)
        d += step
    pdf.set_draw_color(60, 68, 78)
    pdf.set_line_width(0.5)
    pdf.set_text_color(110, 118, 128)
    pdf.set_font("Helvetica", "", 6.2)
    pdf.set_xy(x, y + (h - 8) / 2.0)
    pdf.cell(w, 8, "N/A", align="C")
    pdf.set_text_color(18, 22, 28)


def _render_xrf_grid(spec: PmiSpec, out_pdf: Path) -> None:
    """Landscape wide multi-element XRF chemistry grid with diagonally hatched N/A cells."""
    t = spec.truth
    rep_disp = _format_date(date.fromisoformat(t["report_date"]), spec.date_style)

    pdf = FPDF(unit="pt", format=(792, 612))
    pdf.set_auto_page_break(False)
    pdf.add_page()
    pdf.set_text_color(18, 22, 28)
    pdf.set_draw_color(55, 62, 72)

    # Header bar
    pdf.set_font("Helvetica", "B", 14)
    pdf.set_xy(24, 20)
    pdf.cell(420, 18, "POSITIVE MATERIAL IDENTIFICATION (PMI / XRF) REPORT")
    pdf.set_font("Helvetica", "B", 9.5)
    pdf.set_xy(470, 20)
    pdf.cell(298, 13, _safe(spec.nde_company), align="R")
    pdf.set_font("Helvetica", "", 8)
    pdf.set_xy(470, 34)
    pdf.cell(298, 11, _safe(spec.nde_city), align="R")

    # Metadata strip
    y = 50
    meta = [
        (f"Report No: {t['report_number']}", f"Client: {t['client_name']}", f"Date: {rep_disp}"),
        (f"Project: {t['project_name']}", f"Location: {t['location']}", f"Specified Alloy: {t['specified_alloy_grade']}"),
        (f"XRF Analyzer: {t['analyzer_model_serial']}", f"Cal Check: {t['calibration_check_alloy']}", f"Analyzer Cal Due: {spec.analyzer_cal_due}"),
        (f"Procedure: {t['test_procedure_standard']}", f"Acceptance: {t['acceptance_criteria']}", f"Conclusion: {t['conclusion']}"),
    ]
    pdf.set_font("Helvetica", "", 7.8)
    for c1, c2, c3 in meta:
        pdf.set_xy(24, y)
        pdf.cell(264, 15, _safe(f" {c1}"), border=1)
        pdf.cell(280, 15, _safe(f" {c2}"), border=1)
        pdf.cell(200, 15, _safe(f" {c3}"), border=1)
        y += 15

    # Wide multi-element chemistry table
    # Total width = 744
    # PMI#(52) | Comp/Weld(118) | Spec(56) | ID Grade(60) | 11 elements x 37 (407) | Result(51) = 744
    y += 10
    pdf.set_fill_color(228, 234, 244)
    pdf.set_font("Helvetica", "B", 7.5)
    pdf.set_xy(24, y)
    pdf.cell(52, 22, "PMI #", border=1, align="C", fill=True)
    pdf.cell(118, 22, "Component / Weld ID", border=1, align="C", fill=True)
    pdf.cell(56, 22, "Spec", border=1, align="C", fill=True)
    pdf.cell(60, 22, "ID Grade", border=1, align="C", fill=True)
    for el in ELEMENTS:
        pdf.cell(37, 22, f"{el} %", border=1, align="C", fill=True)
    pdf.cell(51, 22, "Result", border=1, align="C", fill=True)
    y += 22

    row_h = 22
    for r in spec.rows:
        x = 24.0
        pdf.set_xy(x, y)
        pdf.set_font("Helvetica", "B", 7.5)
        pdf.cell(52, row_h, r.pmi_id, border=1, align="C")
        x += 52
        pdf.set_font("Helvetica", "", 7.3)
        pdf.cell(118, row_h, _safe(f" {r.component_or_weld_id}"), border=1)
        x += 118
        pdf.cell(56, row_h, r.specified_grade, border=1, align="C")
        x += 56
        pdf.set_font("Helvetica", "B", 7.5)
        if r.pass_fail == "Fail":
            pdf.set_text_color(180, 24, 34)
        pdf.cell(60, row_h, r.identified_grade, border=1, align="C")
        pdf.set_text_color(18, 22, 28)
        x += 60

        pdf.set_font("Helvetica", "", 7.2)
        for el in ELEMENTS:
            val = r.chemistry_wt_pct[el]
            if val is None:
                _draw_hatched_na_cell(pdf, x, y, 37, row_h)
            else:
                pdf.set_xy(x, y)
                pdf.cell(37, row_h, f"{val:.2f}", border=1, align="C")
            x += 37

        pdf.set_xy(x, y)
        if r.pass_fail == "Fail":
            pdf.set_text_color(180, 24, 34)
            pdf.set_font("Helvetica", "B", 7.8)
        else:
            pdf.set_font("Helvetica", "", 7.8)
        pdf.cell(51, row_h, "PASS" if r.pass_fail == "Pass" else "FAIL", border=1, align="C")
        pdf.set_text_color(18, 22, 28)
        y += row_h

    # Sign-off footer
    sy = 524
    pdf.rect(24, sy, 744, 58)
    pdf.set_font("Helvetica", "B", 8.5)
    pdf.set_xy(34, sy + 9)
    pdf.cell(360, 14, _safe(f"PMI Technician: {t['inspector_name']}   ({t['inspector_certification_number']})"))
    pdf.set_xy(420, sy + 9)
    pdf.cell(338, 14, _safe(f"Overall Conclusion: {t['conclusion']}"), align="R")
    pdf.set_font("Helvetica", "", 7.8)
    pdf.set_xy(34, sy + 30)
    pdf.cell(720, 12, "Hatched N/A cells indicate trace or non-specified elements below alloy verification threshold. All values in wt%.")

    pdf.output(str(out_pdf))


def _render_monospace_continuation(spec: PmiSpec, out_pdf: Path) -> None:
    """Dense 22-32 row Courier monospace turnaround PMI continuation sheet."""
    t = spec.truth
    rep_disp = _format_date(date.fromisoformat(t["report_date"]), spec.date_style)

    pdf = FPDF(unit="pt", format="letter")
    pdf.set_auto_page_break(False)
    pdf.add_page()
    pdf.set_text_color(18, 22, 26)
    pdf.set_draw_color(45, 50, 58)

    pdf.set_font("Courier", "B", 11)
    pdf.set_xy(28, 22)
    pdf.cell(360, 14, _safe(spec.nde_company.upper()))
    pdf.set_font("Courier", "B", 9.5)
    pdf.set_xy(390, 22)
    pdf.cell(194, 14, f"Page {spec.page_num} of {spec.page_total} - continued", align="R")

    pdf.set_font("Courier", "", 8)
    header_lines = [
        f"PMI REPORT NO : {t['report_number']:<22}  DATE      : {rep_disp}",
        f"CLIENT / PROJ : {t['client_name'][:24]:<24}  SITE      : {t['location']}",
        f"PROJECT       : {t['project_name'][:36]:<36}  SPEC ALLOY: {t['specified_alloy_grade']}",
        f"XRF ANALYZER  : {t['analyzer_model_serial'][:36]:<36}  CAL DUE   : {spec.analyzer_cal_due}",
        f"PROCEDURE     : {t['test_procedure_standard'][:36]:<36}  CAL CHECK : {t['calibration_check_alloy'][:22]}",
    ]
    y = 40
    for ln in header_lines:
        pdf.set_xy(28, y)
        pdf.cell(556, 11, _safe(ln))
        y += 11

    y += 4
    sep = "-" * 96
    pdf.set_font("Courier", "B", 7.4)
    pdf.set_xy(28, y)
    pdf.cell(556, 10, sep)
    y += 10
    col_hdr = (
        f"{'PMI#':<8} {'LINE/DWG':<13} {'COMP / WELD':<17} {'SPEC':<10} {'FOUND':<11} "
        f"{'Cr%':>5} {'Mo%':>5} {'Ni%':>5} {'Predominant Bal':<15} {'P/F':<4}"
    )
    pdf.set_xy(28, y)
    pdf.cell(556, 11, col_hdr)
    y += 11
    pdf.set_xy(28, y)
    pdf.cell(556, 10, sep)
    y += 11

    pdf.set_font("Courier", "", 7.3)
    for r in spec.rows:
        cr = f"{r.chemistry_wt_pct['Cr']:5.2f}" if r.chemistry_wt_pct["Cr"] is not None else "  N/A"
        mo = f"{r.chemistry_wt_pct['Mo']:5.2f}" if r.chemistry_wt_pct["Mo"] is not None else "  N/A"
        ni = f"{r.chemistry_wt_pct['Ni']:5.2f}" if r.chemistry_wt_pct["Ni"] is not None else "  N/A"
        pf_txt = "PASS" if r.pass_fail == "Pass" else "FAIL"
        line_str = (
            f"{r.pmi_id:<8} {r.line_or_dwg[:13]:<13} {r.component_or_weld_id[:17]:<17} "
            f"{r.specified_grade[:10]:<10} {r.identified_grade[:11]:<11} "
            f"{cr} {mo} {ni} {r.predominant_balance:<15} {pf_txt:<4}"
        )
        if r.pass_fail == "Fail":
            pdf.set_text_color(175, 22, 30)
            pdf.set_font("Courier", "B", 7.3)
        pdf.set_xy(28, y)
        pdf.cell(556, 16, _safe(line_str))
        if r.pass_fail == "Fail":
            pdf.set_text_color(18, 22, 26)
            pdf.set_font("Courier", "", 7.3)
        y += 16.5

    y += 2
    pdf.set_font("Courier", "B", 7.4)
    pdf.set_xy(28, y)
    pdf.cell(556, 10, sep)

    # Compact monospace footer
    fy = 716
    pdf.set_font("Courier", "B", 8)
    pdf.set_xy(28, fy)
    pdf.cell(556, 12, _safe(f"EXAMINER: {t['inspector_name']} ({t['inspector_certification_number']})   |   CONCLUSION: {t['conclusion']}"))
    pdf.set_font("Courier", "", 7.5)
    pdf.set_xy(28, fy + 14)
    pdf.cell(556, 11, _safe(f"ACCEPTANCE: {t['acceptance_criteria']}   |   Page {spec.page_num} of {spec.page_total} - continued"))

    pdf.output(str(out_pdf))


RENDERERS = {
    "xrf_grid": _render_xrf_grid,
    "monospace_continuation": _render_monospace_continuation,
}


def render_pmi_pdf(record: PmiSpec, pdf_path: Path | str) -> Path:
    """Render a synthesized PMI record to a clean vector PDF."""
    out_path = Path(pdf_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    RENDERERS[record.template](record, out_path)
    return out_path


def generate_pmi_document(
    seed: str,
    out_dir: Path | str,
    *,
    level: int | str = 0,
    template: str | None = None,
    alloy_grade: str | None = None,
    num_items: int | None = None,
    save_png: bool = True,
    **degrade_kwargs: Any,
) -> dict[str, Any]:
    lvl = parse_level(level)
    level_name = LEVEL_NAMES[lvl]
    out_root = Path(out_dir)
    out_root.mkdir(parents=True, exist_ok=True)

    spec = synthesize_pmi(seed, template=template, alloy_grade=alloy_grade, num_items=num_items)
    safe_seed = "".join(c if c.isalnum() or c in "-_" else "_" for c in seed)
    clean_pdf = out_root / f"{safe_seed}_L0_clean.pdf"
    render_pmi_pdf(spec, clean_pdf)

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
        "schema_id": "weldpoint.pmi.v1",
        "track": "pmi-extract",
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
    alloy_grade = degrade_kwargs.pop("alloy_grade", None)
    num_items = degrade_kwargs.pop("num_items", None)
    save_png = degrade_kwargs.pop("save_png", True)
    return generate_pmi_document(
        seed,
        out_dir,
        level=level,
        template=template,
        alloy_grade=alloy_grade,
        num_items=num_items,
        save_png=save_png,
        **degrade_kwargs,
    )


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--seed", required=True, help="Deterministic seed (e.g. practice-pmi-0001)")
    p.add_argument("--out-dir", type=Path, required=True, help="Output directory")
    p.add_argument("--level", default="0", help="0/digital-clean, 1/raster-clean, 2/scan-light, 3/scan-bad")
    p.add_argument("--template", default=None, choices=TEMPLATES)
    p.add_argument("--alloy-grade", default=None, choices=PRIMARY_GRADES)
    p.add_argument("--num-items", type=int, default=None, help="Override PMI reading row count")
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
    meta = generate_pmi_document(
        args.seed,
        args.out_dir,
        level=args.level,
        template=args.template,
        alloy_grade=args.alloy_grade,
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
