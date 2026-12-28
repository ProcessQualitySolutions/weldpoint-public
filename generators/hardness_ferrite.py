"""Seed-derived synthetic Brinell Hardness (HT) & Ferrite Test (FT) Report generator.

Generates deterministic, domain-valid metallurgical hardness (3-point HAZ / Weld / HAZ BHN)
and ferrite number (dual-column FN / %) reports matching
``generators/schemas/hardness_ferrite.schema.json`` across 2 realistic templates
(``brinell_ht``, ``ferrite_ft``) and all output quality levels via
``generators/degrade.py``.

Usage:
    python -m generators.hardness_ferrite --seed practice-ht-0001 --level scan-light --out-dir tmp/ht_demo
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

TEMPLATES = ("brinell_ht", "ferrite_ft")

NDE_COMPANIES = [
    ("Ironwood Metallurgical Testing LLC", "Pasadena, TX"),
    ("Heartland Field Metallurgy Inc.", "Toledo, OH"),
    ("Brazos Weld Quality Services", "Lake Charles, LA"),
    ("Cascade NDE & Hardness Labs", "Tacoma, WA"),
    ("Keystone Mechanical Testing Corp.", "Pittsburgh, PA"),
]

CLIENTS = [
    ("Gulfstream Refining Partners", "Sour Service Piping PWHT Verification", "Freeport, TX"),
    ("Bayou Process Energy LLC", "Duplex & 316L Header Fabrication", "Lake Charles, LA"),
    ("Midwest Power & Steam Corp.", "P11/P22 Steam Line Replacement", "Joliet, IL"),
    ("Cascade Chemical Partners", "Stainless Reactor Tie-Ins", "Anacortes, WA"),
    ("Red River Pipeline Operators", "NACE MR0175 Compressor Piping", "Shreveport, LA"),
]

INSPECTORS = [
    ("Jesse Morales", "MET-II-40821"),
    ("Adam Kowalski", "MET-II-51904"),
    ("Rachel Whitaker", "MET-II-63112"),
    ("William Cho", "MET-II-47295"),
    ("Sandra Holloway", "MET-II-58410"),
]

HT_INSTRUMENTS = [
    ("Tele-Brineller Model 610 Impact Tester", "Ref Bar 174 HBW (Verified)"),
    ("Proceq Equotip 550 Leeb D Impact", "Test Block 182 HBW (Verified)"),
    ("King Portable Brinell Model A (3000 kg)", "Master Block 190 HBW (Verified)"),
]

FT_INSTRUMENTS = [
    ("Fischer Feritscope FMP30 (Probe FGAB1.3-Fe)", "Secondary Standards 3.1 / 11.4 FN (Verified)"),
    ("Fischer Feritscope MP30E-S", "Secondary Standards 2.8 / 9.6 FN (Verified)"),
    ("Elcometer 456 Ferrite Gauge", "NIST Traceable Standards 4.0 / 12.2 FN (Verified)"),
]

DATE_FORMATS = ("iso", "us_slash", "dd_mon_yyyy")


def _validate_seed(seed: str) -> str:
    if not isinstance(seed, str) or not seed.strip():
        raise ValueError("seed must be a non-empty string")
    return seed


def _rng_for_seed(seed: str) -> random.Random:
    digest = hashlib.sha256(f"weldpoint.hardness_ferrite.v1|{seed}".encode("utf-8")).digest()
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


@dataclass
class HtFtRow:
    item_number: str
    drawing_number: str
    weld_id: str
    reading_summary: str
    haz_1_bhn: int | None
    weld_bhn: int | None
    haz_2_bhn: int | None
    ferrite_value: float | None
    ferrite_unit: str | None
    pass_fail: str


@dataclass
class HtFtSpec:
    seed: str
    template: str
    date_style: str
    nde_company: str
    nde_city: str
    cal_due_display: str
    ref_check_note: str
    max_bhn: int | None
    ferrite_range_str: str | None
    material_spec: str
    rows: list[HtFtRow]
    truth: dict[str, Any]


def synthesize_hardness_ferrite(
    seed: str,
    *,
    template: str | None = None,
    num_items: int | None = None,
) -> HtFtSpec:
    """Deterministically synthesize a Brinell Hardness (HT) or Ferrite Test (FT) record."""
    _validate_seed(seed)
    rng = _rng_for_seed(seed)

    if template is not None and template not in TEMPLATES:
        raise ValueError(f"Unknown template {template!r}; expected one of {TEMPLATES}")
    chosen_template = template if template is not None else rng.choice(TEMPLATES)

    nde_co, nde_city = rng.choice(NDE_COMPANIES)
    client_name, project_name, location = rng.choice(CLIENTS)
    insp_name, insp_cert = rng.choice(INSPECTORS)

    rep_day = date(2024, 2, 15) + timedelta(days=rng.randint(0, 900))
    cal_due = rep_day + timedelta(days=rng.randint(40, 175))
    date_style = rng.choice(DATE_FORMATS)

    dwg_num = f"ISO-{rng.randint(100, 899)}-{rng.randint(1, 9):02d}"
    weld_base = rng.randint(100, 700)
    cal_cert = f"CAL-{rep_day.strftime('%y')}-{rng.randint(10000, 99999)}"

    rows: list[HtFtRow] = []
    meas_truth: list[dict[str, Any]] = []
    any_fail = False

    if chosen_template == "brinell_ht":
        test_type = "Brinell Hardness (HT)"
        report_num = f"HT-{rep_day.strftime('%y')}-{rng.randint(10000, 99999)}"
        inst_mod, ref_note = rng.choice(HT_INSTRUMENTS)
        inst_full = f"{inst_mod} (S/N HT-{rng.randint(1000, 9999)})"
        max_bhn = rng.choice((200, 225))
        mat_spec = "A106 Gr. B / NACE MR0175" if max_bhn == 200 else "A335 P11 / P22 Post-PWHT"
        proc_std = "HT-04 Rev. 7 / ASTM A833 & ASTM E10"
        acc_crit = f"Max Allowable {max_bhn} BHN (HAZ / Weld / HAZ)"
        ferrite_range = None

        n_rows = rng.randint(12, 22) if num_items is None else max(1, min(22, int(num_items)))
        fail_idx = n_rows - 2 if rng.random() < 0.45 else -1

        for i in range(n_rows):
            wid = f"FW-{weld_base + i:03d}"
            if i == fail_idx:
                any_fail = True
                h1 = rng.randint(max_bhn - 14, max_bhn - 4)
                wm = rng.randint(max_bhn + 6, max_bhn + 24)
                h2 = rng.randint(max_bhn - 12, max_bhn - 2)
                pf = "Fail"
            else:
                h1 = rng.randint(142, max_bhn - 22)
                wm = rng.randint(154, max_bhn - 12)
                h2 = rng.randint(144, max_bhn - 20)
                pf = "Pass"
            summary = f"{h1} / {wm} / {h2} BHN"
            rows.append(HtFtRow(
                item_number=str(i + 1),
                drawing_number=dwg_num,
                weld_id=wid,
                reading_summary=summary,
                haz_1_bhn=h1,
                weld_bhn=wm,
                haz_2_bhn=h2,
                ferrite_value=None,
                ferrite_unit=None,
                pass_fail=pf,
            ))
            meas_truth.append({
                "item_number": str(i + 1),
                "drawing_number": dwg_num,
                "weld_id": wid,
                "reading_summary": summary,
                "haz_1_bhn": h1,
                "weld_bhn": wm,
                "haz_2_bhn": h2,
                "ferrite_value": None,
                "ferrite_unit": None,
                "pass_fail": pf,
            })
    else:
        test_type = "Ferrite Test (FT)"
        report_num = f"FT-{rep_day.strftime('%y')}-{rng.randint(10000, 99999)}"
        inst_mod, ref_note = rng.choice(FT_INSTRUMENTS)
        inst_full = f"{inst_mod} (S/N FT-{rng.randint(1000, 9999)})"
        max_bhn = None
        unit = rng.choice(("FN", "%"))
        lo_spec, hi_spec = (3.0, 10.0) if unit == "FN" else (4.0, 10.0)
        ferrite_range = f"{int(lo_spec)}-{int(hi_spec)} {unit}"
        mat_spec = rng.choice(("A312 TP316L (ER316L)", "A312 TP304L (ER308L)"))
        proc_std = "FT-03 Rev. 5 / AWS A4.2 & ASME Sec. III NB-2433"
        acc_crit = f"Acceptable Ferrite Range: {ferrite_range}"

        n_rows = rng.randint(16, 26) if num_items is None else max(1, min(30, int(num_items)))
        fail_idx = n_rows - 3 if rng.random() < 0.40 else -1

        for i in range(n_rows):
            wid = f"SW-{weld_base + i:03d}"
            if i == fail_idx:
                any_fail = True
                fval = round(rng.uniform(1.4, lo_spec - 0.5), 1)
                pf = "Fail"
            else:
                fval = round(rng.uniform(lo_spec + 0.6, hi_spec - 0.7), 1)
                pf = "Pass"
            summary = f"{fval:.1f} FN" if unit == "FN" else f"{fval:.1f}%"
            rows.append(HtFtRow(
                item_number=str(i + 1),
                drawing_number=dwg_num,
                weld_id=wid,
                reading_summary=summary,
                haz_1_bhn=None,
                weld_bhn=None,
                haz_2_bhn=None,
                ferrite_value=fval,
                ferrite_unit=unit,
                pass_fail=pf,
            ))
            meas_truth.append({
                "item_number": str(i + 1),
                "drawing_number": dwg_num,
                "weld_id": wid,
                "reading_summary": summary,
                "haz_1_bhn": None,
                "weld_bhn": None,
                "haz_2_bhn": None,
                "ferrite_value": fval,
                "ferrite_unit": unit,
                "pass_fail": pf,
            })

    conclusion = "Reject - Out of Specification" if any_fail else "Accept"
    truth = {
        "report_number": report_num,
        "report_date": rep_day.isoformat(),
        "test_type": test_type,
        "client_name": client_name,
        "project_name": project_name,
        "location": location,
        "inspector_name": insp_name,
        "inspector_certification_number": insp_cert,
        "instrument_model_serial": inst_full,
        "calibration_cert_number": cal_cert,
        "test_procedure_standard": proc_std,
        "acceptance_criteria": acc_crit,
        "measurements": meas_truth,
        "conclusion": conclusion,
    }

    return HtFtSpec(
        seed=seed,
        template=chosen_template,
        date_style=date_style,
        nde_company=nde_co,
        nde_city=nde_city,
        cal_due_display=_format_date(cal_due, date_style),
        ref_check_note=ref_note,
        max_bhn=max_bhn,
        ferrite_range_str=ferrite_range,
        material_spec=mat_spec,
        rows=rows,
        truth=truth,
    )


generate_hardness_ferrite_record = synthesize_hardness_ferrite


def _render_brinell_ht(spec: HtFtSpec, out_pdf: Path) -> None:
    """3-point HAZ / Weld / HAZ BHN reading table (12-22 weld rows)."""
    t = spec.truth
    rep_disp = _format_date(date.fromisoformat(t["report_date"]), spec.date_style)

    pdf = FPDF(unit="pt", format="letter")
    pdf.set_auto_page_break(False)
    pdf.add_page()
    pdf.set_text_color(18, 22, 28)
    pdf.set_draw_color(45, 52, 62)

    pdf.set_font("Helvetica", "B", 13.5)
    pdf.set_xy(36, 22)
    pdf.cell(350, 16, "BRINELL HARDNESS (HT) EXAMINATION REPORT")
    pdf.set_font("Helvetica", "B", 9.5)
    pdf.set_xy(390, 22)
    pdf.cell(186, 12, _safe(spec.nde_company), align="R")
    pdf.set_font("Helvetica", "", 8)
    pdf.set_xy(390, 35)
    pdf.cell(186, 11, _safe(spec.nde_city), align="R")

    y = 50
    meta = [
        ("CLIENT", t["client_name"], "REPORT NO.", t["report_number"], "DATE", rep_disp),
        ("PROJECT", t["project_name"], "LOCATION", t["location"], "MATERIAL", spec.material_spec),
        ("INSTRUMENT", t["instrument_model_serial"], "CAL CERT #", t["calibration_cert_number"], "CAL DUE", spec.cal_due_display),
        ("PROCEDURE", t["test_procedure_standard"], "ACCEPTANCE", t["acceptance_criteria"], "CONCLUSION", t["conclusion"]),
    ]
    for l1, v1, l2, v2, l3, v3 in meta:
        rx = 36
        for lbl, val, cw in ((l1, v1, 210), (l2, v2, 195), (l3, v3, 135)):
            pdf.rect(rx, y, cw, 22)
            pdf.set_font("Helvetica", "B", 6.5)
            pdf.set_xy(rx + 3, y + 2)
            pdf.cell(cw - 6, 8, lbl)
            pdf.set_font("Helvetica", "", 7.6)
            pdf.set_xy(rx + 3, y + 10)
            pdf.cell(cw - 6, 10, _safe(val))
            rx += cw
        y += 22

    # Reference bar verification line
    pdf.set_xy(36, y)
    pdf.set_font("Helvetica", "", 7.8)
    pdf.cell(540, 15, _safe(f" Reference Bar Verification: {spec.ref_check_note}   |   Max Allowable Hardness: {spec.max_bhn} BHN"), border=1)
    y += 22

    # 3-point HAZ / Weld / HAZ BHN Table
    # Total = 540: Item(36) | DWG #(100) | Weld ID(70) | HAZ 1 (BHN)(62) | Weld (BHN)(62) | HAZ 2 (BHN)(62) | Max(48) | Result(100)
    cols = [
        ("Item", 36),
        ("Drawing #", 100),
        ("Weld ID", 70),
        ("HAZ 1 (BHN)", 62),
        ("Weld (BHN)", 62),
        ("HAZ 2 (BHN)", 62),
        ("Peak", 48),
        ("Accept / Reject", 100),
    ]
    pdf.set_fill_color(230, 235, 242)
    pdf.set_font("Helvetica", "B", 7.8)
    pdf.set_xy(36, y)
    for lbl, cw in cols:
        pdf.cell(cw, 18, lbl, border=1, align="C", fill=True)
    y += 18

    row_h = 20 if len(spec.rows) <= 18 else 18
    for r in spec.rows:
        peak = max(r.haz_1_bhn or 0, r.weld_bhn or 0, r.haz_2_bhn or 0)
        pdf.set_xy(36, y)
        pdf.set_font("Helvetica", "", 8)
        pdf.cell(36, row_h, r.item_number, border=1, align="C")
        pdf.cell(100, row_h, r.drawing_number, border=1, align="C")
        pdf.set_font("Helvetica", "B", 8)
        pdf.cell(70, row_h, r.weld_id, border=1, align="C")
        pdf.set_font("Helvetica", "", 8)
        pdf.cell(62, row_h, str(r.haz_1_bhn), border=1, align="C")
        pdf.cell(62, row_h, str(r.weld_bhn), border=1, align="C")
        pdf.cell(62, row_h, str(r.haz_2_bhn), border=1, align="C")
        pdf.set_font("Helvetica", "B", 8)
        pdf.cell(48, row_h, str(peak), border=1, align="C")
        if r.pass_fail == "Fail":
            pdf.set_text_color(180, 24, 34)
        pdf.cell(100, row_h, "Accept" if r.pass_fail == "Pass" else "Reject", border=1, align="C")
        pdf.set_text_color(18, 22, 28)
        y += row_h

    # Sign-off block at bottom
    sy = 696
    pdf.rect(36, sy, 540, 56)
    pdf.set_font("Helvetica", "B", 8.5)
    pdf.set_xy(44, sy + 9)
    pdf.cell(280, 14, _safe(f"Inspector / Tech: {t['inspector_name']}  ({t['inspector_certification_number']})"))
    pdf.set_xy(340, sy + 9)
    pdf.cell(228, 14, _safe(f"Conclusion: {t['conclusion']}"), align="R")
    pdf.set_font("Helvetica", "", 8)
    pdf.set_xy(44, sy + 30)
    pdf.cell(520, 12, f"Report Date: {rep_disp}   |   3-point HAZ / Weld / HAZ impressions evaluated per {t['test_procedure_standard']}.")

    pdf.output(str(out_pdf))


def _render_ferrite_ft(spec: HtFtSpec, out_pdf: Path) -> None:
    """Dual-column side-by-side ITEM / WELD / READING (FN or %) / DWG ferrite report."""
    t = spec.truth
    rep_disp = _format_date(date.fromisoformat(t["report_date"]), spec.date_style)

    pdf = FPDF(unit="pt", format="letter")
    pdf.set_auto_page_break(False)
    pdf.add_page()
    pdf.set_text_color(18, 22, 28)
    pdf.set_draw_color(45, 52, 62)

    pdf.set_font("Helvetica", "B", 13.5)
    pdf.set_xy(36, 22)
    pdf.cell(350, 16, "FERRITE NUMBER (FT) EXAMINATION REPORT")
    pdf.set_font("Helvetica", "B", 9.5)
    pdf.set_xy(390, 22)
    pdf.cell(186, 12, _safe(spec.nde_company), align="R")
    pdf.set_font("Helvetica", "", 8)
    pdf.set_xy(390, 35)
    pdf.cell(186, 11, _safe(spec.nde_city), align="R")

    y = 50
    meta = [
        ("CLIENT", t["client_name"], "REPORT NO.", t["report_number"], "DATE", rep_disp),
        ("PROJECT", t["project_name"], "LOCATION", t["location"], "ALLOY / FILLER", spec.material_spec),
        ("FERITSCOPE", t["instrument_model_serial"], "CAL CERT #", t["calibration_cert_number"], "CAL DUE", spec.cal_due_display),
        ("PROCEDURE", t["test_procedure_standard"], "SPEC RANGE", t["acceptance_criteria"], "CONCLUSION", t["conclusion"]),
    ]
    for l1, v1, l2, v2, l3, v3 in meta:
        rx = 36
        for lbl, val, cw in ((l1, v1, 210), (l2, v2, 195), (l3, v3, 135)):
            pdf.rect(rx, y, cw, 22)
            pdf.set_font("Helvetica", "B", 6.5)
            pdf.set_xy(rx + 3, y + 2)
            pdf.cell(cw - 6, 8, lbl)
            pdf.set_font("Helvetica", "", 7.5)
            pdf.set_xy(rx + 3, y + 10)
            pdf.cell(cw - 6, 10, _safe(val))
            rx += cw
        y += 22

    pdf.set_xy(36, y)
    pdf.set_font("Helvetica", "", 7.8)
    pdf.cell(540, 15, _safe(f" Calibration Standards Check: {spec.ref_check_note}   |   Acceptable Ferrite Range: {spec.ferrite_range_str}"), border=1)
    y += 24

    # Dual-column side-by-side table: Left half (x=36, w=266), gap=8, Right half (x=310, w=266)
    # Each half: ITEM(32) | WELD(56) | READING(58) | DWG(78) | P/F(42) = 266
    half_cols = [("ITEM", 32), ("WELD", 56), ("READING", 58), ("DWG", 78), ("P/F", 42)]
    half = (len(spec.rows) + 1) // 2
    left_rows = spec.rows[:half]
    right_rows = spec.rows[half:]

    for start_x, subset in ((36, left_rows), (310, right_rows)):
        hy = y
        pdf.set_fill_color(230, 236, 244)
        pdf.set_font("Helvetica", "B", 7.5)
        pdf.set_xy(start_x, hy)
        for lbl, cw in half_cols:
            pdf.cell(cw, 18, lbl, border=1, align="C", fill=True)
        hy += 18

        for idx in range(half):
            pdf.set_xy(start_x, hy)
            if idx < len(subset):
                r = subset[idx]
                pdf.set_font("Helvetica", "", 7.8)
                pdf.cell(32, 22, r.item_number, border=1, align="C")
                pdf.set_font("Helvetica", "B", 7.8)
                pdf.cell(56, 22, r.weld_id, border=1, align="C")
                pdf.set_font("Helvetica", "", 7.8)
                pdf.cell(58, 22, r.reading_summary, border=1, align="C")
                pdf.set_font("Helvetica", "", 7.2)
                pdf.cell(78, 22, r.drawing_number, border=1, align="C")
                if r.pass_fail == "Fail":
                    pdf.set_text_color(180, 24, 34)
                    pdf.set_font("Helvetica", "B", 7.8)
                pdf.cell(42, 22, "ACC" if r.pass_fail == "Pass" else "REJ", border=1, align="C")
                pdf.set_text_color(18, 22, 28)
            else:
                for _lbl, cw in half_cols:
                    pdf.cell(cw, 22, "", border=1)
            hy += 22

    # Sign-off block
    sy = 696
    pdf.rect(36, sy, 540, 56)
    pdf.set_font("Helvetica", "B", 8.5)
    pdf.set_xy(44, sy + 9)
    pdf.cell(280, 14, _safe(f"Inspector / Tech: {t['inspector_name']}  ({t['inspector_certification_number']})"))
    pdf.set_xy(340, sy + 9)
    pdf.cell(228, 14, _safe(f"Conclusion: {t['conclusion']}"), align="R")
    pdf.set_font("Helvetica", "", 8)
    pdf.set_xy(44, sy + 30)
    pdf.cell(520, 12, f"Report Date: {rep_disp}   |   Minimum 3 readings averaged per weld cap; ACC = Within {spec.ferrite_range_str}.")

    pdf.output(str(out_pdf))


RENDERERS = {
    "brinell_ht": _render_brinell_ht,
    "ferrite_ft": _render_ferrite_ft,
}


def render_hardness_ferrite_pdf(record: HtFtSpec, pdf_path: Path | str) -> Path:
    """Render a synthesized HT or FT record to a clean vector PDF."""
    out_path = Path(pdf_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    RENDERERS[record.template](record, out_path)
    return out_path


def generate_hardness_ferrite_document(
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

    spec = synthesize_hardness_ferrite(seed, template=template, num_items=num_items)
    safe_seed = "".join(c if c.isalnum() or c in "-_" else "_" for c in seed)
    clean_pdf = out_root / f"{safe_seed}_L0_clean.pdf"
    render_hardness_ferrite_pdf(spec, clean_pdf)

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
        "schema_id": "weldpoint.hardness_ferrite.v1",
        "track": "ht-ft-extract",
        "seed": seed,
        "template": spec.template,
        "test_type": spec.truth["test_type"],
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
    return generate_hardness_ferrite_document(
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
    p.add_argument("--seed", required=True, help="Deterministic seed (e.g. practice-ht-0001)")
    p.add_argument("--out-dir", type=Path, required=True, help="Output directory")
    p.add_argument("--level", default="0", help="0/digital-clean, 1/raster-clean, 2/scan-light, 3/scan-bad")
    p.add_argument("--template", default=None, choices=TEMPLATES)
    p.add_argument("--num-items", type=int, default=None, help="Override measurement row count")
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
    meta = generate_hardness_ferrite_document(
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
