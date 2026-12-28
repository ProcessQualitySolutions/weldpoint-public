"""Seed-derived synthetic Post-Weld Heat Treatment (PWHT) packet generator (PWHT-Extract).

Generates deterministic, physically realistic PWHT certificates + plotted
time-vs-temperature strip charts matching ``generators/schemas/pwht.schema.json``
across 2 layouts (2-page landscape strip chart + portrait cert, and 1-page
combined cert with embedded thermal plot) and all 4 output quality levels.

Usage:
    python -m generators.pwht --seed practice-pwht-0001 --level scan-bad --out-dir tmp/pwht_demo
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import date, datetime, timedelta
import hashlib
import json
from pathlib import Path
import random
from typing import Any

from fpdf import FPDF

from generators.degrade import LEVEL_NAMES, add_empirical_degrade_cli_args, degrade_pdf, parse_level

TEMPLATES = ("strip_chart_packet", "heat_treat_cert_with_plot")

PWHT_VENDORS = [
    ("Thermal Stress Relief Services LLC", "Pasadena, TX"),
    ("Midwest Heat Treating Co.", "Toledo, OH"),
    ("Red River Thermal Engineering Inc.", "Baton Rouge, LA"),
    ("Keystone PWHT & Stress Relief Corp.", "Pittsburgh, PA"),
]

CLIENTS = [
    ("Heartland Refining Co.", "Sulfur Block Piping Revamp", "Lima, OH"),
    ("Bayou Process Energy LLC", "Hydrocracker Feed Header", "Lake Charles, LA"),
    ("Cascade Power Partners", "Main Steam Line Replacement", "Tacoma, WA"),
    ("Gulfstream Chemical Corp.", "Reformer Outlet Tie-Ins", "Freeport, TX"),
]

TECHNICIANS = ["Jesse Morales", "Adam Kowalski", "Devon Brooks", "Maria Delgado", "Curtis O'Neil"]
INSPECTORS = ["Rachel Whitaker", "William Cho", "Sandra Holloway", "Kenneth Alvarez"]

CYCLES = [
    # (soak_temp, units, duration_str, soak_hrs, heat_rate, cool_rate, code, criteria, mat)
    (1150, "Fahrenheit", "2 hours", 2.0, "300 °F/hr", "300 °F/hr", "ASME B31.3", "ASME B31.3 Table 331.1.1 (P-1)", "Carbon Steel (P-1)"),
    (1350, "Fahrenheit", "2 hours", 2.0, "250 °F/hr", "250 °F/hr", "ASME B31.1", "ASME B31.1 Table 132 (P-4 / 1.25Cr)", "1.25Cr-0.5Mo (P11)"),
    (1375, "Fahrenheit", "3 hours", 3.0, "200 °F/hr", "200 °F/hr", "ASME Section VIII Div. 1", "ASME Sec. VIII UCS-56 (P-5A / 2.25Cr)", "2.25Cr-1Mo (P22)"),
    (620, "Celsius", "120 minutes", 2.0, "150 °C/hr", "150 °C/hr", "ASME B31.3", "ASME B31.3 Table 331.1.1 (Metric)", "Carbon Steel (P-1)"),
]

REMARKS_POOL = [
    "All thermocouples remained within +/-25 deg tolerance band throughout soak period.",
    "Furnace cycle completed per approved procedure; chart and calibration certs verified.",
    "Electric resistance pad heaters insulated with ceramic fiber blankets; zero excursions.",
]


def _rng_for_seed(seed: str) -> random.Random:
    digest = hashlib.sha256(f"weldpoint.pwht.v1|{seed}".encode("utf-8")).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))


def _safe(text: str) -> str:
    return text.replace("\u2014", "-").replace("\u2013", "-").replace("\u00b0", " deg ")


TC_COLORS = [
    (182, 34, 46),   # #10 Crimson
    (28, 78, 178),   # #11 Cobalt Blue
    (26, 134, 62),   # #12 Forest Green
    (212, 108, 18),  # #13 Burnt Orange
    (124, 42, 156),  # #14 Deep Violet
    (18, 136, 148),  # #15 Teal
    (184, 38, 118),  # #16 Magenta
    (118, 74, 34),   # #17 Dark Brown
]


@dataclass
class TcChannel:
    channel_id: str
    weld_id: str
    rgb: tuple[int, int, int]
    temp_offset: float
    spike_u: float | None
    spike_delta: float


def _build_tc_channels(seed: str, weld_numbers: list[str], units: str) -> list[TcChannel]:
    """Deterministically generate 4-8 multi-color thermocouple channels (#10..#17) with occasional spikes."""
    rng = _rng_for_seed(f"{seed}|tc_channels")
    n_tc = rng.randint(4, 8)
    max_off = 18.0 if units == "Fahrenheit" else 10.0
    spike_mag_lo, spike_mag_hi = (110.0, 230.0) if units == "Fahrenheit" else (60.0, 130.0)
    spike_indices = set(rng.sample(range(n_tc), k=rng.choice([1, 2])))
    channels: list[TcChannel] = []
    for idx in range(n_tc):
        ch_id = f"#{10 + idx}"
        weld_id = weld_numbers[idx % len(weld_numbers)]
        rgb = TC_COLORS[idx % len(TC_COLORS)]
        offset = round(rng.uniform(-max_off, max_off), 1)
        if idx in spike_indices:
            spike_u = round(rng.uniform(0.18, 0.84), 3)
            spike_delta = round(rng.choice([-1.0, 1.0]) * rng.uniform(spike_mag_lo, spike_mag_hi), 1)
        else:
            spike_u = None
            spike_delta = 0.0
        channels.append(TcChannel(ch_id, weld_id, rgb, offset, spike_u, spike_delta))
    return channels


def _draw_thermal_plot(
    pdf: FPDF,
    x: float,
    y: float,
    w: float,
    h: float,
    curve: list[dict[str, Any]],
    units: str,
    soak_temp: int,
    *,
    tc_channels: list[TcChannel] | None = None,
    legend_x: float | None = None,
    legend_w: float = 82.0,
    seed_str: str = "pwht",
) -> None:
    """Draw a vector time-vs-temperature strip chart with 4-8 multi-color TC traces & left-margin legend."""
    max_y = 2000 if units == "Fahrenheit" else 1000
    step_y = 200 if units == "Fahrenheit" else 100

    # Left-margin TC legend (if provided)
    if tc_channels and legend_x is not None:
        leg_h = min(h, 20.0 + len(tc_channels) * 14.5 + 8.0)
        pdf.set_draw_color(120, 128, 140)
        pdf.set_fill_color(250, 251, 253)
        pdf.set_line_width(0.6)
        pdf.rect(legend_x, y, legend_w, leg_h, style="DF")
        pdf.set_font("Helvetica", "B", 6.8)
        pdf.set_text_color(30, 36, 46)
        pdf.set_xy(legend_x + 3, y + 4)
        pdf.cell(legend_w - 6, 10, "TC CHANNELS", align="C")
        ly = y + 17.5
        for ch in tc_channels:
            pdf.set_draw_color(*ch.rgb)
            pdf.set_line_width(1.6)
            pdf.line(legend_x + 5, ly + 4, legend_x + 17, ly + 4)
            pdf.set_font("Helvetica", "", 6.6)
            pdf.set_text_color(28, 34, 44)
            pdf.set_xy(legend_x + 20, ly)
            pdf.cell(legend_w - 23, 9, _safe(f"{ch.channel_id} {ch.weld_id}"))
            ly += 14.5

    # Chart frame & subtle grid
    pdf.set_draw_color(210, 216, 224)
    pdf.set_line_width(0.4)
    for temp in range(0, max_y + 1, step_y):
        py = y + h - (temp / max_y) * h
        pdf.line(x, py, x + w, py)
        pdf.set_font("Helvetica", "", 7)
        pdf.set_text_color(70, 76, 86)
        pdf.set_xy(x - 34, py - 4)
        pdf.cell(30, 8, f"{temp:,}", align="R")

    n = len(curve)
    for idx, pt in enumerate(curve):
        px = x + (idx / max(1, n - 1)) * w
        pdf.line(px, y, px, y + h)
        pdf.set_font("Helvetica", "", 7)
        pdf.set_text_color(70, 76, 86)
        pdf.set_xy(px - 22, y + h + 3)
        pdf.cell(44, 9, pt["time"], align="C")

    # Axes
    pdf.set_draw_color(40, 46, 56)
    pdf.set_line_width(0.8)
    pdf.line(x, y, x, y + h)
    pdf.line(x, y + h, x + w, y + h)

    # Helper to interpolate base curve temperature at u in [0, 1]
    def _interp_base(u: float) -> float:
        pos = u * (n - 1)
        i0 = min(n - 2, max(0, int(pos)))
        frac = pos - i0
        t0_v = float(curve[i0]["temperature"])
        t1_v = float(curve[i0 + 1]["temperature"])
        return t0_v + (t1_v - t0_v) * frac

    # Multi-color overlapping thermocouple traces (#10..#17) with occasional sharp TC noise spikes
    channels = tc_channels or [TcChannel("#10", "", (182, 42, 54), 0.0, None, 0.0)]
    jitter_amp = 4.5 if units == "Fahrenheit" else 2.5
    n_samples = 72
    for ch_idx, ch in enumerate(channels):
        crng = _rng_for_seed(f"{seed_str}|trace|{ch.channel_id}")
        pdf.set_draw_color(*ch.rgb)
        pdf.set_line_width(1.15 if ch_idx > 0 else 1.45)
        pts: list[tuple[float, float]] = []
        for s in range(n_samples + 1):
            u = s / float(n_samples)
            base_t = _interp_base(u)
            # Ramp/soak envelope so endpoints start near ambient
            env = min(1.0, u * 4.0) * min(1.0, (1.0 - u) * 5.0 + 0.35)
            temp_v = base_t + ch.temp_offset * env + crng.uniform(-jitter_amp, jitter_amp)
            if ch.spike_u is not None and abs(u - ch.spike_u) < (0.8 / n_samples):
                temp_v += ch.spike_delta
            temp_v = max(0.0, min(float(max_y), temp_v))
            pts.append((x + u * w, y + h - (temp_v / max_y) * h))
        for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
            pdf.line(x1, y1, x2, y2)

    # Mark nominal checkpoint dots on primary trace
    pdf.set_fill_color(182, 34, 46)
    for i, pt in enumerate(curve):
        cx = x + (i / max(1, n - 1)) * w
        cy = y + h - (pt["temperature"] / max_y) * h
        pdf.ellipse(cx - 2, cy - 2, 4, 4, style="F")

    # Prominent red soak callout box (like real PWHT strip charts!)
    pdf.set_line_width(0.9)
    pdf.set_draw_color(182, 42, 54)
    pdf.set_fill_color(255, 255, 255)
    pdf.rect(x + 12, y + 10, 108, 24, style="DF")
    pdf.set_text_color(182, 42, 54)
    pdf.set_font("Helvetica", "B", 10.5)
    u_short = "DEG F" if units == "Fahrenheit" else "DEG C"
    pdf.set_xy(x + 14, y + 15)
    pdf.cell(104, 14, f"{soak_temp} {u_short}", align="C")

    pdf.set_text_color(20, 24, 30)
    pdf.set_draw_color(40, 46, 56)
    pdf.set_line_width(0.5)


@dataclass
class PwhtSpec:
    seed: str
    template: str
    vendor_name: str
    vendor_city: str
    material_desc: str
    line_iso: str
    chart_id: str
    tc_channels: list[TcChannel]
    truth: dict[str, Any]


def synthesize_pwht(seed: str, *, template: str | None = None) -> PwhtSpec:
    rng = _rng_for_seed(seed)
    chosen_template = template if template in TEMPLATES else rng.choice(TEMPLATES)
    if template is not None and template not in TEMPLATES:
        raise ValueError(f"Unknown template {template!r}; expected one of {TEMPLATES}")

    vendor_name, vendor_city = rng.choice(PWHT_VENDORS)
    client_name, project_name, location = rng.choice(CLIENTS)
    soak_temp, units, duration_str, soak_hrs, heat_rate, cool_rate, code, criteria, mat = rng.choice(CYCLES)

    rep_day = date(2024, 2, 10) + timedelta(days=rng.randint(0, 920))
    rep_num = f"PWHT-{rep_day.strftime('%y')}-{rng.randint(1000, 9999)}"
    chart_id = f"{rng.randint(300000, 399999)}"
    line_iso = f"{rng.randint(2, 12):02d}-PS-{rng.randint(100, 999)} Sht {rng.randint(1, 4)}"

    base_w = rng.randint(100, 9500)
    prefix = rng.choice(["B", "W", "FW-"])
    n_welds = rng.randint(3, 6)
    weld_nums = [f"{prefix}{base_w + i}" for i in range(n_welds)]

    # Build physically realistic 7-point thermal curve
    start_hr = rng.randint(6, 10)
    t0 = datetime(rep_day.year, rep_day.month, rep_day.day, start_hr, 0)
    base_temp = 100 if units == "Fahrenheit" else 40
    ctrl_temp = 600 if units == "Fahrenheit" else 315
    mid_ramp = int((ctrl_temp + soak_temp) / 2)

    curve = [
        {"time": (t0 + timedelta(hours=0)).strftime("%H:%M"), "temperature": base_temp},
        {"time": (t0 + timedelta(hours=1)).strftime("%H:%M"), "temperature": ctrl_temp},
        {"time": (t0 + timedelta(hours=2)).strftime("%H:%M"), "temperature": mid_ramp},
        {"time": (t0 + timedelta(hours=3)).strftime("%H:%M"), "temperature": soak_temp},
        {"time": (t0 + timedelta(hours=3 + soak_hrs)).strftime("%H:%M"), "temperature": soak_temp},
        {"time": (t0 + timedelta(hours=4 + soak_hrs)).strftime("%H:%M"), "temperature": mid_ramp},
        {"time": (t0 + timedelta(hours=5 + soak_hrs)).strftime("%H:%M"), "temperature": ctrl_temp},
    ]

    cal_d1 = rep_day - timedelta(days=rng.randint(20, 180))
    cal_d2 = rep_day - timedelta(days=rng.randint(15, 160))
    equipment = [
        {
            "type": rng.choice(["Electric Resistance Console", "Shop Stress-Relief Furnace", "Induction Heater"]),
            "equipment_id": f"HT-{rng.randint(100, 999)}",
            "calibration_date": cal_d1.isoformat(),
            "calibration_status": "Valid",
        },
        {
            "type": "Multi-Channel Strip Chart Recorder",
            "equipment_id": f"REC-{rng.randint(1000, 9999)}",
            "calibration_date": cal_d2.isoformat(),
            "calibration_status": "Valid",
        },
    ]

    truth = {
        "report_number": rep_num,
        "report_date": rep_day.isoformat(),
        "project_name": project_name,
        "client_name": client_name,
        "weld_numbers": weld_nums,
        "governing_code": code,
        "acceptance_criteria": criteria,
        "heat_treat_parameters": {
            "temperature": soak_temp,
            "temperature_units": units,
            "duration": duration_str,
            "temperature_curve": curve,
            "heating_rate": heat_rate,
            "cooling_rate": cool_rate,
        },
        "equipment": equipment,
        "personnel": {
            "technician_name": rng.choice(TECHNICIANS),
            "inspector_name": rng.choice(INSPECTORS),
        },
        "location": location,
        "remarks": rng.choice(REMARKS_POOL),
    }

    return PwhtSpec(
        seed=seed,
        template=chosen_template,
        vendor_name=vendor_name,
        vendor_city=vendor_city,
        material_desc=mat,
        line_iso=line_iso,
        chart_id=chart_id,
        tc_channels=_build_tc_channels(seed, weld_nums, units),
        truth=truth,
    )


def _render_strip_chart_packet(spec: PwhtSpec, out_pdf: Path) -> None:
    """2-page packet: Page 1 landscape thermal strip chart + Page 2 portrait PWHT cert & equipment log."""
    t = spec.truth
    ht = t["heat_treat_parameters"]

    pdf = FPDF(unit="pt")
    pdf.set_auto_page_break(False)

    # --- PAGE 1: LANDSCAPE THERMAL STRIP CHART ---
    pdf.add_page(orientation="L", format="letter")
    pdf.set_text_color(20, 24, 30)
    pdf.set_draw_color(60, 66, 76)

    pdf.set_font("Helvetica", "B", 11.5)
    pdf.set_xy(32, 22)
    pdf.cell(275, 16, _safe(spec.vendor_name.upper()))
    pdf.set_font("Helvetica", "", 8.5)
    pdf.set_xy(32, 40)
    pdf.cell(275, 12, f"PWHT THERMAL STRIP CHART  |  Chart ID: {spec.chart_id}")

    pdf.set_xy(315, 22)
    pdf.cell(225, 12, _safe(f"Report #: {t['report_number']}   Date: {t['report_date']}"))
    pdf.set_xy(545, 22)
    pdf.cell(215, 12, _safe(f"Material: {spec.material_desc}"), align="R")
    pdf.set_xy(315, 36)
    pdf.cell(445, 12, _safe(f"Line/ISO: {spec.line_iso}   |   Welds: {', '.join(t['weld_numbers'])}"))
    pdf.set_xy(315, 50)
    pdf.cell(445, 12, _safe(f"Client: {t['client_name']}   |   Project: {t['project_name']}   |   Location: {t['location']}"))
    pdf.line(32, 68, 760, 68)

    _draw_thermal_plot(
        pdf, 152, 84, 600, 424,
        ht["temperature_curve"], ht["temperature_units"], ht["temperature"],
        tc_channels=spec.tc_channels,
        legend_x=28,
        legend_w=86,
        seed_str=spec.seed,
    )

    # Notes box on strip chart with comma-separated multi-weld list
    pdf.rect(28, 530, 728, 52)
    pdf.set_font("Helvetica", "B", 7.8)
    pdf.set_xy(34, 534)
    pdf.cell(
        716, 12,
        _safe(
            f"CHART NOTES & TREATED WELDS ({len(spec.tc_channels)} TCs: "
            f"{spec.tc_channels[0].channel_id}..{spec.tc_channels[-1].channel_id}): "
            f"{', '.join(t['weld_numbers'])}"
        ),
    )
    pdf.set_font("Helvetica", "", 7.8)
    pdf.set_xy(34, 548)
    pdf.cell(
        716, 12,
        _safe(
            f"Soak: {ht['temperature']} {ht['temperature_units']} for {ht['duration']}  |  "
            f"Heat Rate: {ht['heating_rate']}  |  Cool Rate: {ht['cooling_rate']}  |  Page 1 of 2"
        ),
    )
    pdf.set_xy(34, 562)
    pdf.cell(716, 12, _safe(f"Remarks: {t['remarks']}"))

    # --- PAGE 2: PORTRAIT PWHT CERTIFICATE & EQUIPMENT LOG ---
    pdf.add_page(orientation="P", format="letter")
    pdf.set_text_color(20, 24, 30)
    pdf.set_draw_color(50, 56, 66)

    pdf.set_font("Helvetica", "B", 14)
    pdf.set_xy(38, 30)
    pdf.cell(536, 18, "POST-WELD HEAT TREATMENT (PWHT) REPORT", align="C")
    pdf.set_font("Helvetica", "", 9)
    pdf.set_xy(38, 50)
    pdf.cell(536, 13, _safe(f"{spec.vendor_name} - {spec.vendor_city}  |  Page 2 of 2"), align="C")

    y = 74
    meta = [
        ("Report Number", t["report_number"], "Report Date", t["report_date"]),
        ("Client Name", t["client_name"], "Project Name", t["project_name"]),
        ("Location", t["location"], "Governing Code", t["governing_code"]),
        ("Acceptance Criteria", t["acceptance_criteria"], "Chart ID", spec.chart_id),
    ]
    for l1, v1, l2, v2 in meta:
        pdf.set_xy(38, y)
        pdf.set_fill_color(242, 245, 249)
        pdf.set_font("Helvetica", "B", 8)
        pdf.cell(96, 20, f" {l1}", border=1, fill=True)
        pdf.set_font("Helvetica", "", 8.5)
        pdf.cell(172, 20, _safe(f" {v1}"), border=1)
        pdf.set_font("Helvetica", "B", 8)
        pdf.cell(96, 20, f" {l2}", border=1, fill=True)
        pdf.set_font("Helvetica", "", 8.5)
        pdf.cell(172, 20, _safe(f" {v2}"), border=1)
        y += 20

    y += 12
    pdf.set_font("Helvetica", "B", 9.5)
    pdf.set_xy(38, y)
    pdf.cell(536, 14, _safe(f"TREATED WELDS: {', '.join(t['weld_numbers'])}"))

    y += 22
    pdf.set_font("Helvetica", "B", 9.5)
    pdf.set_xy(38, y)
    pdf.cell(536, 14, "HEAT TREAT PARAMETERS & TEMPERATURE CURVE LOG")
    y += 16
    pdf.set_xy(38, y)
    pdf.set_font("Helvetica", "", 8.5)
    pdf.cell(
        536, 20,
        _safe(
            f" Soak Temp: {ht['temperature']} {ht['temperature_units']}   |   Duration: {ht['duration']}   |   "
            f"Heating Rate: {ht['heating_rate']}   |   Cooling Rate: {ht['cooling_rate']}"
        ),
        border=1,
    )
    y += 24
    pdf.set_xy(38, y)
    pdf.set_fill_color(235, 239, 246)
    pdf.set_font("Helvetica", "B", 8)
    pdf.cell(120, 16, "Time", border=1, align="C", fill=True)
    pdf.cell(140, 16, _safe(f"Temperature ({ht['temperature_units']})"), border=1, align="C", fill=True)
    y += 16
    pdf.set_font("Helvetica", "", 8.5)
    for pt in ht["temperature_curve"]:
        pdf.set_xy(38, y)
        pdf.cell(120, 15, pt["time"], border=1, align="C")
        pdf.cell(140, 15, str(pt["temperature"]), border=1, align="C")
        y += 15

    # Equipment table
    y += 18
    pdf.set_font("Helvetica", "B", 9.5)
    pdf.set_xy(38, y)
    pdf.cell(536, 14, "EQUIPMENT & CALIBRATION VERIFICATION")
    y += 16
    pdf.set_xy(38, y)
    pdf.set_font("Helvetica", "B", 8)
    for lbl, cw in (("Equipment Type", 216), ("Equipment ID", 100), ("Calibration Date", 110), ("Status", 110)):
        pdf.cell(cw, 17, lbl, border=1, align="C", fill=True)
    y += 17
    pdf.set_font("Helvetica", "", 8.5)
    for eq in t["equipment"]:
        pdf.set_xy(38, y)
        pdf.cell(216, 17, _safe(f" {eq['type']}"), border=1)
        pdf.cell(100, 17, eq["equipment_id"], border=1, align="C")
        pdf.cell(110, 17, eq["calibration_date"], border=1, align="C")
        pdf.cell(110, 17, eq["calibration_status"], border=1, align="C")
        y += 17

    y += 16
    pdf.rect(38, y, 536, 56)
    pdf.set_font("Helvetica", "B", 8)
    pdf.set_xy(44, y + 4)
    pdf.cell(524, 12, _safe(f"NOTES / REMARKS (WELDS: {', '.join(t['weld_numbers'])}):"))
    pdf.set_font("Helvetica", "", 8.3)
    pdf.set_xy(44, y + 18)
    pdf.multi_cell(
        524, 12.5,
        _safe(f"{t['remarks']}  TC Channels: {', '.join(ch.channel_id for ch in spec.tc_channels)}."),
    )

    y = 695
    pdf.line(38, y, 270, y)
    pdf.line(330, y, 574, y)
    pdf.set_font("Helvetica", "B", 9)
    pdf.set_xy(38, y + 6)
    pdf.cell(232, 13, _safe(f"PWHT Technician: {t['personnel']['technician_name']}"))
    pdf.set_xy(330, y + 6)
    pdf.cell(244, 13, _safe(f"QC Inspector: {t['personnel']['inspector_name']}"))

    pdf.output(str(out_pdf))


def _render_heat_treat_cert_with_plot(spec: PwhtSpec, out_pdf: Path) -> None:
    """Single-page portrait PWHT certificate with embedded thermal plot."""
    t = spec.truth
    ht = t["heat_treat_parameters"]

    pdf = FPDF(unit="pt", format="letter")
    pdf.set_auto_page_break(False)
    pdf.add_page()
    pdf.set_text_color(20, 24, 30)
    pdf.set_draw_color(50, 56, 66)

    pdf.set_font("Helvetica", "B", 14)
    pdf.set_xy(36, 26)
    pdf.cell(350, 18, "POST-WELD HEAT TREATMENT CERTIFICATE")
    pdf.set_font("Helvetica", "", 8.5)
    pdf.set_xy(386, 28)
    pdf.cell(190, 14, _safe(f"{spec.vendor_name}"), align="R")

    y = 52
    rows = [
        ("Report #", t["report_number"], "Date", t["report_date"]),
        ("Client", t["client_name"], "Project", t["project_name"]),
        ("Location", t["location"], "Governing Code", t["governing_code"]),
        ("Acceptance", t["acceptance_criteria"], "Welds Treated", ", ".join(t["weld_numbers"])),
    ]
    for l1, v1, l2, v2 in rows:
        pdf.set_xy(36, y)
        pdf.set_font("Helvetica", "B", 7.5)
        pdf.cell(72, 18, f" {l1}:", border=1)
        pdf.set_font("Helvetica", "", 8)
        pdf.cell(198, 18, _safe(f" {v1}"), border=1)
        pdf.set_font("Helvetica", "B", 7.5)
        pdf.cell(76, 18, f" {l2}:", border=1)
        pdf.set_font("Helvetica", "", 8)
        pdf.cell(194, 18, _safe(f" {v2}"), border=1)
        y += 18

    y += 10
    pdf.set_xy(36, y)
    pdf.set_fill_color(240, 244, 250)
    pdf.set_font("Helvetica", "B", 8)
    pdf.cell(
        540, 20,
        _safe(
            f" TARGET SOAK: {ht['temperature']} {ht['temperature_units']}   |   DURATION: {ht['duration']}   |   "
            f"HEAT: {ht['heating_rate']}   |   COOL: {ht['cooling_rate']}"
        ),
        border=1, fill=True,
    )

    # Embedded thermal plot with left-margin TC legend
    _draw_thermal_plot(
        pdf, 148, y + 30, 424, 214,
        ht["temperature_curve"], ht["temperature_units"], ht["temperature"],
        tc_channels=spec.tc_channels,
        legend_x=36,
        legend_w=76,
        seed_str=spec.seed,
    )

    # Compact time/temp log row
    y_log = y + 266
    pdf.set_font("Helvetica", "B", 7.5)
    pdf.set_xy(36, y_log)
    pdf.cell(540, 12, "RECORDED CYCLE POINTS:")
    y_log += 13
    pdf.set_font("Helvetica", "", 7.8)
    pdf.set_xy(36, y_log)
    pts_str = "   |   ".join(f"{p['time']}: {p['temperature']}" for p in ht["temperature_curve"])
    pdf.cell(540, 16, pts_str, border=1, align="C")

    # Equipment table
    y_eq = y_log + 22
    pdf.set_xy(36, y_eq)
    pdf.set_fill_color(235, 239, 246)
    pdf.set_font("Helvetica", "B", 8)
    for lbl, cw in (("Equipment Type", 220), ("Equipment ID", 100), ("Calibration Date", 110), ("Cal Status", 110)):
        pdf.cell(cw, 16, lbl, border=1, align="C", fill=True)
    y_eq += 16
    pdf.set_font("Helvetica", "", 8)
    for eq in t["equipment"]:
        pdf.set_xy(36, y_eq)
        pdf.cell(220, 16, _safe(f" {eq['type']}"), border=1)
        pdf.cell(100, 16, eq["equipment_id"], border=1, align="C")
        pdf.cell(110, 16, eq["calibration_date"], border=1, align="C")
        pdf.cell(110, 16, eq["calibration_status"], border=1, align="C")
        y_eq += 16

    y_rem = y_eq + 10
    pdf.rect(36, y_rem, 540, 46)
    pdf.set_font("Helvetica", "B", 7.8)
    pdf.set_xy(42, y_rem + 4)
    pdf.cell(528, 11, _safe(f"NOTES / TREATED WELDS: {', '.join(t['weld_numbers'])}"))
    pdf.set_font("Helvetica", "", 8)
    pdf.set_xy(42, y_rem + 17)
    pdf.multi_cell(
        528, 11.5,
        _safe(f"Remarks: {t['remarks']}  TCs: {', '.join(ch.channel_id for ch in spec.tc_channels)}."),
    )

    pdf.set_font("Helvetica", "B", 8.5)
    pdf.set_xy(36, 725)
    pdf.cell(260, 14, _safe(f"Technician: {t['personnel']['technician_name']}"))
    pdf.set_xy(316, 725)
    pdf.cell(260, 14, _safe(f"Inspector: {t['personnel']['inspector_name']}"), align="R")

    pdf.output(str(out_pdf))


RENDERERS = {
    "strip_chart_packet": _render_strip_chart_packet,
    "heat_treat_cert_with_plot": _render_heat_treat_cert_with_plot,
}


def generate_pwht_document(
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

    spec = synthesize_pwht(seed, template=template)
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
        "schema_id": "weldpoint.pwht.v1",
        "track": "pwht-extract",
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
    p.add_argument("--seed", required=True, help="Deterministic seed (e.g. practice-pwht-0001)")
    p.add_argument("--out-dir", type=Path, required=True)
    p.add_argument("--level", default="0")
    p.add_argument("--template", default=None, choices=TEMPLATES)
    p.add_argument("--no-png", action="store_true")
    add_empirical_degrade_cli_args(p)
    args = p.parse_args()
    meta = generate_pwht_document(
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
