"""SpoolLab v0.1 — Deterministic synthetic PCF piping spool generator, isometric renderer,
4-level scan degradation pipeline, and spec-compliant .zipmap v1.1 ground-truth packager.

100% synthetic: zero proprietary client names, line numbers, specs, or coordinates.
Every identifier, dimension, material, and scan artifact is procedurally derived from
a deterministic SHA-256 seed.

Archetypes
----------
1. ``simple_l_spool``        Flange -> pipe -> 90° elbow(s) -> pipe -> cap/flange (4–6 BW welds)
2. ``branch_olet_spool``     Header with 1–2 elbows + Weld-o-let (OW) branch takeoff (6–10 welds)
3. ``tee_manifold_spool``    Header with 3-weld TEE + branch leg + concentric reducer (9–14 welds)
4. ``socket_weld_smallbore`` Small-bore 0.75"–2" 3000# socket-weld (SW) spool (8–16 welds)
5. ``dense_process_spool``   Multi-elevation process spool with 4–6 elbows, tee, reducer, olet,
                             flanges, and shop/field/field_fit weld mix (14–24 welds)
6. ``zero_weld_bolted``      Threaded/bolted non-welded spool (0 welds — false-positive test)

Usage
-----
    python -m generators.spoollab --seed practice-spool-01 --level 2 --out-dir tmp/spool_demo
    python -m generators.spoollab --batch-practice --count 6 --out-dir tmp/practice_spools
"""
from __future__ import annotations

import argparse
import atexit
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import random
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from typing import Any

from generators.degrade import LEVEL_NAMES, degrade_pdf, parse_level, transform_point

Vec3 = tuple[float, float, float]

ARCHETYPES: tuple[str, ...] = (
    "simple_l_spool",
    "branch_olet_spool",
    "tee_manifold_spool",
    "socket_weld_smallbore",
    "dense_process_spool",
    "zero_weld_bolted",
)

V6_ARCHETYPES: tuple[str, ...] = (
    "sw_valve_loop_spool",
    "flanged_valve_and_inst_spool",
    "clean_elbow_chain_spool",
)

V7_ARCHETYPES: tuple[str, ...] = (
    "fitting_to_fitting_spool",
    "mixed_bw_sw_tap_spool",
)

V8_ARCHETYPES: tuple[str, ...] = (
    "random_topology_spool",
)

V9_ARCHETYPES: tuple[str, ...] = (
    "tight_cluster_flange_spool",
    "multi_olet_drain_vent_spool",
    "long_run_corner_cluster_spool",
    "hand_sketch_steel_spool",
)

ALL_ARCHETYPES: tuple[str, ...] = (
    ARCHETYPES + V6_ARCHETYPES + V7_ARCHETYPES + V8_ARCHETYPES + V9_ARCHETYPES
)

SW_STYLES: tuple[str, ...] = ("classic", "isogen_cup", "ticks", "dotless")

FONT_STYLES: tuple[str, ...] = ("helvetica", "shx_cad", "hand_draft", "condensed")

TIEIN_FLANGE_STYLES: tuple[str, ...] = ("default", "thin_bar_dotless", "mustang_bolted", "mustang_cone")

WELDED_SUPPORT_STYLES: tuple[str, ...] = ("none", "pipe_shoe", "welded_shoe", "trunnion")

BOLTED_SUPPORT_STYLES: tuple[str, ...] = ("none", "bolt_shoe", "ubolt", "clamp", "guide")

_DECOY_UNIT_PREFIXES: tuple[str, ...] = (
    "11", "14", "18", "21", "22", "24", "28", "31", "34", "36",
    "41", "42", "48", "52", "61", "64", "72", "81", "90",
)

_HAND_SKETCH_STEEL_SPECS: tuple[dict[str, str], ...] = (
    {
        "spec": "CS150",
        "schedule": "SCH40",
        "flange_rating": "150#",
        "pipe_mat": "A106-B",
        "fitting_mat": "A234-WPB",
        "forged_mat": "A105",
        "pipe_desc": "Pipe-A106-B-CS-SCH40",
    },
    {
        "spec": "CS150STD",
        "schedule": "STD",
        "flange_rating": "150#",
        "pipe_mat": "A106-B",
        "fitting_mat": "A234-WPB",
        "forged_mat": "A105",
        "pipe_desc": "Pipe-A106-B-CS-STD",
    },
    {
        "spec": "CS300",
        "schedule": "SCH80",
        "flange_rating": "300#",
        "pipe_mat": "A106-B",
        "fitting_mat": "A234-WPB",
        "forged_mat": "A105",
        "pipe_desc": "Pipe-A106-B-CS-SCH80",
    },
    {
        "spec": "SS150",
        "schedule": "SCH40S",
        "flange_rating": "150#",
        "pipe_mat": "A312-TP316L",
        "fitting_mat": "A403-WP316L",
        "forged_mat": "A182-F316L",
        "pipe_desc": "Pipe-A312-TP316L-SCH40S",
    },
    {
        "spec": "SS300",
        "schedule": "SCH80S",
        "flange_rating": "300#",
        "pipe_mat": "A312-TP304L",
        "fitting_mat": "A403-WP304L",
        "forged_mat": "A182-F304L",
        "pipe_desc": "Pipe-A312-TP304L-SCH80S",
    },
)

WELD_GAP_IN = 0.0625

_CARDINAL_DIRS: tuple[Vec3, ...] = (
    (1.0, 0.0, 0.0),
    (-1.0, 0.0, 0.0),
    (0.0, 1.0, 0.0),
    (0.0, -1.0, 0.0),
    (0.0, 0.0, 1.0),
    (0.0, 0.0, -1.0),
)

_COS30 = math.cos(math.radians(30.0))
_SIN30 = math.sin(math.radians(30.0))

_SYNTH_PROJECTS: tuple[str, ...] = (
    "SPOOLLAB-UNIT-01",
    "SYNTH-MOD-ALPHA",
    "DEMO-PLANT-NORTH",
    "BENCH-PROC-04",
    "MESA-UTIL-02",
    "VALLEY-STEAM-03",
    "HARBOR-COOL-05",
    "CANYON-SKID-07",
)

_SYNTH_SERVICES: tuple[tuple[str, str], ...] = (
    ("CW", "Cooling Water"),
    ("PS", "Process Steam"),
    ("CA", "Instrument Air"),
    ("CH", "Chilled Water"),
    ("NP", "Nitrogen Purge"),
    ("BD", "Blowdown"),
    ("FO", "Fuel Gas"),
    ("PW", "Process Water"),
)

_BW_SPECS: tuple[dict[str, str], ...] = (
    {
        "spec": "CS150",
        "schedule": "SCH40",
        "flange_rating": "150#",
        "pipe_mat": "A106-B",
        "fitting_mat": "A234-WPB",
        "forged_mat": "A105",
        "pipe_desc": "Pipe-A106-B-CS-SCH40",
    },
    {
        "spec": "CS300",
        "schedule": "SCH80",
        "flange_rating": "300#",
        "pipe_mat": "A106-B",
        "fitting_mat": "A234-WPB",
        "forged_mat": "A105",
        "pipe_desc": "Pipe-A106-B-CS-SCH80",
    },
    {
        "spec": "SS150",
        "schedule": "SCH40S",
        "flange_rating": "150#",
        "pipe_mat": "A312-TP316L",
        "fitting_mat": "A403-WP316L",
        "forged_mat": "A182-F316L",
        "pipe_desc": "Pipe-A312-TP316L-SCH40S",
    },
)

_SW_SPECS: tuple[dict[str, str], ...] = (
    {
        "spec": "CS600SW",
        "schedule": "SCH80",
        "fitting_rating": "3000#",
        "flange_rating": "300#",
        "pipe_mat": "A106-B",
        "forged_mat": "A105",
        "pipe_desc": "Pipe-A106-B-CS-SCH80",
    },
    {
        "spec": "SS600SW",
        "schedule": "SCH80S",
        "fitting_rating": "3000#",
        "flange_rating": "300#",
        "pipe_mat": "A312-TP316L",
        "forged_mat": "A182-F316L",
        "pipe_desc": "Pipe-A312-TP316L-SCH80S",
    },
)

_THD_SPECS: tuple[dict[str, str], ...] = (
    {
        "spec": "CS150THD",
        "schedule": "SCH80",
        "fitting_rating": "3000#",
        "flange_rating": "150#",
        "pipe_mat": "A53-B",
        "forged_mat": "A105",
        "pipe_desc": "Pipe-A53-B-CS-SCH80-TBE",
    },
    {
        "spec": "SS150THD",
        "schedule": "SCH80S",
        "fitting_rating": "3000#",
        "flange_rating": "150#",
        "pipe_mat": "A312-TP304L",
        "forged_mat": "A182-F304L",
        "pipe_desc": "Pipe-A312-TP304L-SCH80S-TBE",
    },
)

_EXTENDED_BW_SPECS: tuple[dict[str, str], ...] = _BW_SPECS + (
    {
        "spec": "CS150STD",
        "schedule": "STD",
        "flange_rating": "150#",
        "pipe_mat": "A106-B",
        "fitting_mat": "A234-WPB",
        "forged_mat": "A105",
        "pipe_desc": "Pipe-A106-B-CS-STD",
    },
    {
        "spec": "CS300XS",
        "schedule": "XS",
        "flange_rating": "300#",
        "pipe_mat": "A106-B",
        "fitting_mat": "A234-WPB",
        "forged_mat": "A105",
        "pipe_desc": "Pipe-A106-B-CS-XS",
    },
    {
        "spec": "CS600",
        "schedule": "SCH80",
        "flange_rating": "600#",
        "pipe_mat": "A106-B",
        "fitting_mat": "A234-WPB",
        "forged_mat": "A105",
        "pipe_desc": "Pipe-A106-B-CS-SCH80",
    },
    {
        "spec": "CS900",
        "schedule": "SCH160",
        "flange_rating": "900#",
        "pipe_mat": "A106-B",
        "fitting_mat": "A234-WPB",
        "forged_mat": "A105",
        "pipe_desc": "Pipe-A106-B-CS-SCH160",
    },
    {
        "spec": "SS150-10S",
        "schedule": "SCH10S",
        "flange_rating": "150#",
        "pipe_mat": "A312-TP304L",
        "fitting_mat": "A403-WP304L",
        "forged_mat": "A182-F304L",
        "pipe_desc": "Pipe-A312-TP304L-SCH10S",
    },
    {
        "spec": "SS150-5S",
        "schedule": "SCH5S",
        "flange_rating": "150#",
        "pipe_mat": "A312-TP316L",
        "fitting_mat": "A403-WP316L",
        "forged_mat": "A182-F316L",
        "pipe_desc": "Pipe-A312-TP316L-SCH5S",
    },
    {
        "spec": "SS300-80S",
        "schedule": "SCH80S",
        "flange_rating": "300#",
        "pipe_mat": "A312-TP316L",
        "fitting_mat": "A403-WP316L",
        "forged_mat": "A182-F316L",
        "pipe_desc": "Pipe-A312-TP316L-SCH80S",
    },
    {
        "spec": "CS600XXS",
        "schedule": "XXS",
        "flange_rating": "600#",
        "pipe_mat": "A106-B",
        "fitting_mat": "A234-WPB",
        "forged_mat": "A105",
        "pipe_desc": "Pipe-A106-B-CS-XXS",
    },
)

_EXTENDED_SW_SPECS: tuple[dict[str, str], ...] = _SW_SPECS + (
    {
        "spec": "CS300XS-SW",
        "schedule": "XS",
        "fitting_rating": "3000#",
        "flange_rating": "150#",
        "pipe_mat": "A106-B",
        "forged_mat": "A105",
        "pipe_desc": "Pipe-A106-B-CS-XS",
    },
    {
        "spec": "CS900SW",
        "schedule": "SCH160",
        "fitting_rating": "6000#",
        "flange_rating": "600#",
        "pipe_mat": "A106-B",
        "forged_mat": "A105",
        "pipe_desc": "Pipe-A106-B-CS-SCH160",
    },
)

# Authentic small-bore (<= 2") refinery socket-weld BOM pool (V6 realism).
SMALL_BORE_SW_SPECS: tuple[dict[str, str], ...] = (
    {
        "spec": "CS150XS-SW",
        "schedule": "XS",
        "fitting_rating": "3000#",
        "valve_rating": "800#",
        "flange_rating": "150#",
        "pipe_mat": "A106-B",
        "forged_mat": "A105",
        "pipe_desc": "PIPE XS SMLS ASTM A106-B",
        "ell_desc": "ELL 90 DEG 3000# SW STL A105",
        "tee_desc": "TEE 3000# SW A105",
        "flg_desc": "FLG SW 150# RF STL XS BORE A105",
        "valve_desc": "GATE VALVE SW 800#",
        "check_valve_desc": "CHECK VALVE SW 800#",
        "drain_valve_desc": "GATE VALVE SWxTHD 800#",
        "union_desc": "UNION SW 3000#",
        "coupling_desc": "COUPLING 3000# SW",
        "swage_desc": "SWAGE CONC XS",
        "sockolet_desc": "SOCKOLET 3000# A105",
        "cap_desc": "CAP 3000# SW A105",
        "plug_desc": "HEX PLUG 3000# THD A105",
    },
    {
        "spec": "A20-80S-SW",
        "schedule": "SCH80S",
        "fitting_rating": "3000#",
        "valve_rating": "800#",
        "flange_rating": "150#",
        "pipe_mat": "ALLOY-20",
        "forged_mat": "ALLOY-20",
        "pipe_desc": "PIPE SCH 80S SMLS ALLOY 20",
        "ell_desc": "ELL 90 DEG 3000# SW ALLOY 20",
        "tee_desc": "TEE 3000# SW ALLOY 20",
        "flg_desc": "FLG SW 150# RF ALLOY 20 SCH 80S",
        "valve_desc": "GATE VALVE SW 800#",
        "check_valve_desc": "CHECK VALVE SW 800#",
        "drain_valve_desc": "GATE VALVE SWxTHD 800#",
        "union_desc": "UNION SW 3000#",
        "coupling_desc": "COUPLING 3000# SW",
        "swage_desc": "SWAGE CONC SCH 80S",
        "sockolet_desc": "SOCKOLET 3000# ALLOY 20",
        "cap_desc": "CAP 3000# SW ALLOY 20",
        "plug_desc": "HEX PLUG 3000# THD ALLOY 20",
    },
    {
        "spec": "SS300-80S-SW",
        "schedule": "SCH80S",
        "fitting_rating": "3000#",
        "valve_rating": "800#",
        "flange_rating": "300#",
        "pipe_mat": "A312-TP316L",
        "forged_mat": "A182-F316L",
        "pipe_desc": "PIPE SCH 80S SMLS ASTM A312-TP316L",
        "ell_desc": "ELL 90 DEG 3000# SW SS 316L",
        "tee_desc": "TEE 3000# SW SS 316L",
        "flg_desc": "FLG SW 300# RF SS 316L SCH 80S",
        "valve_desc": "GATE VALVE SW 800#",
        "check_valve_desc": "CHECK VALVE SW 800#",
        "drain_valve_desc": "GATE VALVE SWxTHD 800#",
        "union_desc": "UNION SW 3000#",
        "coupling_desc": "COUPLING 3000# SW",
        "swage_desc": "SWAGE CONC SCH 80S",
        "sockolet_desc": "SOCKOLET 3000# SS 316L",
        "cap_desc": "CAP 3000# SW SS 316L",
        "plug_desc": "HEX PLUG 3000# THD SS 316L",
    },
    {
        "spec": "CS600-160-SW",
        "schedule": "SCH160",
        "fitting_rating": "6000#",
        "valve_rating": "800#",
        "flange_rating": "600#",
        "pipe_mat": "A106-B",
        "forged_mat": "A105",
        "pipe_desc": "PIPE SCH 160 SMLS ASTM A106-B",
        "ell_desc": "ELL 90 DEG 6000# SW STL A105",
        "tee_desc": "TEE 6000# SW A105",
        "flg_desc": "FLG SW 600# RF STL SCH 160 A105",
        "valve_desc": "GATE VALVE SW 800#",
        "check_valve_desc": "CHECK VALVE SW 800#",
        "drain_valve_desc": "GATE VALVE SWxTHD 800#",
        "union_desc": "UNION SW 6000#",
        "coupling_desc": "COUPLING 6000# SW",
        "swage_desc": "SWAGE CONC SCH 160",
        "sockolet_desc": "SOCKOLET 6000# A105",
        "cap_desc": "CAP 6000# SW A105",
        "plug_desc": "HEX PLUG 6000# THD A105",
    },
)

_HYGIENIC_BW_SPECS: tuple[dict[str, str], ...] = (
    {
        "spec": "SS-BPE-316L",
        "schedule": "SCH10S",
        "flange_rating": "150#",
        "pipe_mat": "A270-TP316L",
        "fitting_mat": "A403-WP316L",
        "forged_mat": "A182-F316L",
        "pipe_desc": "TUBE OD SMLS 316L HYGIENIC SCH10S",
    },
    {
        "spec": "SS150-10S-PROC",
        "schedule": "SCH10S",
        "flange_rating": "150#",
        "pipe_mat": "A312-TP316L",
        "fitting_mat": "A403-WP316L",
        "forged_mat": "A182-F316L",
        "pipe_desc": "PIPE SCH 10S SMLS ASTM A312-TP316L",
    },
)

# V8 procedural generator spec pools (BW steel/SS/alloy, SW small-bore, HDPE butt-fusion).
_V8_BW_BORES: tuple[float, ...] = (1.5, 2.0, 3.0, 4.0, 6.0, 8.0, 10.0, 12.0, 16.0, 20.0, 24.0, 30.0)
_V8_MIXED_MAIN_BORES: tuple[float, ...] = (2.0, 3.0, 4.0, 6.0, 8.0, 10.0, 12.0, 16.0, 20.0, 24.0)
_V8_SW_BORES: tuple[float, ...] = (0.5, 0.75, 1.0, 1.5, 2.0)
_V8_HDPE_BORES: tuple[float, ...] = (6.0, 8.0, 12.0, 16.0, 20.0, 24.0, 30.0, 36.0)

_V8_BW_SPECS: tuple[dict[str, str], ...] = (
    {
        "spec": "CS150-STD",
        "schedule": "STD",
        "flange_rating": "150#",
        "pipe_mat": "A106-B",
        "fitting_mat": "A234-WPB",
        "forged_mat": "A105",
        "pipe_desc": "Pipe-A106-B-CS-STD",
    },
    {
        "spec": "CS150-40",
        "schedule": "SCH40",
        "flange_rating": "150#",
        "pipe_mat": "A106-B",
        "fitting_mat": "A234-WPB",
        "forged_mat": "A105",
        "pipe_desc": "Pipe-A106-B-CS-SCH40",
    },
    {
        "spec": "CS300-40",
        "schedule": "SCH40",
        "flange_rating": "300#",
        "pipe_mat": "A53-B",
        "fitting_mat": "A234-WPB",
        "forged_mat": "A105",
        "pipe_desc": "Pipe-A53-B-CS-SCH40",
    },
    {
        "spec": "CS300-XS",
        "schedule": "XS",
        "flange_rating": "300#",
        "pipe_mat": "A106-B",
        "fitting_mat": "A234-WPB",
        "forged_mat": "A105",
        "pipe_desc": "Pipe-A106-B-CS-XS",
    },
    {
        "spec": "CS300-80",
        "schedule": "SCH80",
        "flange_rating": "300#",
        "pipe_mat": "A106-B",
        "fitting_mat": "A234-WPB",
        "forged_mat": "A105",
        "pipe_desc": "Pipe-A106-B-CS-SCH80",
    },
    {
        "spec": "CS600-80",
        "schedule": "SCH80",
        "flange_rating": "600#",
        "pipe_mat": "A106-B",
        "fitting_mat": "A234-WPB",
        "forged_mat": "A105",
        "pipe_desc": "Pipe-A106-B-CS-SCH80",
    },
    {
        "spec": "CS900-160",
        "schedule": "SCH160",
        "flange_rating": "900#",
        "pipe_mat": "A106-B",
        "fitting_mat": "A234-WPB",
        "forged_mat": "A105",
        "pipe_desc": "Pipe-A106-B-CS-SCH160",
    },
    {
        "spec": "CS600-XXS",
        "schedule": "XXS",
        "flange_rating": "600#",
        "pipe_mat": "A106-B",
        "fitting_mat": "A234-WPB",
        "forged_mat": "A105",
        "pipe_desc": "Pipe-A106-B-CS-XXS",
    },
    {
        "spec": "SS150-10S",
        "schedule": "SCH10S",
        "flange_rating": "150#",
        "pipe_mat": "A312-TP316L",
        "fitting_mat": "A403-WP316L",
        "forged_mat": "A182-F316L",
        "pipe_desc": "Pipe-A312-TP316L-SCH10S",
    },
    {
        "spec": "SS150-10S-304",
        "schedule": "SCH10S",
        "flange_rating": "150#",
        "pipe_mat": "A312-TP304L",
        "fitting_mat": "A403-WP304L",
        "forged_mat": "A182-F304L",
        "pipe_desc": "Pipe-A312-TP304L-SCH10S",
    },
    {
        "spec": "SS150-40S",
        "schedule": "SCH40S",
        "flange_rating": "150#",
        "pipe_mat": "A312-TP316L",
        "fitting_mat": "A403-WP316L",
        "forged_mat": "A182-F316L",
        "pipe_desc": "Pipe-A312-TP316L-SCH40S",
    },
    {
        "spec": "SS300-40S",
        "schedule": "SCH40S",
        "flange_rating": "300#",
        "pipe_mat": "A312-TP304L",
        "fitting_mat": "A403-WP304L",
        "forged_mat": "A182-F304L",
        "pipe_desc": "Pipe-A312-TP304L-SCH40S",
    },
    {
        "spec": "CR300-80",
        "schedule": "SCH80",
        "flange_rating": "300#",
        "pipe_mat": "A335-P11",
        "fitting_mat": "A234-WP11",
        "forged_mat": "A182-F11",
        "pipe_desc": "Pipe-A335-P11-SCH80",
    },
)

_V8_SW_SPECS: tuple[dict[str, str], ...] = SMALL_BORE_SW_SPECS + (
    {
        "spec": "CS300-80-SW",
        "schedule": "SCH80",
        "fitting_rating": "3000#",
        "valve_rating": "800#",
        "flange_rating": "300#",
        "pipe_mat": "A106-B",
        "forged_mat": "A105",
        "pipe_desc": "PIPE SCH 80 SMLS ASTM A106-B",
        "ell_desc": "ELL 90 DEG 3000# SW STL A105",
        "tee_desc": "TEE 3000# SW A105",
        "flg_desc": "FLG SW 300# RF STL SCH 80 A105",
        "valve_desc": "GATE VALVE SW 800#",
        "check_valve_desc": "CHECK VALVE SW 800#",
        "drain_valve_desc": "GATE VALVE SWxTHD 800#",
        "union_desc": "UNION SW 3000#",
        "coupling_desc": "COUPLING 3000# SW",
        "swage_desc": "SWAGE CONC SCH 80",
        "sockolet_desc": "SOCKOLET 3000# A105",
        "cap_desc": "CAP 3000# SW A105",
        "plug_desc": "HEX PLUG 3000# THD A105",
    },
    {
        "spec": "SS150-80S-SW",
        "schedule": "SCH80S",
        "fitting_rating": "3000#",
        "valve_rating": "800#",
        "flange_rating": "150#",
        "pipe_mat": "A312-TP304L",
        "forged_mat": "A182-F304L",
        "pipe_desc": "PIPE SCH 80S SMLS ASTM A312-TP304L",
        "ell_desc": "ELL 90 DEG 3000# SW SS 304L",
        "tee_desc": "TEE 3000# SW SS 304L",
        "flg_desc": "FLG SW 150# RF SS 304L SCH 80S",
        "valve_desc": "GATE VALVE SW 800#",
        "check_valve_desc": "CHECK VALVE SW 800#",
        "drain_valve_desc": "GATE VALVE SWxTHD 800#",
        "union_desc": "UNION SW 3000#",
        "coupling_desc": "COUPLING 3000# SW",
        "swage_desc": "SWAGE CONC SCH 80S",
        "sockolet_desc": "SOCKOLET 3000# SS 304L",
        "cap_desc": "CAP 3000# SW SS 304L",
        "plug_desc": "HEX PLUG 3000# THD SS 304L",
    },
)

_V8_HDPE_SPECS: tuple[dict[str, str], ...] = (
    {
        "spec": "HDPE-DR11",
        "schedule": "DR11",
        "flange_rating": "DR11",
        "pipe_mat": "PE4710",
        "fitting_mat": "PE4710",
        "forged_mat": "PE4710",
        "pipe_desc": "PE 4710 IPS PIPE DR11 (40')",
    },
    {
        "spec": "HDPE-DR11-D3261",
        "schedule": "DR11",
        "flange_rating": "DR11",
        "pipe_mat": "PE4710",
        "fitting_mat": "PE4710",
        "forged_mat": "PE4710",
        "pipe_desc": "HDPE PIPE ASTM D3261 DR11",
    },
    {
        "spec": "HDPE-DR17",
        "schedule": "DR17",
        "flange_rating": "DR17",
        "pipe_mat": "PE4710",
        "fitting_mat": "PE4710",
        "forged_mat": "PE4710",
        "pipe_desc": "PE 4710 IPS PIPE DR17 (40')",
    },
    {
        "spec": "HDPE-DR17-D3261",
        "schedule": "DR17",
        "flange_rating": "DR17",
        "pipe_mat": "PE4710",
        "fitting_mat": "PE4710",
        "forged_mat": "PE4710",
        "pipe_desc": "HDPE PIPE ASTM D3261 DR17",
    },
)

# Realistic approximate component lengths / weights by nominal bore (inches).
_FLANGE_LEN_IN = {0.5: 1.875, 0.75: 2.0, 1.0: 2.25, 1.5: 2.5, 2.0: 2.5, 3.0: 2.75, 4.0: 3.0, 6.0: 3.5, 8.0: 4.0, 10.0: 4.0, 12.0: 4.5, 16.0: 5.0, 20.0: 5.75, 24.0: 6.0, 30.0: 6.5, 36.0: 7.0}
_FLANGE_WT_LB = {0.5: 2.0, 0.75: 2.5, 1.0: 3.5, 1.5: 5.0, 2.0: 7.0, 3.0: 11.5, 4.0: 16.5, 6.0: 26.0, 8.0: 42.0, 10.0: 54.0, 12.0: 88.0, 16.0: 142.0, 20.0: 197.0, 24.0: 268.0, 30.0: 350.0, 36.0: 440.0}
_PIPE_WT_PER_FT = {0.5: 1.1, 0.75: 1.5, 1.0: 2.2, 1.5: 3.6, 2.0: 5.0, 3.0: 7.6, 4.0: 10.8, 6.0: 19.0, 8.0: 28.6, 10.0: 40.5, 12.0: 49.6, 16.0: 62.6, 20.0: 78.6, 24.0: 94.6, 30.0: 118.7, 36.0: 142.7}
_TEE_HALF_IN = {0.5: 1.125, 0.75: 1.25, 1.0: 1.5, 1.5: 2.25, 2.0: 2.5, 3.0: 3.375, 4.0: 4.125, 6.0: 5.625, 8.0: 7.0, 10.0: 8.5, 12.0: 10.0, 16.0: 12.0, 20.0: 15.0, 24.0: 17.0, 30.0: 22.0, 36.0: 26.5}
_CAP_LEN_IN = {0.5: 1.0, 0.75: 1.25, 1.0: 1.5, 1.5: 1.75, 2.0: 2.0, 3.0: 2.25, 4.0: 2.5, 6.0: 3.5, 8.0: 4.0, 10.0: 5.0, 12.0: 6.0, 16.0: 7.0, 20.0: 9.0, 24.0: 10.5, 30.0: 10.5, 36.0: 12.0}
_VALVE_LEN_IN = {0.5: 4.0, 0.75: 4.5, 1.0: 5.5, 1.5: 6.5, 2.0: 7.0, 3.0: 8.0, 4.0: 9.0, 6.0: 10.5, 8.0: 11.5, 10.0: 13.0, 12.0: 14.0, 16.0: 16.0, 20.0: 18.0, 24.0: 20.0, 30.0: 24.0, 36.0: 28.0}

# Cache extracted pcf2isometric.skill archives per (resolved path, mtime_ns)
_EXTRACTED_SKILL_CACHE: dict[tuple[str, int], Path] = {}
_TEMP_SKILL_DIRS: list[tempfile.TemporaryDirectory[str]] = []


def _cleanup_skill_caches() -> None:
    for td in _TEMP_SKILL_DIRS:
        try:
            td.cleanup()
        except OSError:
            pass
    _TEMP_SKILL_DIRS.clear()
    _EXTRACTED_SKILL_CACHE.clear()


atexit.register(_cleanup_skill_caches)


# ---------------------------------------------------------------------------
# Seed hygiene & deterministic RNG
# ---------------------------------------------------------------------------

def validate_spool_seed(seed: str, *, public_pack: bool = False) -> None:
    """Validate seed syntax and enforce holdout-* isolation for public packs."""
    clean = seed.strip()
    if not clean:
        raise ValueError("seed must not be empty")
    low = clean.lower()
    if public_pack:
        if low.startswith("holdout"):
            raise ValueError(
                f"Refusing to export holdout-* seed {seed!r} in a public pack; "
                "keep holdout seeds inside weldpoint-hidden."
            )
        if not low.startswith("practice-"):
            raise ValueError(
                f"Public pack export requires a 'practice-' seed prefix (got {seed!r})."
            )


def _rng_from_seed(seed: str, salt: str = "") -> random.Random:
    digest = hashlib.sha256(f"spoollab-v0.1|{seed}|{salt}".encode("utf-8")).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))


def _format_nps(bore: float) -> str:
    if abs(bore - round(bore)) < 1e-6:
        return f'{int(round(bore))}"'
    return f'{bore:g}"'


# ---------------------------------------------------------------------------
# 3D & 2D isometric geometry helpers
# ---------------------------------------------------------------------------

def _vadd(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _vsub(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _vscale(a: Vec3, s: float) -> Vec3:
    return (a[0] * s, a[1] * s, a[2] * s)


def _vdot(a: Vec3, b: Vec3) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _vlen(a: Vec3) -> float:
    return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])


def _vdist(a: Vec3, b: Vec3) -> float:
    return _vlen(_vsub(a, b))


def _iso_2d(p: Vec3) -> tuple[float, float]:
    return ((p[0] + p[1]) * _COS30, (p[0] - p[1]) * _SIN30 - p[2])


def _point_seg_dist_3d(p: Vec3, a: Vec3, b: Vec3) -> float:
    ab = _vsub(b, a)
    denom = _vdot(ab, ab)
    if denom < 1e-12:
        return _vdist(p, a)
    t = max(0.0, min(1.0, _vdot(_vsub(p, a), ab) / denom))
    proj = _vadd(a, _vscale(ab, t))
    return _vdist(p, proj)


def _seg_seg_dist_3d(a1: Vec3, a2: Vec3, b1: Vec3, b2: Vec3) -> float:
    """Exact minimum 3D Euclidean distance between closed segments [a1, a2] and [b1, b2]."""
    u = _vsub(a2, a1)
    v = _vsub(b2, b1)
    w = _vsub(a1, b1)
    a = _vdot(u, u)
    b = _vdot(u, v)
    c = _vdot(v, v)
    d = _vdot(u, w)
    e = _vdot(v, w)
    denom = a * c - b * b

    if denom < 1e-9:
        return min(
            _point_seg_dist_3d(a1, b1, b2),
            _point_seg_dist_3d(a2, b1, b2),
            _point_seg_dist_3d(b1, a1, a2),
            _point_seg_dist_3d(b2, a1, a2),
        )

    s = max(0.0, min(1.0, (b * e - c * d) / denom))
    t = max(0.0, min(1.0, (a * e - b * d) / denom))
    # Re-project endpoints to handle clamped boundary cases accurately
    c1 = _vadd(a1, _vscale(u, s))
    c2 = _vadd(b1, _vscale(v, t))
    return min(
        _vdist(c1, c2),
        _point_seg_dist_3d(a1, b1, b2),
        _point_seg_dist_3d(a2, b1, b2),
        _point_seg_dist_3d(b1, a1, a2),
        _point_seg_dist_3d(b2, a1, a2),
    )


def _iso_parallel_overlap(a1: Vec3, a2: Vec3, b1: Vec3, b2: Vec3, tol_2d: float = 8.0) -> bool:
    """Return True if two segments project nearly colinearly and overlap on the 2D isometric."""
    p1, p2 = _iso_2d(a1), _iso_2d(a2)
    q1, q2 = _iso_2d(b1), _iso_2d(b2)
    du = (p2[0] - p1[0], p2[1] - p1[1])
    dv = (q2[0] - q1[0], q2[1] - q1[1])
    lu = math.hypot(du[0], du[1])
    lv = math.hypot(dv[0], dv[1])
    if lu < 1e-6 or lv < 1e-6:
        return False
    ux, uy = du[0] / lu, du[1] / lu
    vx, vy = dv[0] / lv, dv[1] / lv
    # Check parallelism in 2D
    if abs(ux * vy - uy * vx) > 0.08:
        return False
    # Perpendicular distance from q1 to line (p1, u)
    perp = abs((q1[0] - p1[0]) * (-uy) + (q1[1] - p1[1]) * ux)
    if perp > tol_2d:
        return False
    # Check 1D projection overlap along u
    t1 = (q1[0] - p1[0]) * ux + (q1[1] - p1[1]) * uy
    t2 = (q2[0] - p1[0]) * ux + (q2[1] - p1[1]) * uy
    lo, hi = min(t1, t2), max(t1, t2)
    return hi >= -tol_2d and lo <= lu + tol_2d


# ---------------------------------------------------------------------------
# PCF Builder with collision-safe routing
# ---------------------------------------------------------------------------

class _SpoolBuilder:
    """Stateful builder emitting exact-connectivity ISOGEN PCF blocks + weld metadata."""

    def __init__(
        self,
        *,
        line_number: str,
        piping_spec: str,
        date_dmy: str,
        default_spool_id: str,
    ) -> None:
        self.line_number = line_number
        self.piping_spec = piping_spec
        self.date_dmy = date_dmy
        self.default_spool_id = default_spool_id

        self.blocks: list[list[str]] = []
        self._desc_to_code: dict[tuple[str, str], int] = {}
        self._code_to_desc: list[tuple[int, str]] = []
        self.welds_meta: list[dict[str, Any]] = []
        self.segments: list[tuple[Vec3, Vec3]] = []
        self._bom_rollup: dict[tuple[str, str, str], dict[str, Any]] = {}

    def _item_code(self, desc: str, bore: float | None = None) -> int:
        nps_key = _format_nps(bore) if bore is not None else ""
        key = (desc, nps_key)
        code = self._desc_to_code.get(key)
        if code is None:
            code = len(self._code_to_desc) + 1
            self._desc_to_code[key] = code
            self._code_to_desc.append((code, desc))
        return code

    def _record_bom(
        self,
        *,
        cls: str,
        desc: str,
        bore: float,
        qty: int = 1,
        length_in: float = 0.0,
        material: str = "",
        schedule_or_rating: str = "",
    ) -> None:
        nps = _format_nps(bore)
        key = (cls, desc, nps)
        entry = self._bom_rollup.get(key)
        if entry is None:
            entry = {
                "item_code": self._item_code(desc, bore),
                "class": cls,
                "description": desc,
                "nps": nps,
                "qty": 0,
                "length_in": 0.0,
                "material": material,
                "schedule_or_rating": schedule_or_rating,
            }
            self._bom_rollup[key] = entry
        entry["qty"] += qty
        entry["length_in"] = round(entry["length_in"] + length_in, 3)

    def _pt_line(self, tag: str, p: Vec3, bore: float | None = None, conn: str | None = None) -> str:
        if bore is None:
            return f"    {tag}  {p[0]:.4f}  {p[1]:.4f}  {p[2]:.4f}"
        suffix = f"  {conn}" if conn else ""
        return f"    {tag}  {p[0]:.4f}  {p[1]:.4f}  {p[2]:.4f}  {bore:.4f}{suffix}"

    def _check_segment_clear(
        self,
        p0: Vec3,
        p1: Vec3,
        *,
        ignore_near_point: Vec3 | None = None,
        min_clearance_3d: float = 12.0,
    ) -> bool:
        for sa, sb in self.segments:
            if ignore_near_point is not None:
                if _point_seg_dist_3d(ignore_near_point, sa, sb) < 8.0:
                    continue
            if _seg_seg_dist_3d(p0, p1, sa, sb) < min_clearance_3d:
                return False
            if _iso_parallel_overlap(p0, p1, sa, sb, tol_2d=8.0):
                return False
        return True

    def pick_turn_dir(
        self,
        pos: Vec3,
        cur_dir: Vec3,
        proposed_len: float,
        rng: random.Random,
        *,
        elbow_radius: float = 4.0,
        prefer_axes: tuple[Vec3, ...] = (),
        require_z: bool = False,
        forbid_z: bool = False,
    ) -> Vec3:
        """Choose an orthogonal cardinal direction that avoids 3D collisions and 2D iso overlap."""
        orth = [d for d in _CARDINAL_DIRS if abs(_vdot(d, cur_dir)) < 1e-6]
        if require_z:
            orth = [d for d in orth if abs(d[2]) > 0.5]
        elif forbid_z:
            orth = [d for d in orth if abs(d[2]) < 0.5]

        # Score candidates: prefer clean clearance, then prefer_axes, then random tie-break
        candidates: list[tuple[int, float, Vec3]] = []
        for d in orth:
            start = _vadd(_vadd(pos, _vscale(cur_dir, elbow_radius)), _vscale(d, elbow_radius))
            end = _vadd(start, _vscale(d, proposed_len))
            clear = self._check_segment_clear(start, end, ignore_near_point=pos)
            # Keep elevation above ground (Z >= 24")
            above_ground = end[2] >= 24.0
            pref_bonus = 0 if d in prefer_axes else 1
            rank = (0 if (clear and above_ground) else (1 if clear else 2), pref_bonus, rng.random())
            candidates.append((rank[0] * 10 + rank[1], rank[2], d))

        candidates.sort(key=lambda item: (item[0], item[1]))
        return candidates[0][2]

    def pick_branch_dir(
        self,
        origin: Vec3,
        run_dir: Vec3,
        branch_len: float,
        rng: random.Random,
    ) -> Vec3:
        orth = [d for d in _CARDINAL_DIRS if abs(_vdot(d, run_dir)) < 1e-6]
        scored: list[tuple[int, float, Vec3]] = []
        for d in orth:
            p0 = _vadd(origin, _vscale(d, 4.0))
            p1 = _vadd(origin, _vscale(d, branch_len))
            clear = self._check_segment_clear(p0, p1, ignore_near_point=origin)
            above_ground = p1[2] >= 24.0
            # Prefer horizontal or upward branch takeoffs over straight down
            down_pen = 1 if d[2] < -0.5 else 0
            score = (0 if (clear and above_ground) else (1 if clear else 2)) * 10 + down_pen
            scored.append((score, rng.random(), d))
        scored.sort(key=lambda item: (item[0], item[1]))
        return scored[0][2]

    def add_weld(
        self,
        pos: Vec3,
        direction: Vec3,
        bore: float,
        *,
        joint_type: str,
        shop_or_field: str,
        schedule_or_rating: str,
        material: str,
        spool_id: str | None = None,
    ) -> Vec3:
        """Emit a 0.0625" root-gap COUPLING weld record and capture canonical weld metadata."""
        if joint_type not in ("BW", "SW", "FW"):
            raise ValueError(f"Unsupported gap-coupling joint_type {joint_type!r}")
        if shop_or_field not in ("shop", "field", "field_fit"):
            raise ValueError(f"Unsupported shop_or_field {shop_or_field!r}")

        p_end = _vadd(pos, _vscale(direction, WELD_GAP_IN))
        mid = _vadd(pos, _vscale(direction, WELD_GAP_IN * 0.5))

        if joint_type == "SW":
            if shop_or_field == "field":
                desc = "Field Socket Weld - .0625"
                pcf_label = "FW"
            elif shop_or_field == "field_fit":
                desc = "Field Fit Socket Weld - .0625"
                pcf_label = "FFW"
            else:
                desc = "Shop Socket Weld - .0625"
                pcf_label = "SW"
        elif joint_type == "FW":
            if shop_or_field == "field":
                desc = "Field Slip-On Fillet Weld - .0625"
                pcf_label = "FW"
            elif shop_or_field == "field_fit":
                desc = "Field Fit Slip-On Fillet Weld - .0625"
                pcf_label = "FFW"
            else:
                desc = "Shop Slip-On Fillet Weld - .0625"
                pcf_label = "SW"
        else:
            if shop_or_field == "field":
                desc = "Field Weld - .0625"
                pcf_label = "FW"
            elif shop_or_field == "field_fit":
                desc = "Field Fit Weld - .0625"
                pcf_label = "FFW"
            else:
                desc = "Shop Weld - .0625"
                pcf_label = "SW"

        code = self._item_code(desc, bore)
        sp = spool_id or self.default_spool_id
        fab_tag = "    ERECTION-ITEM" if shop_or_field in ("field", "field_fit") else "    FABRICATION-ITEM"
        self.blocks.append([
            "COUPLING",
            self._pt_line("END-POINT", pos, bore, "PL"),
            self._pt_line("END-POINT", p_end, bore, "PL"),
            "    SKEY COCP",
            f"    ITEM-CODE  {code}",
            f"    ITEM-DESCRIPTION  {desc}",
            fab_tag,
            f"    SPOOL-IDENTIFIER  {sp}",
            "    WEIGHT  0.0",
        ])
        self.welds_meta.append({
            "joint_type": joint_type,
            "shop_or_field": shop_or_field,
            "pcf_label": pcf_label,
            "nps": _format_nps(bore),
            "bore_in": bore,
            "schedule_or_rating": schedule_or_rating,
            "material": material,
            "world_xyz": [round(mid[0], 4), round(mid[1], 4), round(mid[2], 4)],
            "description": desc,
        })
        return p_end

    def add_flange(
        self,
        pos: Vec3,
        direction: Vec3,
        bore: float,
        *,
        face_first: bool,
        skey: str,
        desc: str,
        pipe_conn: str = "PL",
        material: str = "",
        schedule_or_rating: str = "",
        spool_id: str | None = None,
    ) -> Vec3:
        flen = _FLANGE_LEN_IN.get(bore, 3.0)
        fwt = _FLANGE_WT_LB.get(bore, 12.0)
        p_end = _vadd(pos, _vscale(direction, flen))
        c1, c2 = ("FL", pipe_conn) if face_first else (pipe_conn, "FL")
        code = self._item_code(desc, bore)
        sp = spool_id or self.default_spool_id
        self.blocks.append([
            "FLANGE",
            self._pt_line("END-POINT", pos, bore, c1),
            self._pt_line("END-POINT", p_end, bore, c2),
            f"    SKEY {skey}",
            f"    ITEM-CODE  {code}",
            f"    ITEM-DESCRIPTION  {desc}",
            "    FABRICATION-ITEM",
            f"    SPOOL-IDENTIFIER  {sp}",
            f"    WEIGHT  {fwt:.1f}",
        ])
        self.segments.append((pos, p_end))
        self._record_bom(
            cls="FLANGE", desc=desc, bore=bore, qty=1,
            material=material, schedule_or_rating=schedule_or_rating,
        )
        return p_end

    def add_pipe(
        self,
        pos: Vec3,
        direction: Vec3,
        length: float,
        bore: float,
        *,
        conn: str = "PL",
        desc: str,
        material: str = "",
        schedule_or_rating: str = "",
        spool_id: str | None = None,
    ) -> tuple[Vec3, Vec3, Vec3]:
        p_end = _vadd(pos, _vscale(direction, length))
        wt = max(1.0, (length / 12.0) * _PIPE_WT_PER_FT.get(bore, 10.0))
        code = self._item_code(desc, bore)
        sp = spool_id or self.default_spool_id
        self.blocks.append([
            "PIPE",
            self._pt_line("END-POINT", pos, bore, conn),
            self._pt_line("END-POINT", p_end, bore, conn),
            f"    ITEM-CODE  {code}",
            f"    ITEM-DESCRIPTION  {desc}",
            "    FABRICATION-ITEM",
            f"    SPOOL-IDENTIFIER  {sp}",
            f"    WEIGHT  {wt:.1f}",
        ])
        self.segments.append((pos, p_end))
        self._record_bom(
            cls="PIPE", desc=desc, bore=bore, qty=1, length_in=length,
            material=material, schedule_or_rating=schedule_or_rating,
        )
        return p_end, pos, p_end

    def add_elbow(
        self,
        pos: Vec3,
        dir_in: Vec3,
        dir_out: Vec3,
        bore: float,
        *,
        radius: float | None = None,
        angle_deg: int = 90,
        conn: str = "PL",
        skey: str = "ELBW",
        desc: str,
        material: str = "",
        schedule_or_rating: str = "",
        spool_id: str | None = None,
    ) -> Vec3:
        r = radius if radius is not None else max(1.5, bore * 1.5)
        leg = r if angle_deg == 90 else r * math.tan(math.radians(angle_deg * 0.5))
        centre = _vadd(pos, _vscale(dir_in, leg))
        p_out = _vadd(centre, _vscale(dir_out, leg))
        wt = max(1.0, bore * 2.2)
        code = self._item_code(desc, bore)
        sp = spool_id or self.default_spool_id
        self.blocks.append([
            "ELBOW",
            self._pt_line("END-POINT", pos, bore, conn),
            self._pt_line("END-POINT", p_out, bore, conn),
            self._pt_line("CENTRE-POINT", centre),
            f"    SKEY {skey}",
            f"    ITEM-CODE  {code}",
            f"    ITEM-DESCRIPTION  {desc}",
            "    FABRICATION-ITEM",
            f"    ANGLE  {int(angle_deg * 100)}",
            f"    SPOOL-IDENTIFIER  {sp}",
            f"    WEIGHT  {wt:.1f}",
        ])
        self.segments.append((pos, centre))
        self.segments.append((centre, p_out))
        self._record_bom(
            cls="ELBOW", desc=desc, bore=bore, qty=1,
            material=material, schedule_or_rating=schedule_or_rating,
        )
        return p_out

    def add_tee(
        self,
        pos: Vec3,
        run_dir: Vec3,
        branch_dir: Vec3,
        run_bore: float,
        branch_bore: float,
        *,
        conn: str = "PL",
        skey: str = "TEBW",
        desc: str,
        material: str = "",
        schedule_or_rating: str = "",
        spool_id: str | None = None,
    ) -> tuple[Vec3, Vec3, Vec3]:
        half = _TEE_HALF_IN.get(run_bore, max(2.0, run_bore))
        b_len = _TEE_HALF_IN.get(branch_bore, max(2.0, branch_bore))
        centre = _vadd(pos, _vscale(run_dir, half))
        p_out = _vadd(centre, _vscale(run_dir, half))
        p_branch = _vadd(centre, _vscale(branch_dir, b_len))
        wt = max(1.5, run_bore * 3.1)
        code = self._item_code(desc, run_bore)
        sp = spool_id or self.default_spool_id
        self.blocks.append([
            "TEE",
            self._pt_line("END-POINT", pos, run_bore, conn),
            self._pt_line("END-POINT", p_out, run_bore, conn),
            self._pt_line("CENTRE-POINT", centre),
            self._pt_line("BRANCH1-POINT", p_branch, branch_bore, conn),
            f"    SKEY {skey}",
            f"    ITEM-CODE  {code}",
            f"    ITEM-DESCRIPTION  {desc}",
            "    FABRICATION-ITEM",
            f"    SPOOL-IDENTIFIER  {sp}",
            f"    WEIGHT  {wt:.1f}",
        ])
        self.segments.append((pos, p_out))
        self.segments.append((centre, p_branch))
        self._record_bom(
            cls="TEE", desc=desc, bore=run_bore, qty=1,
            material=material, schedule_or_rating=schedule_or_rating,
        )
        return p_out, p_branch, centre

    def add_reducer(
        self,
        pos: Vec3,
        direction: Vec3,
        bore_in: float,
        bore_out: float,
        *,
        length: float | None = None,
        eccentric: bool = False,
        conn: str = "PL",
        conn_out: str | None = None,
        skey: str = "RCBW",
        desc: str,
        material: str = "",
        schedule_or_rating: str = "",
        spool_id: str | None = None,
    ) -> Vec3:
        rlen = length if length is not None else max(3.5, max(bore_in, bore_out) * 0.9)
        p_out = _vadd(pos, _vscale(direction, rlen))
        wt = max(1.5, max(bore_in, bore_out) * 1.8)
        code = self._item_code(desc, bore_in)
        sp = spool_id or self.default_spool_id
        block_name = "REDUCER-ECCENTRIC" if eccentric else "REDUCER-CONCENTRIC"
        c_out = conn_out if conn_out is not None else conn
        self.blocks.append([
            block_name,
            self._pt_line("END-POINT", pos, bore_in, conn),
            self._pt_line("END-POINT", p_out, bore_out, c_out),
            f"    SKEY {skey}",
            f"    ITEM-CODE  {code}",
            f"    ITEM-DESCRIPTION  {desc}",
            "    FABRICATION-ITEM",
            f"    SPOOL-IDENTIFIER  {sp}",
            f"    WEIGHT  {wt:.1f}",
        ])
        self.segments.append((pos, p_out))
        self._record_bom(
            cls="REDUCER", desc=desc, bore=bore_in, qty=1,
            material=material, schedule_or_rating=schedule_or_rating,
        )
        return p_out

    def add_olet(
        self,
        centre: Vec3,
        branch_dir: Vec3,
        branch_bore: float,
        *,
        olet_len: float = 3.0,
        conn: str = "PL",
        skey: str = "OLBW",
        desc: str = "Weld-o-let, 3000#, A105",
        schedule_or_rating: str = "3000#",
        material: str = "A105",
        shop_or_field: str = "shop",
        spool_id: str | None = None,
    ) -> Vec3:
        p_branch = _vadd(centre, _vscale(branch_dir, olet_len))
        code = self._item_code(desc, branch_bore)
        sp = spool_id or self.default_spool_id
        self.blocks.append([
            "OLET",
            self._pt_line("CENTRE-POINT", centre),
            self._pt_line("BRANCH1-POINT", p_branch, branch_bore, conn),
            f"    SKEY {skey}",
            f"    ITEM-CODE  {code}",
            f"    ITEM-DESCRIPTION  {desc}",
            "    FABRICATION-ITEM",
            f"    SPOOL-IDENTIFIER  {sp}",
            "    WEIGHT  1.5",
        ])
        self.segments.append((centre, p_branch))
        self._record_bom(
            cls="OLET", desc=desc, bore=branch_bore, qty=1,
            material=material, schedule_or_rating=schedule_or_rating,
        )
        self.welds_meta.append({
            "joint_type": "OW",
            "shop_or_field": shop_or_field,
            "pcf_label": "SW" if shop_or_field == "shop" else "FW",
            "nps": _format_nps(branch_bore),
            "bore_in": branch_bore,
            "schedule_or_rating": schedule_or_rating,
            "material": material,
            "world_xyz": [round(centre[0], 4), round(centre[1], 4), round(centre[2], 4)],
            "description": desc,
        })
        return p_branch

    def add_cap(
        self,
        pos: Vec3,
        direction: Vec3,
        bore: float,
        *,
        conn: str = "PL",
        skey: str = "KAPL",
        desc: str,
        material: str = "",
        schedule_or_rating: str = "",
        spool_id: str | None = None,
    ) -> Vec3:
        clen = _CAP_LEN_IN.get(bore, 2.5)
        tip = _vadd(pos, _vscale(direction, clen))
        wt = max(0.6, bore * 0.9)
        code = self._item_code(desc, bore)
        sp = spool_id or self.default_spool_id
        self.blocks.append([
            "CAP",
            self._pt_line("END-POINT", pos, bore, conn),
            self._pt_line("END-POINT", tip, bore, conn),
            f"    SKEY {skey}",
            f"    ITEM-CODE  {code}",
            f"    ITEM-DESCRIPTION  {desc}",
            "    FABRICATION-ITEM",
            f"    SPOOL-IDENTIFIER  {sp}",
            f"    WEIGHT  {wt:.1f}",
        ])
        self.segments.append((pos, tip))
        self._record_bom(
            cls="CAP", desc=desc, bore=bore, qty=1,
            material=material, schedule_or_rating=schedule_or_rating,
        )
        return tip

    def add_valve(
        self,
        pos: Vec3,
        direction: Vec3,
        bore: float,
        *,
        conn: str = "FL",
        conn_out: str | None = None,
        skey: str = "VGFL",
        desc: str,
        material: str = "",
        schedule_or_rating: str = "",
        spool_id: str | None = None,
    ) -> Vec3:
        vlen = _VALVE_LEN_IN.get(bore, 7.0)
        mid = _vadd(pos, _vscale(direction, vlen * 0.5))
        p_out = _vadd(pos, _vscale(direction, vlen))
        wt = max(4.0, bore * 9.5)
        code = self._item_code(desc, bore)
        sp = spool_id or self.default_spool_id
        c_out = conn_out if conn_out is not None else conn
        self.blocks.append([
            "VALVE",
            self._pt_line("END-POINT", pos, bore, conn),
            self._pt_line("END-POINT", p_out, bore, c_out),
            self._pt_line("CENTRE-POINT", mid),
            f"    SKEY {skey}",
            f"    ITEM-CODE  {code}",
            f"    ITEM-DESCRIPTION  {desc}",
            "    ERECTION-ITEM" if conn == "FL" else "    FABRICATION-ITEM",
            f"    SPOOL-IDENTIFIER  {sp}",
            f"    WEIGHT  {wt:.1f}",
        ])
        self.segments.append((pos, p_out))
        self._record_bom(
            cls="VALVE", desc=desc, bore=bore, qty=1,
            material=material, schedule_or_rating=schedule_or_rating,
        )
        return p_out

    def add_coupling(
        self,
        pos: Vec3,
        direction: Vec3,
        bore: float,
        *,
        block_type: str = "COUPLING",
        length: float = 2.5,
        conn: str = "PL",
        conn_out: str | None = None,
        skey: str = "COSW",
        desc: str,
        material: str = "",
        schedule_or_rating: str = "",
        spool_id: str | None = None,
    ) -> Vec3:
        """Emit a physical COUPLING or UNION (not a weld gap coupling)."""
        if "weld" in desc.lower():
            raise ValueError(f"Physical coupling/union description must not contain 'weld': {desc!r}")
        clen = max(1.0, float(length))
        p_out = _vadd(pos, _vscale(direction, clen))
        wt = max(0.8, bore * 1.4)
        code = self._item_code(desc, bore)
        sp = spool_id or self.default_spool_id
        c_out = conn_out if conn_out is not None else conn
        btype = block_type.upper()
        self.blocks.append([
            btype,
            self._pt_line("END-POINT", pos, bore, conn),
            self._pt_line("END-POINT", p_out, bore, c_out),
            f"    SKEY {skey}",
            f"    ITEM-CODE  {code}",
            f"    ITEM-DESCRIPTION  {desc}",
            "    FABRICATION-ITEM",
            f"    SPOOL-IDENTIFIER  {sp}",
            f"    WEIGHT  {wt:.1f}",
        ])
        self.segments.append((pos, p_out))
        self._record_bom(
            cls=btype, desc=desc, bore=bore, qty=1,
            material=material, schedule_or_rating=schedule_or_rating,
        )
        return p_out

    def add_instrument(
        self,
        pos: Vec3,
        direction: Vec3,
        bore: float,
        *,
        length: float = 8.0,
        conn: str = "FL",
        skey: str = "IIFL",
        desc: str,
        material: str = "",
        schedule_or_rating: str = "",
        spool_id: str | None = None,
    ) -> Vec3:
        """Emit a 0-weld bolted flanged inline/nozzle instrument."""
        ilen = max(4.0, float(length))
        p_out = _vadd(pos, _vscale(direction, ilen))
        wt = max(5.0, bore * 4.5)
        code = self._item_code(desc, bore)
        sp = spool_id or self.default_spool_id
        self.blocks.append([
            "INSTRUMENT",
            self._pt_line("END-POINT", pos, bore, conn),
            self._pt_line("END-POINT", p_out, bore, conn),
            f"    SKEY {skey}",
            f"    ITEM-CODE  {code}",
            f"    ITEM-DESCRIPTION  {desc}",
            "    ERECTION-ITEM",
            f"    SPOOL-IDENTIFIER  {sp}",
            f"    WEIGHT  {wt:.1f}",
        ])
        self.segments.append((pos, p_out))
        self._record_bom(
            cls="INSTRUMENT", desc=desc, bore=bore, qty=1,
            material=material, schedule_or_rating=schedule_or_rating,
        )
        return p_out

    def to_pcf_text(self) -> str:
        lines = [
            "ISOGEN-FILES ISOGEN.FLS",
            "UNITS-BORE INCH",
            "UNITS-CO-ORDS INCH",
            "UNITS-BOLT-LENGTH INCH",
            "UNITS-BOLT-DIA INCH",
            "UNITS-WEIGHT LBS",
            "UNITS-WEIGHT-LENGTH FEET",
            f"PIPELINE-REFERENCE {self.line_number}",
            f"    PIPING-SPEC  {self.piping_spec}",
            f"    DATE-DMY  {self.date_dmy}",
        ]
        for blk in self.blocks:
            lines.extend(blk)
        lines.append("MATERIALS")
        for code, desc in self._code_to_desc:
            lines.append(f"ITEM-CODE  {code}")
            lines.append(f"    DESCRIPTION  {desc}")
        return "\n".join(lines) + "\n"

    def bom_summary(self) -> list[dict[str, Any]]:
        return sorted(self._bom_rollup.values(), key=lambda r: r["item_code"])


# ---------------------------------------------------------------------------
# Six procedural piping spool archetypes
# ---------------------------------------------------------------------------

def _pick_length(rng: random.Random, lo: int = 24, hi: int = 96) -> float:
    """Pick a realistic pipe run length in inches (clean 2" increments)."""
    steps = max(1, (hi - lo) // 2)
    return float(lo + 2 * rng.randint(0, steps))


def _build_simple_l_spool(b: _SpoolBuilder, rng: random.Random, spec: dict[str, str], bore: float) -> None:
    """Archetype 1: Simple L/Z spool — Flange -> pipe -> 1–2 elbows -> pipe -> cap/flange (4–6 BW welds)."""
    sched = spec["schedule"]
    mat = spec["pipe_mat"]
    flg_desc = f"Weld Neck Flange RF {sched} {spec['flange_rating']}"
    elb_desc = f"Elbow 90 LR {sched} (BW)"
    cap_desc = f"Cap {sched} (BW)"

    pos: Vec3 = (0.0, 0.0, 100.0)
    cur_dir: Vec3 = rng.choice([(1.0, 0.0, 0.0), (0.0, 1.0, 0.0)])

    pos = b.add_flange(
        pos, cur_dir, bore, face_first=True, skey="FLWN", desc=flg_desc,
        material=spec["forged_mat"], schedule_or_rating=spec["flange_rating"],
    )
    pos = b.add_weld(pos, cur_dir, bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)

    n_elbows = rng.choice([1, 2])
    for i in range(n_elbows):
        run_len = _pick_length(rng, 30, 84)
        pos, _, _ = b.add_pipe(pos, cur_dir, run_len, bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched)
        pos = b.add_weld(pos, cur_dir, bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)

        next_len = _pick_length(rng, 28, 72)
        next_dir = b.pick_turn_dir(
            pos, cur_dir, next_len, rng,
            elbow_radius=bore * 1.5,
            prefer_axes=((0.0, 0.0, 1.0), (0.0, 1.0, 0.0), (1.0, 0.0, 0.0)),
            require_z=(i == 0 and rng.random() < 0.5),
        )
        pos = b.add_elbow(
            pos, cur_dir, next_dir, bore, skey="ELBW", desc=elb_desc,
            material=spec["fitting_mat"], schedule_or_rating=sched,
        )
        cur_dir = next_dir
        pos = b.add_weld(pos, cur_dir, bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)

    tail_len = _pick_length(rng, 28, 76)
    pos, _, _ = b.add_pipe(pos, cur_dir, tail_len, bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched)
    end_kind = rng.choice(["shop", "field"])
    pos = b.add_weld(pos, cur_dir, bore, joint_type="BW", shop_or_field=end_kind, schedule_or_rating=sched, material=mat)

    if rng.random() < 0.55:
        b.add_flange(
            pos, cur_dir, bore, face_first=False, skey="FLWN", desc=flg_desc,
            material=spec["forged_mat"], schedule_or_rating=spec["flange_rating"],
        )
    else:
        b.add_cap(pos, cur_dir, bore, skey="KAPL", desc=cap_desc, material=spec["fitting_mat"], schedule_or_rating=sched)


def _build_branch_olet_spool(b: _SpoolBuilder, rng: random.Random, spec: dict[str, str], bore: float) -> None:
    """Archetype 2: Header with 1–2 elbows + Weld-o-let (OW) branch takeoff + flange/cap (6–10 welds)."""
    sched = spec["schedule"]
    mat = spec["pipe_mat"]
    flg_desc = f"Weld Neck Flange RF {sched} {spec['flange_rating']}"
    elb_desc = f"Elbow 90 LR {sched} (BW)"
    cap_desc = f"Cap {sched} (BW)"

    branch_bore = rng.choice([1.0, 1.5, 2.0]) if bore >= 4.0 else 1.0
    olet_desc = f"Weld-o-let, 3000#, {spec['forged_mat']}"

    pos: Vec3 = (0.0, 0.0, 100.0)
    cur_dir: Vec3 = rng.choice([(1.0, 0.0, 0.0), (0.0, 1.0, 0.0)])

    pos = b.add_flange(
        pos, cur_dir, bore, face_first=True, skey="FLWN", desc=flg_desc,
        material=spec["forged_mat"], schedule_or_rating=spec["flange_rating"],
    )
    pos = b.add_weld(pos, cur_dir, bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)

    # First elbow on header
    run1 = _pick_length(rng, 32, 72)
    pos, _, _ = b.add_pipe(pos, cur_dir, run1, bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched)
    pos = b.add_weld(pos, cur_dir, bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)

    hdr_len = _pick_length(rng, 48, 88)
    next_dir = b.pick_turn_dir(
        pos, cur_dir, hdr_len, rng, elbow_radius=bore * 1.5,
        prefer_axes=((0.0, 0.0, 1.0), (0.0, 1.0, 0.0), (1.0, 0.0, 0.0)),
    )
    pos = b.add_elbow(
        pos, cur_dir, next_dir, bore, skey="ELBW", desc=elb_desc,
        material=spec["fitting_mat"], schedule_or_rating=sched,
    )
    cur_dir = next_dir
    pos = b.add_weld(pos, cur_dir, bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)

    # Header pipe hosting the OLET
    pos, hdr_start, hdr_end = b.add_pipe(
        pos, cur_dir, hdr_len, bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched,
    )
    olet_frac = rng.uniform(0.42, 0.58)
    olet_centre = _vadd(hdr_start, _vscale(_vsub(hdr_end, hdr_start), olet_frac))

    # Optional second header elbow
    if rng.random() < 0.5:
        pos = b.add_weld(pos, cur_dir, bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)
        tail_len = _pick_length(rng, 26, 60)
        d2 = b.pick_turn_dir(pos, cur_dir, tail_len, rng, elbow_radius=bore * 1.5)
        pos = b.add_elbow(
            pos, cur_dir, d2, bore, skey="ELBW", desc=elb_desc,
            material=spec["fitting_mat"], schedule_or_rating=sched,
        )
        cur_dir = d2
        pos = b.add_weld(pos, cur_dir, bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)
        pos, _, _ = b.add_pipe(pos, cur_dir, tail_len, bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched)

    pos = b.add_weld(pos, cur_dir, bore, joint_type="BW", shop_or_field="field", schedule_or_rating=sched, material=mat)
    b.add_flange(
        pos, cur_dir, bore, face_first=False, skey="FLWN", desc=flg_desc,
        material=spec["forged_mat"], schedule_or_rating=spec["flange_rating"],
    )

    # OLET + branch takeoff leg (host pipe runs along next_dir)
    b_len = _pick_length(rng, 22, 44)
    b_dir = b.pick_branch_dir(olet_centre, next_dir, b_len + 8.0, rng)

    b_pos = b.add_olet(
        olet_centre, b_dir, branch_bore, olet_len=max(2.5, bore * 0.5 + 1.0),
        skey="OLBW", desc=olet_desc, schedule_or_rating="3000#", material=spec["forged_mat"],
    )
    b_pos = b.add_weld(
        b_pos, b_dir, branch_bore, joint_type="BW", shop_or_field="shop",
        schedule_or_rating="SCH80", material=mat,
    )
    b_pos, _, _ = b.add_pipe(
        b_pos, b_dir, b_len, branch_bore,
        desc=f"Pipe-{mat}-SCH80", material=mat, schedule_or_rating="SCH80",
    )
    b_pos = b.add_weld(
        b_pos, b_dir, branch_bore, joint_type="BW", shop_or_field="shop",
        schedule_or_rating="SCH80", material=mat,
    )
    if rng.random() < 0.6:
        b.add_flange(
            b_pos, b_dir, branch_bore, face_first=False, skey="FLWN",
            desc=f"Weld Neck Flange RF SCH80 {spec['flange_rating']}",
            material=spec["forged_mat"], schedule_or_rating=spec["flange_rating"],
        )
    else:
        b.add_cap(
            b_pos, b_dir, branch_bore, skey="KAPL", desc="Cap SCH80 (BW)",
            material=spec["fitting_mat"], schedule_or_rating="SCH80",
        )


def _build_tee_manifold_spool(b: _SpoolBuilder, rng: random.Random, spec: dict[str, str], bore: float) -> None:
    """Archetype 3: Header with 3-weld TEE + branch leg + concentric reducer (9–14 BW welds)."""
    sched = spec["schedule"]
    mat = spec["pipe_mat"]
    flg_desc = f"Weld Neck Flange RF {sched} {spec['flange_rating']}"
    elb_desc = f"Elbow 90 LR {sched} (BW)"
    cap_desc = f"Cap {sched} (BW)"

    red_map = {8.0: 6.0, 6.0: 4.0, 4.0: 3.0, 3.0: 2.0}
    red_bore = red_map.get(bore, 2.0)
    branch_bore = rng.choice([bore, red_bore])
    tee_desc = (
        f"Equal Tee {sched} (BW)" if branch_bore == bore
        else f"Reducing Tee {_format_nps(bore)}x{_format_nps(branch_bore)} {sched} (BW)"
    )
    red_desc = f"Concentric Reducer {_format_nps(bore)}x{_format_nps(red_bore)} {sched} (BW)"

    pos: Vec3 = (0.0, 0.0, 100.0)
    cur_dir: Vec3 = rng.choice([(1.0, 0.0, 0.0), (0.0, 1.0, 0.0)])

    # Header inlet flange -> pipe -> elbow -> pipe -> TEE
    pos = b.add_flange(
        pos, cur_dir, bore, face_first=True, skey="FLWN", desc=flg_desc,
        material=spec["forged_mat"], schedule_or_rating=spec["flange_rating"],
    )
    pos = b.add_weld(pos, cur_dir, bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)

    pos, _, _ = b.add_pipe(pos, cur_dir, _pick_length(rng, 26, 60), bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched)
    pos = b.add_weld(pos, cur_dir, bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)

    run2_len = _pick_length(rng, 30, 64)
    d1 = b.pick_turn_dir(pos, cur_dir, run2_len, rng, elbow_radius=bore * 1.5, forbid_z=True)
    pos = b.add_elbow(pos, cur_dir, d1, bore, skey="ELBW", desc=elb_desc, material=spec["fitting_mat"], schedule_or_rating=sched)
    cur_dir = d1
    pos = b.add_weld(pos, cur_dir, bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)

    pos, _, _ = b.add_pipe(pos, cur_dir, run2_len, bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched)
    # TEE weld #1 (inlet)
    pos = b.add_weld(pos, cur_dir, bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)

    b_dir = b.pick_branch_dir(pos, cur_dir, 48.0, rng)
    pos, branch_start, _ = b.add_tee(
        pos, cur_dir, b_dir, bore, branch_bore, skey="TEBW", desc=tee_desc,
        material=spec["fitting_mat"], schedule_or_rating=sched,
    )
    # TEE weld #2 (run outlet)
    pos = b.add_weld(pos, cur_dir, bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)

    pos, _, _ = b.add_pipe(pos, cur_dir, _pick_length(rng, 24, 52), bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched)
    # Reducer inlet weld -> concentric reducer -> reducer outlet weld
    pos = b.add_weld(pos, cur_dir, bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)
    pos = b.add_reducer(
        pos, cur_dir, bore, red_bore, skey="RCBW", desc=red_desc,
        material=spec["fitting_mat"], schedule_or_rating=sched,
    )
    pos = b.add_weld(pos, cur_dir, red_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)

    pos, _, _ = b.add_pipe(pos, cur_dir, _pick_length(rng, 24, 54), red_bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched)
    pos = b.add_weld(pos, cur_dir, red_bore, joint_type="BW", shop_or_field="field", schedule_or_rating=sched, material=mat)
    b.add_flange(
        pos, cur_dir, red_bore, face_first=False, skey="FLWN", desc=flg_desc,
        material=spec["forged_mat"], schedule_or_rating=spec["flange_rating"],
    )

    # Branch leg from TEE (TEE weld #3)
    b_pos = b.add_weld(
        branch_start, b_dir, branch_bore, joint_type="BW", shop_or_field="shop",
        schedule_or_rating=sched, material=mat,
    )
    b_pos, _, _ = b.add_pipe(
        b_pos, b_dir, _pick_length(rng, 24, 48), branch_bore,
        desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched,
    )
    if rng.random() < 0.65:
        b_pos = b.add_weld(b_pos, b_dir, branch_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)
        b_len2 = _pick_length(rng, 22, 46)
        b_dir2 = b.pick_turn_dir(b_pos, b_dir, b_len2, rng, elbow_radius=branch_bore * 1.5)
        b_pos = b.add_elbow(
            b_pos, b_dir, b_dir2, branch_bore, skey="ELBW", desc=elb_desc,
            material=spec["fitting_mat"], schedule_or_rating=sched,
        )
        b_dir = b_dir2
        b_pos = b.add_weld(b_pos, b_dir, branch_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)
        b_pos, _, _ = b.add_pipe(b_pos, b_dir, b_len2, branch_bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched)

    b_pos = b.add_weld(b_pos, b_dir, branch_bore, joint_type="BW", shop_or_field="field", schedule_or_rating=sched, material=mat)
    if rng.random() < 0.5:
        b.add_flange(
            b_pos, b_dir, branch_bore, face_first=False, skey="FLWN", desc=flg_desc,
            material=spec["forged_mat"], schedule_or_rating=spec["flange_rating"],
        )
    else:
        b.add_cap(b_pos, b_dir, branch_bore, skey="KAPL", desc=cap_desc, material=spec["fitting_mat"], schedule_or_rating=sched)


def _build_socket_weld_smallbore(b: _SpoolBuilder, rng: random.Random, spec: dict[str, str], bore: float) -> None:
    """Archetype 4: Small-bore 0.75"–2" 3000# socket-weld (SW) spool with SW elbows, SW tee, SW flanges (8–16 welds)."""
    rating = spec["fitting_rating"]
    flg_weld_rating = spec["flange_rating"] if "flg_desc" in spec else rating
    val_weld_rating = spec.get("valve_rating", rating)
    mat = spec["pipe_mat"]
    fmat = spec["forged_mat"]
    flg_desc = spec.get("flg_desc") or f"Socket Weld Flange RF {spec['flange_rating']}"
    elb_desc = spec.get("ell_desc") or f"Elbow 90 {rating} {fmat} (SW)"
    tee_desc = spec.get("tee_desc") or f"Equal Tee {rating} {fmat} (SW)"
    cap_desc = spec.get("cap_desc") or f"Cap {rating} {fmat} (SW)"
    val_desc = spec.get("valve_desc") or f"Gate Valve {rating} {fmat} (SW)"
    sw_r = max(1.5, bore * 1.25)

    pos: Vec3 = (0.0, 0.0, 80.0)
    cur_dir: Vec3 = rng.choice([(1.0, 0.0, 0.0), (0.0, 1.0, 0.0)])

    # SW Flange -> SW weld -> Pipe -> SW Elbow -> Pipe -> SW Tee -> Pipe -> SW Elbow -> Pipe -> SW Flange
    pos = b.add_flange(
        pos, cur_dir, bore, face_first=True, skey="FLSW", desc=flg_desc,
        material=fmat, schedule_or_rating=spec["flange_rating"],
    )
    pos = b.add_weld(pos, cur_dir, bore, joint_type="SW", shop_or_field="shop", schedule_or_rating=flg_weld_rating, material=mat)

    pos, _, _ = b.add_pipe(pos, cur_dir, _pick_length(rng, 20, 48), bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=spec["schedule"])
    pos = b.add_weld(pos, cur_dir, bore, joint_type="SW", shop_or_field="shop", schedule_or_rating=rating, material=mat)

    run2 = _pick_length(rng, 24, 52)
    d1 = b.pick_turn_dir(pos, cur_dir, run2, rng, elbow_radius=sw_r, prefer_axes=((0.0, 0.0, 1.0),))
    pos = b.add_elbow(pos, cur_dir, d1, bore, radius=sw_r, skey="ELSW", desc=elb_desc, material=fmat, schedule_or_rating=rating)
    cur_dir = d1
    pos = b.add_weld(pos, cur_dir, bore, joint_type="SW", shop_or_field="shop", schedule_or_rating=rating, material=mat)

    pos, _, _ = b.add_pipe(pos, cur_dir, run2, bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=spec["schedule"])
    pos = b.add_weld(pos, cur_dir, bore, joint_type="SW", shop_or_field="shop", schedule_or_rating=rating, material=mat)

    b_dir = b.pick_branch_dir(pos, cur_dir, 40.0, rng)
    pos, branch_start, _ = b.add_tee(
        pos, cur_dir, b_dir, bore, bore, skey="TESW", desc=tee_desc,
        material=fmat, schedule_or_rating=rating,
    )
    pos = b.add_weld(pos, cur_dir, bore, joint_type="SW", shop_or_field="shop", schedule_or_rating=rating, material=mat)

    pos, _, _ = b.add_pipe(pos, cur_dir, _pick_length(rng, 20, 44), bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=spec["schedule"])
    pos = b.add_weld(pos, cur_dir, bore, joint_type="SW", shop_or_field="shop", schedule_or_rating=rating, material=mat)

    run3 = _pick_length(rng, 20, 44)
    d2 = b.pick_turn_dir(pos, cur_dir, run3, rng, elbow_radius=sw_r)
    pos = b.add_elbow(pos, cur_dir, d2, bore, radius=sw_r, skey="ELSW", desc=elb_desc, material=fmat, schedule_or_rating=rating)
    cur_dir = d2
    pos = b.add_weld(pos, cur_dir, bore, joint_type="SW", shop_or_field="shop", schedule_or_rating=rating, material=mat)

    pos, _, _ = b.add_pipe(pos, cur_dir, run3, bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=spec["schedule"])
    pos = b.add_weld(pos, cur_dir, bore, joint_type="SW", shop_or_field="field", schedule_or_rating=flg_weld_rating, material=mat)
    b.add_flange(
        pos, cur_dir, bore, face_first=False, skey="FLSW", desc=flg_desc,
        material=fmat, schedule_or_rating=spec["flange_rating"],
    )

    # Branch leg from SW Tee (with optional SW valve or SW elbow)
    b_pos = b.add_weld(branch_start, b_dir, bore, joint_type="SW", shop_or_field="shop", schedule_or_rating=rating, material=mat)
    b_pos, _, _ = b.add_pipe(b_pos, b_dir, _pick_length(rng, 18, 36), bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=spec["schedule"])

    branch_mode = rng.choice(["valve", "elbow", "direct"])
    if branch_mode == "valve":
        b_pos = b.add_weld(b_pos, b_dir, bore, joint_type="SW", shop_or_field="shop", schedule_or_rating=val_weld_rating, material=mat)
        b_pos = b.add_valve(b_pos, b_dir, bore, conn="PL", skey="VGSW", desc=val_desc, material=fmat, schedule_or_rating=val_weld_rating)
        b_pos = b.add_weld(b_pos, b_dir, bore, joint_type="SW", shop_or_field="shop", schedule_or_rating=val_weld_rating, material=mat)
        b_pos, _, _ = b.add_pipe(b_pos, b_dir, _pick_length(rng, 18, 30), bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=spec["schedule"])
    elif branch_mode == "elbow":
        b_pos = b.add_weld(b_pos, b_dir, bore, joint_type="SW", shop_or_field="shop", schedule_or_rating=rating, material=mat)
        blen2 = _pick_length(rng, 18, 34)
        bd2 = b.pick_turn_dir(b_pos, b_dir, blen2, rng, elbow_radius=sw_r)
        b_pos = b.add_elbow(b_pos, b_dir, bd2, bore, radius=sw_r, skey="ELSW", desc=elb_desc, material=fmat, schedule_or_rating=rating)
        b_dir = bd2
        b_pos = b.add_weld(b_pos, b_dir, bore, joint_type="SW", shop_or_field="shop", schedule_or_rating=rating, material=mat)
        b_pos, _, _ = b.add_pipe(b_pos, b_dir, blen2, bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=spec["schedule"])

    if rng.random() < 0.5:
        b_pos = b.add_weld(b_pos, b_dir, bore, joint_type="SW", shop_or_field="field", schedule_or_rating=flg_weld_rating, material=mat)
        b.add_flange(b_pos, b_dir, bore, face_first=False, skey="FLSW", desc=flg_desc, material=fmat, schedule_or_rating=spec["flange_rating"])
    else:
        b_pos = b.add_weld(b_pos, b_dir, bore, joint_type="SW", shop_or_field="field", schedule_or_rating=rating, material=mat)
        b.add_cap(b_pos, b_dir, bore, skey="KASW", desc=cap_desc, material=fmat, schedule_or_rating=rating)


def _build_dense_process_spool(b: _SpoolBuilder, rng: random.Random, spec: dict[str, str], bore: float) -> None:
    """Archetype 5: Multi-elevation process spool with 4–6 elbows, tee, reducer, olet, flanges,
    and a mix of shop (SW), field (FW), and field_fit (FFW) welds (14–24 welds).
    """
    sched = spec["schedule"]
    mat = spec["pipe_mat"]
    flg_desc = f"Weld Neck Flange RF {sched} {spec['flange_rating']}"
    elb_desc = f"Elbow 90 LR {sched} (BW)"
    cap_desc = f"Cap {sched} (BW)"

    red_map = {8.0: 6.0, 6.0: 4.0, 4.0: 3.0}
    red_bore = red_map.get(bore, 4.0)
    branch_bore = red_bore
    olet_bore = 1.5 if bore >= 6.0 else 1.0

    tee_desc = f"Reducing Tee {_format_nps(bore)}x{_format_nps(branch_bore)} {sched} (BW)"
    red_desc = f"Concentric Reducer {_format_nps(bore)}x{_format_nps(red_bore)} {sched} (BW)"
    olet_desc = f"Weld-o-let, 3000#, {spec['forged_mat']}"

    sp_a = f"{b.default_spool_id}A"
    sp_b = f"{b.default_spool_id}B"

    pos: Vec3 = (0.0, 0.0, 100.0)
    cur_dir: Vec3 = (1.0, 0.0, 0.0) if rng.random() < 0.5 else (0.0, 1.0, 0.0)

    # 1. Start flange -> shop weld -> horizontal pipe
    pos = b.add_flange(
        pos, cur_dir, bore, face_first=True, skey="FLWN", desc=flg_desc,
        material=spec["forged_mat"], schedule_or_rating=spec["flange_rating"], spool_id=sp_a,
    )
    pos = b.add_weld(pos, cur_dir, bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat, spool_id=sp_a)
    pos, _, _ = b.add_pipe(pos, cur_dir, _pick_length(rng, 28, 56), bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched, spool_id=sp_a)

    # 2. Elbow #1 -> riser UP (+Z)
    pos = b.add_weld(pos, cur_dir, bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat, spool_id=sp_a)
    riser_len = _pick_length(rng, 36, 66)
    d1 = (0.0, 0.0, 1.0)
    pos = b.add_elbow(pos, cur_dir, d1, bore, skey="ELBW", desc=elb_desc, material=spec["fitting_mat"], schedule_or_rating=sched, spool_id=sp_a)
    cur_dir = d1
    pos = b.add_weld(pos, cur_dir, bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat, spool_id=sp_a)
    pos, riser_start, riser_end = b.add_pipe(pos, cur_dir, riser_len, bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched, spool_id=sp_a)

    # Place OLET halfway up the riser (gives OW weld + branch stub)
    olet_centre = _vadd(riser_start, _vscale(_vsub(riser_end, riser_start), 0.52))
    olet_dir = b.pick_branch_dir(olet_centre, cur_dir, 30.0, rng)

    # 3. Elbow #2 -> horizontal upper run
    pos = b.add_weld(pos, cur_dir, bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat, spool_id=sp_a)
    upper_len = _pick_length(rng, 32, 60)
    d2 = b.pick_turn_dir(pos, cur_dir, upper_len, rng, elbow_radius=bore * 1.5, forbid_z=True)
    pos = b.add_elbow(pos, cur_dir, d2, bore, skey="ELBW", desc=elb_desc, material=spec["fitting_mat"], schedule_or_rating=sched, spool_id=sp_a)
    cur_dir = d2
    pos = b.add_weld(pos, cur_dir, bore, joint_type="BW", shop_or_field="field_fit", schedule_or_rating=sched, material=mat, spool_id=sp_a)
    pos, _, _ = b.add_pipe(pos, cur_dir, upper_len, bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched, spool_id=sp_a)

    # 4. TEE (3 welds) on upper elevation
    pos = b.add_weld(pos, cur_dir, bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat, spool_id=sp_a)
    t_bdir = b.pick_branch_dir(pos, cur_dir, 52.0, rng)
    pos, tee_branch_pt, _ = b.add_tee(
        pos, cur_dir, t_bdir, bore, branch_bore, skey="TEBW", desc=tee_desc,
        material=spec["fitting_mat"], schedule_or_rating=sched, spool_id=sp_a,
    )
    pos = b.add_weld(pos, cur_dir, bore, joint_type="BW", shop_or_field="field", schedule_or_rating=sched, material=mat, spool_id=sp_b)

    # 5. Pipe -> Concentric Reducer -> reduced run -> Elbow #3 -> drop/offset -> Elbow #4 -> end Flange
    pos, _, _ = b.add_pipe(pos, cur_dir, _pick_length(rng, 24, 48), bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched, spool_id=sp_b)
    pos = b.add_weld(pos, cur_dir, bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat, spool_id=sp_b)
    pos = b.add_reducer(pos, cur_dir, bore, red_bore, skey="RCBW", desc=red_desc, material=spec["fitting_mat"], schedule_or_rating=sched, spool_id=sp_b)
    pos = b.add_weld(pos, cur_dir, red_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat, spool_id=sp_b)

    pos, _, _ = b.add_pipe(pos, cur_dir, _pick_length(rng, 24, 46), red_bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched, spool_id=sp_b)
    pos = b.add_weld(pos, cur_dir, red_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat, spool_id=sp_b)

    # Elbow #3 (elevation step or horizontal turn)
    leg3_len = _pick_length(rng, 26, 48)
    d3 = b.pick_turn_dir(pos, cur_dir, leg3_len, rng, elbow_radius=red_bore * 1.5, prefer_axes=((0.0, 0.0, -1.0), (0.0, 0.0, 1.0)))
    pos = b.add_elbow(pos, cur_dir, d3, red_bore, skey="ELBW", desc=elb_desc, material=spec["fitting_mat"], schedule_or_rating=sched, spool_id=sp_b)
    cur_dir = d3
    pos = b.add_weld(pos, cur_dir, red_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat, spool_id=sp_b)
    pos, _, _ = b.add_pipe(pos, cur_dir, leg3_len, red_bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched, spool_id=sp_b)

    # Elbow #4
    pos = b.add_weld(pos, cur_dir, red_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat, spool_id=sp_b)
    leg4_len = _pick_length(rng, 24, 48)
    d4 = b.pick_turn_dir(pos, cur_dir, leg4_len, rng, elbow_radius=red_bore * 1.5, forbid_z=True)
    pos = b.add_elbow(pos, cur_dir, d4, red_bore, skey="ELBW", desc=elb_desc, material=spec["fitting_mat"], schedule_or_rating=sched, spool_id=sp_b)
    cur_dir = d4
    pos = b.add_weld(pos, cur_dir, red_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat, spool_id=sp_b)
    pos, _, _ = b.add_pipe(pos, cur_dir, leg4_len, red_bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched, spool_id=sp_b)

    # End flange (field weld)
    pos = b.add_weld(pos, cur_dir, red_bore, joint_type="BW", shop_or_field="field", schedule_or_rating=sched, material=mat, spool_id=sp_b)
    b.add_flange(
        pos, cur_dir, red_bore, face_first=False, skey="FLWN", desc=flg_desc,
        material=spec["forged_mat"], schedule_or_rating=spec["flange_rating"], spool_id=sp_b,
    )

    # 6. Branch leg from TEE (with Elbow #5 -> flange)
    b_pos = b.add_weld(tee_branch_pt, t_bdir, branch_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat, spool_id=sp_a)
    b_pos, _, _ = b.add_pipe(b_pos, t_bdir, _pick_length(rng, 22, 42), branch_bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched, spool_id=sp_a)
    b_pos = b.add_weld(b_pos, t_bdir, branch_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat, spool_id=sp_a)
    b_leg2 = _pick_length(rng, 22, 40)
    b_d2 = b.pick_turn_dir(b_pos, t_bdir, b_leg2, rng, elbow_radius=branch_bore * 1.5)
    b_pos = b.add_elbow(b_pos, t_bdir, b_d2, branch_bore, skey="ELBW", desc=elb_desc, material=spec["fitting_mat"], schedule_or_rating=sched, spool_id=sp_a)
    t_bdir = b_d2
    b_pos = b.add_weld(b_pos, t_bdir, branch_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat, spool_id=sp_a)
    b_pos, _, _ = b.add_pipe(b_pos, t_bdir, b_leg2, branch_bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched, spool_id=sp_a)
    b_pos = b.add_weld(b_pos, t_bdir, branch_bore, joint_type="BW", shop_or_field="field", schedule_or_rating=sched, material=mat, spool_id=sp_a)
    b.add_flange(
        b_pos, t_bdir, branch_bore, face_first=False, skey="FLWN", desc=flg_desc,
        material=spec["forged_mat"], schedule_or_rating=spec["flange_rating"], spool_id=sp_a,
    )

    # 7. OLET stub on riser (OW + stub weld + cap)
    o_pos = b.add_olet(
        olet_centre, olet_dir, olet_bore, olet_len=max(2.5, bore * 0.5 + 1.0),
        skey="OLBW", desc=olet_desc, schedule_or_rating="3000#", material=spec["forged_mat"], spool_id=sp_a,
    )
    o_pos = b.add_weld(o_pos, olet_dir, olet_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating="SCH80", material=mat, spool_id=sp_a)
    o_pos, _, _ = b.add_pipe(o_pos, olet_dir, _pick_length(rng, 18, 28), olet_bore, desc=f"Pipe-{mat}-SCH80", material=mat, schedule_or_rating="SCH80", spool_id=sp_a)
    o_pos = b.add_weld(o_pos, olet_dir, olet_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating="SCH80", material=mat, spool_id=sp_a)
    b.add_cap(o_pos, olet_dir, olet_bore, skey="KAPL", desc=cap_desc, material=spec["fitting_mat"], schedule_or_rating="SCH80", spool_id=sp_a)


def _build_zero_weld_bolted(b: _SpoolBuilder, rng: random.Random, spec: dict[str, str], bore: float) -> None:
    """Archetype 6: Threaded & bolted non-welded spool (0 welds — tests false-positive resistance)."""
    rating = spec["fitting_rating"]
    frat = spec["flange_rating"]
    mat = spec["pipe_mat"]
    fmat = spec["forged_mat"]
    flg_desc = f"Threaded Flange RF {frat} {fmat}"
    elb_desc = f"Elbow 90 {rating} {fmat} (THD)"
    tee_desc = f"Equal Tee {rating} {fmat} (THD)"
    cap_desc = f"Cap {rating} {fmat} (THD)"
    val_desc = f"Ball Valve RF {frat} (FLG)"
    r_thd = max(1.5, bore * 1.25)

    pos: Vec3 = (0.0, 0.0, 90.0)
    cur_dir: Vec3 = rng.choice([(1.0, 0.0, 0.0), (0.0, 1.0, 0.0)])

    # Threaded flange (FL -> SC) -> threaded pipe -> threaded elbow -> threaded pipe -> threaded tee
    pos = b.add_flange(
        pos, cur_dir, bore, face_first=True, skey="FLSC", desc=flg_desc, pipe_conn="SC",
        material=fmat, schedule_or_rating=frat,
    )
    pos, _, _ = b.add_pipe(pos, cur_dir, _pick_length(rng, 22, 48), bore, conn="SC", desc=spec["pipe_desc"], material=mat, schedule_or_rating=spec["schedule"])

    run2 = _pick_length(rng, 24, 52)
    d1 = b.pick_turn_dir(pos, cur_dir, run2, rng, elbow_radius=r_thd, prefer_axes=((0.0, 0.0, 1.0),))
    pos = b.add_elbow(pos, cur_dir, d1, bore, radius=r_thd, conn="SC", skey="ELSC", desc=elb_desc, material=fmat, schedule_or_rating=rating)
    cur_dir = d1

    pos, _, _ = b.add_pipe(pos, cur_dir, run2, bore, conn="SC", desc=spec["pipe_desc"], material=mat, schedule_or_rating=spec["schedule"])
    b_dir = b.pick_branch_dir(pos, cur_dir, 36.0, rng)
    pos, branch_pt, _ = b.add_tee(
        pos, cur_dir, b_dir, bore, bore, conn="SC", skey="TESC", desc=tee_desc,
        material=fmat, schedule_or_rating=rating,
    )

    # Main run continues into bolted flanged valve assembly (Flange -> Flanged Valve -> Flange -> Pipe -> Cap)
    pos, _, _ = b.add_pipe(pos, cur_dir, _pick_length(rng, 20, 42), bore, conn="SC", desc=spec["pipe_desc"], material=mat, schedule_or_rating=spec["schedule"])
    pos = b.add_flange(
        pos, cur_dir, bore, face_first=False, skey="FLSC", desc=flg_desc, pipe_conn="SC",
        material=fmat, schedule_or_rating=frat,
    )
    pos = b.add_valve(
        pos, cur_dir, bore, conn="FL", skey="VBFL", desc=val_desc,
        material=fmat, schedule_or_rating=frat,
    )
    pos = b.add_flange(
        pos, cur_dir, bore, face_first=True, skey="FLSC", desc=flg_desc, pipe_conn="SC",
        material=fmat, schedule_or_rating=frat,
    )
    pos, _, _ = b.add_pipe(pos, cur_dir, _pick_length(rng, 20, 38), bore, conn="SC", desc=spec["pipe_desc"], material=mat, schedule_or_rating=spec["schedule"])
    b.add_cap(pos, cur_dir, bore, conn="SC", skey="KASC", desc=cap_desc, material=fmat, schedule_or_rating=rating)

    # Threaded branch leg -> elbow -> pipe -> threaded cap
    b_pos, _, _ = b.add_pipe(branch_pt, b_dir, _pick_length(rng, 18, 34), bore, conn="SC", desc=spec["pipe_desc"], material=mat, schedule_or_rating=spec["schedule"])
    b_len2 = _pick_length(rng, 18, 32)
    b_d2 = b.pick_turn_dir(b_pos, b_dir, b_len2, rng, elbow_radius=r_thd)
    b_pos = b.add_elbow(b_pos, b_dir, b_d2, bore, radius=r_thd, conn="SC", skey="ELSC", desc=elb_desc, material=fmat, schedule_or_rating=rating)
    b_pos, _, _ = b.add_pipe(b_pos, b_d2, b_len2, bore, conn="SC", desc=spec["pipe_desc"], material=mat, schedule_or_rating=spec["schedule"])
    b.add_cap(b_pos, b_d2, bore, conn="SC", skey="KASC", desc=cap_desc, material=fmat, schedule_or_rating=rating)


# ---------------------------------------------------------------------------
# V6 real-world piping realism archetypes (opt-in via V6_ARCHETYPES)
# ---------------------------------------------------------------------------

def _build_sw_valve_loop_spool(b: _SpoolBuilder, rng: random.Random, spec: dict[str, str], bore: float) -> None:
    """V6 Archetype: Rich small-bore (3/4"–2") socket-weld control/steam-trap/instrument loop
    with SW 90° elbows (2 SW each), SW tee (3 SW), SW gate/check valves (2 SW each),
    SW union or coupling (2 SW), SW flanges (1 SW each), optional SW swage (2 SW),
    and a 0-weld threaded hex plug on the vent/drain leg.
    """
    rating = spec["fitting_rating"]
    v_rating = spec["valve_rating"]
    f_rating = spec["flange_rating"]
    sched = spec["schedule"]
    mat = spec["pipe_mat"]
    fmat = spec["forged_mat"]
    sw_r = max(1.5, bore * 1.25)

    pos: Vec3 = (0.0, 0.0, 80.0)
    cur_dir: Vec3 = rng.choice([(1.0, 0.0, 0.0), (0.0, 1.0, 0.0)])

    # 1. Start SW flange (1 SW)
    pos = b.add_flange(
        pos, cur_dir, bore, face_first=True, skey="FLSW", desc=spec["flg_desc"],
        material=fmat, schedule_or_rating=f_rating,
    )
    pos = b.add_weld(pos, cur_dir, bore, joint_type="SW", shop_or_field="shop", schedule_or_rating=f_rating, material=mat)

    # 2. Pipe -> SW 90° Elbow #1 (2 SW)
    pos, _, _ = b.add_pipe(pos, cur_dir, _pick_length(rng, 20, 42), bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched)
    pos = b.add_weld(pos, cur_dir, bore, joint_type="SW", shop_or_field="shop", schedule_or_rating=rating, material=mat)
    leg1 = _pick_length(rng, 22, 44)
    d1 = b.pick_turn_dir(pos, cur_dir, leg1 + 14.0, rng, elbow_radius=sw_r, prefer_axes=((0.0, 0.0, 1.0),))
    pos = b.add_elbow(pos, cur_dir, d1, bore, radius=sw_r, skey="ELSW", desc=spec["ell_desc"], material=fmat, schedule_or_rating=rating)
    cur_dir = d1
    pos = b.add_weld(pos, cur_dir, bore, joint_type="SW", shop_or_field="shop", schedule_or_rating=rating, material=mat)

    # 3. Pipe -> SW Gate Valve (2 SW) -> Pipe -> SW Union or Coupling (2 SW)
    pos, _, _ = b.add_pipe(pos, cur_dir, _pick_length(rng, 16, 30), bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched)
    pos = b.add_weld(pos, cur_dir, bore, joint_type="SW", shop_or_field="shop", schedule_or_rating=v_rating, material=mat)
    pos = b.add_valve(pos, cur_dir, bore, conn="PL", skey="VGSW", desc=spec["valve_desc"], material=fmat, schedule_or_rating=v_rating)
    pos = b.add_weld(pos, cur_dir, bore, joint_type="SW", shop_or_field="shop", schedule_or_rating=v_rating, material=mat)

    pos, _, _ = b.add_pipe(pos, cur_dir, _pick_length(rng, 16, 28), bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched)
    pos = b.add_weld(pos, cur_dir, bore, joint_type="SW", shop_or_field="shop", schedule_or_rating=rating, material=mat)
    if rng.random() < 0.55:
        pos = b.add_coupling(
            pos, cur_dir, bore, block_type="UNION", length=2.5, conn="PL",
            skey="UNSW", desc=spec["union_desc"], material=fmat, schedule_or_rating=rating,
        )
    else:
        pos = b.add_coupling(
            pos, cur_dir, bore, block_type="COUPLING", length=2.5, conn="PL",
            skey="COSW", desc=spec["coupling_desc"], material=fmat, schedule_or_rating=rating,
        )
    pos = b.add_weld(pos, cur_dir, bore, joint_type="SW", shop_or_field="shop", schedule_or_rating=rating, material=mat)

    # 4. Pipe -> SW 90° Elbow #2 (2 SW)
    pos, _, _ = b.add_pipe(pos, cur_dir, _pick_length(rng, 18, 34), bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched)
    pos = b.add_weld(pos, cur_dir, bore, joint_type="SW", shop_or_field="shop", schedule_or_rating=rating, material=mat)
    leg2 = _pick_length(rng, 24, 46)
    d2 = b.pick_turn_dir(pos, cur_dir, leg2, rng, elbow_radius=sw_r, forbid_z=True)
    pos = b.add_elbow(pos, cur_dir, d2, bore, radius=sw_r, skey="ELSW", desc=spec["ell_desc"], material=fmat, schedule_or_rating=rating)
    cur_dir = d2
    pos = b.add_weld(pos, cur_dir, bore, joint_type="SW", shop_or_field="shop", schedule_or_rating=rating, material=mat)

    # 5. Pipe -> SW Tee (3 SW total: run in, run out, branch)
    pos, _, _ = b.add_pipe(pos, cur_dir, leg2, bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched)
    pos = b.add_weld(pos, cur_dir, bore, joint_type="SW", shop_or_field="shop", schedule_or_rating=rating, material=mat)
    b_dir = b.pick_branch_dir(pos, cur_dir, 40.0, rng)
    pos, branch_start, _ = b.add_tee(
        pos, cur_dir, b_dir, bore, bore, skey="TESW", desc=spec["tee_desc"],
        material=fmat, schedule_or_rating=rating,
    )
    pos = b.add_weld(pos, cur_dir, bore, joint_type="SW", shop_or_field="shop", schedule_or_rating=rating, material=mat)

    # 6. Main run continuation: optional SW Check Valve (2 SW) -> SW 90° Elbow #3 (2 SW) -> End SW Flange (1 SW)
    pos, _, _ = b.add_pipe(pos, cur_dir, _pick_length(rng, 18, 34), bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched)
    if rng.random() < 0.55:
        pos = b.add_weld(pos, cur_dir, bore, joint_type="SW", shop_or_field="shop", schedule_or_rating=v_rating, material=mat)
        pos = b.add_valve(pos, cur_dir, bore, conn="PL", skey="VCSW", desc=spec["check_valve_desc"], material=fmat, schedule_or_rating=v_rating)
        pos = b.add_weld(pos, cur_dir, bore, joint_type="SW", shop_or_field="shop", schedule_or_rating=v_rating, material=mat)
        pos, _, _ = b.add_pipe(pos, cur_dir, _pick_length(rng, 16, 30), bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched)

    pos = b.add_weld(pos, cur_dir, bore, joint_type="SW", shop_or_field="shop", schedule_or_rating=rating, material=mat)
    leg3 = _pick_length(rng, 20, 40)
    d3 = b.pick_turn_dir(pos, cur_dir, leg3, rng, elbow_radius=sw_r)
    pos = b.add_elbow(pos, cur_dir, d3, bore, radius=sw_r, skey="ELSW", desc=spec["ell_desc"], material=fmat, schedule_or_rating=rating)
    cur_dir = d3
    pos = b.add_weld(pos, cur_dir, bore, joint_type="SW", shop_or_field="shop", schedule_or_rating=rating, material=mat)

    pos, _, _ = b.add_pipe(pos, cur_dir, leg3, bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched)
    pos = b.add_weld(pos, cur_dir, bore, joint_type="SW", shop_or_field="field", schedule_or_rating=f_rating, material=mat)
    b.add_flange(
        pos, cur_dir, bore, face_first=False, skey="FLSW", desc=spec["flg_desc"],
        material=fmat, schedule_or_rating=f_rating,
    )

    # 7. Vent/drain leg from SW Tee:
    #    Tee branch SW weld (1 SW) -> Pipe -> [optional SW swage (2 SW) for >=1.5"]
    #    -> SWxTHD drain gate valve (1 SW on inlet, SC threaded outlet = 0 welds)
    #    -> 0-weld threaded hex plug!
    b_pos = b.add_weld(branch_start, b_dir, bore, joint_type="SW", shop_or_field="shop", schedule_or_rating=rating, material=mat)
    vent_bore = bore
    b_pos, _, _ = b.add_pipe(b_pos, b_dir, _pick_length(rng, 16, 28), vent_bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched)
    if bore >= 1.5 and rng.random() < 0.6:
        vent_bore = 0.75
        swage_desc = f"{spec['swage_desc']} {_format_nps(bore)}x{_format_nps(vent_bore)} SW"
        b_pos = b.add_weld(b_pos, b_dir, bore, joint_type="SW", shop_or_field="shop", schedule_or_rating=rating, material=mat)
        b_pos = b.add_reducer(
            b_pos, b_dir, bore, vent_bore, length=3.5, conn="PL", skey="RCSW",
            desc=swage_desc, material=fmat, schedule_or_rating=rating,
        )
        b_pos = b.add_weld(b_pos, b_dir, vent_bore, joint_type="SW", shop_or_field="shop", schedule_or_rating=rating, material=mat)
        b_pos, _, _ = b.add_pipe(b_pos, b_dir, _pick_length(rng, 12, 20), vent_bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched)

    b_pos = b.add_weld(b_pos, b_dir, vent_bore, joint_type="SW", shop_or_field="shop", schedule_or_rating=v_rating, material=mat)
    b_pos = b.add_valve(
        b_pos, b_dir, vent_bore, conn="PL", conn_out="SC", skey="VGSW",
        desc=spec["drain_valve_desc"], material=fmat, schedule_or_rating=v_rating,
    )
    # 0-weld threaded hex plug screwed into drain valve outlet
    b.add_cap(
        b_pos, b_dir, vent_bore, conn="SC", skey="KASC",
        desc=spec["plug_desc"], material=fmat, schedule_or_rating=rating,
    )


def _build_flanged_valve_and_inst_spool(b: _SpoolBuilder, rng: random.Random, spec: dict[str, str], bore: float) -> None:
    """V6 Archetype: Process spool (2"–8") featuring 0-weld bolted/threaded inline components:
    - Flanged gate/plug/control valve mated between two WN flanges (welds ONLY on 2 WN flange backs, 0 on valve body)
    - Concentric or eccentric reducer (2 BW welds — both ends)
    - Threadolet (TOL) on header run (1 OW weld at run ONLY — 0 welds on threaded hex plug)
    - Optional bolted flanged instrument / magnetic level gage nozzle (weld ONLY at WN flange neck, 0 on instrument)
    """
    sched = spec["schedule"]
    frat = spec["flange_rating"]
    mat = spec["pipe_mat"]
    fmat = spec["forged_mat"]
    fit_mat = spec["fitting_mat"]

    red_map = {8.0: 6.0, 6.0: 4.0, 4.0: 3.0, 3.0: 2.0, 2.0: 1.5}
    red_bore = red_map.get(bore, 2.0)
    tol_bore = 0.75 if bore >= 2.0 else 0.5

    flg_desc = f"Weld Neck Flange RF {sched} {frat}"
    elb_desc = f"Elbow 90 LR {sched} (BW)"
    valve_kind, valve_skey = rng.choice([
        ("GATE VALVE", "VGFL"),
        ("PLUG VALVE", "VPFL"),
        ("CONTROL VALVE", "VBFL"),
    ])
    val_desc = f"{valve_kind} {frat} RF FLG {fmat}"

    use_eccentric = rng.random() < 0.5
    if use_eccentric:
        red_desc = f"Eccentric Reducer {_format_nps(bore)}x{_format_nps(red_bore)} {sched} (BW)"
        red_skey = "REBW"
    else:
        red_desc = f"Concentric Reducer {_format_nps(bore)}x{_format_nps(red_bore)} {sched} (BW)"
        red_skey = "RCBW"

    tol_desc = f"THREDOLET {_format_nps(bore)}x{_format_nps(tol_bore)} 3000# {fmat}"
    plug_desc = f"HEX PLUG 3000# THD {fmat}"
    inst_label = rng.choice(["MAGNETIC LEVEL GAGE", "PRESSURE TRANSMITTER", "VORTEX FLOW METER"])
    inst_desc = f"{inst_label} {frat} RF FLG"

    pos: Vec3 = (0.0, 0.0, 100.0)
    cur_dir: Vec3 = rng.choice([(1.0, 0.0, 0.0), (0.0, 1.0, 0.0)])

    # 1. Start WN Flange (1 BW)
    pos = b.add_flange(
        pos, cur_dir, bore, face_first=True, skey="FLWN", desc=flg_desc,
        material=fmat, schedule_or_rating=frat,
    )
    pos = b.add_weld(pos, cur_dir, bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)

    # 2. Pipe -> BW 90° Elbow #1 (2 BW)
    pos, _, _ = b.add_pipe(pos, cur_dir, _pick_length(rng, 26, 48), bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched)
    pos = b.add_weld(pos, cur_dir, bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)
    hdr_len = _pick_length(rng, 44, 72)
    d1 = b.pick_turn_dir(
        pos, cur_dir, hdr_len + 36.0, rng, elbow_radius=bore * 1.5,
        prefer_axes=((0.0, 1.0, 0.0), (1.0, 0.0, 0.0)), forbid_z=True,
    )
    pos = b.add_elbow(pos, cur_dir, d1, bore, skey="ELBW", desc=elb_desc, material=fit_mat, schedule_or_rating=sched)
    cur_dir = d1
    pos = b.add_weld(pos, cur_dir, bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)

    # 3. Header pipe hosting Threadolet (TOL) -> 1 OW weld ONLY + 0-weld threaded hex plug
    pos, hdr_start, hdr_end = b.add_pipe(pos, cur_dir, hdr_len, bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched)
    tol_centre = _vadd(hdr_start, _vscale(_vsub(hdr_end, hdr_start), rng.uniform(0.42, 0.58)))
    tol_dir = b.pick_branch_dir(tol_centre, cur_dir, 14.0, rng)
    tol_branch = b.add_olet(
        tol_centre, tol_dir, tol_bore, olet_len=max(2.5, bore * 0.5 + 1.0),
        conn="SC", skey="OLSC", desc=tol_desc, schedule_or_rating="3000#", material=fmat,
    )
    # 0-weld threaded hex plug on TOL branch
    b.add_cap(
        tol_branch, tol_dir, tol_bore, conn="SC", skey="KASC",
        desc=plug_desc, material=fmat, schedule_or_rating="3000#",
    )

    # 4. Bolted flanged valve between two WN flanges:
    #    1 BW on upstream WN flange back -> 0 on valve body -> 1 BW on downstream WN flange back
    pos = b.add_weld(pos, cur_dir, bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)
    pos = b.add_flange(
        pos, cur_dir, bore, face_first=False, skey="FLWN", desc=flg_desc,
        material=fmat, schedule_or_rating=frat,
    )
    pos = b.add_valve(
        pos, cur_dir, bore, conn="FL", skey=valve_skey, desc=val_desc,
        material=fmat, schedule_or_rating=frat,
    )
    pos = b.add_flange(
        pos, cur_dir, bore, face_first=True, skey="FLWN", desc=flg_desc,
        material=fmat, schedule_or_rating=frat,
    )
    pos = b.add_weld(pos, cur_dir, bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)

    # 5. Pipe -> Concentric/Eccentric Reducer (2 BW welds — both ends!)
    pos, _, _ = b.add_pipe(pos, cur_dir, _pick_length(rng, 22, 42), bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched)
    pos = b.add_weld(pos, cur_dir, bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)
    pos = b.add_reducer(
        pos, cur_dir, bore, red_bore, eccentric=use_eccentric, skey=red_skey,
        desc=red_desc, material=fit_mat, schedule_or_rating=sched,
    )
    pos = b.add_weld(pos, cur_dir, red_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)

    # 6. Reduced pipe -> BW 90° Elbow #2 (2 BW) -> Reduced pipe
    pos, _, _ = b.add_pipe(pos, cur_dir, _pick_length(rng, 20, 40), red_bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched)
    pos = b.add_weld(pos, cur_dir, red_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)
    tail_len = _pick_length(rng, 24, 46)
    d2 = b.pick_turn_dir(pos, cur_dir, tail_len + 14.0, rng, elbow_radius=red_bore * 1.5, prefer_axes=((0.0, 0.0, 1.0),))
    pos = b.add_elbow(pos, cur_dir, d2, red_bore, skey="ELBW", desc=elb_desc, material=fit_mat, schedule_or_rating=sched)
    cur_dir = d2
    pos = b.add_weld(pos, cur_dir, red_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)
    pos, _, _ = b.add_pipe(pos, cur_dir, tail_len, red_bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched)

    # 7. End WN Flange (1 BW) + optional 0-weld bolted flanged instrument / magnetic level gage
    pos = b.add_weld(pos, cur_dir, red_bore, joint_type="BW", shop_or_field="field", schedule_or_rating=sched, material=mat)
    pos = b.add_flange(
        pos, cur_dir, red_bore, face_first=False, skey="FLWN", desc=flg_desc,
        material=fmat, schedule_or_rating=frat,
    )
    if rng.random() < 0.75:
        b.add_instrument(
            pos, cur_dir, red_bore, length=8.5, conn="FL", skey="IIFL",
            desc=inst_desc, material=fmat, schedule_or_rating=frat,
        )


def _build_clean_elbow_chain_spool(b: _SpoolBuilder, rng: random.Random, spec: dict[str, str], bore: float) -> None:
    """V6 Archetype: Clean multi-elbow (3–5 x 90°/45° elbows + optional reducer/cap)
    process or hygienic tube spool — ideal for dotless --hide-weld-symbols training,
    where every elbow receives 2 BW welds and every reducer receives 2 BW welds.
    """
    sched = spec["schedule"]
    mat = spec["pipe_mat"]
    fit_mat = spec["fitting_mat"]
    fmat = spec["forged_mat"]
    frat = spec["flange_rating"]

    is_hygienic = "HYGIENIC" in spec["pipe_desc"].upper()
    flg_desc = f"Weld Neck Flange RF {sched} {frat}"
    ell90_desc = f"ELBOW 90 DEG {sched} HYGIENIC (BW)" if is_hygienic else f"Elbow 90 LR {sched} (BW)"
    ell45_desc = f"ELBOW 45 DEG {sched} HYGIENIC (BW)" if is_hygienic else f"Elbow 45 LR {sched} (BW)"
    cap_desc = f"CAP {sched} HYGIENIC (BW)" if is_hygienic else f"Cap {sched} (BW)"

    red_map = {6.0: 4.0, 4.0: 3.0, 3.0: 2.0, 2.0: 1.5}
    has_reducer = bore in red_map and rng.random() < 0.65
    red_bore = red_map.get(bore, bore)
    red_desc = (
        f"REDUCER CONC {_format_nps(bore)}x{_format_nps(red_bore)} {sched} HYGIENIC (BW)"
        if is_hygienic
        else f"Concentric Reducer {_format_nps(bore)}x{_format_nps(red_bore)} {sched} (BW)"
    )

    n_elbows = rng.choice([3, 4, 5])
    use_45_pair = (n_elbows >= 4) and (rng.random() < 0.5)
    reducer_after_idx = (n_elbows // 2) if has_reducer else -1

    pos: Vec3 = (0.0, 0.0, 100.0)
    cur_dir: Vec3 = rng.choice([(1.0, 0.0, 0.0), (0.0, 1.0, 0.0)])
    cur_bore = bore

    # Start WN Flange (1 BW)
    pos = b.add_flange(
        pos, cur_dir, cur_bore, face_first=True, skey="FLWN", desc=flg_desc,
        material=fmat, schedule_or_rating=frat,
    )
    pos = b.add_weld(pos, cur_dir, cur_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)

    elbows_done = 0
    did_45_pair = False
    while elbows_done < n_elbows:
        run_len = _pick_length(rng, 24, 56)
        pos, _, _ = b.add_pipe(pos, cur_dir, run_len, cur_bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched)

        # Insert optional concentric reducer mid-chain (2 BW welds)
        if has_reducer and elbows_done == reducer_after_idx and cur_bore == bore:
            pos = b.add_weld(pos, cur_dir, bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)
            pos = b.add_reducer(
                pos, cur_dir, bore, red_bore, skey="RCBW", desc=red_desc,
                material=fit_mat, schedule_or_rating=sched,
            )
            cur_bore = red_bore
            pos = b.add_weld(pos, cur_dir, cur_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)
            pos, _, _ = b.add_pipe(pos, cur_dir, _pick_length(rng, 20, 42), cur_bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched)

        # Optionally emit a clean 45° planar riser offset pair (2 x 45° elbows = 4 BW welds)
        if use_45_pair and (not did_45_pair) and (n_elbows - elbows_done >= 2) and abs(cur_dir[2]) < 0.5:
            did_45_pair = True
            inv_s2 = math.sqrt(0.5)
            orth_up: Vec3 = (0.0, 0.0, 1.0)
            diag_dir: Vec3 = _vadd(_vscale(cur_dir, inv_s2), _vscale(orth_up, inv_s2))

            # 45° elbow #1 (2 BW)
            pos = b.add_weld(pos, cur_dir, cur_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)
            pos = b.add_elbow(
                pos, cur_dir, diag_dir, cur_bore, angle_deg=45, skey="ELBW",
                desc=ell45_desc, material=fit_mat, schedule_or_rating=sched,
            )
            pos = b.add_weld(pos, diag_dir, cur_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)

            # Diagonal pipe run
            pos, _, _ = b.add_pipe(pos, diag_dir, _pick_length(rng, 26, 44), cur_bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched)

            # 45° elbow #2 returning to horizontal cur_dir (2 BW)
            pos = b.add_weld(pos, diag_dir, cur_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)
            pos = b.add_elbow(
                pos, diag_dir, cur_dir, cur_bore, angle_deg=45, skey="ELBW",
                desc=ell45_desc, material=fit_mat, schedule_or_rating=sched,
            )
            pos = b.add_weld(pos, cur_dir, cur_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)
            elbows_done += 2
            continue

        # Standard 90° BW elbow (2 BW)
        pos = b.add_weld(pos, cur_dir, cur_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)
        next_len = _pick_length(rng, 24, 52)
        next_dir = b.pick_turn_dir(
            pos, cur_dir, next_len, rng, elbow_radius=cur_bore * 1.5,
            prefer_axes=((0.0, 0.0, 1.0), (0.0, 1.0, 0.0), (1.0, 0.0, 0.0)),
            require_z=(elbows_done == 0 and not use_45_pair and rng.random() < 0.5),
        )
        pos = b.add_elbow(
            pos, cur_dir, next_dir, cur_bore, skey="ELBW", desc=ell90_desc,
            material=fit_mat, schedule_or_rating=sched,
        )
        cur_dir = next_dir
        pos = b.add_weld(pos, cur_dir, cur_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)
        elbows_done += 1

    # Final run -> End Cap or WN Flange (1 BW)
    pos, _, _ = b.add_pipe(pos, cur_dir, _pick_length(rng, 24, 52), cur_bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched)
    end_sof = rng.choice(["shop", "field"])
    pos = b.add_weld(pos, cur_dir, cur_bore, joint_type="BW", shop_or_field=end_sof, schedule_or_rating=sched, material=mat)
    if rng.random() < 0.5:
        b.add_cap(pos, cur_dir, cur_bore, skey="KAPL", desc=cap_desc, material=fit_mat, schedule_or_rating=sched)
    else:
        b.add_flange(
            pos, cur_dir, cur_bore, face_first=False, skey="FLWN", desc=flg_desc,
            material=fmat, schedule_or_rating=frat,
        )


# ---------------------------------------------------------------------------
# V7 real-world piping realism archetypes (opt-in via V7_ARCHETYPES)
# ---------------------------------------------------------------------------

def _pick_45_offset_dir(cur_dir: Vec3, rng: random.Random, *, rolling: bool) -> Vec3:
    """Return a unit 3D direction at exact 45° to horizontal ``cur_dir``.

    When ``rolling=True``, combines horizontal + vertical displacement so the
    offset rolls in 3D space while maximizing 2D isometric visibility.
    """
    inv_s2 = math.sqrt(0.5)
    orth_z: Vec3 = (0.0, 0.0, 1.0)
    if not rolling:
        return _vadd(_vscale(cur_dir, inv_s2), _vscale(orth_z, inv_s2))

    # Perpendicular horizontal candidates
    horiz_cands = [d for d in ((1.0, 0.0, 0.0), (-1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, -1.0, 0.0))
                   if abs(_vdot(d, cur_dir)) < 1e-6]
    # Pick horizontal roll sign that yields the clearest 2D isometric projection
    scored: list[tuple[float, float, Vec3]] = []
    for h_dir in horiz_cands:
        trans = _vadd(_vscale(h_dir, inv_s2), _vscale(orth_z, inv_s2))
        diag = _vadd(_vscale(cur_dir, inv_s2), _vscale(trans, inv_s2))
        p2 = _iso_2d(diag)
        proj_len = math.hypot(p2[0], p2[1])
        # Avoid nearly vertical 2D projections (which look like a riser)
        horiz_comp = abs(p2[0])
        scored.append((proj_len + 0.5 * horiz_comp, rng.random(), diag))
    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return scored[0][2]


def _build_fitting_to_fitting_spool(b: _SpoolBuilder, rng: random.Random, spec: dict[str, str], bore: float) -> None:
    """V7 Archetype: Process spool (2"–20") exercising direct fitting-to-fitting welded seams
    (ZERO pipe between adjacent fittings) plus a 45° rolling/vertical offset pair:
    - Direct WN FLANGE -> CONCENTRIC/ECCENTRIC REDUCER (1 shared BW weld)
    - Direct REDUCER -> 90° ELBOW (or TEE -> REDUCER) (1 shared BW weld)
    - Pair of 45° elbows forming a rolling/vertical offset (2 BW welds per 45° elbow)
    - Direct 90° ELBOW -> WN FLANGE at exit (1 shared BW weld)
    - Optional TOL or WOL olet on the main run
    """
    sched = spec["schedule"]
    frat = spec["flange_rating"]
    mat = spec["pipe_mat"]
    fit_mat = spec["fitting_mat"]
    fmat = spec["forged_mat"]

    red_map = {
        20.0: 16.0,
        16.0: 12.0,
        12.0: 8.0,
        8.0: 6.0,
        6.0: 4.0,
        4.0: 3.0,
        3.0: 2.0,
        2.0: 1.5,
    }
    red_bore = red_map.get(bore, 1.5)
    red_bore2 = red_map.get(red_bore)

    flg_desc = f"Weld Neck Flange RF {sched} {frat}"
    ell90_desc = f"Elbow 90 LR {sched} (BW)"
    ell45_desc = f"Elbow 45 LR {sched} (BW)"
    cap_desc = f"Cap {sched} (BW)"

    use_ecc = rng.random() < 0.5
    red1_skey = "REBW" if use_ecc else "RCBW"
    red1_desc = (
        f"Eccentric Reducer {_format_nps(bore)}x{_format_nps(red_bore)} {sched} (BW)"
        if use_ecc
        else f"Concentric Reducer {_format_nps(bore)}x{_format_nps(red_bore)} {sched} (BW)"
    )

    # Variant B (TEE -> REDUCER direct seam) when bore >= 3" and randomly chosen
    use_tee_to_red = (red_bore2 is not None) and (bore >= 3.0) and (rng.random() < 0.45)

    def _run_len(b_in: float, lo_mult: float = 3.0, hi_mult: float = 4.5, lo_min: int = 28, hi_min: int = 52) -> float:
        lo = max(lo_min, int(b_in * lo_mult))
        hi = max(hi_min, int(b_in * hi_mult))
        if hi <= lo:
            hi = lo + 12
        return _pick_length(rng, lo, hi)

    pos: Vec3 = (0.0, 0.0, 100.0)
    cur_dir: Vec3 = rng.choice([(1.0, 0.0, 0.0), (0.0, 1.0, 0.0)])

    # 1. Direct Seam #1: WN FLANGE -> (1 shared BW) -> CONCENTRIC/ECCENTRIC REDUCER (ZERO pipe!)
    pos = b.add_flange(
        pos, cur_dir, bore, face_first=True, skey="FLWN", desc=flg_desc,
        material=fmat, schedule_or_rating=frat,
    )
    pos = b.add_weld(pos, cur_dir, bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)
    pos = b.add_reducer(
        pos, cur_dir, bore, red_bore, eccentric=use_ecc, skey=red1_skey,
        desc=red1_desc, material=fit_mat, schedule_or_rating=sched,
    )
    cur_bore = red_bore

    tee_branch_info: tuple[Vec3, Vec3, float] | None = None

    if use_tee_to_red:
        assert red_bore2 is not None
        # Pipe -> TEE -> Direct Seam #2: TEE -> (1 shared BW) -> REDUCER #2 (ZERO pipe!)
        pos = b.add_weld(pos, cur_dir, cur_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)
        pos, _, _ = b.add_pipe(pos, cur_dir, _run_len(cur_bore, 2.5, 4.0, 26, 48), cur_bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched)
        pos = b.add_weld(pos, cur_dir, cur_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)

        branch_bore = rng.choice([cur_bore, red_bore2])
        tee_desc = (
            f"Equal Tee {sched} (BW)" if branch_bore == cur_bore
            else f"Reducing Tee {_format_nps(cur_bore)}x{_format_nps(branch_bore)} {sched} (BW)"
        )
        t_bdir = b.pick_branch_dir(pos, cur_dir, max(36.0, cur_bore * 4.0), rng)
        pos, tee_branch_pt, _ = b.add_tee(
            pos, cur_dir, t_bdir, cur_bore, branch_bore, skey="TEBW", desc=tee_desc,
            material=fit_mat, schedule_or_rating=sched,
        )
        tee_branch_info = (tee_branch_pt, t_bdir, branch_bore)

        # Shared BW weld directly between TEE run outlet and REDUCER #2 inlet
        pos = b.add_weld(pos, cur_dir, cur_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)
        red2_desc = f"Concentric Reducer {_format_nps(cur_bore)}x{_format_nps(red_bore2)} {sched} (BW)"
        pos = b.add_reducer(
            pos, cur_dir, cur_bore, red_bore2, eccentric=False, skey="RCBW",
            desc=red2_desc, material=fit_mat, schedule_or_rating=sched,
        )
        cur_bore = red_bore2
        pos = b.add_weld(pos, cur_dir, cur_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)
    else:
        # Direct Seam #2: REDUCER -> (1 shared BW) -> 90° ELBOW (ZERO pipe!)
        pos = b.add_weld(pos, cur_dir, cur_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)
        d1 = b.pick_turn_dir(
            pos, cur_dir, _run_len(cur_bore, 3.0, 4.5, 36, 56), rng,
            elbow_radius=cur_bore * 1.5, forbid_z=True,
        )
        pos = b.add_elbow(
            pos, cur_dir, d1, cur_bore, skey="ELBW", desc=ell90_desc,
            material=fit_mat, schedule_or_rating=sched,
        )
        cur_dir = d1
        pos = b.add_weld(pos, cur_dir, cur_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)

    # 2. Main horizontal pipe run (hosts optional TOL or WOL olet)
    main_len = _run_len(cur_bore, 3.5, 5.2, 40, 66)
    pos, main_start, main_end = b.add_pipe(
        pos, cur_dir, main_len, cur_bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched,
    )
    main_dir = cur_dir
    main_bore = cur_bore

    # 3. Pair of 45° elbows forming a rolling (or vertical) offset (2 BW welds per 45° elbow = 4 BW)
    use_rolling = rng.random() < 0.7
    diag_dir = _pick_45_offset_dir(cur_dir, rng, rolling=use_rolling)
    diag_len = _run_len(cur_bore, 2.5, 3.8, 26, 46)

    pos = b.add_weld(pos, cur_dir, cur_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)
    pos = b.add_elbow(
        pos, cur_dir, diag_dir, cur_bore, angle_deg=45, skey="ELBW", desc=ell45_desc,
        material=fit_mat, schedule_or_rating=sched,
    )
    pos = b.add_weld(pos, diag_dir, cur_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)

    pos, _, _ = b.add_pipe(pos, diag_dir, diag_len, cur_bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched)

    pos = b.add_weld(pos, diag_dir, cur_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)
    pos = b.add_elbow(
        pos, diag_dir, cur_dir, cur_bore, angle_deg=45, skey="ELBW", desc=ell45_desc,
        material=fit_mat, schedule_or_rating=sched,
    )
    pos = b.add_weld(pos, cur_dir, cur_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)

    # 4. Tail pipe -> Exit 90° ELBOW -> Direct Seam #3: ELBOW -> (1 shared BW) -> WN FLANGE (ZERO pipe!)
    tail_len = _run_len(cur_bore, 2.5, 4.0, 26, 48)
    pos, _, _ = b.add_pipe(pos, cur_dir, tail_len, cur_bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched)
    pos = b.add_weld(pos, cur_dir, cur_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)

    exit_dir = b.pick_turn_dir(
        pos, cur_dir, max(24.0, cur_bore * 2.5), rng,
        elbow_radius=cur_bore * 1.5,
        prefer_axes=((0.0, 0.0, 1.0), (0.0, 1.0, 0.0), (1.0, 0.0, 0.0)),
    )
    pos = b.add_elbow(
        pos, cur_dir, exit_dir, cur_bore, skey="ELBW", desc=ell90_desc,
        material=fit_mat, schedule_or_rating=sched,
    )
    cur_dir = exit_dir
    exit_sof = rng.choice(["shop", "field"])
    pos = b.add_weld(pos, cur_dir, cur_bore, joint_type="BW", shop_or_field=exit_sof, schedule_or_rating=sched, material=mat)
    b.add_flange(
        pos, cur_dir, cur_bore, face_first=False, skey="FLWN", desc=flg_desc,
        material=fmat, schedule_or_rating=frat,
    )

    # 5. Complete TEE branch leg (if Variant B)
    if tee_branch_info is not None:
        tb_pt, tb_dir, tb_bore = tee_branch_info
        b_pos = b.add_weld(tb_pt, tb_dir, tb_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)
        b_pos, _, _ = b.add_pipe(
            b_pos, tb_dir, _run_len(tb_bore, 2.5, 3.8, 22, 42), tb_bore,
            desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched,
        )
        b_pos = b.add_weld(b_pos, tb_dir, tb_bore, joint_type="BW", shop_or_field="field", schedule_or_rating=sched, material=mat)
        if rng.random() < 0.55:
            b.add_flange(
                b_pos, tb_dir, tb_bore, face_first=False, skey="FLWN", desc=flg_desc,
                material=fmat, schedule_or_rating=frat,
            )
        else:
            b.add_cap(b_pos, tb_dir, tb_bore, skey="KAPL", desc=cap_desc, material=fit_mat, schedule_or_rating=sched)

    # 6. Optional TOL or WOL olet on the main run
    if rng.random() < 0.7:
        olet_centre = _vadd(main_start, _vscale(_vsub(main_end, main_start), rng.uniform(0.42, 0.58)))
        olet_kind = rng.choice(["TOL", "WOL"])
        if olet_kind == "TOL":
            tol_bore = 0.75 if main_bore <= 6.0 else 1.0
            o_dir = b.pick_branch_dir(olet_centre, main_dir, 14.0, rng)
            tol_desc = f"THREDOLET {_format_nps(main_bore)}x{_format_nps(tol_bore)} 3000# {fmat}"
            plug_desc = f"HEX PLUG 3000# THD {fmat}"
            o_pos = b.add_olet(
                olet_centre, o_dir, tol_bore, olet_len=max(2.5, main_bore * 0.5 + 1.0),
                conn="SC", skey="OLSC", desc=tol_desc, schedule_or_rating="3000#", material=fmat,
            )
            b.add_cap(
                o_pos, o_dir, tol_bore, conn="SC", skey="KASC",
                desc=plug_desc, material=fmat, schedule_or_rating="3000#",
            )
        else:
            wol_bore = 1.0 if main_bore <= 2.0 else (1.5 if main_bore <= 4.0 else 2.0)
            o_len = _pick_length(rng, 18, 32)
            o_dir = b.pick_branch_dir(olet_centre, main_dir, o_len + 10.0, rng)
            wol_desc = f"Weld-o-let, 3000#, {fmat}"
            o_pos = b.add_olet(
                olet_centre, o_dir, wol_bore, olet_len=max(2.5, main_bore * 0.5 + 1.0),
                conn="PL", skey="OLBW", desc=wol_desc, schedule_or_rating="3000#", material=fmat,
            )
            o_pos = b.add_weld(o_pos, o_dir, wol_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating="SCH80", material=mat)
            o_pos, _, _ = b.add_pipe(
                o_pos, o_dir, o_len, wol_bore,
                desc=f"Pipe-{mat}-SCH80", material=mat, schedule_or_rating="SCH80",
            )
            o_pos = b.add_weld(o_pos, o_dir, wol_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating="SCH80", material=mat)
            b.add_cap(
                o_pos, o_dir, wol_bore, skey="KAPL", desc="Cap SCH80 (BW)",
                material=fit_mat, schedule_or_rating="SCH80",
            )


def _build_mixed_bw_sw_tap_spool(b: _SpoolBuilder, rng: random.Random, spec: dict[str, str], bore: float) -> None:
    """V7 Archetype: Large-bore (3"–16") Butt-Weld process main (with 90°/45° BW elbows,
    BW tee or reducer, and WN flanges) PLUS 1 to 2 small-bore (3/4", 1", or 1.5")
    Socket-Weld instrument/drain/vent taps directly off the BW main:
    - SOCKOLET 3000# (1 OW run weld + 1 SW branch socket weld)
    - Short 3"/6" PIPE XS nipple
    - SW GATE VALVE 800# (2 SW) or SWxTHD GATE VALVE 800# (1 SW)
    - Ending in HEX PLUG 3000# THD (0 welds) OR SW 90° ELL 3000# + SW FLANGE 150# (2 SW + 1 SW)
    """
    sched = spec["schedule"]
    frat = spec["flange_rating"]
    mat = spec["pipe_mat"]
    fit_mat = spec["fitting_mat"]
    fmat = spec["forged_mat"]

    # Match small-bore 3000# SW material family to main BW process spec
    if "A312" in mat or "SS" in spec["spec"]:
        sw_spec = SMALL_BORE_SW_SPECS[2]  # SS300-80S-SW (3000# fittings, 800# valves)
    else:
        sw_spec = SMALL_BORE_SW_SPECS[0]  # CS150XS-SW (PIPE XS, 3000# SW, 800# valves, 150# SW flg)

    sw_rating = sw_spec["fitting_rating"]   # 3000#
    sw_v_rating = sw_spec["valve_rating"]   # 800#
    sw_f_rating = "150#"
    sw_flg_desc = (
        f"FLG SW 150# RF SS 316L {sw_spec['schedule']}"
        if "316L" in sw_spec["forged_mat"]
        else sw_spec["flg_desc"]
    )
    sw_pipe_mat = sw_spec["pipe_mat"]
    sw_fmat = sw_spec["forged_mat"]
    sw_pipe_desc = sw_spec["pipe_desc"]
    sw_pipe_sched = sw_spec["schedule"]

    flg_desc = f"Weld Neck Flange RF {sched} {frat}"
    ell90_desc = f"Elbow 90 LR {sched} (BW)"
    ell45_desc = f"Elbow 45 LR {sched} (BW)"
    cap_desc = f"Cap {sched} (BW)"

    red_map = {16.0: 12.0, 12.0: 8.0, 8.0: 6.0, 6.0: 4.0, 4.0: 3.0, 3.0: 2.0}
    red_bore = red_map.get(bore, 2.0)

    def _run_len(b_in: float, lo_mult: float = 2.0, hi_mult: float = 3.0, lo_min: int = 24, hi_min: int = 40) -> float:
        lo = min(44, max(lo_min, int(b_in * lo_mult)))
        hi = min(56, max(hi_min, int(b_in * hi_mult)))
        if hi <= lo:
            hi = lo + 8
        return _pick_length(rng, lo, hi)

    pos: Vec3 = (0.0, 0.0, 100.0)
    cur_dir: Vec3 = rng.choice([(1.0, 0.0, 0.0), (0.0, 1.0, 0.0)])
    cur_bore = bore

    # 1. Start WN Flange (1 BW) -> Pipe #1 (hosts Tap #1)
    pos = b.add_flange(
        pos, cur_dir, cur_bore, face_first=True, skey="FLWN", desc=flg_desc,
        material=fmat, schedule_or_rating=frat,
    )
    pos = b.add_weld(pos, cur_dir, cur_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)
    pos, p1_start, p1_end = b.add_pipe(
        pos, cur_dir, _run_len(cur_bore, 2.4, 3.4, 30, 44), cur_bore,
        desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched,
    )
    tap_hosts: list[tuple[Vec3, Vec3, Vec3, float]] = [(p1_start, p1_end, cur_dir, cur_bore)]

    use_tee = rng.random() < 0.5
    if use_tee:
        # BW 90° Elbow #1 -> Pipe #2 (hosts Tap #2) -> BW Tee -> Tail -> End WN Flange
        pos = b.add_weld(pos, cur_dir, cur_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)
        run2_len = _run_len(cur_bore, 2.4, 3.4, 30, 44)
        d1 = b.pick_turn_dir(pos, cur_dir, run2_len, rng, elbow_radius=cur_bore * 1.5, forbid_z=True)
        pos = b.add_elbow(pos, cur_dir, d1, cur_bore, skey="ELBW", desc=ell90_desc, material=fit_mat, schedule_or_rating=sched)
        cur_dir = d1
        pos = b.add_weld(pos, cur_dir, cur_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)

        pos, p2_start, p2_end = b.add_pipe(pos, cur_dir, run2_len, cur_bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched)
        tap_hosts.append((p2_start, p2_end, cur_dir, cur_bore))

        # BW Tee (3 BW welds)
        pos = b.add_weld(pos, cur_dir, cur_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)
        branch_bore = rng.choice([cur_bore, red_bore])
        tee_desc = (
            f"Equal Tee {sched} (BW)" if branch_bore == cur_bore
            else f"Reducing Tee {_format_nps(cur_bore)}x{_format_nps(branch_bore)} {sched} (BW)"
        )
        t_bdir = b.pick_branch_dir(pos, cur_dir, max(30.0, cur_bore * 3.0), rng)
        pos, tee_branch_pt, _ = b.add_tee(
            pos, cur_dir, t_bdir, cur_bore, branch_bore, skey="TEBW", desc=tee_desc,
            material=fit_mat, schedule_or_rating=sched,
        )
        pos = b.add_weld(pos, cur_dir, cur_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)

        pos, _, _ = b.add_pipe(pos, cur_dir, _run_len(cur_bore, 1.8, 2.8, 22, 36), cur_bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched)
        pos = b.add_weld(pos, cur_dir, cur_bore, joint_type="BW", shop_or_field="field", schedule_or_rating=sched, material=mat)
        b.add_flange(pos, cur_dir, cur_bore, face_first=False, skey="FLWN", desc=flg_desc, material=fmat, schedule_or_rating=frat)

        # BW Tee branch leg -> WN Flange (or BW Cap)
        b_pos = b.add_weld(tee_branch_pt, t_bdir, branch_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)
        b_pos, _, _ = b.add_pipe(
            b_pos, t_bdir, _run_len(branch_bore, 1.8, 2.8, 20, 34), branch_bore,
            desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched,
        )
        b_pos = b.add_weld(b_pos, t_bdir, branch_bore, joint_type="BW", shop_or_field="field", schedule_or_rating=sched, material=mat)
        if rng.random() < 0.6:
            b.add_flange(b_pos, t_bdir, branch_bore, face_first=False, skey="FLWN", desc=flg_desc, material=fmat, schedule_or_rating=frat)
        else:
            b.add_cap(b_pos, t_bdir, branch_bore, skey="KAPL", desc=cap_desc, material=fit_mat, schedule_or_rating=sched)
    else:
        # 45° BW elbow horizontal sweep (2 x 45° elbows = 4 BW, turning +X <-> +Y across wide landscape sheet)
        # -> Pipe #2 (hosts Tap #2) -> BW Reducer (2 BW) -> End WN Flange
        inv_s2 = math.sqrt(0.5)
        next_dir: Vec3 = (0.0, 1.0, 0.0) if abs(cur_dir[0]) > 0.5 else (1.0, 0.0, 0.0)
        diag_dir: Vec3 = _vadd(_vscale(cur_dir, inv_s2), _vscale(next_dir, inv_s2))
        pos = b.add_weld(pos, cur_dir, cur_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)
        pos = b.add_elbow(pos, cur_dir, diag_dir, cur_bore, angle_deg=45, skey="ELBW", desc=ell45_desc, material=fit_mat, schedule_or_rating=sched)
        pos = b.add_weld(pos, diag_dir, cur_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)

        pos, _, _ = b.add_pipe(pos, diag_dir, _run_len(cur_bore, 1.8, 2.6, 22, 34), cur_bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched)

        pos = b.add_weld(pos, diag_dir, cur_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)
        pos = b.add_elbow(pos, diag_dir, next_dir, cur_bore, angle_deg=45, skey="ELBW", desc=ell45_desc, material=fit_mat, schedule_or_rating=sched)
        cur_dir = next_dir
        pos = b.add_weld(pos, cur_dir, cur_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)

        pos, p2_start, p2_end = b.add_pipe(
            pos, cur_dir, _run_len(cur_bore, 2.4, 3.4, 30, 44), cur_bore,
            desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched,
        )
        tap_hosts.append((p2_start, p2_end, cur_dir, cur_bore))

        # BW Concentric or Eccentric Reducer (2 BW)
        use_ecc = rng.random() < 0.5
        red_skey = "REBW" if use_ecc else "RCBW"
        red_desc = (
            f"Eccentric Reducer {_format_nps(cur_bore)}x{_format_nps(red_bore)} {sched} (BW)"
            if use_ecc
            else f"Concentric Reducer {_format_nps(cur_bore)}x{_format_nps(red_bore)} {sched} (BW)"
        )
        pos = b.add_weld(pos, cur_dir, cur_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)
        pos = b.add_reducer(
            pos, cur_dir, cur_bore, red_bore, eccentric=use_ecc, skey=red_skey,
            desc=red_desc, material=fit_mat, schedule_or_rating=sched,
        )
        cur_bore = red_bore
        pos = b.add_weld(pos, cur_dir, cur_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)

        pos, _, _ = b.add_pipe(pos, cur_dir, _run_len(cur_bore, 1.8, 2.8, 20, 34), cur_bore, desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched)
        pos = b.add_weld(pos, cur_dir, cur_bore, joint_type="BW", shop_or_field="field", schedule_or_rating=sched, material=mat)
        b.add_flange(pos, cur_dir, cur_bore, face_first=False, skey="FLWN", desc=flg_desc, material=fmat, schedule_or_rating=frat)

    # 2. Small-bore (3/4", 1", or 1.5") Socket-Weld instrument/drain/vent taps off the BW main
    #    (Use 1"–1.5" mechanical-strength taps on >=8" large-bore headers so small SW valves stay crisp)
    n_taps = rng.choice([1, 2])
    tap_bore = rng.choice([0.75, 1.0, 1.5] if bore <= 6.0 else [1.0, 1.5])
    if n_taps == 1:
        tap_modes = [rng.choice(["plug", "flange"])]
    else:
        tap_modes = ["plug", "flange"]
        rng.shuffle(tap_modes)

    sw_r = max(1.5, tap_bore * 1.25)
    for tap_idx in range(n_taps):
        h_start, h_end, h_dir, h_bore = tap_hosts[tap_idx]
        t_mode = tap_modes[tap_idx]
        tap_centre = _vadd(h_start, _vscale(_vsub(h_end, h_start), rng.uniform(0.44, 0.56)))
        tap_reach = 22.0 if t_mode == "plug" else 34.0
        tap_dir = b.pick_branch_dir(tap_centre, h_dir, tap_reach, rng)

        sol_desc = f"SOCKOLET {_format_nps(h_bore)}x{_format_nps(tap_bore)} {sw_rating} {sw_fmat}"
        # SOCKOLET welded onto BW main: 1 OW at main run + 1 SW at branch socket
        t_pos = b.add_olet(
            tap_centre, tap_dir, tap_bore, olet_len=max(2.5, h_bore * 0.5 + 1.0),
            conn="PL", skey="OLSW", desc=sol_desc, schedule_or_rating=sw_rating, material=sw_fmat,
        )
        t_pos = b.add_weld(
            t_pos, tap_dir, tap_bore, joint_type="SW", shop_or_field="shop",
            schedule_or_rating=sw_rating, material=sw_pipe_mat,
        )

        # Short 3" or 6" PIPE XS nipple
        nipple_len = rng.choice([3.0, 6.0])
        t_pos, _, _ = b.add_pipe(
            t_pos, tap_dir, nipple_len, tap_bore,
            desc=sw_pipe_desc, material=sw_pipe_mat, schedule_or_rating=sw_pipe_sched,
        )

        if t_mode == "plug":
            # SWxTHD Gate Valve 800# (1 SW on inlet, SC threaded outlet) -> 0-weld HEX PLUG 3000# THD
            t_pos = b.add_weld(
                t_pos, tap_dir, tap_bore, joint_type="SW", shop_or_field="shop",
                schedule_or_rating=sw_v_rating, material=sw_pipe_mat,
            )
            t_pos = b.add_valve(
                t_pos, tap_dir, tap_bore, conn="PL", conn_out="SC", skey="VGSW",
                desc=sw_spec["drain_valve_desc"], material=sw_fmat, schedule_or_rating=sw_v_rating,
            )
            b.add_cap(
                t_pos, tap_dir, tap_bore, conn="SC", skey="KASC",
                desc=sw_spec["plug_desc"], material=sw_fmat, schedule_or_rating=sw_rating,
            )
        else:
            # SW Gate Valve 800# (2 SW) -> short nipple -> SW 90° ELL 3000# (2 SW) -> short nipple -> SW FLANGE 150# (1 SW)
            t_pos = b.add_weld(
                t_pos, tap_dir, tap_bore, joint_type="SW", shop_or_field="shop",
                schedule_or_rating=sw_v_rating, material=sw_pipe_mat,
            )
            t_pos = b.add_valve(
                t_pos, tap_dir, tap_bore, conn="PL", skey="VGSW",
                desc=sw_spec["valve_desc"], material=sw_fmat, schedule_or_rating=sw_v_rating,
            )
            t_pos = b.add_weld(
                t_pos, tap_dir, tap_bore, joint_type="SW", shop_or_field="shop",
                schedule_or_rating=sw_v_rating, material=sw_pipe_mat,
            )
            t_pos, _, _ = b.add_pipe(
                t_pos, tap_dir, rng.choice([6.0, 10.0]), tap_bore,
                desc=sw_pipe_desc, material=sw_pipe_mat, schedule_or_rating=sw_pipe_sched,
            )
            t_pos = b.add_weld(
                t_pos, tap_dir, tap_bore, joint_type="SW", shop_or_field="shop",
                schedule_or_rating=sw_rating, material=sw_pipe_mat,
            )
            stub_len = rng.choice([6.0, 10.0])
            t_turn = b.pick_turn_dir(t_pos, tap_dir, stub_len + 6.0, rng, elbow_radius=sw_r)
            t_pos = b.add_elbow(
                t_pos, tap_dir, t_turn, tap_bore, radius=sw_r, skey="ELSW",
                desc=sw_spec["ell_desc"], material=sw_fmat, schedule_or_rating=sw_rating,
            )
            t_pos = b.add_weld(
                t_pos, t_turn, tap_bore, joint_type="SW", shop_or_field="shop",
                schedule_or_rating=sw_rating, material=sw_pipe_mat,
            )
            t_pos, _, _ = b.add_pipe(
                t_pos, t_turn, stub_len, tap_bore,
                desc=sw_pipe_desc, material=sw_pipe_mat, schedule_or_rating=sw_pipe_sched,
            )
            t_pos = b.add_weld(
                t_pos, t_turn, tap_bore, joint_type="SW", shop_or_field=rng.choice(["shop", "field"]),
                schedule_or_rating=sw_f_rating, material=sw_pipe_mat,
            )
            b.add_flange(
                t_pos, t_turn, tap_bore, face_first=False, skey="FLSW",
                desc=sw_flg_desc, material=sw_fmat, schedule_or_rating=sw_f_rating,
            )


# ---------------------------------------------------------------------------
# V8 Procedural Random Piping Graph Generator (opt-in via V8_ARCHETYPES)
# ---------------------------------------------------------------------------

def _v8_select_regime_spec_bore(proc_rng: random.Random) -> tuple[str, dict[str, str], float]:
    """Independently sample one of four piping regimes, spec, and starting nominal bore."""
    u = proc_rng.random()
    if u < 0.50:
        regime = "bw_steel"
        spec = proc_rng.choice(_V8_BW_SPECS)
        bore = proc_rng.choice(_V8_BW_BORES)
    elif u < 0.72:
        regime = "sw_smallbore"
        spec = proc_rng.choice(_V8_SW_SPECS)
        bore = proc_rng.choice(_V8_SW_BORES)
    elif u < 0.93:
        regime = "mixed_bw_sw"
        spec = proc_rng.choice(_V8_BW_SPECS)
        bore = proc_rng.choice(_V8_MIXED_MAIN_BORES)
    else:
        regime = "hdpe_fusion"
        spec = proc_rng.choice(_V8_HDPE_SPECS)
        bore = proc_rng.choice(_V8_HDPE_BORES)
    return regime, spec, bore


def _v8_bore_ladder(regime: str) -> tuple[float, ...]:
    if regime == "sw_smallbore":
        return _V8_SW_BORES
    if regime == "hdpe_fusion":
        return _V8_HDPE_BORES
    if regime == "mixed_bw_sw":
        return _V8_MIXED_MAIN_BORES
    return _V8_BW_BORES


def _v8_step_bore(cur_bore: float, ladder: tuple[float, ...], rng: random.Random) -> float | None:
    """Step nominal bore down (preferred) or up by 1 ladder step while staying in bounds."""
    if cur_bore not in ladder:
        return None
    idx = ladder.index(cur_bore)
    can_down = idx > 0
    can_up = idx + 1 < len(ladder)
    if can_down and can_up:
        return ladder[idx - 1] if rng.random() < 0.80 else ladder[idx + 1]
    if can_down:
        return ladder[idx - 1]
    if can_up:
        return ladder[idx + 1]
    return None


def _v8_make_nipple_desc(
    nip_len: float,
    sw_spec: dict[str, str],
    style_idx: int,
) -> str:
    """Format realistic short 3\"/6\" SW pipe nipple BOM descriptions."""
    nip_in = int(round(nip_len))
    sched = sw_spec["schedule"]
    sched_lbl = (
        sched.replace("SCH", "SCH ")
        if sched.startswith("SCH") and not sched.startswith("SCH ")
        else sched
    )
    mat = sw_spec["pipe_mat"]
    if style_idx == 0:
        return f'PIPE NIPPLE, {nip_in}" LONG, PBE, {sched_lbl}'
    if style_idx == 1:
        return f'NIPPLE {sched_lbl} SMLS {mat} PBE {nip_in}" LONG'
    return f'PIPE NIPPLE {nip_in}" LG {sched_lbl} {mat} PBE'


def _v8_pick_clear_45_dir(
    b: _SpoolBuilder,
    pos: Vec3,
    cur_dir: Vec3,
    diag_len: float,
    return_len: float,
    bore: float,
    rng: random.Random,
    *,
    prefer_planar: bool = False,
) -> Vec3 | None:
    """Choose a collision-free unit 3D direction at exact 45 deg to ``cur_dir``."""
    inv_s2 = math.sqrt(0.5)
    leg45 = max(1.5, bore * 1.5) * math.tan(math.radians(22.5))
    min_clr = max(14.0, bore * 2.0)

    candidates: list[Vec3] = []
    if abs(cur_dir[2]) < 0.5:
        # Horizontal run: try vertical +Z, rolling (+H/+Z), and vertical -Z
        candidates.append(_vadd(_vscale(cur_dir, inv_s2), (0.0, 0.0, inv_s2)))
        candidates.append(_vadd(_vscale(cur_dir, inv_s2), (0.0, 0.0, -inv_s2)))
        horiz_orth = [
            d for d in ((1.0, 0.0, 0.0), (-1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, -1.0, 0.0))
            if abs(_vdot(d, cur_dir)) < 1e-6
        ]
        for h_dir in horiz_orth:
            for z_sgn in (1.0, -1.0):
                trans = _vadd(_vscale(h_dir, inv_s2), (0.0, 0.0, z_sgn * inv_s2))
                candidates.append(_vadd(_vscale(cur_dir, inv_s2), _vscale(trans, inv_s2)))
            candidates.append(_vadd(_vscale(cur_dir, inv_s2), _vscale(h_dir, inv_s2)))
    else:
        # Vertical riser/drop: 45 deg offset toward any horizontal cardinal axis
        for h_dir in ((1.0, 0.0, 0.0), (-1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, -1.0, 0.0)):
            candidates.append(_vadd(_vscale(cur_dir, inv_s2), _vscale(h_dir, inv_s2)))

    scored: list[tuple[int, float, Vec3]] = []
    for diag in candidates:
        c1 = _vadd(pos, _vscale(cur_dir, leg45))
        d_start = _vadd(c1, _vscale(diag, leg45))
        d_end = _vadd(d_start, _vscale(diag, diag_len))
        c2 = _vadd(d_end, _vscale(diag, leg45))
        r_start = _vadd(c2, _vscale(cur_dir, leg45))
        r_end = _vadd(r_start, _vscale(cur_dir, return_len))

        if d_end[2] < 24.0 or r_end[2] < 24.0:
            continue
        p2 = _iso_2d(diag)
        if math.hypot(p2[0], p2[1]) < 0.25:
            continue
        ok1 = b._check_segment_clear(d_start, d_end, ignore_near_point=pos, min_clearance_3d=min_clr)
        ok2 = b._check_segment_clear(r_start, r_end, ignore_near_point=pos, min_clearance_3d=min_clr)
        if not (ok1 and ok2):
            continue
        # Prefer rolling on BW/HDPE or planar when small-bore valves share the sheet
        is_rolling = abs(diag[0]) > 0.1 and abs(diag[1]) > 0.1 and abs(diag[2]) > 0.1
        bonus = (1 if is_rolling else 0) if prefer_planar else (0 if is_rolling else 1)
        scored.append((bonus, rng.random(), diag))

    if not scored:
        return None
    scored.sort(key=lambda item: (item[0], item[1]))
    return scored[0][2]


def _v8_pick_clear_turn_dir(
    b: _SpoolBuilder,
    pos: Vec3,
    cur_dir: Vec3,
    proposed_len: float,
    bore: float,
    rng: random.Random,
    *,
    elbow_radius: float,
    forbid_z: bool = False,
) -> Vec3:
    """Choose a cardinal orthogonal turn direction avoiding 3D collisions and 2D iso overlap."""
    orth = [d for d in _CARDINAL_DIRS if abs(_vdot(d, cur_dir)) < 1e-6]
    if forbid_z:
        orth = [d for d in orth if abs(d[2]) < 0.5]
    min_clr = max(14.0, bore * 2.2)

    scored: list[tuple[int, float, Vec3]] = []
    for d in orth:
        start = _vadd(_vadd(pos, _vscale(cur_dir, elbow_radius)), _vscale(d, elbow_radius))
        end = _vadd(start, _vscale(d, proposed_len))
        clear = b._check_segment_clear(start, end, ignore_near_point=pos, min_clearance_3d=min_clr)
        above_ground = end[2] >= 24.0
        # Slight preference for spreading into positive coordinates rather than looping back
        spread_pen = 0 if (end[0] >= -40.0 and end[1] >= -40.0) else 1
        rank = (0 if (clear and above_ground) else (1 if clear else 2)) * 10 + spread_pen
        scored.append((rank, rng.random(), d))
    scored.sort(key=lambda item: (item[0], item[1]))
    return scored[0][2]


def _v8_pick_valve_safe_branch_dir(
    b: _SpoolBuilder,
    origin: Vec3,
    run_dir: Vec3,
    branch_len: float,
    diag_boxes: list[tuple[Vec3, Vec3]],
    rng: random.Random,
) -> Vec3:
    """Pick an orthogonal branch direction that avoids 3D collisions AND avoids
    overlapping any rigid 45-degree diagonal bounding interval along its active axis
    (so NTS projection can always expand small valves freely).
    """
    orth = [d for d in _CARDINAL_DIRS if abs(_vdot(d, run_dir)) < 1e-6]
    scored: list[tuple[int, float, Vec3]] = []
    for d in orth:
        p0 = _vadd(origin, _vscale(d, 4.0))
        p1 = _vadd(origin, _vscale(d, branch_len))
        clear = b._check_segment_clear(p0, p1, ignore_near_point=origin)
        above_ground = p1[2] >= 24.0
        down_pen = 1 if d[2] < -0.5 else 0

        # Check overlap with rigid 45-degree offset intervals along this branch's axis
        ax = 0 if abs(d[0]) > 0.5 else (1 if abs(d[1]) > 0.5 else 2)
        lo_b = min(origin[ax], p1[ax])
        hi_b = max(origin[ax], p1[ax])
        overlaps_diag = False
        for d_a, d_b in diag_boxes:
            lo_d = min(d_a[ax], d_b[ax])
            hi_d = max(d_a[ax], d_b[ax])
            if hi_d - lo_d > 1.0 and hi_b > lo_d + 0.5 and lo_b < hi_d - 0.5:
                overlaps_diag = True
                break

        clr_rank = 0 if (clear and above_ground) else (1 if clear else 2)
        diag_pen = 1 if overlaps_diag else 0
        score = diag_pen * 100 + clr_rank * 10 + down_pen
        scored.append((score, rng.random(), d))
    scored.sort(key=lambda item: (item[0], item[1]))
    return scored[0][2]


def _build_random_topology_spool(
    b: _SpoolBuilder,
    proc_rng: random.Random,
    regime: str,
    spec: dict[str, str],
    bore: float,
) -> None:
    """V8 fully procedural random piping graph generator across 4 independent regimes:
    - ``bw_steel`` (~50%): metallic butt-weld piping (1.5\"–30\") across SCH10S..XXS
    - ``sw_smallbore`` (~22%): small-bore socket-weld piping (1/2\"–2\", 3000#/6000#, 800# valves)
    - ``mixed_bw_sw`` (~21%): large-bore BW main (2\"–24\") + 1–4 independently randomized taps
    - ``hdpe_fusion`` (~7%): plastic HDPE butt-fusion piping (6\"–36\", DR11/DR17, 10'–40' legs)
    """
    is_sw_regime = regime == "sw_smallbore"
    is_hdpe = regime == "hdpe_fusion"
    is_mixed = regime == "mixed_bw_sw"

    main_jt = "SW" if is_sw_regime else "BW"
    sched = spec["schedule"]
    pipe_mat = spec["pipe_mat"]
    fit_mat = spec.get("fitting_mat", spec["forged_mat"])
    fmat = spec["forged_mat"]
    frat = spec["flange_rating"]
    sw_fit_rating = spec.get("fitting_rating", "3000#")
    sw_val_rating = spec.get("valve_rating", "800#")
    ladder = _v8_bore_ladder(regime)

    # Description phrasing style chosen once per spool so BOM stays compact & authentic
    bw_style = proc_rng.randint(0, 2)
    nipple_style = proc_rng.randint(0, 2)

    def _pipe_desc() -> str:
        if is_sw_regime or is_hdpe:
            return spec["pipe_desc"]
        if bw_style == 0:
            return spec["pipe_desc"]
        if bw_style == 1:
            return f"PIPE {sched} SMLS {pipe_mat}"
        return f"PIPE SMLS ASTM {pipe_mat} {sched}"

    def _flg_desc() -> str:
        if is_hdpe:
            return f"FLANGE ADAPTER (STUB END X BUTT FUSION) {sched}"
        if is_sw_regime:
            return spec["flg_desc"]
        if bw_style == 0:
            return f"Weld Neck Flange RF {sched} {frat}"
        if bw_style == 1:
            return f"FLG WN {frat} RF {sched} {fmat}"
        return f"WELD NECK FLANGE {frat} RF {sched} {fmat}"

    def _ell90_desc() -> str:
        if is_hdpe:
            return f"FABRICATED 90 ELBOW - MITERED BEND (BUTT FUSION) {sched}"
        if is_sw_regime:
            return spec["ell_desc"]
        if bw_style == 0:
            return f"Elbow 90 LR {sched} (BW)"
        if bw_style == 1:
            return f"ELL 90 DEG LR BW {sched} {fit_mat}"
        return f"90 DEG LR ELBOW BW {sched} {fit_mat}"

    def _ell45_desc() -> str:
        if is_hdpe:
            return f"FABRICATED 45 ELBOW - TWO-SEGMENT MITERED BEND (BUTT FUSION) {sched}"
        if is_sw_regime:
            return f"ELL 45 DEG {sw_fit_rating} SW {fmat}"
        if bw_style == 0:
            return f"Elbow 45 LR {sched} (BW)"
        if bw_style == 1:
            return f"ELL 45 DEG LR BW {sched} {fit_mat}"
        return f"45 DEG LR ELBOW BW {sched} {fit_mat}"

    def _cap_desc() -> str:
        if is_hdpe:
            return f"HDPE END CAP {sched} (BUTT FUSION)"
        if is_sw_regime:
            return spec["cap_desc"]
        if bw_style == 0:
            return f"Cap {sched} (BW)"
        if bw_style == 1:
            return f"CAP BW {sched} {fit_mat}"
        return f"BUTT WELD CAP {sched} {fit_mat}"

    def _tee_desc(b_run: float, b_br: float) -> str:
        sz = f"{_format_nps(b_run)}x{_format_nps(b_br)}"
        if is_hdpe:
            if abs(b_run - b_br) < 1e-6:
                return f"HDPE TEE {sched} (BUTT FUSION)"
            return f"HDPE REDUCING TEE {sz} {sched} (BUTT FUSION)"
        if is_sw_regime:
            if abs(b_run - b_br) < 1e-6:
                return spec["tee_desc"]
            return f"TEE RED {sz} {sw_fit_rating} SW {fmat}"
        if abs(b_run - b_br) < 1e-6:
            if bw_style == 0:
                return f"Equal Tee {sched} (BW)"
            if bw_style == 1:
                return f"TEE EQ BW {sched} {fit_mat}"
            return f"EQUAL TEE BW {sched} {fit_mat}"
        if bw_style == 0:
            return f"Reducing Tee {sz} {sched} (BW)"
        if bw_style == 1:
            return f"TEE RED {sz} BW {sched} {fit_mat}"
        return f"REDUCING TEE {sz} BW {sched} {fit_mat}"

    def _red_desc(b_in: float, b_out: float, eccentric: bool) -> str:
        hi_b, lo_b = max(b_in, b_out), min(b_in, b_out)
        sz = f"{_format_nps(hi_b)}x{_format_nps(lo_b)}"
        if is_hdpe:
            return f"HDPE REDUCER {sz} {sched} (BUTT FUSION)"
        if is_sw_regime:
            return f"{spec['swage_desc']} {sz} SW"
        if eccentric:
            if bw_style == 0:
                return f"Eccentric Reducer {sz} {sched} (BW)"
            if bw_style == 1:
                return f"RED ECC {sz} BW {sched} {fit_mat}"
            return f"ECC REDUCER {sz} BW {sched} {fit_mat}"
        if bw_style == 0:
            return f"Concentric Reducer {sz} {sched} (BW)"
        if bw_style == 1:
            return f"RED CONC {sz} BW {sched} {fit_mat}"
        return f"CONC REDUCER {sz} BW {sched} {fit_mat}"

    def _weld_sched(kind: str = "fit") -> str:
        if is_hdpe:
            return sched  # DR11 or DR17
        if is_sw_regime:
            if kind == "flg":
                return frat
            if kind == "val":
                return sw_val_rating
            return sw_fit_rating
        return sched

    def _pick_sof(terminal: bool = False) -> str:
        if is_hdpe:
            return "field" if (terminal or proc_rng.random() < 0.45) else "shop"
        u = proc_rng.random()
        if terminal:
            if u < 0.55:
                return "field"
            if u < 0.94:
                return "shop"
            return "field_fit"
        if u < 0.85:
            return "shop"
        if u < 0.94:
            return "field"
        return "field_fit"

    def _elbow_r(b_in: float) -> float:
        return max(1.5, b_in * (1.25 if is_sw_regime else 1.5))

    # Budgets keeping weld count in [2, 26] and sheet crisp with 0 pcf2iso warnings
    max_welds = 26
    max_pipes = 12 if (is_sw_regime or is_mixed) else 14
    pipe_count = 0

    def _can_add(dw: int, dp: int, res_w: int = 0, res_p: int = 0) -> bool:
        return (len(b.welds_meta) + dw + res_w <= max_welds) and (pipe_count + dp + res_p <= max_pipes)

    def _emit_pipe(
        p: Vec3,
        d: Vec3,
        length: float,
        b_in: float,
        *,
        desc: str | None = None,
        mat: str | None = None,
        sch: str | None = None,
    ) -> tuple[Vec3, Vec3, Vec3]:
        nonlocal pipe_count
        pipe_count += 1
        return b.add_pipe(
            p, d, length, b_in,
            desc=desc if desc is not None else _pipe_desc(),
            material=mat if mat is not None else pipe_mat,
            schedule_or_rating=sch if sch is not None else sched,
        )

    # 1. Independently sample terminations (explicit ~26% 0-flange spools!)
    zero_flange_mode = proc_rng.random() < 0.26
    if zero_flange_mode:
        start_term = proc_rng.choices(["plain", "cap"], weights=[0.70, 0.30])[0]
        end_term = proc_rng.choices(["plain", "cap"], weights=[0.60, 0.40])[0]
    else:
        start_term = proc_rng.choices(["flange", "plain", "cap"], weights=[0.62, 0.24, 0.14])[0]
        end_term = proc_rng.choices(["flange", "plain", "cap"], weights=[0.58, 0.24, 0.18])[0]
    if is_sw_regime and proc_rng.random() < 0.16:
        end_term = "swxthd_valve_plug"

    # 2. Independently sample leg-length profile
    long_runs = (
        True
        if is_hdpe
        else (False if (is_mixed and bore >= 12.0) else (proc_rng.random() < (0.30 if is_sw_regime else 0.36)))
    )

    def _pick_run_len(b_in: float, *, min_floor: int = 20) -> float:
        if is_hdpe:
            return float(12 * proc_rng.randint(10, 40))  # 10' to 40'
        safe_lo = max(min_floor, int(math.ceil(b_in * 2.2)))
        if long_runs and proc_rng.random() < 0.72:
            if is_sw_regime:
                lo, hi = max(safe_lo, 60), 168
            elif is_mixed:
                lo, hi = max(safe_lo, 60), 168
            else:
                lo, hi = max(safe_lo, 60), 360
            return _pick_length(proc_rng, lo, max(lo + 12, hi))
        if is_sw_regime:
            lo, hi = max(16, safe_lo), max(48, safe_lo + 28)
        elif is_mixed and b_in >= 12.0:
            lo, hi = max(24, safe_lo), max(60, safe_lo + 24)
        else:
            lo, hi = max(22, safe_lo), max(72, safe_lo + 36)
        return _pick_length(proc_rng, lo, hi)

    # 3. Independently sample structural topology counts
    if is_hdpe:
        n_turns = proc_rng.choices([1, 2, 3, 4, 5], weights=[0.20, 0.30, 0.25, 0.15, 0.10])[0]
    elif is_mixed:
        n_turns = proc_rng.choices([1, 2, 3, 4, 5], weights=[0.20, 0.32, 0.26, 0.14, 0.08])[0]
    else:
        n_turns = proc_rng.choices(
            [0, 1, 2, 3, 4, 5, 6, 7],
            weights=[0.04, 0.15, 0.22, 0.21, 0.16, 0.11, 0.07, 0.04],
        )[0]

    has_45 = proc_rng.random() < 0.30
    n_45_pairs = (2 if (proc_rng.random() < 0.20 and not is_mixed) else 1) if has_45 else 0
    if n_turns == 0 and n_45_pairs == 0:
        n_turns = 1

    if is_hdpe:
        n_reducers = proc_rng.choices([0, 1], weights=[0.55, 0.45])[0]
    elif is_sw_regime:
        n_reducers = proc_rng.choices([0, 1], weights=[0.65, 0.35])[0] if bore >= 1.0 else 0
    else:
        n_reducers = proc_rng.choices([0, 1, 2], weights=[0.48, 0.38, 0.14])[0]

    if is_hdpe:
        n_tees = proc_rng.choices([0, 1], weights=[0.58, 0.42])[0]
    else:
        n_tees = proc_rng.choices([0, 1, 2], weights=[0.54, 0.35, 0.11])[0]

    if is_hdpe:
        n_valves = 0
    elif is_sw_regime:
        n_valves = proc_rng.choices([0, 1, 2], weights=[0.28, 0.44, 0.28])[0]
    elif zero_flange_mode or (is_mixed and bore >= 12.0):
        n_valves = 0
    else:
        n_valves = proc_rng.choices([0, 1, 2], weights=[0.58, 0.32, 0.10])[0]

    if is_mixed:
        n_olets = proc_rng.choices([1, 2, 3, 4], weights=[0.28, 0.36, 0.24, 0.12])[0]
    elif is_hdpe:
        n_olets = 0
    elif is_sw_regime:
        n_olets = proc_rng.choices([0, 1, 2], weights=[0.68, 0.24, 0.08])[0] if bore >= 1.0 else 0
    else:
        n_olets = proc_rng.choices([0, 1, 2, 3], weights=[0.52, 0.28, 0.14, 0.06])[0]

    # Direct fitting-to-fitting seams (~25% on BW regimes only; SW always uses nipples/pipe)
    allow_f2f = (not is_sw_regime) and (proc_rng.random() < 0.26)
    f2f_start_flg_red = allow_f2f and (start_term == "flange") and (n_reducers >= 1) and (proc_rng.random() < 0.70)
    f2f_red_ell = allow_f2f and (proc_rng.random() < 0.65)
    f2f_ell_end_flg = allow_f2f and (end_term == "flange") and (proc_rng.random() < 0.70)
    f2f_ell_end_cap = allow_f2f and (not f2f_ell_end_flg) and (end_term == "cap") and (proc_rng.random() < 0.60)

    # Reserve budget for end termination + at least 1 SW tap on mixed_bw_sw
    end_res_w = 0 if end_term == "plain" else (2 if (f2f_ell_end_flg or f2f_ell_end_cap) else 1)
    tap_res_w = 3 if is_mixed else 0
    tap_res_p = 1 if is_mixed else 0
    branch_res_w = 0
    branch_res_p = 0

    def _res_w() -> int:
        return end_res_w + tap_res_w + branch_res_w

    def _res_p() -> int:
        return tap_res_p + branch_res_p

    # Start coordinates & direction (higher Z floor for long/HDPE runs)
    pos: Vec3 = (0.0, 0.0, 320.0 if (is_hdpe or long_runs) else 120.0)
    cur_dir: Vec3 = proc_rng.choice([(1.0, 0.0, 0.0), (0.0, 1.0, 0.0)])
    cur_bore = bore
    host_pipes: list[tuple[Vec3, Vec3, Vec3, float]] = []
    tee_branches: list[tuple[Vec3, Vec3, float]] = []
    diag_boxes: list[tuple[Vec3, Vec3]] = []

    # 4. Start termination
    reducers_left = n_reducers
    if start_term == "flange":
        pos = b.add_flange(
            pos, cur_dir, cur_bore, face_first=True,
            skey="FLSW" if is_sw_regime else "FLWN",
            desc=_flg_desc(), material=fmat, schedule_or_rating=frat,
        )
        pos = b.add_weld(
            pos, cur_dir, cur_bore, joint_type=main_jt, shop_or_field=_pick_sof(terminal=True),
            schedule_or_rating=_weld_sched("flg"), material=pipe_mat,
        )
        if f2f_start_flg_red and reducers_left > 0:
            nxt_b = _v8_step_bore(cur_bore, ladder, proc_rng)
            if nxt_b is not None and _can_add(1, 1, _res_w(), _res_p()):
                ecc = (not is_hdpe) and (proc_rng.random() < 0.45)
                pos = b.add_reducer(
                    pos, cur_dir, cur_bore, nxt_b, eccentric=ecc,
                    skey="REBW" if ecc else "RCBW",
                    desc=_red_desc(cur_bore, nxt_b, ecc),
                    material=fit_mat, schedule_or_rating=sched,
                )
                cur_bore = nxt_b
                reducers_left -= 1
                pos = b.add_weld(
                    pos, cur_dir, cur_bore, joint_type=main_jt, shop_or_field=_pick_sof(),
                    schedule_or_rating=_weld_sched("fit"), material=pipe_mat,
                )
    elif start_term == "cap":
        pos = b.add_cap(
            pos, cur_dir, cur_bore,
            skey="KASW" if is_sw_regime else "KAPL",
            desc=_cap_desc(), material=fit_mat, schedule_or_rating=_weld_sched("fit"),
        )
        pos = b.add_weld(
            pos, cur_dir, cur_bore, joint_type=main_jt, shop_or_field=_pick_sof(terminal=True),
            schedule_or_rating=_weld_sched("fit"), material=pipe_mat,
        )

    # First main pipe segment (ensure mixed_bw_sw always has room for at least 1 olet tap)
    first_min = max(40, int(math.ceil(cur_bore * 2.5 + 16))) if is_mixed else 20
    pos, p0_s, p0_e = _emit_pipe(pos, cur_dir, _pick_run_len(cur_bore, min_floor=first_min), cur_bore)
    host_pipes.append((p0_s, p0_e, cur_dir, cur_bore))

    # 5. Build shuffled sequence of inline events
    turns_in_loop = max(0, n_turns - (1 if (f2f_ell_end_flg or f2f_ell_end_cap) and n_turns >= 2 else 0))
    events: list[str] = (
        ["turn90"] * turns_in_loop
        + ["offset45"] * n_45_pairs
        + ["reducer"] * reducers_left
        + ["tee"] * n_tees
        + ["valve"] * n_valves
    )
    proc_rng.shuffle(events)

    idx_ev = 0
    while idx_ev < len(events):
        ev = events[idx_ev]
        idx_ev += 1

        if ev == "turn90":
            if not _can_add(2, 1, _res_w(), _res_p()):
                continue
            next_len = _pick_run_len(cur_bore)
            next_dir = _v8_pick_clear_turn_dir(
                b, pos, cur_dir, next_len, cur_bore, proc_rng,
                elbow_radius=_elbow_r(cur_bore),
            )
            pos = b.add_weld(
                pos, cur_dir, cur_bore, joint_type=main_jt, shop_or_field=_pick_sof(),
                schedule_or_rating=_weld_sched("fit"), material=pipe_mat,
            )
            pos = b.add_elbow(
                pos, cur_dir, next_dir, cur_bore, radius=_elbow_r(cur_bore),
                skey="ELSW" if is_sw_regime else "ELBW",
                desc=_ell90_desc(), material=fit_mat, schedule_or_rating=_weld_sched("fit"),
            )
            cur_dir = next_dir
            pos = b.add_weld(
                pos, cur_dir, cur_bore, joint_type=main_jt, shop_or_field=_pick_sof(),
                schedule_or_rating=_weld_sched("fit"), material=pipe_mat,
            )
            pos, ps, pe = _emit_pipe(pos, cur_dir, next_len, cur_bore)
            host_pipes.append((ps, pe, cur_dir, cur_bore))

        elif ev == "offset45":
            if not _can_add(4, 2, _res_w(), _res_p()):
                continue
            diag_len = _pick_run_len(cur_bore, min_floor=22)
            if not is_hdpe:
                diag_len = min(diag_len, 96.0)
            ret_len = _pick_run_len(cur_bore)
            diag_dir = _v8_pick_clear_45_dir(
                b, pos, cur_dir, diag_len, ret_len, cur_bore, proc_rng,
                prefer_planar=(is_mixed or is_sw_regime),
            )
            if diag_dir is None:
                continue
            diag_box_start = pos
            ell45_skey = "ELSW" if is_sw_regime else "ELBW"
            ell45_r = _elbow_r(cur_bore)
            pos = b.add_weld(
                pos, cur_dir, cur_bore, joint_type=main_jt, shop_or_field=_pick_sof(),
                schedule_or_rating=_weld_sched("fit"), material=pipe_mat,
            )
            pos = b.add_elbow(
                pos, cur_dir, diag_dir, cur_bore, radius=ell45_r, angle_deg=45,
                skey=ell45_skey, desc=_ell45_desc(), material=fit_mat, schedule_or_rating=_weld_sched("fit"),
            )
            pos = b.add_weld(
                pos, diag_dir, cur_bore, joint_type=main_jt, shop_or_field=_pick_sof(),
                schedule_or_rating=_weld_sched("fit"), material=pipe_mat,
            )
            pos, _, _ = _emit_pipe(pos, diag_dir, diag_len, cur_bore)
            pos = b.add_weld(
                pos, diag_dir, cur_bore, joint_type=main_jt, shop_or_field=_pick_sof(),
                schedule_or_rating=_weld_sched("fit"), material=pipe_mat,
            )
            pos = b.add_elbow(
                pos, diag_dir, cur_dir, cur_bore, radius=ell45_r, angle_deg=45,
                skey=ell45_skey, desc=_ell45_desc(), material=fit_mat, schedule_or_rating=_weld_sched("fit"),
            )
            pos = b.add_weld(
                pos, cur_dir, cur_bore, joint_type=main_jt, shop_or_field=_pick_sof(),
                schedule_or_rating=_weld_sched("fit"), material=pipe_mat,
            )
            diag_boxes.append((diag_box_start, pos))
            pos, ps, pe = _emit_pipe(pos, cur_dir, ret_len, cur_bore)
            host_pipes.append((ps, pe, cur_dir, cur_bore))

        elif ev == "reducer":
            nxt_b = _v8_step_bore(cur_bore, ladder, proc_rng)
            if nxt_b is None or not _can_add(2, 1, _res_w(), _res_p()):
                continue
            ecc = (not is_sw_regime) and (not is_hdpe) and (proc_rng.random() < 0.45)
            r_skey = "RCSW" if is_sw_regime else ("REBW" if ecc else "RCBW")
            r_len = 3.5 if is_sw_regime else None
            pos = b.add_weld(
                pos, cur_dir, cur_bore, joint_type=main_jt, shop_or_field=_pick_sof(),
                schedule_or_rating=_weld_sched("fit"), material=pipe_mat,
            )
            pos = b.add_reducer(
                pos, cur_dir, cur_bore, nxt_b, length=r_len, eccentric=ecc,
                skey=r_skey, desc=_red_desc(cur_bore, nxt_b, ecc),
                material=fit_mat, schedule_or_rating=_weld_sched("fit"),
            )
            cur_bore = nxt_b
            pos = b.add_weld(
                pos, cur_dir, cur_bore, joint_type=main_jt, shop_or_field=_pick_sof(),
                schedule_or_rating=_weld_sched("fit"), material=pipe_mat,
            )
            # Optional direct REDUCER -> 90° ELBOW fitting-to-fitting shared seam
            if f2f_red_ell and _can_add(1, 1, _res_w(), _res_p()):
                f2f_red_ell = False
                next_len = _pick_run_len(cur_bore)
                next_dir = _v8_pick_clear_turn_dir(
                    b, pos, cur_dir, next_len, cur_bore, proc_rng,
                    elbow_radius=_elbow_r(cur_bore),
                )
                pos = b.add_elbow(
                    pos, cur_dir, next_dir, cur_bore, radius=_elbow_r(cur_bore),
                    skey="ELBW", desc=_ell90_desc(), material=fit_mat,
                    schedule_or_rating=_weld_sched("fit"),
                )
                cur_dir = next_dir
                pos = b.add_weld(
                    pos, cur_dir, cur_bore, joint_type=main_jt, shop_or_field=_pick_sof(),
                    schedule_or_rating=_weld_sched("fit"), material=pipe_mat,
                )
                pos, ps, pe = _emit_pipe(pos, cur_dir, next_len, cur_bore)
                host_pipes.append((ps, pe, cur_dir, cur_bore))
            else:
                pos, ps, pe = _emit_pipe(pos, cur_dir, _pick_run_len(cur_bore), cur_bore)
                host_pipes.append((ps, pe, cur_dir, cur_bore))

        elif ev == "tee":
            if not _can_add(4, 2, _res_w(), _res_p()):
                continue
            b_idx = ladder.index(cur_bore) if cur_bore in ladder else 0
            if b_idx > 0 and proc_rng.random() < 0.55:
                step = proc_rng.choice([1, 2]) if (b_idx >= 2 and not is_sw_regime) else 1
                branch_bore = ladder[b_idx - step]
            else:
                branch_bore = cur_bore
            b_dir = b.pick_branch_dir(pos, cur_dir, max(36.0, branch_bore * 3.5), proc_rng)
            pos = b.add_weld(
                pos, cur_dir, cur_bore, joint_type=main_jt, shop_or_field=_pick_sof(),
                schedule_or_rating=_weld_sched("fit"), material=pipe_mat,
            )
            pos, branch_pt, _ = b.add_tee(
                pos, cur_dir, b_dir, cur_bore, branch_bore,
                skey="TESW" if is_sw_regime else "TEBW",
                desc=_tee_desc(cur_bore, branch_bore),
                material=fit_mat, schedule_or_rating=_weld_sched("fit"),
            )
            tee_branches.append((branch_pt, b_dir, branch_bore))
            branch_res_w += 1
            branch_res_p += 1
            pos = b.add_weld(
                pos, cur_dir, cur_bore, joint_type=main_jt, shop_or_field=_pick_sof(),
                schedule_or_rating=_weld_sched("fit"), material=pipe_mat,
            )
            pos, ps, pe = _emit_pipe(pos, cur_dir, _pick_run_len(cur_bore), cur_bore)
            host_pipes.append((ps, pe, cur_dir, cur_bore))

        elif ev == "valve":
            if not _can_add(2, 1, _res_w(), _res_p()):
                continue
            if is_sw_regime:
                dev_kind = proc_rng.choices(
                    ["gate", "ball", "check", "union", "coupling"],
                    weights=[0.32, 0.22, 0.16, 0.15, 0.15],
                )[0]
                if dev_kind in ("union", "coupling"):
                    w_sch = _weld_sched("fit")
                    pos = b.add_weld(
                        pos, cur_dir, cur_bore, joint_type="SW", shop_or_field=_pick_sof(),
                        schedule_or_rating=w_sch, material=pipe_mat,
                    )
                    pos = b.add_coupling(
                        pos, cur_dir, cur_bore,
                        block_type="UNION" if dev_kind == "union" else "COUPLING",
                        length=2.5, conn="PL",
                        skey="UNSW" if dev_kind == "union" else "COSW",
                        desc=spec["union_desc"] if dev_kind == "union" else spec["coupling_desc"],
                        material=fmat, schedule_or_rating=sw_fit_rating,
                    )
                    pos = b.add_weld(
                        pos, cur_dir, cur_bore, joint_type="SW", shop_or_field=_pick_sof(),
                        schedule_or_rating=w_sch, material=pipe_mat,
                    )
                else:
                    v_skey = {"gate": "VGSW", "ball": "VBSW", "check": "VCSW"}[dev_kind]
                    v_desc = {
                        "gate": spec["valve_desc"],
                        "ball": f"BALL VALVE SW {sw_val_rating}",
                        "check": spec["check_valve_desc"],
                    }[dev_kind]
                    pos = b.add_weld(
                        pos, cur_dir, cur_bore, joint_type="SW", shop_or_field=_pick_sof(),
                        schedule_or_rating=sw_val_rating, material=pipe_mat,
                    )
                    pos = b.add_valve(
                        pos, cur_dir, cur_bore, conn="PL", skey=v_skey, desc=v_desc,
                        material=fmat, schedule_or_rating=sw_val_rating,
                    )
                    pos = b.add_weld(
                        pos, cur_dir, cur_bore, joint_type="SW", shop_or_field=_pick_sof(),
                        schedule_or_rating=sw_val_rating, material=pipe_mat,
                    )
                pos, ps, pe = _emit_pipe(pos, cur_dir, _pick_run_len(cur_bore), cur_bore)
                host_pipes.append((ps, pe, cur_dir, cur_bore))
            elif not zero_flange_mode:
                # Metallic BW inline flanged RF valve between two mating WN flanges
                v_kind, v_skey = proc_rng.choice([
                    ("GATE VALVE", "VGFL"),
                    ("GLOBE VALVE", "VGFL"),
                    ("SWING CHECK VALVE", "VCFL"),
                    ("BALL VALVE", "VBFL"),
                ])
                v_mat = "A351-CF8M" if ("316" in pipe_mat or "304" in pipe_mat) else "A216-WCB"
                v_desc = f"{v_kind} {frat} RF FLG {v_mat}"
                pos = b.add_weld(
                    pos, cur_dir, cur_bore, joint_type="BW", shop_or_field=_pick_sof(),
                    schedule_or_rating=sched, material=pipe_mat,
                )
                pos = b.add_flange(
                    pos, cur_dir, cur_bore, face_first=False, skey="FLWN",
                    desc=_flg_desc(), material=fmat, schedule_or_rating=frat,
                )
                pos = b.add_valve(
                    pos, cur_dir, cur_bore, conn="FL", skey=v_skey,
                    desc=v_desc, material=v_mat, schedule_or_rating=frat,
                )
                pos = b.add_flange(
                    pos, cur_dir, cur_bore, face_first=True, skey="FLWN",
                    desc=_flg_desc(), material=fmat, schedule_or_rating=frat,
                )
                pos = b.add_weld(
                    pos, cur_dir, cur_bore, joint_type="BW", shop_or_field=_pick_sof(),
                    schedule_or_rating=sched, material=pipe_mat,
                )
                pos, ps, pe = _emit_pipe(pos, cur_dir, _pick_run_len(cur_bore), cur_bore)
                host_pipes.append((ps, pe, cur_dir, cur_bore))

    # Guarantee at least 2 welds before closing if plain-to-plain somehow skipped all events
    if len(b.welds_meta) + (0 if end_term == "plain" else 1) < 2:
        next_len = _pick_run_len(cur_bore)
        next_dir = _v8_pick_clear_turn_dir(
            b, pos, cur_dir, next_len, cur_bore, proc_rng, elbow_radius=_elbow_r(cur_bore),
        )
        pos = b.add_weld(
            pos, cur_dir, cur_bore, joint_type=main_jt, shop_or_field="shop",
            schedule_or_rating=_weld_sched("fit"), material=pipe_mat,
        )
        pos = b.add_elbow(
            pos, cur_dir, next_dir, cur_bore, radius=_elbow_r(cur_bore),
            skey="ELSW" if is_sw_regime else "ELBW",
            desc=_ell90_desc(), material=fit_mat, schedule_or_rating=_weld_sched("fit"),
        )
        cur_dir = next_dir
        pos = b.add_weld(
            pos, cur_dir, cur_bore, joint_type=main_jt, shop_or_field="shop",
            schedule_or_rating=_weld_sched("fit"), material=pipe_mat,
        )
        pos, ps, pe = _emit_pipe(pos, cur_dir, next_len, cur_bore)
        host_pipes.append((ps, pe, cur_dir, cur_bore))

    # 6. End termination (with optional direct ELBOW -> FLANGE/CAP fitting-to-fitting seam)
    rem_res_w = tap_res_w + branch_res_w
    rem_res_p = tap_res_p + branch_res_p
    if (f2f_ell_end_flg or f2f_ell_end_cap) and _can_add(2, 0, rem_res_w, rem_res_p):
        exit_dir = _v8_pick_clear_turn_dir(
            b, pos, cur_dir, max(20.0, cur_bore * 2.5), cur_bore, proc_rng,
            elbow_radius=_elbow_r(cur_bore),
        )
        pos = b.add_weld(
            pos, cur_dir, cur_bore, joint_type=main_jt, shop_or_field=_pick_sof(),
            schedule_or_rating=_weld_sched("fit"), material=pipe_mat,
        )
        pos = b.add_elbow(
            pos, cur_dir, exit_dir, cur_bore, radius=_elbow_r(cur_bore),
            skey="ELBW", desc=_ell90_desc(), material=fit_mat, schedule_or_rating=_weld_sched("fit"),
        )
        cur_dir = exit_dir
        pos = b.add_weld(
            pos, cur_dir, cur_bore, joint_type=main_jt, shop_or_field=_pick_sof(terminal=True),
            schedule_or_rating=_weld_sched("flg" if f2f_ell_end_flg else "fit"), material=pipe_mat,
        )
        if f2f_ell_end_flg:
            b.add_flange(
                pos, cur_dir, cur_bore, face_first=False, skey="FLWN",
                desc=_flg_desc(), material=fmat, schedule_or_rating=frat,
            )
        else:
            b.add_cap(
                pos, cur_dir, cur_bore, skey="KAPL", desc=_cap_desc(),
                material=fit_mat, schedule_or_rating=_weld_sched("fit"),
            )
    elif end_term == "flange" and _can_add(1, 0, rem_res_w, rem_res_p):
        pos = b.add_weld(
            pos, cur_dir, cur_bore, joint_type=main_jt, shop_or_field=_pick_sof(terminal=True),
            schedule_or_rating=_weld_sched("flg"), material=pipe_mat,
        )
        b.add_flange(
            pos, cur_dir, cur_bore, face_first=False,
            skey="FLSW" if is_sw_regime else "FLWN",
            desc=_flg_desc(), material=fmat, schedule_or_rating=frat,
        )
    elif end_term == "cap" and _can_add(1, 0, rem_res_w, rem_res_p):
        pos = b.add_weld(
            pos, cur_dir, cur_bore, joint_type=main_jt, shop_or_field=_pick_sof(terminal=True),
            schedule_or_rating=_weld_sched("fit"), material=pipe_mat,
        )
        b.add_cap(
            pos, cur_dir, cur_bore,
            skey="KASW" if is_sw_regime else "KAPL",
            desc=_cap_desc(), material=fit_mat, schedule_or_rating=_weld_sched("fit"),
        )
    elif end_term == "swxthd_valve_plug" and is_sw_regime and _can_add(1, 0, rem_res_w, rem_res_p):
        pos = b.add_weld(
            pos, cur_dir, cur_bore, joint_type="SW", shop_or_field=_pick_sof(terminal=True),
            schedule_or_rating=sw_val_rating, material=pipe_mat,
        )
        v_desc = proc_rng.choice([spec["drain_valve_desc"], f"BALL VALVE SWxTHD {sw_val_rating}"])
        pos = b.add_valve(
            pos, cur_dir, cur_bore, conn="PL", conn_out="SC", skey="VGSW",
            desc=v_desc, material=fmat, schedule_or_rating=sw_val_rating,
        )
        b.add_cap(
            pos, cur_dir, cur_bore, conn="SC", skey="KASC",
            desc=spec["plug_desc"], material=fmat, schedule_or_rating=sw_fit_rating,
        )

    # 7. Complete queued tee branches
    for b_idx_loop, (branch_pt, b_dir, b_bore) in enumerate(tee_branches):
        rem_branches = len(tee_branches) - b_idx_loop - 1
        br_res_w = tap_res_w + rem_branches
        br_res_p = tap_res_p + rem_branches

        # Mandatory TEE branch weld #3 + first branch pipe
        bp = b.add_weld(
            branch_pt, b_dir, b_bore, joint_type=main_jt, shop_or_field=_pick_sof(),
            schedule_or_rating=_weld_sched("fit"), material=pipe_mat,
        )
        br_len = _pick_run_len(b_bore)
        if not is_hdpe:
            br_len = min(br_len, 120.0)
        bp, bps, bpe = _emit_pipe(bp, b_dir, br_len, b_bore)
        host_pipes.append((bps, bpe, b_dir, b_bore))

        # Independently pick branch elbows (0, 1, or 2)
        br_elbows = proc_rng.choices([0, 1, 2], weights=[0.48, 0.38, 0.14])[0]
        for _ in range(br_elbows):
            if not _can_add(2, 1, br_res_w + 1, br_res_p):
                break
            leg_b = _pick_run_len(b_bore)
            if not is_hdpe:
                leg_b = min(leg_b, 96.0)
            bd_next = _v8_pick_clear_turn_dir(
                b, bp, b_dir, leg_b, b_bore, proc_rng, elbow_radius=_elbow_r(b_bore),
            )
            bp = b.add_weld(
                bp, b_dir, b_bore, joint_type=main_jt, shop_or_field=_pick_sof(),
                schedule_or_rating=_weld_sched("fit"), material=pipe_mat,
            )
            bp = b.add_elbow(
                bp, b_dir, bd_next, b_bore, radius=_elbow_r(b_bore),
                skey="ELSW" if is_sw_regime else "ELBW",
                desc=_ell90_desc(), material=fit_mat, schedule_or_rating=_weld_sched("fit"),
            )
            b_dir = bd_next
            bp = b.add_weld(
                bp, b_dir, b_bore, joint_type=main_jt, shop_or_field=_pick_sof(),
                schedule_or_rating=_weld_sched("fit"), material=pipe_mat,
            )
            bp, _, _ = _emit_pipe(bp, b_dir, leg_b, b_bore)

        # Independently pick branch termination
        if zero_flange_mode:
            br_term = proc_rng.choices(["plain", "cap"], weights=[0.55, 0.45])[0]
        else:
            br_term = proc_rng.choices(["flange", "cap", "plain"], weights=[0.46, 0.27, 0.27])[0]
        if is_sw_regime and proc_rng.random() < 0.25:
            br_term = "swxthd_valve_plug"

        if br_term == "flange" and _can_add(1, 0, br_res_w, br_res_p):
            bp = b.add_weld(
                bp, b_dir, b_bore, joint_type=main_jt, shop_or_field=_pick_sof(terminal=True),
                schedule_or_rating=_weld_sched("flg"), material=pipe_mat,
            )
            b.add_flange(
                bp, b_dir, b_bore, face_first=False,
                skey="FLSW" if is_sw_regime else "FLWN",
                desc=_flg_desc(), material=fmat, schedule_or_rating=frat,
            )
        elif br_term == "cap" and _can_add(1, 0, br_res_w, br_res_p):
            bp = b.add_weld(
                bp, b_dir, b_bore, joint_type=main_jt, shop_or_field=_pick_sof(terminal=True),
                schedule_or_rating=_weld_sched("fit"), material=pipe_mat,
            )
            b.add_cap(
                bp, b_dir, b_bore,
                skey="KASW" if is_sw_regime else "KAPL",
                desc=_cap_desc(), material=fit_mat, schedule_or_rating=_weld_sched("fit"),
            )
        elif br_term == "swxthd_valve_plug" and is_sw_regime and _can_add(1, 0, br_res_w, br_res_p):
            bp = b.add_weld(
                bp, b_dir, b_bore, joint_type="SW", shop_or_field=_pick_sof(terminal=True),
                schedule_or_rating=sw_val_rating, material=pipe_mat,
            )
            v_desc = proc_rng.choice([spec["drain_valve_desc"], f"BALL VALVE SWxTHD {sw_val_rating}"])
            bp = b.add_valve(
                bp, b_dir, b_bore, conn="PL", conn_out="SC", skey="VGSW",
                desc=v_desc, material=fmat, schedule_or_rating=sw_val_rating,
            )
            b.add_cap(
                bp, b_dir, b_bore, conn="SC", skey="KASC",
                desc=spec["plug_desc"], material=fmat, schedule_or_rating=sw_fit_rating,
            )

    # 8. Place olets / small-bore taps cleanly on straight host pipe segments (>= 14" end clearance)
    if n_olets <= 0 or not host_pipes:
        return

    # Build candidate attachment slots with strict >= 14" clearance from segment ends
    tap_slots: list[tuple[Vec3, Vec3, float]] = []
    shuffled_hosts = list(host_pipes)
    proc_rng.shuffle(shuffled_hosts)
    for hs, he, hdir, hbore in shuffled_hosts:
        seg_len = _vdist(hs, he)
        margin = max(14.0, hbore * 1.15)
        if seg_len >= 2.0 * margin + 32.0:
            # Long host pipe can hold up to 2 well-spaced taps (>= 24" apart)
            for frac in (proc_rng.uniform(0.28, 0.34), proc_rng.uniform(0.66, 0.72)):
                pt = _vadd(hs, _vscale(_vsub(he, hs), frac))
                if _vdist(pt, hs) >= margin and _vdist(pt, he) >= margin:
                    tap_slots.append((pt, hdir, hbore))
        elif seg_len >= 2.0 * margin + 4.0:
            lo_f = margin / seg_len
            hi_f = 1.0 - lo_f
            frac = proc_rng.uniform(max(0.35, lo_f), min(0.65, hi_f)) if hi_f > lo_f else 0.5
            pt = _vadd(hs, _vscale(_vsub(he, hs), frac))
            tap_slots.append((pt, hdir, hbore))

    if not tap_slots:
        return

    # Match small-bore SW spec for mixed_bw_sw taps
    if is_mixed:
        if "316" in pipe_mat or "304" in pipe_mat or "SS" in spec["spec"]:
            sw_tap_spec = proc_rng.choice([_V8_SW_SPECS[2], _V8_SW_SPECS[5]])  # SS 3000# SW (150#/300# flg)
        else:
            sw_tap_spec = proc_rng.choice([_V8_SW_SPECS[0], _V8_SW_SPECS[3], _V8_SW_SPECS[4]])  # CS 3000#/6000# SW
    else:
        sw_tap_spec = spec

    sw_t_rating = sw_tap_spec.get("fitting_rating", "3000#")
    sw_t_vrating = sw_tap_spec.get("valve_rating", "800#")
    sw_t_frating = sw_tap_spec.get("flange_rating", "150#")
    if sw_t_frating not in ("150#", "300#"):
        sw_t_frating = proc_rng.choice(["150#", "300#"])
    sw_t_mat = sw_tap_spec.get("pipe_mat", pipe_mat)
    sw_t_fmat = sw_tap_spec.get("forged_mat", fmat)
    sw_t_sched = sw_tap_spec.get("schedule", "XS")
    sw_t_flg_desc = (
        f"FLG SW {sw_t_frating} RF SS 316L {sw_t_sched}"
        if ("316" in sw_t_fmat or "304" in sw_t_fmat)
        else f"FLG SW {sw_t_frating} RF STL {sw_t_sched} {sw_t_fmat}"
    )

    if is_mixed:
        # Independently pick EACH tap from the 6 distinct branch patterns, guaranteeing >= 1 SW tap
        sw_patterns = [1, 4] if zero_flange_mode else [1, 2, 3, 4]
        all_patterns = [1, 3, 4, 5, 6] if zero_flange_mode else [1, 2, 3, 4, 5, 6]
        n_actual = min(n_olets, len(tap_slots))
        patterns = [proc_rng.choice(sw_patterns)] + [proc_rng.choice(all_patterns) for _ in range(n_actual - 1)]
        proc_rng.shuffle(patterns)
    elif is_sw_regime:
        n_actual = min(n_olets, len(tap_slots))
        patterns = [proc_rng.choice([1, 4, 5]) for _ in range(n_actual)]
    else:
        n_actual = min(n_olets, len(tap_slots))
        patterns = [proc_rng.choice([5, 6]) for _ in range(n_actual)]

    for slot_idx in range(n_actual):
        olet_centre, h_dir, h_bore = tap_slots[slot_idx]
        pat = patterns[slot_idx]

        # Valid small-bore tap size strictly smaller than host bore
        valid_sw_bores = [tb for tb in _V8_SW_BORES if tb < h_bore]
        if not valid_sw_bores:
            continue
        if pat in (1, 3):
            if is_sw_regime and pipe_count >= 9:
                pat = 4
            elif h_bore >= 10.0:
                crisp_bores = [tb for tb in valid_sw_bores if tb >= 1.5]
                if crisp_bores:
                    valid_sw_bores = crisp_bores
            elif h_bore >= 6.0:
                crisp_bores = [tb for tb in valid_sw_bores if tb >= 1.0]
                if crisp_bores:
                    valid_sw_bores = crisp_bores
            elif is_sw_regime:
                crisp_bores = [tb for tb in valid_sw_bores if tb >= 0.75]
                if crisp_bores:
                    valid_sw_bores = crisp_bores
                else:
                    pat = 4
        tap_bore = proc_rng.choice(valid_sw_bores)
        sw_r = max(1.5, tap_bore * 1.25)
        olet_len = max(2.5, h_bore * 0.5 + 1.0)

        # Downgrade complex tap patterns gracefully if near weld/pipe budget
        if pat == 3 and not _can_add(7, 3):
            pat = 1 if _can_add(3, 1) else 5
        elif pat in (1, 2, 4) and not _can_add(3, 1):
            pat = 5
        elif pat == 6 and not _can_add(3, 1):
            pat = 5
        if pat == 5 and not _can_add(1, 0):
            break

        if pat == 5:
            # Pattern 5: THREDOLET (1 OW) + HEX PLUG 3000# THD (0 welds)
            tap_dir = b.pick_branch_dir(olet_centre, h_dir, 14.0, proc_rng)
            tol_desc = f"THREDOLET {_format_nps(h_bore)}x{_format_nps(tap_bore)} {sw_t_rating} {sw_t_fmat}"
            plug_desc = f"HEX PLUG {sw_t_rating} THD {sw_t_fmat}"
            t_pos = b.add_olet(
                olet_centre, tap_dir, tap_bore, olet_len=olet_len,
                conn="SC", skey="OLSC", desc=tol_desc,
                schedule_or_rating=sw_t_rating, material=sw_t_fmat,
            )
            b.add_cap(
                t_pos, tap_dir, tap_bore, conn="SC", skey="KASC",
                desc=plug_desc, material=sw_t_fmat, schedule_or_rating=sw_t_rating,
            )

        elif pat == 6:
            # Pattern 6: WELDOLET (1 OW + 1 BW) -> short BW pup -> BW FLANGE / BW CAP / BW 90° ELL -> BW FLANGE
            sub = proc_rng.choice(["cap", "flange", "ell_end"])
            if zero_flange_mode and sub == "flange":
                sub = "cap"
            if sub == "ell_end" and not _can_add(5, 2):
                sub = "cap" if zero_flange_mode else "flange"
            reach = 36.0 if sub == "ell_end" else 24.0
            tap_dir = b.pick_branch_dir(olet_centre, h_dir, reach, proc_rng)
            wol_bore = proc_rng.choice([tb for tb in (0.75, 1.0, 1.5, 2.0) if tb < h_bore] or [tap_bore])
            wol_desc = f"WELDOLET {_format_nps(h_bore)}x{_format_nps(wol_bore)} 3000# {fmat}"
            wol_sched = "SCH80" if sched in ("STD", "SCH40", "SCH10S", "SCH40S") else sched
            wol_pipe_desc = f"PIPE {wol_sched} SMLS {pipe_mat}"
            t_pos = b.add_olet(
                olet_centre, tap_dir, wol_bore, olet_len=olet_len,
                conn="PL", skey="OLBW", desc=wol_desc,
                schedule_or_rating="3000#", material=fmat,
            )
            t_pos = b.add_weld(
                t_pos, tap_dir, wol_bore, joint_type="BW", shop_or_field="shop",
                schedule_or_rating=wol_sched, material=pipe_mat,
            )
            pup_len = _pick_length(proc_rng, 10, 20)
            t_pos, _, _ = _emit_pipe(t_pos, tap_dir, pup_len, wol_bore, desc=wol_pipe_desc, mat=pipe_mat, sch=wol_sched)

            if sub == "ell_end":
                t_pos = b.add_weld(
                    t_pos, tap_dir, wol_bore, joint_type="BW", shop_or_field="shop",
                    schedule_or_rating=wol_sched, material=pipe_mat,
                )
                stub_len = _pick_length(proc_rng, 10, 18)
                t_turn = _v8_pick_clear_turn_dir(
                    b, t_pos, tap_dir, stub_len + 6.0, wol_bore, proc_rng,
                    elbow_radius=max(1.5, wol_bore * 1.5),
                )
                t_pos = b.add_elbow(
                    t_pos, tap_dir, t_turn, wol_bore, skey="ELBW",
                    desc=f"Elbow 90 LR {wol_sched} (BW)", material=fit_mat, schedule_or_rating=wol_sched,
                )
                t_pos = b.add_weld(
                    t_pos, t_turn, wol_bore, joint_type="BW", shop_or_field="shop",
                    schedule_or_rating=wol_sched, material=pipe_mat,
                )
                t_pos, _, _ = _emit_pipe(t_pos, t_turn, stub_len, wol_bore, desc=wol_pipe_desc, mat=pipe_mat, sch=wol_sched)
                t_pos = b.add_weld(
                    t_pos, t_turn, wol_bore, joint_type="BW", shop_or_field=_pick_sof(terminal=True),
                    schedule_or_rating=wol_sched, material=pipe_mat,
                )
                if zero_flange_mode:
                    b.add_cap(
                        t_pos, t_turn, wol_bore, skey="KAPL", desc=f"Cap {wol_sched} (BW)",
                        material=fit_mat, schedule_or_rating=wol_sched,
                    )
                else:
                    b.add_flange(
                        t_pos, t_turn, wol_bore, face_first=False, skey="FLWN",
                        desc=f"Weld Neck Flange RF {wol_sched} {frat}",
                        material=fmat, schedule_or_rating=frat,
                    )
            else:
                t_pos = b.add_weld(
                    t_pos, tap_dir, wol_bore, joint_type="BW", shop_or_field=_pick_sof(terminal=True),
                    schedule_or_rating=wol_sched, material=pipe_mat,
                )
                if sub == "flange" and not zero_flange_mode:
                    b.add_flange(
                        t_pos, tap_dir, wol_bore, face_first=False, skey="FLWN",
                        desc=f"Weld Neck Flange RF {wol_sched} {frat}",
                        material=fmat, schedule_or_rating=frat,
                    )
                else:
                    b.add_cap(
                        t_pos, tap_dir, wol_bore, skey="KAPL", desc=f"Cap {wol_sched} (BW)",
                        material=fit_mat, schedule_or_rating=wol_sched,
                    )

        else:
            # Patterns 1, 2, 3, 4: SOCKOLET (1 OW + 1 SW) -> short 3"/6" PIPE NIPPLE -> SW assembly
            reach = 34.0 if pat == 3 else 20.0
            tap_dir = (
                _v8_pick_valve_safe_branch_dir(b, olet_centre, h_dir, reach, diag_boxes, proc_rng)
                if pat in (1, 3) and diag_boxes
                else b.pick_branch_dir(olet_centre, h_dir, reach, proc_rng)
            )
            sol_desc = f"SOCKOLET {_format_nps(h_bore)}x{_format_nps(tap_bore)} {sw_t_rating} {sw_t_fmat}"
            t_pos = b.add_olet(
                olet_centre, tap_dir, tap_bore, olet_len=olet_len,
                conn="PL", skey="OLSW", desc=sol_desc,
                schedule_or_rating=sw_t_rating, material=sw_t_fmat,
            )
            t_pos = b.add_weld(
                t_pos, tap_dir, tap_bore, joint_type="SW", shop_or_field="shop",
                schedule_or_rating=sw_t_rating, material=sw_t_mat,
            )
            nip_len = proc_rng.choice([3.0, 6.0])
            nip_desc = _v8_make_nipple_desc(nip_len, sw_tap_spec, nipple_style)
            t_pos, _, _ = _emit_pipe(
                t_pos, tap_dir, nip_len, tap_bore,
                desc=nip_desc, mat=sw_t_mat, sch=sw_t_sched,
            )

            if pat == 1:
                # Pattern 1: GATE/BALL VALVE SWxTHD 800# (1 SW) + HEX PLUG 3000# THD (0 welds)
                v_kind = proc_rng.choice(["GATE", "BALL"])
                v_skey = "VGSW" if v_kind == "GATE" else "VBSW"
                t_pos = b.add_weld(
                    t_pos, tap_dir, tap_bore, joint_type="SW", shop_or_field="shop",
                    schedule_or_rating=sw_t_vrating, material=sw_t_mat,
                )
                t_pos = b.add_valve(
                    t_pos, tap_dir, tap_bore, conn="PL", conn_out="SC", skey=v_skey,
                    desc=f"{v_kind} VALVE SWxTHD {sw_t_vrating}",
                    material=sw_t_fmat, schedule_or_rating=sw_t_vrating,
                )
                b.add_cap(
                    t_pos, tap_dir, tap_bore, conn="SC", skey="KASC",
                    desc=f"HEX PLUG {sw_t_rating} THD {sw_t_fmat}",
                    material=sw_t_fmat, schedule_or_rating=sw_t_rating,
                )

            elif pat == 2 and not zero_flange_mode:
                # Pattern 2: SW FLANGE 150#/300# (1 SW)
                t_pos = b.add_weld(
                    t_pos, tap_dir, tap_bore, joint_type="SW", shop_or_field=_pick_sof(terminal=True),
                    schedule_or_rating=sw_t_frating, material=sw_t_mat,
                )
                b.add_flange(
                    t_pos, tap_dir, tap_bore, face_first=False, skey="FLSW",
                    desc=sw_t_flg_desc, material=sw_t_fmat, schedule_or_rating=sw_t_frating,
                )

            elif pat == 3:
                # Pattern 3: SW GATE VALVE 800# (2 SW) -> short nipple -> SW 90° ELL (2 SW) -> short nipple -> SW FLANGE/CAP (1 SW)
                t_pos = b.add_weld(
                    t_pos, tap_dir, tap_bore, joint_type="SW", shop_or_field="shop",
                    schedule_or_rating=sw_t_vrating, material=sw_t_mat,
                )
                t_pos = b.add_valve(
                    t_pos, tap_dir, tap_bore, conn="PL", skey="VGSW",
                    desc=f"GATE VALVE SW {sw_t_vrating}",
                    material=sw_t_fmat, schedule_or_rating=sw_t_vrating,
                )
                t_pos = b.add_weld(
                    t_pos, tap_dir, tap_bore, joint_type="SW", shop_or_field="shop",
                    schedule_or_rating=sw_t_vrating, material=sw_t_mat,
                )
                nip2_len = proc_rng.choice([6.0, 8.0])
                t_pos, _, _ = _emit_pipe(
                    t_pos, tap_dir, nip2_len, tap_bore,
                    desc=_v8_make_nipple_desc(nip2_len, sw_tap_spec, nipple_style),
                    mat=sw_t_mat, sch=sw_t_sched,
                )
                t_pos = b.add_weld(
                    t_pos, tap_dir, tap_bore, joint_type="SW", shop_or_field="shop",
                    schedule_or_rating=sw_t_rating, material=sw_t_mat,
                )
                stub_len = proc_rng.choice([6.0, 10.0])
                t_turn = _v8_pick_clear_turn_dir(
                    b, t_pos, tap_dir, stub_len + 6.0, tap_bore, proc_rng, elbow_radius=sw_r,
                )
                t_pos = b.add_elbow(
                    t_pos, tap_dir, t_turn, tap_bore, radius=sw_r, skey="ELSW",
                    desc=sw_tap_spec.get("ell_desc", f"ELL 90 DEG {sw_t_rating} SW {sw_t_fmat}"),
                    material=sw_t_fmat, schedule_or_rating=sw_t_rating,
                )
                t_pos = b.add_weld(
                    t_pos, t_turn, tap_bore, joint_type="SW", shop_or_field="shop",
                    schedule_or_rating=sw_t_rating, material=sw_t_mat,
                )
                t_pos, _, _ = _emit_pipe(
                    t_pos, t_turn, stub_len, tap_bore,
                    desc=sw_tap_spec.get("pipe_desc", f"PIPE {sw_t_sched} SMLS {sw_t_mat}"),
                    mat=sw_t_mat, sch=sw_t_sched,
                )
                if zero_flange_mode:
                    t_pos = b.add_weld(
                        t_pos, t_turn, tap_bore, joint_type="SW", shop_or_field=_pick_sof(terminal=True),
                        schedule_or_rating=sw_t_rating, material=sw_t_mat,
                    )
                    b.add_cap(
                        t_pos, t_turn, tap_bore, skey="KASW",
                        desc=f"CAP {sw_t_rating} SW {sw_t_fmat}",
                        material=sw_t_fmat, schedule_or_rating=sw_t_rating,
                    )
                else:
                    t_pos = b.add_weld(
                        t_pos, t_turn, tap_bore, joint_type="SW", shop_or_field=_pick_sof(terminal=True),
                        schedule_or_rating=sw_t_frating, material=sw_t_mat,
                    )
                    b.add_flange(
                        t_pos, t_turn, tap_bore, face_first=False, skey="FLSW",
                        desc=sw_t_flg_desc, material=sw_t_fmat, schedule_or_rating=sw_t_frating,
                    )

            else:
                # Pattern 4: SW CAP 3000# (1 SW)
                t_pos = b.add_weld(
                    t_pos, tap_dir, tap_bore, joint_type="SW", shop_or_field=_pick_sof(terminal=True),
                    schedule_or_rating=sw_t_rating, material=sw_t_mat,
                )
                b.add_cap(
                    t_pos, tap_dir, tap_bore, skey="KASW",
                    desc=f"CAP {sw_t_rating} SW {sw_t_fmat}",
                    material=sw_t_fmat, schedule_or_rating=sw_t_rating,
                )


# ---------------------------------------------------------------------------
# V9 Targeted Realism Archetypes (opt-in via V9_ARCHETYPES)
# ---------------------------------------------------------------------------

def _build_tight_cluster_flange_spool(
    b: _SpoolBuilder,
    rng: random.Random,
    regime: str,
    spec: dict[str, str],
    bore: float,
) -> None:
    """V9 Archetype 1: Tight fitting-to-fitting clusters separated by long straight runs
    (ideal hosts for [1] item boxes, flow arrows, and welded/bolted supports).

    - BW steel variant: WN flange -> concentric reducer -> 90-ell cluster,
      TEE -> direct WN flange + bolted flanged gate/plug valve -> WN flange cluster,
      and exit 90-ell -> direct WN flange cluster.
    - SW small-bore variant: SW flange -> direct SW gate/ball valve cluster,
      SW TEE -> direct SW 90-ell cluster, and exit SW 90-ell -> direct SW flange cluster.
    """
    if regime == "sw_smallbore":
        rating = spec["fitting_rating"]
        v_rating = spec["valve_rating"]
        f_rating = spec["flange_rating"]
        sched = spec["schedule"]
        mat = spec["pipe_mat"]
        fmat = spec["forged_mat"]
        sw_r = max(1.5, bore * 1.25)

        pos: Vec3 = (0.0, 0.0, 96.0)
        cur_dir: Vec3 = rng.choice([(1.0, 0.0, 0.0), (0.0, 1.0, 0.0)])

        # Cluster 1: SW Flange -> (1 shared SW) -> SW Gate/Ball Valve (ZERO pipe!)
        pos = b.add_flange(
            pos, cur_dir, bore, face_first=True, skey="FLSW", desc=spec["flg_desc"],
            material=fmat, schedule_or_rating=f_rating,
        )
        pos = b.add_weld(pos, cur_dir, bore, joint_type="SW", shop_or_field="shop", schedule_or_rating=v_rating, material=mat)
        v_skey, v_desc = rng.choice([("VGSW", spec["valve_desc"]), ("VBSW", f"BALL VALVE SW {v_rating}")])
        pos = b.add_valve(
            pos, cur_dir, bore, conn="PL", skey=v_skey, desc=v_desc,
            material=fmat, schedule_or_rating=v_rating,
        )
        pos = b.add_weld(pos, cur_dir, bore, joint_type="SW", shop_or_field="shop", schedule_or_rating=v_rating, material=mat)

        # Straight Pipe Run #1 (long clean host for item boxes, flow arrows, supports)
        pos, _, _ = b.add_pipe(
            pos, cur_dir, _pick_length(rng, 52, 82), bore,
            desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched,
        )

        # Cluster 2: SW Tee -> (1 shared SW) -> SW 90° Elbow (ZERO pipe!)
        pos = b.add_weld(pos, cur_dir, bore, joint_type="SW", shop_or_field="shop", schedule_or_rating=rating, material=mat)
        b_dir = b.pick_branch_dir(pos, cur_dir, 40.0, rng)
        pos, branch_pt, _ = b.add_tee(
            pos, cur_dir, b_dir, bore, bore, skey="TESW", desc=spec["tee_desc"],
            material=fmat, schedule_or_rating=rating,
        )
        pos = b.add_weld(pos, cur_dir, bore, joint_type="SW", shop_or_field="shop", schedule_or_rating=rating, material=mat)
        run2_len = _pick_length(rng, 52, 82)
        d1 = b.pick_turn_dir(pos, cur_dir, run2_len, rng, elbow_radius=sw_r, forbid_z=True)
        pos = b.add_elbow(
            pos, cur_dir, d1, bore, radius=sw_r, skey="ELSW", desc=spec["ell_desc"],
            material=fmat, schedule_or_rating=rating,
        )
        cur_dir = d1
        pos = b.add_weld(pos, cur_dir, bore, joint_type="SW", shop_or_field="shop", schedule_or_rating=rating, material=mat)

        # Straight Pipe Run #2
        pos, _, _ = b.add_pipe(
            pos, cur_dir, run2_len, bore,
            desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched,
        )

        # Cluster 3: SW 90° Elbow -> (1 shared SW) -> SW Flange (ZERO pipe!)
        pos = b.add_weld(pos, cur_dir, bore, joint_type="SW", shop_or_field="shop", schedule_or_rating=rating, material=mat)
        d2 = b.pick_turn_dir(pos, cur_dir, 22.0, rng, elbow_radius=sw_r, prefer_axes=((0.0, 0.0, 1.0),))
        pos = b.add_elbow(
            pos, cur_dir, d2, bore, radius=sw_r, skey="ELSW", desc=spec["ell_desc"],
            material=fmat, schedule_or_rating=rating,
        )
        cur_dir = d2
        pos = b.add_weld(pos, cur_dir, bore, joint_type="SW", shop_or_field="field", schedule_or_rating=f_rating, material=mat)
        b.add_flange(
            pos, cur_dir, bore, face_first=False, skey="FLSW", desc=spec["flg_desc"],
            material=fmat, schedule_or_rating=f_rating,
        )

        # SW Tee branch leg -> pipe -> SW Flange
        bp = b.add_weld(branch_pt, b_dir, bore, joint_type="SW", shop_or_field="shop", schedule_or_rating=rating, material=mat)
        bp, _, _ = b.add_pipe(
            bp, b_dir, _pick_length(rng, 26, 44), bore,
            desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched,
        )
        bp = b.add_weld(bp, b_dir, bore, joint_type="SW", shop_or_field="field", schedule_or_rating=f_rating, material=mat)
        b.add_flange(
            bp, b_dir, bore, face_first=False, skey="FLSW", desc=spec["flg_desc"],
            material=fmat, schedule_or_rating=f_rating,
        )
        return

    # BW Steel variant (2"–8")
    sched = spec["schedule"]
    frat = spec["flange_rating"]
    mat = spec["pipe_mat"]
    fit_mat = spec["fitting_mat"]
    fmat = spec["forged_mat"]

    red_map = {8.0: 6.0, 6.0: 4.0, 4.0: 3.0, 3.0: 2.0, 2.0: 1.5}
    red_bore = red_map.get(bore, 2.0)

    flg_desc = f"Weld Neck Flange RF {sched} {frat}"
    ell_desc = f"Elbow 90 LR {sched} (BW)"
    red_desc = f"Concentric Reducer {_format_nps(bore)}x{_format_nps(red_bore)} {sched} (BW)"
    tee_desc = f"Equal Tee {sched} (BW)"
    v_kind, v_skey = rng.choice([("GATE VALVE", "VGFL"), ("PLUG VALVE", "VPFL")])
    val_desc = f"{v_kind} {frat} RF FLG {fmat}"

    pos = (0.0, 0.0, 100.0)
    cur_dir = rng.choice([(1.0, 0.0, 0.0), (0.0, 1.0, 0.0)])

    # Cluster 1: WN Flange -> (1 shared BW) -> Concentric Reducer -> (1 shared BW) -> 90° Elbow (ZERO pipe!)
    pos = b.add_flange(
        pos, cur_dir, bore, face_first=True, skey="FLWN", desc=flg_desc,
        material=fmat, schedule_or_rating=frat,
    )
    pos = b.add_weld(pos, cur_dir, bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)
    pos = b.add_reducer(
        pos, cur_dir, bore, red_bore, eccentric=False, skey="RCBW", desc=red_desc,
        material=fit_mat, schedule_or_rating=sched,
    )
    cur_bore = red_bore
    pos = b.add_weld(pos, cur_dir, cur_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)
    run1_len = _pick_length(rng, 54, 86)
    d1 = b.pick_turn_dir(pos, cur_dir, run1_len, rng, elbow_radius=cur_bore * 1.5, forbid_z=True)
    pos = b.add_elbow(
        pos, cur_dir, d1, cur_bore, skey="ELBW", desc=ell_desc,
        material=fit_mat, schedule_or_rating=sched,
    )
    cur_dir = d1
    pos = b.add_weld(pos, cur_dir, cur_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)

    # Straight Pipe Run #1 (clean host for supports / item boxes / flow arrows)
    pos, _, _ = b.add_pipe(
        pos, cur_dir, run1_len, cur_bore,
        desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched,
    )

    # Cluster 2: TEE -> (1 shared BW) -> WN Flange + Flanged Gate/Plug Valve (0 welds) + WN Flange
    pos = b.add_weld(pos, cur_dir, cur_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)
    b_dir = b.pick_branch_dir(pos, cur_dir, 46.0, rng)
    pos, branch_pt, _ = b.add_tee(
        pos, cur_dir, b_dir, cur_bore, cur_bore, skey="TEBW", desc=tee_desc,
        material=fit_mat, schedule_or_rating=sched,
    )
    pos = b.add_weld(pos, cur_dir, cur_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)
    pos = b.add_flange(
        pos, cur_dir, cur_bore, face_first=False, skey="FLWN", desc=flg_desc,
        material=fmat, schedule_or_rating=frat,
    )
    pos = b.add_valve(
        pos, cur_dir, cur_bore, conn="FL", skey=v_skey, desc=val_desc,
        material=fmat, schedule_or_rating=frat,
    )
    pos = b.add_flange(
        pos, cur_dir, cur_bore, face_first=True, skey="FLWN", desc=flg_desc,
        material=fmat, schedule_or_rating=frat,
    )
    pos = b.add_weld(pos, cur_dir, cur_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)

    # Straight Pipe Run #2 (clean host for supports / item boxes / flow arrows)
    run2_len = _pick_length(rng, 54, 86)
    pos, _, _ = b.add_pipe(
        pos, cur_dir, run2_len, cur_bore,
        desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched,
    )

    # Cluster 3: 90° Elbow -> (1 shared BW) -> WN Flange (ZERO pipe!)
    pos = b.add_weld(pos, cur_dir, cur_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)
    d2 = b.pick_turn_dir(
        pos, cur_dir, max(24.0, cur_bore * 2.5), rng,
        elbow_radius=cur_bore * 1.5, prefer_axes=((0.0, 0.0, 1.0),),
    )
    pos = b.add_elbow(
        pos, cur_dir, d2, cur_bore, skey="ELBW", desc=ell_desc,
        material=fit_mat, schedule_or_rating=sched,
    )
    cur_dir = d2
    pos = b.add_weld(pos, cur_dir, cur_bore, joint_type="BW", shop_or_field="field", schedule_or_rating=sched, material=mat)
    b.add_flange(
        pos, cur_dir, cur_bore, face_first=False, skey="FLWN", desc=flg_desc,
        material=fmat, schedule_or_rating=frat,
    )

    # TEE branch leg -> pipe -> WN Flange (or BW Cap)
    bp = b.add_weld(branch_pt, b_dir, cur_bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)
    bp, _, _ = b.add_pipe(
        bp, b_dir, _pick_length(rng, 28, 48), cur_bore,
        desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched,
    )
    bp = b.add_weld(bp, b_dir, cur_bore, joint_type="BW", shop_or_field="field", schedule_or_rating=sched, material=mat)
    if rng.random() < 0.65:
        b.add_flange(
            bp, b_dir, cur_bore, face_first=False, skey="FLWN", desc=flg_desc,
            material=fmat, schedule_or_rating=frat,
        )
    else:
        b.add_cap(
            bp, b_dir, cur_bore, skey="KAPL", desc=f"Cap {sched} (BW)",
            material=fit_mat, schedule_or_rating=sched,
        )


def _build_multi_olet_drain_vent_spool(
    b: _SpoolBuilder,
    rng: random.Random,
    spec: dict[str, str],
    bore: float,
) -> None:
    """V9 Archetype 2: 3"–12" BW steel header with 2–4 olet branches (mix of WOL, SOL, TOL)
    feeding short 3/4" / 1/2" drain/vent nipples (3"–6" long) into SW valves, SW caps, or SW unions.
    """
    sched = spec["schedule"]
    frat = spec["flange_rating"]
    mat = spec["pipe_mat"]
    fit_mat = spec["fitting_mat"]
    fmat = spec["forged_mat"]

    if "A312" in mat or "SS" in spec["spec"]:
        sw_spec = SMALL_BORE_SW_SPECS[2]  # SS300-80S-SW
    else:
        sw_spec = SMALL_BORE_SW_SPECS[0]  # CS150XS-SW

    sw_rating = sw_spec["fitting_rating"]
    sw_v_rating = sw_spec["valve_rating"]
    sw_mat = sw_spec["pipe_mat"]
    sw_fmat = sw_spec["forged_mat"]
    sw_sched = sw_spec["schedule"]

    flg_desc = f"Weld Neck Flange RF {sched} {frat}"
    ell_desc = f"Elbow 90 LR {sched} (BW)"
    cap_desc = f"Cap {sched} (BW)"

    pos: Vec3 = (0.0, 0.0, 110.0)
    cur_dir: Vec3 = rng.choice([(1.0, 0.0, 0.0), (0.0, 1.0, 0.0)])

    # Header: Start WN Flange -> Long Pipe #1 -> 90° BW Elbow -> Long Pipe #2 -> End WN Flange / BW Cap
    pos = b.add_flange(
        pos, cur_dir, bore, face_first=True, skey="FLWN", desc=flg_desc,
        material=fmat, schedule_or_rating=frat,
    )
    pos = b.add_weld(pos, cur_dir, bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)

    hdr1_len = _pick_length(rng, 72, 108)
    pos, h1_s, h1_e = b.add_pipe(
        pos, cur_dir, hdr1_len, bore,
        desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched,
    )
    h1_dir = cur_dir

    pos = b.add_weld(pos, cur_dir, bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)
    hdr2_len = _pick_length(rng, 72, 108)
    d1 = b.pick_turn_dir(pos, cur_dir, hdr2_len, rng, elbow_radius=bore * 1.5, forbid_z=True)
    pos = b.add_elbow(
        pos, cur_dir, d1, bore, skey="ELBW", desc=ell_desc,
        material=fit_mat, schedule_or_rating=sched,
    )
    cur_dir = d1
    pos = b.add_weld(pos, cur_dir, bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)

    pos, h2_s, h2_e = b.add_pipe(
        pos, cur_dir, hdr2_len, bore,
        desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched,
    )
    h2_dir = cur_dir

    pos = b.add_weld(pos, cur_dir, bore, joint_type="BW", shop_or_field="field", schedule_or_rating=sched, material=mat)
    if rng.random() < 0.7:
        b.add_flange(
            pos, cur_dir, bore, face_first=False, skey="FLWN", desc=flg_desc,
            material=fmat, schedule_or_rating=frat,
        )
    else:
        b.add_cap(pos, cur_dir, bore, skey="KAPL", desc=cap_desc, material=fit_mat, schedule_or_rating=sched)

    # 2 to 4 well-spaced olet slots across the two long header runs
    n_olets = rng.choice([2, 3, 4])
    if n_olets == 2:
        olet_kinds = ["SOL", rng.choice(["WOL", "TOL"])]
        slots = [
            (_vadd(h1_s, _vscale(_vsub(h1_e, h1_s), 0.50)), h1_dir),
            (_vadd(h2_s, _vscale(_vsub(h2_e, h2_s), 0.50)), h2_dir),
        ]
    elif n_olets == 3:
        olet_kinds = ["SOL", "WOL", "TOL"]
        slots = [
            (_vadd(h1_s, _vscale(_vsub(h1_e, h1_s), 0.30)), h1_dir),
            (_vadd(h1_s, _vscale(_vsub(h1_e, h1_s), 0.70)), h1_dir),
            (_vadd(h2_s, _vscale(_vsub(h2_e, h2_s), 0.50)), h2_dir),
        ]
    else:
        olet_kinds = ["SOL", "SOL", "WOL", "TOL"]
        slots = [
            (_vadd(h1_s, _vscale(_vsub(h1_e, h1_s), 0.28)), h1_dir),
            (_vadd(h1_s, _vscale(_vsub(h1_e, h1_s), 0.72)), h1_dir),
            (_vadd(h2_s, _vscale(_vsub(h2_e, h2_s), 0.28)), h2_dir),
            (_vadd(h2_s, _vscale(_vsub(h2_e, h2_s), 0.72)), h2_dir),
        ]
    rng.shuffle(olet_kinds)

    # Keep small-bore tap bore consistent per spool so BOM stays crisp and compact
    sol_bore = 0.75 if bore >= 6.0 else rng.choice([0.5, 0.75])
    tol_bore = sol_bore
    wol_bore = 1.5 if bore <= 4.0 else 2.0
    nipple_style = rng.randint(0, 2)
    olet_len = max(2.5, bore * 0.5 + 1.0)

    # Track whether we already placed a valve on a SOL so we cover valves, caps, and unions cleanly
    sol_endings = ["swxthd_valve", "sw_valve_cap", "sw_union_cap", "sw_cap"]
    rng.shuffle(sol_endings)
    sol_idx = 0

    for (centre, h_dir), kind in zip(slots, olet_kinds):
        if kind == "TOL":
            # TOL: 1 OW weld ONLY + 0-weld threaded hex plug
            t_dir = b.pick_branch_dir(centre, h_dir, 14.0, rng)
            tol_desc = f"THREDOLET {_format_nps(bore)}x{_format_nps(tol_bore)} {sw_rating} {sw_fmat}"
            t_pos = b.add_olet(
                centre, t_dir, tol_bore, olet_len=olet_len,
                conn="SC", skey="OLSC", desc=tol_desc,
                schedule_or_rating=sw_rating, material=sw_fmat,
            )
            b.add_cap(
                t_pos, t_dir, tol_bore, conn="SC", skey="KASC",
                desc=f"HEX PLUG {sw_rating} THD {sw_fmat}",
                material=sw_fmat, schedule_or_rating=sw_rating,
            )
        elif kind == "WOL":
            # WOL: 1 OW + 1 BW -> short BW pup -> 1 BW -> BW Cap
            w_dir = b.pick_branch_dir(centre, h_dir, 24.0, rng)
            wol_sched = "SCH80" if sched in ("STD", "SCH40", "SCH10S", "SCH40S") else sched
            wol_desc = f"WELDOLET {_format_nps(bore)}x{_format_nps(wol_bore)} 3000# {fmat}"
            w_pos = b.add_olet(
                centre, w_dir, wol_bore, olet_len=olet_len,
                conn="PL", skey="OLBW", desc=wol_desc,
                schedule_or_rating="3000#", material=fmat,
            )
            w_pos = b.add_weld(
                w_pos, w_dir, wol_bore, joint_type="BW", shop_or_field="shop",
                schedule_or_rating=wol_sched, material=mat,
            )
            w_pos, _, _ = b.add_pipe(
                w_pos, w_dir, _pick_length(rng, 10, 18), wol_bore,
                desc=f"Pipe-{mat}-{wol_sched}", material=mat, schedule_or_rating=wol_sched,
            )
            w_pos = b.add_weld(
                w_pos, w_dir, wol_bore, joint_type="BW", shop_or_field="shop",
                schedule_or_rating=wol_sched, material=mat,
            )
            b.add_cap(
                w_pos, w_dir, wol_bore, skey="KAPL", desc=f"Cap {wol_sched} (BW)",
                material=fit_mat, schedule_or_rating=wol_sched,
            )
        else:
            # SOL: 1 OW + 1 SW -> short 3" or 6" drain/vent nipple -> SW valve / SW union / SW cap
            ending = sol_endings[sol_idx % len(sol_endings)]
            sol_idx += 1
            s_dir = b.pick_branch_dir(centre, h_dir, 24.0, rng)
            sol_desc = f"SOCKOLET {_format_nps(bore)}x{_format_nps(sol_bore)} {sw_rating} {sw_fmat}"
            s_pos = b.add_olet(
                centre, s_dir, sol_bore, olet_len=olet_len,
                conn="PL", skey="OLSW", desc=sol_desc,
                schedule_or_rating=sw_rating, material=sw_fmat,
            )
            s_pos = b.add_weld(
                s_pos, s_dir, sol_bore, joint_type="SW", shop_or_field="shop",
                schedule_or_rating=sw_rating, material=sw_mat,
            )
            nip_len = rng.choice([3.0, 6.0])
            s_pos, _, _ = b.add_pipe(
                s_pos, s_dir, nip_len, sol_bore,
                desc=_v8_make_nipple_desc(nip_len, sw_spec, nipple_style),
                material=sw_mat, schedule_or_rating=sw_sched,
            )

            if ending == "swxthd_valve":
                s_pos = b.add_weld(
                    s_pos, s_dir, sol_bore, joint_type="SW", shop_or_field="shop",
                    schedule_or_rating=sw_v_rating, material=sw_mat,
                )
                s_pos = b.add_valve(
                    s_pos, s_dir, sol_bore, conn="PL", conn_out="SC", skey="VGSW",
                    desc=sw_spec["drain_valve_desc"], material=sw_fmat, schedule_or_rating=sw_v_rating,
                )
                b.add_cap(
                    s_pos, s_dir, sol_bore, conn="SC", skey="KASC",
                    desc=sw_spec["plug_desc"], material=sw_fmat, schedule_or_rating=sw_rating,
                )
            elif ending == "sw_valve_cap":
                s_pos = b.add_weld(
                    s_pos, s_dir, sol_bore, joint_type="SW", shop_or_field="shop",
                    schedule_or_rating=sw_v_rating, material=sw_mat,
                )
                s_pos = b.add_valve(
                    s_pos, s_dir, sol_bore, conn="PL", skey="VGSW",
                    desc=sw_spec["valve_desc"], material=sw_fmat, schedule_or_rating=sw_v_rating,
                )
                s_pos = b.add_weld(
                    s_pos, s_dir, sol_bore, joint_type="SW", shop_or_field="shop",
                    schedule_or_rating=sw_v_rating, material=sw_mat,
                )
                s_pos, _, _ = b.add_pipe(
                    s_pos, s_dir, 6.0, sol_bore,
                    desc=_v8_make_nipple_desc(6.0, sw_spec, nipple_style),
                    material=sw_mat, schedule_or_rating=sw_sched,
                )
                s_pos = b.add_weld(
                    s_pos, s_dir, sol_bore, joint_type="SW", shop_or_field="shop",
                    schedule_or_rating=sw_rating, material=sw_mat,
                )
                b.add_cap(
                    s_pos, s_dir, sol_bore, skey="KASW", desc=sw_spec["cap_desc"],
                    material=sw_fmat, schedule_or_rating=sw_rating,
                )
            elif ending == "sw_union_cap":
                s_pos = b.add_weld(
                    s_pos, s_dir, sol_bore, joint_type="SW", shop_or_field="shop",
                    schedule_or_rating=sw_rating, material=sw_mat,
                )
                s_pos = b.add_coupling(
                    s_pos, s_dir, sol_bore, block_type="UNION", length=2.5, conn="PL",
                    skey="UNSW", desc=sw_spec["union_desc"],
                    material=sw_fmat, schedule_or_rating=sw_rating,
                )
                s_pos = b.add_weld(
                    s_pos, s_dir, sol_bore, joint_type="SW", shop_or_field="shop",
                    schedule_or_rating=sw_rating, material=sw_mat,
                )
                s_pos, _, _ = b.add_pipe(
                    s_pos, s_dir, 6.0, sol_bore,
                    desc=_v8_make_nipple_desc(6.0, sw_spec, nipple_style),
                    material=sw_mat, schedule_or_rating=sw_sched,
                )
                s_pos = b.add_weld(
                    s_pos, s_dir, sol_bore, joint_type="SW", shop_or_field="shop",
                    schedule_or_rating=sw_rating, material=sw_mat,
                )
                b.add_cap(
                    s_pos, s_dir, sol_bore, skey="KASW", desc=sw_spec["cap_desc"],
                    material=sw_fmat, schedule_or_rating=sw_rating,
                )
            else:
                s_pos = b.add_weld(
                    s_pos, s_dir, sol_bore, joint_type="SW", shop_or_field="shop",
                    schedule_or_rating=sw_rating, material=sw_mat,
                )
                b.add_cap(
                    s_pos, s_dir, sol_bore, skey="KASW", desc=sw_spec["cap_desc"],
                    material=sw_fmat, schedule_or_rating=sw_rating,
                )


def _build_long_run_corner_cluster_spool(
    b: _SpoolBuilder,
    rng: random.Random,
    regime: str,
    spec: dict[str, str],
    bore: float,
) -> None:
    """V9 Archetype 3: Long unobstructed straight runs (zero intermediate pipe welds)
    with tight 45°/90° corner bends and edge-of-sheet tie-point flanges at both ends.
    Supports steel BW, steel SW, and HDPE butt-fusion regimes cleanly without conflating steel with DR17.
    """
    is_sw = regime == "sw_smallbore"
    is_hdpe = regime == "hdpe_fusion"
    jt = "SW" if is_sw else "BW"
    sched = spec["schedule"]
    mat = spec["pipe_mat"]
    fit_mat = spec.get("fitting_mat", spec["forged_mat"])
    fmat = spec["forged_mat"]
    frat = spec["flange_rating"]
    fit_sch = spec.get("fitting_rating", sched) if is_sw else sched
    flg_sch = frat if is_sw else sched
    ell_r = max(1.5, bore * (1.25 if is_sw else 1.5))

    if is_hdpe:
        flg_desc = f"FLANGE ADAPTER (STUB END X BUTT FUSION) {sched}"
        ell90_desc = f"FABRICATED 90 ELBOW - MITERED BEND (BUTT FUSION) {sched}"
        ell45_desc = f"FABRICATED 45 ELBOW - TWO-SEGMENT MITERED BEND (BUTT FUSION) {sched}"
    elif is_sw:
        flg_desc = spec["flg_desc"]
        ell90_desc = spec["ell_desc"]
        ell45_desc = f"ELL 45 DEG {fit_sch} SW {fmat}"
    else:
        flg_desc = f"Weld Neck Flange RF {sched} {frat}"
        ell90_desc = f"Elbow 90 LR {sched} (BW)"
        ell45_desc = f"Elbow 45 LR {sched} (BW)"

    flg_skey = "FLSW" if is_sw else "FLWN"
    ell_skey = "ELSW" if is_sw else "ELBW"

    def _long_len() -> float:
        if is_hdpe:
            return float(12 * rng.randint(20, 40))  # 20'–40'
        if is_sw:
            return float(12 * rng.randint(8, 16))   # 8'–16'
        return float(12 * rng.randint(10, 24))      # 10'–24'

    def _corner_stub() -> float:
        floor = max(16, int(math.ceil(bore * 2.2)))
        return _pick_length(rng, floor, max(floor + 12, 30))

    pos: Vec3 = (0.0, 0.0, 240.0 if is_hdpe else 140.0)
    cur_dir: Vec3 = rng.choice([(1.0, 0.0, 0.0), (0.0, 1.0, 0.0)])

    # 1. Start edge-of-sheet tie-point flange (1 terminal weld)
    pos = b.add_flange(
        pos, cur_dir, bore, face_first=True, skey=flg_skey, desc=flg_desc,
        material=fmat, schedule_or_rating=frat,
    )
    pos = b.add_weld(
        pos, cur_dir, bore, joint_type=jt, shop_or_field="field",
        schedule_or_rating=flg_sch, material=mat,
    )

    # 2. Long unobstructed straight run #1 (ZERO intermediate pipe welds!)
    pos, _, _ = b.add_pipe(
        pos, cur_dir, _long_len(), bore,
        desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched,
    )

    # 3. Tight corner cluster (45° offset pair + 90° bend OR tight double-90° corner jog)
    use_45_corner = rng.random() < 0.65
    if use_45_corner:
        inv_s2 = math.sqrt(0.5)
        diag_dir: Vec3 = _vadd(_vscale(cur_dir, inv_s2), (0.0, 0.0, inv_s2))
        pos = b.add_weld(pos, cur_dir, bore, joint_type=jt, shop_or_field="shop", schedule_or_rating=fit_sch, material=mat)
        pos = b.add_elbow(
            pos, cur_dir, diag_dir, bore, radius=ell_r, angle_deg=45,
            skey=ell_skey, desc=ell45_desc, material=fit_mat, schedule_or_rating=fit_sch,
        )
        pos = b.add_weld(pos, diag_dir, bore, joint_type=jt, shop_or_field="shop", schedule_or_rating=fit_sch, material=mat)
        pos, _, _ = b.add_pipe(
            pos, diag_dir, _corner_stub(), bore,
            desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched,
        )
        pos = b.add_weld(pos, diag_dir, bore, joint_type=jt, shop_or_field="shop", schedule_or_rating=fit_sch, material=mat)
        pos = b.add_elbow(
            pos, diag_dir, cur_dir, bore, radius=ell_r, angle_deg=45,
            skey=ell_skey, desc=ell45_desc, material=fit_mat, schedule_or_rating=fit_sch,
        )
        pos = b.add_weld(pos, cur_dir, bore, joint_type=jt, shop_or_field="shop", schedule_or_rating=fit_sch, material=mat)
        pos, _, _ = b.add_pipe(
            pos, cur_dir, _corner_stub(), bore,
            desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched,
        )

    # Tight 90° corner turn into Long Run #2
    long2 = _long_len()
    d_turn1 = b.pick_turn_dir(pos, cur_dir, long2, rng, elbow_radius=ell_r, forbid_z=True)
    pos = b.add_weld(pos, cur_dir, bore, joint_type=jt, shop_or_field="shop", schedule_or_rating=fit_sch, material=mat)
    pos = b.add_elbow(
        pos, cur_dir, d_turn1, bore, radius=ell_r,
        skey=ell_skey, desc=ell90_desc, material=fit_mat, schedule_or_rating=fit_sch,
    )
    cur_dir = d_turn1
    pos = b.add_weld(pos, cur_dir, bore, joint_type=jt, shop_or_field="shop", schedule_or_rating=fit_sch, material=mat)

    if not use_45_corner:
        # Tight double-90° corner jog: short corner stub -> second 90° bend
        pos, _, _ = b.add_pipe(
            pos, cur_dir, _corner_stub(), bore,
            desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched,
        )
        d_turn2 = b.pick_turn_dir(
            pos, cur_dir, long2, rng, elbow_radius=ell_r,
            prefer_axes=((0.0, 0.0, 1.0),),
        )
        pos = b.add_weld(pos, cur_dir, bore, joint_type=jt, shop_or_field="shop", schedule_or_rating=fit_sch, material=mat)
        pos = b.add_elbow(
            pos, cur_dir, d_turn2, bore, radius=ell_r,
            skey=ell_skey, desc=ell90_desc, material=fit_mat, schedule_or_rating=fit_sch,
        )
        cur_dir = d_turn2
        pos = b.add_weld(pos, cur_dir, bore, joint_type=jt, shop_or_field="shop", schedule_or_rating=fit_sch, material=mat)

    # 4. Long unobstructed straight run #2 (ZERO intermediate pipe welds!)
    pos, _, _ = b.add_pipe(
        pos, cur_dir, long2, bore,
        desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched,
    )

    # 5. End edge-of-sheet tie-point flange (1 terminal field weld)
    pos = b.add_weld(
        pos, cur_dir, bore, joint_type=jt, shop_or_field="field",
        schedule_or_rating=flg_sch, material=mat,
    )
    b.add_flange(
        pos, cur_dir, bore, face_first=False, skey=flg_skey, desc=flg_desc,
        material=fmat, schedule_or_rating=frat,
    )


def _build_hand_sketch_steel_spool(
    b: _SpoolBuilder,
    rng: random.Random,
    spec: dict[str, str],
    bore: float,
) -> None:
    """V9 Archetype 4: Carbon-steel / stainless-steel process spool (SCH40/STD/SCH80/SCH40S/SCH80S,
    NEVER DR17) with 3–7 well-spaced elbows/tees/flanges designed for hand_x_welds + hand_drawn_grid.
    """
    sched = spec["schedule"]
    frat = spec["flange_rating"]
    mat = spec["pipe_mat"]
    fit_mat = spec["fitting_mat"]
    fmat = spec["forged_mat"]

    flg_desc = f"Weld Neck Flange RF {sched} {frat}"
    ell_desc = f"Elbow 90 LR {sched} (BW)"
    cap_desc = f"Cap {sched} (BW)"
    tee_desc = f"Equal Tee {sched} (BW)"

    # Total welded elbows + tees + flanges strictly in [3, 7]
    include_tee = rng.random() < 0.45
    n_elbows = rng.choice([2, 3]) if include_tee else rng.choice([2, 3, 4])
    has_start_flange = True
    has_end_flange = rng.random() < 0.75

    pos: Vec3 = (0.0, 0.0, 100.0)
    cur_dir: Vec3 = rng.choice([(1.0, 0.0, 0.0), (0.0, 1.0, 0.0)])

    if has_start_flange:
        pos = b.add_flange(
            pos, cur_dir, bore, face_first=True, skey="FLWN", desc=flg_desc,
            material=fmat, schedule_or_rating=frat,
        )
        pos = b.add_weld(
            pos, cur_dir, bore, joint_type="BW", shop_or_field=rng.choice(["shop", "field"]),
            schedule_or_rating=sched, material=mat,
        )

    tee_branch_info: tuple[Vec3, Vec3] | None = None
    tee_after = n_elbows // 2

    for i in range(n_elbows):
        run_len = _pick_length(rng, 32, 68)
        pos, _, _ = b.add_pipe(
            pos, cur_dir, run_len, bore,
            desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched,
        )

        if include_tee and tee_branch_info is None and i == tee_after:
            pos = b.add_weld(pos, cur_dir, bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)
            b_dir = b.pick_branch_dir(pos, cur_dir, 46.0, rng)
            pos, b_pt, _ = b.add_tee(
                pos, cur_dir, b_dir, bore, bore, skey="TEBW", desc=tee_desc,
                material=fit_mat, schedule_or_rating=sched,
            )
            tee_branch_info = (b_pt, b_dir)
            pos = b.add_weld(pos, cur_dir, bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)
            pos, _, _ = b.add_pipe(
                pos, cur_dir, _pick_length(rng, 28, 56), bore,
                desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched,
            )

        pos = b.add_weld(pos, cur_dir, bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)
        next_len = _pick_length(rng, 32, 66)
        next_dir = b.pick_turn_dir(
            pos, cur_dir, next_len, rng, elbow_radius=bore * 1.5,
            prefer_axes=((0.0, 0.0, 1.0), (0.0, 1.0, 0.0), (1.0, 0.0, 0.0)),
            require_z=(i == 0 and rng.random() < 0.5),
        )
        pos = b.add_elbow(
            pos, cur_dir, next_dir, bore, skey="ELBW", desc=ell_desc,
            material=fit_mat, schedule_or_rating=sched,
        )
        cur_dir = next_dir
        pos = b.add_weld(pos, cur_dir, bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)

    pos, _, _ = b.add_pipe(
        pos, cur_dir, _pick_length(rng, 30, 62), bore,
        desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched,
    )
    pos = b.add_weld(
        pos, cur_dir, bore, joint_type="BW", shop_or_field=rng.choice(["shop", "field"]),
        schedule_or_rating=sched, material=mat,
    )
    if has_end_flange:
        b.add_flange(
            pos, cur_dir, bore, face_first=False, skey="FLWN", desc=flg_desc,
            material=fmat, schedule_or_rating=frat,
        )
    else:
        b.add_cap(pos, cur_dir, bore, skey="KAPL", desc=cap_desc, material=fit_mat, schedule_or_rating=sched)

    if tee_branch_info is not None:
        b_pt, b_dir = tee_branch_info
        bp = b.add_weld(b_pt, b_dir, bore, joint_type="BW", shop_or_field="shop", schedule_or_rating=sched, material=mat)
        bp, _, _ = b.add_pipe(
            bp, b_dir, _pick_length(rng, 26, 48), bore,
            desc=spec["pipe_desc"], material=mat, schedule_or_rating=sched,
        )
        bp = b.add_weld(bp, b_dir, bore, joint_type="BW", shop_or_field="field", schedule_or_rating=sched, material=mat)
        # Keep total elbows+tees+flanges <= 7: cap branch if n_elbows==3 and both end flanges exist
        if (1 + (1 if has_end_flange else 0) + n_elbows + 1) < 7 and rng.random() < 0.6:
            b.add_flange(
                bp, b_dir, bore, face_first=False, skey="FLWN", desc=flg_desc,
                material=fmat, schedule_or_rating=frat,
            )
        else:
            b.add_cap(bp, b_dir, bore, skey="KAPL", desc=cap_desc, material=fit_mat, schedule_or_rating=sched)


# ---------------------------------------------------------------------------
# V6 BOM-first compact tally helper
# ---------------------------------------------------------------------------

_FRAC_NPS_MAP: dict[str, str] = {
    '0.25"': '1/4"',
    '0.5"': '1/2"',
    '0.75"': '3/4"',
    '1.25"': '1-1/4"',
}
_PAIR_NPS_RE = re.compile(r'(\d+(?:\.\d+|/\d+)?)"?\s*[xX]\s*(\d+(?:\.\d+|/\d+)?)"?')
_JOINT_ORDER: tuple[str, ...] = ("BW", "SW", "OW", "FW")


def _pretty_nps(nps: str) -> str:
    tok = nps.strip()
    if tok and not tok.endswith('"'):
        tok = f'{tok}"'
    return _FRAC_NPS_MAP.get(tok, tok)


def _extract_size_label(desc: str, default_nps: str) -> str:
    m = _PAIR_NPS_RE.search(desc)
    if m:
        return f"{_pretty_nps(m.group(1))}x{_pretty_nps(m.group(2))}"
    return _pretty_nps(default_nps)


def _ordered_joint_pairs(counts: dict[str, int]) -> list[tuple[str, int]]:
    ordered: list[tuple[str, int]] = []
    for jt in _JOINT_ORDER:
        if counts.get(jt, 0) > 0:
            ordered.append((jt, counts[jt]))
    for jt in sorted(counts):
        if jt not in _JOINT_ORDER and counts[jt] > 0:
            ordered.append((jt, counts[jt]))
    return ordered


def _classify_bom_item_welds(
    cls: str,
    desc: str,
    gold_joint_types: set[str],
) -> tuple[dict[str, int], str, str]:
    """Return (per_unit_joint_counts, joint_prefix, short_label) for a BOM entry."""
    cls_u = cls.upper()
    d_low = desc.lower()

    if cls_u in ("PIPE", "INSTRUMENT", "GASKET", "BOLT"):
        return {}, "", ""

    if cls_u == "SUPPORT":
        # Non-welded bolted/clamped/sliding/guide supports have strictly 0 welds.
        if any(
            tok in d_low
            for tok in ("bolt-on", "bolt on", "bolted", "u-bolt", "ubolt", "clamp", "sliding", "guide", "hanger")
        ):
            return {}, "", ""
        if "trunnion" in d_low:
            return {"FW": 1}, "", "trunnion support"
        if "welded" in d_low and "shoe" in d_low:
            return {"FW": 1}, "", "welded pipe shoe"
        if "pipe shoe" in d_low or "shoe" in d_low:
            if "FW" in gold_joint_types:
                return {"FW": 1}, "", "welded pipe shoe"
            return {}, "", ""
        if "welded" in d_low and "FW" in gold_joint_types:
            return {"FW": 1}, "", "welded support"
        return {}, "", ""

    is_swxthd = ("swxthd" in d_low) or ("sw x thd" in d_low) or ("sw/thd" in d_low)
    is_thd = (not is_swxthd) and any(
        tok in d_low for tok in ("(thd)", " thd", "thd ", "threaded", "hex plug")
    )
    is_flg_conn = any(tok in d_low for tok in ("(flg)", " flg", "flanged"))
    is_sw = (not is_swxthd) and (
        any(tok in d_low for tok in ("(sw)", " sw ", "socket weld", "socket-weld"))
        or d_low.endswith(" sw")
        or d_low.startswith("sw ")
    )
    is_slip_on = ("slip-on" in d_low) or ("slip on" in d_low)

    if cls_u == "FLANGE":
        if is_thd or "blind" in d_low:
            return {}, "", ""
        if is_slip_on:
            return {"FW": 1}, "FW", "flg"
        if is_sw:
            return {"SW": 1}, "SW", "flg"
        return {"BW": 1}, "BW", "flg"

    if cls_u == "ELBOW":
        if is_thd:
            return {}, "", ""
        lbl = "45-ell" if "45" in d_low else "90-ell"
        if is_sw:
            return {"SW": 2}, "SW", lbl
        return {"BW": 2}, "BW", lbl

    if cls_u == "TEE":
        if is_thd:
            return {}, "", ""
        if is_sw:
            return {"SW": 3}, "SW", "tee"
        return {"BW": 3}, "BW", "tee"

    if cls_u == "REDUCER":
        lbl = "swage" if "swage" in d_low else ("ecc-red" if "ecc" in d_low else "red")
        if is_thd:
            return {}, "", ""
        if is_swxthd:
            return {"SW": 1}, "SWxTHD", lbl
        if is_sw:
            return {"SW": 2}, "SW", lbl
        return {"BW": 2}, "BW", lbl

    if cls_u == "OLET":
        tokens = set(re.findall(r"[a-z0-9-]+", d_low))
        if "thredolet" in d_low or "threadolet" in d_low or "tol" in tokens:
            return {"OW": 1}, "", "TOL"
        if "sockolet" in d_low or "sol" in tokens:
            per = {"OW": 1, "SW": 1} if "SW" in gold_joint_types else {"OW": 1}
            return per, "", "SOL"
        per = {"OW": 1, "BW": 1} if "BW" in gold_joint_types else {"OW": 1}
        return per, "", "WOL"

    if cls_u == "CAP":
        if is_thd or "plug" in d_low:
            return {}, "", ""
        if is_sw:
            return {"SW": 1}, "SW", "cap"
        return {"BW": 1}, "BW", "cap"

    if cls_u == "VALVE":
        if is_flg_conn or is_thd:
            return {}, "", ""
        if is_swxthd:
            return {"SW": 1}, "SWxTHD", "vlv"
        if is_sw:
            return {"SW": 2}, "SW", "vlv"
        if "(bw)" in d_low or " bw" in d_low:
            return {"BW": 2}, "BW", "vlv"
        return {}, "", ""

    if cls_u in ("UNION", "COUPLING"):
        lbl = "union" if (cls_u == "UNION" or "union" in d_low) else "cplg"
        if is_thd:
            return {}, "", ""
        if is_swxthd:
            return {"SW": 1}, "SWxTHD", lbl
        if is_sw:
            return {"SW": 2}, "SW", lbl
        if "(bw)" in d_low or " bw" in d_low:
            return {"BW": 2}, "BW", lbl
        return {}, "", ""

    return {}, "", ""


def build_bom_tally(
    gold_welds: list[dict[str, Any]],
    bom_summary: list[dict[str, Any]],
) -> str:
    """Produce a deterministic, ultra-compact BOM/component weld-count summary string
    strictly consistent with ``gold_welds`` and ``bom_summary`` for V6 BOM-first SFT.
    """
    gold_counts: dict[str, int] = {}
    for w in gold_welds:
        jt = str(w.get("joint_type") or "BW").upper()
        gold_counts[jt] = gold_counts.get(jt, 0) + 1

    if not gold_counts:
        return "0 welds"

    gold_jts = set(gold_counts)
    total_str = ", ".join(f"{cnt} {jt}" for jt, cnt in _ordered_joint_pairs(gold_counts))

    grouped: dict[tuple[str, str, str], dict[str, Any]] = {}
    order: list[tuple[str, str, str]] = []
    summed: dict[str, int] = {}

    for row in bom_summary:
        qty = int(row.get("qty") or 0)
        if qty <= 0:
            continue
        cls = str(row.get("class") or "")
        desc = str(row.get("description") or "")
        nps = str(row.get("nps") or "")
        per_unit, jt_prefix, short_lbl = _classify_bom_item_welds(cls, desc, gold_jts)
        if not per_unit or not short_lbl:
            continue

        size_lbl = _extract_size_label(desc, nps) if cls.upper() in ("REDUCER", "TEE", "OLET") else _pretty_nps(nps)
        key = (size_lbl, jt_prefix, short_lbl)
        entry = grouped.get(key)
        if entry is None:
            entry = {"qty": 0, "counts": {}}
            grouped[key] = entry
            order.append(key)
        entry["qty"] += qty
        for jt, per_cnt in per_unit.items():
            add_cnt = per_cnt * qty
            entry["counts"][jt] = entry["counts"].get(jt, 0) + add_cnt
            summed[jt] = summed.get(jt, 0) + add_cnt

    if not order:
        return total_str

    exact_match = (summed == gold_counts) and (sum(summed.values()) == len(gold_welds))
    parts: list[str] = []
    for key in order:
        size_lbl, jt_prefix, short_lbl = key
        entry = grouped[key]
        qty = entry["qty"]
        head = f"{qty}x {size_lbl} {jt_prefix} {short_lbl}" if jt_prefix else f"{qty}x {size_lbl} {short_lbl}"
        if exact_match:
            paren = "+".join(f"{c} {jt}" for jt, c in _ordered_joint_pairs(entry["counts"]))
            parts.append(f"{head} ({paren})")
        else:
            parts.append(head)

    return f"{', '.join(parts)} -> {total_str}"


# ---------------------------------------------------------------------------
# Public API: generate_spool_pcf
# ---------------------------------------------------------------------------

def generate_spool_pcf(
    seed: str,
    archetype: str | None = None,
    *,
    extended_specs: bool = False,
    decoy_line_prefix: bool = False,
) -> dict[str, Any]:
    """Deterministically generate a 100% synthetic piping spool PCF and expected weld metadata."""
    validate_spool_seed(seed, public_pack=False)
    rng = _rng_from_seed(seed, salt="pcf")

    if archetype is None:
        chosen_arch = rng.choice(ARCHETYPES)
    else:
        if archetype not in ALL_ARCHETYPES:
            raise ValueError(f"Unsupported archetype {archetype!r}; expected one of {ALL_ARCHETYPES}")
        chosen_arch = archetype

    project = rng.choice(_SYNTH_PROJECTS)
    svc_code, svc_name = rng.choice(_SYNTH_SERVICES)
    line_seq = rng.randint(1001, 8999)
    spool_seq = rng.randint(1, 39)
    revision = rng.choice(["0", "A", "B", "1"])

    day = rng.randint(1, 28)
    month = rng.randint(1, 12)
    year = rng.choice([2025, 2026])
    date_dmy = f"{day:02d}/{month:02d}/{year}"
    date_iso = f"{year}-{month:02d}-{day:02d}"

    bw_pool = _EXTENDED_BW_SPECS if extended_specs else _BW_SPECS
    sw_pool = (_EXTENDED_SW_SPECS + SMALL_BORE_SW_SPECS) if extended_specs else _SW_SPECS
    v8_regime: str | None = None
    v8_rng: random.Random | None = None
    v9_regime: str | None = None

    if chosen_arch == "random_topology_spool":
        v8_rng = random.Random(f"{seed}:v8proc")
        v8_regime, spec, bore = _v8_select_regime_spec_bore(v8_rng)
    elif chosen_arch == "tight_cluster_flange_spool":
        if rng.random() < 0.30:
            v9_regime = "sw_smallbore"
            spec = rng.choice(SMALL_BORE_SW_SPECS)
            bore = rng.choice([0.75, 1.0, 1.5, 2.0])
        else:
            v9_regime = "bw_steel"
            spec = rng.choice(bw_pool)
            bore = rng.choice([2.0, 3.0, 4.0, 6.0, 8.0])
    elif chosen_arch == "multi_olet_drain_vent_spool":
        v9_regime = "mixed_bw_sw"
        spec = rng.choice(bw_pool)
        bore = rng.choice([3.0, 4.0, 6.0, 8.0, 10.0, 12.0])
    elif chosen_arch == "long_run_corner_cluster_spool":
        u_lr = rng.random()
        if u_lr < 0.55:
            v9_regime = "bw_steel"
            spec = rng.choice(bw_pool)
            bore = rng.choice([2.0, 3.0, 4.0, 6.0, 8.0, 10.0, 12.0, 16.0])
        elif u_lr < 0.75:
            v9_regime = "sw_smallbore"
            spec = rng.choice(SMALL_BORE_SW_SPECS)
            bore = rng.choice([0.75, 1.0, 1.5, 2.0])
        else:
            v9_regime = "hdpe_fusion"
            spec = rng.choice(_V8_HDPE_SPECS)
            bore = rng.choice([6.0, 8.0, 12.0, 16.0, 20.0, 24.0])
    elif chosen_arch == "hand_sketch_steel_spool":
        v9_regime = "bw_steel"
        spec = rng.choice(_HAND_SKETCH_STEEL_SPECS)
        bore = rng.choice([2.0, 3.0, 4.0, 6.0, 8.0])
    elif chosen_arch == "socket_weld_smallbore":
        spec = rng.choice(sw_pool)
        bore = rng.choice([0.5, 0.75, 1.0, 1.5, 2.0] if extended_specs else [0.75, 1.0, 1.5, 2.0])
    elif chosen_arch == "sw_valve_loop_spool":
        spec = rng.choice(SMALL_BORE_SW_SPECS)
        bore = rng.choice([0.75, 1.0, 1.5, 2.0])
    elif chosen_arch == "flanged_valve_and_inst_spool":
        spec = rng.choice(bw_pool)
        bore = rng.choice([2.0, 3.0, 4.0, 6.0, 8.0])
    elif chosen_arch == "clean_elbow_chain_spool":
        spec = rng.choice(bw_pool + _HYGIENIC_BW_SPECS)
        bore = rng.choice([1.5, 2.0, 3.0, 4.0, 6.0])
    elif chosen_arch == "fitting_to_fitting_spool":
        spec = rng.choice(bw_pool)
        bore = rng.choice([2.0, 3.0, 4.0, 6.0, 8.0, 12.0, 16.0, 20.0])
    elif chosen_arch == "mixed_bw_sw_tap_spool":
        spec = rng.choice(bw_pool)
        bore = rng.choice([3.0, 4.0, 6.0, 8.0, 12.0, 16.0])
    elif chosen_arch == "zero_weld_bolted":
        spec = rng.choice(_THD_SPECS)
        bore = rng.choice([0.75, 1.0, 1.5, 2.0])
    elif chosen_arch == "dense_process_spool":
        spec = rng.choice(bw_pool)
        bore = rng.choice([3.0, 4.0, 6.0, 8.0, 10.0, 12.0, 16.0, 20.0] if extended_specs else [4.0, 6.0, 8.0])
    elif chosen_arch == "tee_manifold_spool":
        spec = rng.choice(bw_pool)
        bore = rng.choice([2.0, 3.0, 4.0, 6.0, 8.0, 10.0, 12.0, 16.0, 20.0] if extended_specs else [3.0, 4.0, 6.0, 8.0])
    else:
        spec = rng.choice(bw_pool)
        bore = rng.choice([1.5, 2.0, 3.0, 4.0, 6.0, 8.0, 10.0, 12.0, 16.0, 20.0, 24.0] if extended_specs else [2.0, 3.0, 4.0, 6.0])

    nps_clean = _format_nps(bore).replace('"', "")
    if decoy_line_prefix:
        decoy_rng = _rng_from_seed(seed, salt="decoy-line-prefix")
        valid_prefixes = [p for p in _DECOY_UNIT_PREFIXES if abs(float(p) - bore) > 1e-6 and p != nps_clean]
        unit_prefix = decoy_rng.choice(valid_prefixes)
        decoy_seq = decoy_rng.randint(1, 2999)
        fmt_choice = decoy_rng.randint(0, 2)
        if fmt_choice == 0:
            line_number = f"{unit_prefix}-P-{decoy_seq:04d}"
        elif fmt_choice == 1:
            line_number = f"{unit_prefix}-{svc_code}-{decoy_seq:04d}"
        else:
            line_number = f"{unit_prefix}-{svc_code}-{decoy_seq:04d}-{spec['spec']}"
    else:
        line_number = f"{nps_clean}-{svc_code}-{line_seq}-{spec['spec']}"
    drawing_number = f"ISO-{svc_code}-{line_seq}"
    spool_id = f"SP-{spool_seq:02d}"

    builder = _SpoolBuilder(
        line_number=line_number,
        piping_spec=spec["spec"],
        date_dmy=date_dmy,
        default_spool_id=spool_id,
    )

    if chosen_arch == "simple_l_spool":
        _build_simple_l_spool(builder, rng, spec, bore)
    elif chosen_arch == "branch_olet_spool":
        _build_branch_olet_spool(builder, rng, spec, bore)
    elif chosen_arch == "tee_manifold_spool":
        _build_tee_manifold_spool(builder, rng, spec, bore)
    elif chosen_arch == "socket_weld_smallbore":
        _build_socket_weld_smallbore(builder, rng, spec, bore)
    elif chosen_arch == "dense_process_spool":
        _build_dense_process_spool(builder, rng, spec, bore)
    elif chosen_arch == "zero_weld_bolted":
        _build_zero_weld_bolted(builder, rng, spec, bore)
    elif chosen_arch == "sw_valve_loop_spool":
        _build_sw_valve_loop_spool(builder, rng, spec, bore)
    elif chosen_arch == "flanged_valve_and_inst_spool":
        _build_flanged_valve_and_inst_spool(builder, rng, spec, bore)
    elif chosen_arch == "clean_elbow_chain_spool":
        _build_clean_elbow_chain_spool(builder, rng, spec, bore)
    elif chosen_arch == "fitting_to_fitting_spool":
        _build_fitting_to_fitting_spool(builder, rng, spec, bore)
    elif chosen_arch == "mixed_bw_sw_tap_spool":
        _build_mixed_bw_sw_tap_spool(builder, rng, spec, bore)
    elif chosen_arch == "random_topology_spool":
        assert v8_rng is not None and v8_regime is not None
        _build_random_topology_spool(builder, v8_rng, v8_regime, spec, bore)
    elif chosen_arch == "tight_cluster_flange_spool":
        assert v9_regime is not None
        _build_tight_cluster_flange_spool(builder, rng, v9_regime, spec, bore)
    elif chosen_arch == "multi_olet_drain_vent_spool":
        _build_multi_olet_drain_vent_spool(builder, rng, spec, bore)
    elif chosen_arch == "long_run_corner_cluster_spool":
        assert v9_regime is not None
        _build_long_run_corner_cluster_spool(builder, rng, v9_regime, spec, bore)
    elif chosen_arch == "hand_sketch_steel_spool":
        _build_hand_sketch_steel_spool(builder, rng, spec, bore)

    result: dict[str, Any] = {
        "seed": seed,
        "archetype": chosen_arch,
        "project": project,
        "fluid_service": svc_name,
        "line_number": line_number,
        "drawing_number": drawing_number,
        "revision": revision,
        "piping_spec": spec["spec"],
        "date_iso": date_iso,
        "date_dmy": date_dmy,
        "pcf_text": builder.to_pcf_text(),
        "expected_welds_meta": builder.welds_meta,
        "bom_summary": builder.bom_summary(),
    }
    active_regime = v8_regime if v8_regime is not None else v9_regime
    if active_regime is not None:
        result["regime"] = active_regime
    return result


# ---------------------------------------------------------------------------
# pcf2isometric.skill discovery & invocation
# ---------------------------------------------------------------------------

def default_pcf2iso_skill_path() -> Path | None:
    """Auto-discover pcf2iso repo or pcf2isometric.skill from env var or sibling repos."""
    env_val = os.environ.get("PCF2ISOMETRIC_SKILL")
    if env_val:
        p = Path(env_val)
        if p.exists():
            return p
    here = Path(__file__).resolve()
    pcf2iso_dir = here.parents[2] / "pcf2iso"
    if (pcf2iso_dir / "scripts" / "render_iso.py").is_file():
        return pcf2iso_dir
    candidates = [
        here.parents[2] / "qcdatabase.ai" / "skills_dist" / "pcf2isometric.skill",
        here.parents[1] / "pcf2isometric.skill",
    ]
    for c in candidates:
        if c.exists():
            return c
    return None


def _resolve_render_iso_script(pcf2iso_skill: Path | None) -> Path:
    """Resolve render_iso.py from either a .skill archive or an unpacked directory."""
    skill_path = Path(pcf2iso_skill) if pcf2iso_skill is not None else default_pcf2iso_skill_path()
    if skill_path is None or not skill_path.exists():
        raise FileNotFoundError(
            "Could not locate pcf2isometric.skill. Pass pcf2iso_skill=... or set PCF2ISOMETRIC_SKILL."
        )

    if skill_path.is_dir():
        for rel in ("scripts/render_iso.py", "pcf2isometric/scripts/render_iso.py"):
            cand = skill_path / rel
            if cand.is_file():
                return cand
        raise FileNotFoundError(f"render_iso.py not found inside directory {skill_path}")

    resolved = skill_path.resolve()
    key = (str(resolved), resolved.stat().st_mtime_ns)
    root = _EXTRACTED_SKILL_CACHE.get(key)
    if root is None or not root.is_dir():
        td = tempfile.TemporaryDirectory(prefix="spoollab_pcf2iso_")
        _TEMP_SKILL_DIRS.append(td)
        root = Path(td.name)
        with zipfile.ZipFile(resolved, "r") as zf:
            zf.extractall(root)
        _EXTRACTED_SKILL_CACHE[key] = root

    for rel in ("pcf2isometric/scripts/render_iso.py", "scripts/render_iso.py"):
        cand = root / rel
        if cand.is_file():
            return cand
    raise FileNotFoundError(f"render_iso.py not found inside archive {skill_path}")


# ---------------------------------------------------------------------------
# Coordinate matching & .zipmap v1.1 packager
# ---------------------------------------------------------------------------

def _match_welds_to_meta(
    csv_rows: list[dict[str, str]],
    expected_meta: list[dict[str, Any]],
) -> list[tuple[dict[str, str], dict[str, Any]]]:
    """Match each rendered _welds.csv row 1-to-1 to synthetic PCF metadata by 3D world_xyz."""
    if len(csv_rows) != len(expected_meta):
        raise RuntimeError(
            f"Weld count mismatch between pcf2isometric ({len(csv_rows)}) "
            f"and synthetic PCF metadata ({len(expected_meta)})."
        )
    used: set[int] = set()
    pairs: list[tuple[dict[str, str], dict[str, Any]]] = []
    for row in csv_rows:
        wx = float(row["world_x"])
        wy = float(row["world_y"])
        wz = float(row["world_z"])
        best_idx = -1
        best_dist = float("inf")
        for idx, meta in enumerate(expected_meta):
            if idx in used:
                continue
            mx, my, mz = meta["world_xyz"]
            d = math.sqrt((wx - mx) ** 2 + (wy - my) ** 2 + (wz - mz) ** 2)
            if d < best_dist:
                best_dist = d
                best_idx = idx
        if best_idx < 0 or best_dist > 0.25:
            raise RuntimeError(
                f"Failed to match rendered weld #{row.get('weld_number')} at "
                f"({wx}, {wy}, {wz}) to synthetic PCF weld metadata (best dist={best_dist:.4f}\")."
            )
        used.add(best_idx)
        pairs.append((row, expected_meta[best_idx]))
    return pairs


def _weld_schema_v1() -> dict[str, Any]:
    return {
        "$schema": "http://json-schema.org/draft-07/schema#",
        "title": "WeldPoint SpoolLab weld map item",
        "type": "object",
        "zipmap": {"geometry": "flag"},
        "required": ["id", "x", "y", "x2", "y2"],
        "properties": {
            "id": {"type": "string", "minLength": 1},
            "x": {"type": "number"},
            "y": {"type": "number"},
            "x2": {"type": "number"},
            "y2": {"type": "number"},
            "weld_type": {"type": "string"},
            "joint_type": {"type": "string", "enum": ["BW", "SW", "FW", "OW"]},
            "shop_or_field": {"type": "string", "enum": ["shop", "field", "field_fit"]},
            "size": {"type": "string"},
            "nps": {"type": "string"},
            "schedule": {"type": "string"},
            "schedule_or_rating": {"type": "string"},
            "material": {"type": "string"},
        },
        "additionalProperties": True,
    }


def _compute_balloon_flag_xy(
    x_px: float,
    y_px: float,
    width_px: int,
    height_px: int,
    idx: int,
) -> tuple[float, float]:
    """Deterministic in-bounds flag anchor (x2, y2) offset from weld dot (x, y)."""
    margin = 14.0
    dx_mag = max(24.0, width_px * 0.018)
    dy_mag = max(22.0, height_px * 0.022)
    # Alternate quadrant slightly so adjacent flags separate cleanly
    dx = dx_mag if (idx % 2 == 0) else -dx_mag
    dy = -dy_mag if (y_px > height_px * 0.2) else dy_mag
    x2 = max(margin, min(float(width_px) - margin, x_px + dx))
    y2 = max(margin, min(float(height_px) - margin, y_px + dy))
    return (round(x2, 2), round(y2, 2))


def _write_truth_zipmap(
    out_zipmap: Path,
    *,
    png_path: Path,
    width_px: int,
    height_px: int,
    spool_meta: dict[str, Any],
    welds: list[dict[str, Any]],
    bom_rows: list[dict[str, str]],
    quality_level: int,
    applied_artifacts: list[str] | None = None,
    show_iso_grid: bool = False,
    hide_weld_symbols: bool = False,
    add_weld_gaps: bool = False,
    sw_style: str | None = None,
    thin_pipe: bool = False,
    font_style: str | None = None,
    bilevel_fax: bool = False,
    multi_gen_copy: bool = False,
    qc_annotations: bool = False,
    hand_x_welds: bool = False,
    pipe_item_boxes: bool = False,
    detail_inset: bool = False,
    mixed_stroke_redline: bool = False,
    welded_supports: str = "none",
    bolted_supports: str = "none",
    decoy_line_prefix: bool = False,
) -> None:
    """Write a spec-compliant v1.1 .zipmap archive (image-backed)."""
    manifest = {
        "zipmap": "1.1",
        "title": f"{spool_meta['project']} - {spool_meta['line_number']}",
        "drawing_number": spool_meta["drawing_number"],
        "revision": spool_meta["revision"],
        "created": f"{spool_meta['date_iso']}T00:00:00Z",
        "source": "img",
        "image": {
            "file": "drawing.png",
            "width": width_px,
            "height": height_px,
        },
        "types": ["weld"],
        "extracted_data": True,
    }

    weld_items = []
    for idx, w in enumerate(welds):
        x2, y2 = _compute_balloon_flag_xy(w["x_px"], w["y_px"], width_px, height_px, idx)
        weld_items.append({
            "id": w["id"],
            "x": w["x_px"],
            "y": w["y_px"],
            "x2": x2,
            "y2": y2,
            "weld_type": w["joint_type"],
            "joint_type": w["joint_type"],
            "shop_or_field": w["shop_or_field"],
            "size": w["nps"],
            "nps": w["nps"],
            "schedule": w["schedule_or_rating"],
            "schedule_or_rating": w["schedule_or_rating"],
            "material": w["material"],
        })

    weld_data = {
        "space": "img",
        "width": width_px,
        "height": height_px,
        "schema": "weld",
        "items": weld_items,
    }

    counts_by_label: dict[str, int] = {}
    for w in welds:
        lbl = w["pcf_label"]
        counts_by_label[lbl] = counts_by_label.get(lbl, 0) + 1
    req_str = (
        "WELDS - " + ", ".join(f"{k}: {v}" for k, v in sorted(counts_by_label.items()))
        if counts_by_label else "WELDS - NONE (NON-WELDED SPOOL)"
    )

    extracted_bom = []
    for row in bom_rows:
        is_pipe = row.get("class", "").upper() == "PIPE"
        extracted_bom.append({
            "item_number": row.get("item", ""),
            "nps": row.get("nps", ""),
            "quantity": row.get("length_text", "") if is_pipe else row.get("qty", ""),
            "description": row.get("description", ""),
            "class": row.get("class", ""),
            "unit_of_measurement": "FT" if is_pipe else "EA",
            "is_linear_qty": is_pipe,
        })

    extracted_data = {
        "welded": len(welds) > 0,
        "seed": spool_meta["seed"],
        "archetype": spool_meta["archetype"],
        "quality_level": quality_level,
        "quality_level_name": LEVEL_NAMES[quality_level],
        "applied_artifacts": list(applied_artifacts or []),
        "show_iso_grid": bool(show_iso_grid),
        "hide_weld_symbols": bool(hide_weld_symbols),
        "add_weld_gaps": bool(add_weld_gaps),
        "sw_style": sw_style or "classic",
        "thin_pipe": bool(thin_pipe),
        "font_style": font_style or "helvetica",
        "bilevel_fax": bool(bilevel_fax),
        "multi_gen_copy": bool(multi_gen_copy),
        "qc_annotations": bool(qc_annotations),
        "hand_x_welds": bool(hand_x_welds),
        "pipe_item_boxes": bool(pipe_item_boxes),
        "detail_inset": bool(detail_inset),
        "mixed_stroke_redline": bool(mixed_stroke_redline),
        "welded_supports": str(welded_supports or "none"),
        "bolted_supports": str(bolted_supports or "none"),
        "decoy_line_prefix": bool(decoy_line_prefix),
        "project": spool_meta["project"],
        "line_number": spool_meta["line_number"],
        "sheet_number": "1 of 1",
        "drawing_number": spool_meta["drawing_number"],
        "revision_number": spool_meta["revision"],
        "piping_spec": spool_meta["piping_spec"],
        "fluid_service": spool_meta["fluid_service"],
        "weld_count": len(welds),
        "bill_of_materials": extracted_bom,
        "drawing_requirements": [req_str],
    }

    out_zipmap.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_zipmap, "w") as zf:
        zf.writestr("manifest.json", json.dumps(manifest, indent=2) + "\n", compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("extracted_data.json", json.dumps(extracted_data, indent=2) + "\n", compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("schemata/weld.schema.json", json.dumps(_weld_schema_v1(), indent=2) + "\n", compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("img/weld.json", json.dumps(weld_data, indent=2) + "\n", compress_type=zipfile.ZIP_DEFLATED)
        # PNG is already compressed — store uncompressed per zipmap v1.1 spec rule 9.
        zf.write(png_path, "img/drawing.png", compress_type=zipfile.ZIP_STORED)


def _lookup_host_pipe_meta(
    bom_summary: list[dict[str, Any]],
    nps: str,
    neighbors: str = "",
) -> tuple[str, str]:
    """Resolve (material, schedule_or_rating) of the host PIPE matching ``nps`` / ``neighbors``."""
    target_nps = _pretty_nps(nps) if nps else ""
    neigh_low = (neighbors or "").lower()
    pipe_rows = [r for r in bom_summary if str(r.get("class") or "").upper() == "PIPE"]
    # 1. Exact description + NPS match
    for r in pipe_rows:
        desc = str(r.get("description") or "").lower()
        if desc and desc in neigh_low and (not target_nps or _pretty_nps(str(r.get("nps") or "")) == target_nps):
            return (str(r.get("material") or ""), str(r.get("schedule_or_rating") or ""))
    # 2. NPS match among pipes
    for r in pipe_rows:
        if target_nps and _pretty_nps(str(r.get("nps") or "")) == target_nps:
            return (str(r.get("material") or ""), str(r.get("schedule_or_rating") or ""))
    # 3. Fallback to first pipe
    if pipe_rows:
        return (str(pipe_rows[0].get("material") or ""), str(pipe_rows[0].get("schedule_or_rating") or ""))
    return ("", "")


# ---------------------------------------------------------------------------
# Public API: render_and_package_spool
# ---------------------------------------------------------------------------

def render_and_package_spool(
    seed: str,
    out_dir: Path | str,
    *,
    level: int | str = 0,
    archetype: str | None = None,
    pcf2iso_skill: Path | None = None,
    public_pack: bool = False,
    add_scan_artifacts: bool = False,
    decrease_contrast: bool = False,
    add_noise: bool = False,
    add_jpeg_artifacts: bool = False,
    bilevel_fax: bool = False,
    multi_gen_copy: bool = False,
    qc_annotations: bool = False,
    show_iso_grid: bool = False,
    hide_weld_symbols: bool = False,
    add_weld_gaps: bool = False,
    sw_style: str | None = None,
    thin_pipe: bool = False,
    font_style: str | None = None,
    tiein_flange_style: str | None = None,
    degrade_no_weld_dots: bool = False,
    emit_distractors: bool = False,
    sheet_theme: str = "classic",
    bom_side: str = "right",
    ink_color: str = "black",
    color_cad_layers: bool = False,
    weld_mark_style: str = "default",
    hide_weld_summary: bool = False,
    hide_cut_table: bool = False,
    add_clutter: bool = False,
    add_pipe_supports: bool = False,
    add_flow_arrows: bool = False,
    add_continuations: bool = False,
    add_insulation: bool = False,
    add_offset_triangles: bool = False,
    heavy_dim_arrows: bool = False,
    blank_bom: bool = False,
    add_distractors: bool = False,
    add_redlines: bool = False,
    line_weight_scale: float | None = None,
    spool_scale: float | None = None,
    spool_offset_x: float | None = None,
    spool_offset_y: float | None = None,
    paper: str = "tabloid",
    quadrant: str | None = None,
    extended_specs: bool = False,
    hand_x_welds: bool = False,
    pipe_item_boxes: bool = False,
    detail_inset: bool = False,
    mixed_stroke_redline: bool = False,
    welded_supports: str = "none",
    bolted_supports: str = "none",
    decoy_line_prefix: bool = False,
) -> dict[str, Any]:
    """Generate a synthetic spool PCF, render via pcf2isometric, degrade at level 0..3
    (plus optional granular visual artifacts), and package canonical <seed>.truth.json
    + spec-compliant <seed>.truth.zipmap.
    """
    validate_spool_seed(seed, public_pack=public_pack)
    if welded_supports not in WELDED_SUPPORT_STYLES:
        raise ValueError(
            f"Unsupported welded_supports {welded_supports!r}; expected one of {WELDED_SUPPORT_STYLES}"
        )
    if bolted_supports not in BOLTED_SUPPORT_STYLES:
        raise ValueError(
            f"Unsupported bolted_supports {bolted_supports!r}; expected one of {BOLTED_SUPPORT_STYLES}"
        )
    lvl = parse_level(level)
    out_root = Path(out_dir)
    out_root.mkdir(parents=True, exist_ok=True)

    spool = generate_spool_pcf(
        seed,
        archetype=archetype,
        extended_specs=extended_specs,
        decoy_line_prefix=decoy_line_prefix,
    )
    pcf_path = out_root / f"{seed}.pcf"
    pcf_path.write_text(spool["pcf_text"], encoding="utf-8")

    render_script = _resolve_render_iso_script(pcf2iso_skill)

    # Render clean vector isometric into a temporary work folder, then copy CSVs/clean PDF cleanly
    with tempfile.TemporaryDirectory(prefix="spoollab_render_") as tmp:
        work = Path(tmp)
        cmd = [
            sys.executable,
            str(render_script),
            str(pcf_path),
            "--no-continuations",
            "--paper", str(paper or "tabloid"),
            "--project", spool["project"],
            "--drawing-no", spool["drawing_number"],
            "--revision", spool["revision"],
            "--out-dir", str(work),
        ]
        if quadrant:
            cmd.extend(["--quadrant", str(quadrant)])
        if sheet_theme and sheet_theme != "classic":
            cmd.extend(["--sheet-theme", str(sheet_theme)])
        if bom_side and bom_side != "right":
            cmd.extend(["--bom-side", str(bom_side)])
        if ink_color and ink_color != "black":
            cmd.extend(["--ink-color", str(ink_color)])
        if color_cad_layers:
            cmd.append("--color-cad-layers")
        if weld_mark_style and weld_mark_style != "default":
            cmd.extend(["--weld-mark-style", str(weld_mark_style)])
        if hide_weld_summary:
            cmd.append("--hide-weld-summary")
        if hide_cut_table:
            cmd.append("--hide-cut-table")
        if add_clutter:
            cmd.append("--sim-clutter")
        if add_pipe_supports:
            cmd.append("--sim-pipe-supports")
        if add_flow_arrows:
            cmd.append("--sim-flow-arrows")
        if add_continuations:
            cmd.append("--sim-continuations")
        if add_insulation:
            cmd.append("--sim-insulation")
        if add_offset_triangles:
            cmd.append("--sim-offset-triangles")
        if heavy_dim_arrows:
            cmd.append("--heavy-dim-arrows")
        if blank_bom:
            cmd.append("--sim-blank-bom")
        if add_distractors:
            cmd.append("--sim-distractors")
        if add_redlines:
            cmd.append("--sim-redlines")
        if line_weight_scale is not None:
            cmd.extend(["--line-weight-scale", f"{float(line_weight_scale):.2f}"])
        if spool_scale is not None:
            cmd.extend(["--spool-scale", f"{float(spool_scale):.2f}"])
        if spool_offset_x is not None:
            cmd.extend(["--spool-offset-x", f"{float(spool_offset_x):.2f}"])
        if spool_offset_y is not None:
            cmd.extend(["--spool-offset-y", f"{float(spool_offset_y):.2f}"])
        if show_iso_grid:
            cmd.append("--show-iso-grid")
        if hide_weld_symbols:
            cmd.append("--hide-weld-symbols")
        if add_weld_gaps:
            cmd.append("--sim-weld-gaps")
        if sw_style is not None:
            if sw_style not in SW_STYLES:
                raise ValueError(f"Unsupported sw_style {sw_style!r}; expected one of {SW_STYLES}")
            if sw_style != "classic":
                cmd.extend(["--sim-sw-style", str(sw_style)])
        if thin_pipe:
            cmd.append("--sim-thin-pipe")
        if font_style is not None:
            if font_style not in FONT_STYLES:
                raise ValueError(f"Unsupported font_style {font_style!r}; expected one of {FONT_STYLES}")
            if font_style != "helvetica":
                cmd.extend(["--sim-font-style", str(font_style)])
        if tiein_flange_style is not None:
            if tiein_flange_style not in TIEIN_FLANGE_STYLES:
                raise ValueError(
                    f"Unsupported tiein_flange_style {tiein_flange_style!r}; expected one of {TIEIN_FLANGE_STYLES}"
                )
            if tiein_flange_style != "default":
                cmd.extend(["--sim-tiein-flange-style", str(tiein_flange_style)])
        if degrade_no_weld_dots:
            cmd.append("--degrade-no-weld-dots")
        if emit_distractors:
            cmd.append("--sim-emit-distractors")
        if hand_x_welds:
            cmd.append("--sim-hand-x-welds")
        if pipe_item_boxes:
            cmd.append("--sim-pipe-item-boxes")
        if detail_inset:
            cmd.append("--sim-detail-inset")
        if mixed_stroke_redline:
            cmd.append("--sim-mixed-stroke-redline")
        if welded_supports != "none":
            cmd.extend(["--sim-welded-supports", str(welded_supports), "--emit-welds"])
        if bolted_supports != "none":
            cmd.extend(["--sim-bolted-supports", str(bolted_supports)])
        proc = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise RuntimeError(
                f"pcf2isometric render_iso.py failed (rc={proc.returncode}) for seed={seed!r}:\n"
                f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
            )

        warnings = [
            line.strip()
            for line in (proc.stdout + "\n" + proc.stderr).splitlines()
            if "WARNING:" in line
        ]

        clean_pdf = work / f"{seed}.pdf"
        src_welds_csv = work / f"{seed}_welds.csv"
        src_bom_csv = work / f"{seed}_bom.csv"
        if not clean_pdf.is_file() or not src_welds_csv.is_file() or not src_bom_csv.is_file():
            raise RuntimeError(
                f"pcf2isometric did not emit expected outputs in {work} for {seed!r}"
            )

        welds_csv_out = out_root / f"{seed}_welds.csv"
        bom_csv_out = out_root / f"{seed}_bom.csv"
        shutil.copyfile(src_welds_csv, welds_csv_out)
        shutil.copyfile(src_bom_csv, bom_csv_out)

        raw_distractors_doc: dict[str, Any] | None = None
        src_distractors_json = work / f"{seed}_distractors.json"
        if emit_distractors and src_distractors_json.is_file():
            raw_distractors_doc = json.loads(src_distractors_json.read_text(encoding="utf-8"))

        raw_welds_json_by_num: dict[int, dict[str, Any]] = {}
        src_welds_json = work / f"{seed}_welds.json"
        if welded_supports != "none" and src_welds_json.is_file():
            wj_doc = json.loads(src_welds_json.read_text(encoding="utf-8"))
            for item in wj_doc.get("welds") or []:
                try:
                    raw_welds_json_by_num[int(item["weld_number"])] = item
                except (KeyError, TypeError, ValueError):
                    pass

        # Degrade PDF (Levels 0..3 + optional granular artifacts) and capture exact affine transform + PNG render
        final_pdf = out_root / f"{seed}.pdf"
        png_tmp_dir = work / "pngs"
        deg = degrade_pdf(
            clean_pdf,
            final_pdf,
            seed=seed,
            level=lvl,
            png_dir=png_tmp_dir,
            add_scan_artifacts=add_scan_artifacts,
            decrease_contrast=decrease_contrast,
            add_noise=add_noise,
            add_jpeg_artifacts=add_jpeg_artifacts,
            bilevel_fax=bilevel_fax,
            multi_gen_copy=multi_gen_copy,
            qc_annotations=qc_annotations,
        )
        page_meta = deg.pages[0]
        assert page_meta.png_path is not None
        final_png = out_root / f"{seed}.png"
        shutil.copyfile(page_meta.png_path, final_png)
        page_meta.png_path = str(final_png)

    # Read rendered _welds.csv (handles 0 rows cleanly for zero_weld_bolted!)
    with open(welds_csv_out, newline="", encoding="utf-8") as fh:
        csv_weld_rows = list(csv.DictReader(fh))
    with open(bom_csv_out, newline="", encoding="utf-8") as fh:
        csv_bom_rows = list(csv.DictReader(fh))

    pcf_csv_rows: list[dict[str, str]] = []
    support_csv_rows: list[dict[str, str]] = []
    for row in csv_weld_rows:
        if (
            welded_supports != "none"
            and (row.get("joint") or "").strip().upper() == "FW"
            and (row.get("notes") or "").strip() == "Welded Support"
        ):
            support_csv_rows.append(row)
        else:
            pcf_csv_rows.append(row)

    matched = _match_welds_to_meta(pcf_csv_rows, spool["expected_welds_meta"])

    for srow in support_csv_rows:
        sw_num = int(srow["weld_number"])
        wj_entry = raw_welds_json_by_num.get(sw_num) or {}
        s_nps = (srow.get("nps") or wj_entry.get("nps") or "").strip()
        s_neighbors = (srow.get("neighbors") or wj_entry.get("neighbors") or "").strip()
        s_desc = (srow.get("description") or wj_entry.get("description") or f"Welded Support ({welded_supports})").strip()
        s_label = (srow.get("label") or wj_entry.get("label") or "SW").strip()
        host_mat, host_sch = _lookup_host_pipe_meta(spool["bom_summary"], s_nps, s_neighbors)
        s_sched = host_sch or str(wj_entry.get("schedule") or "").strip() or "STD"
        s_mat = host_mat or "CS"
        matched.append((
            srow,
            {
                "joint_type": "FW",
                "shop_or_field": "shop",
                "pcf_label": s_label,
                "nps": s_nps,
                "schedule_or_rating": s_sched,
                "material": s_mat,
                "description": s_desc,
            },
        ))

    bom_summary_out: list[dict[str, Any]] = [dict(r) for r in spool["bom_summary"]]
    if welded_supports != "none" or bolted_supports != "none":
        next_item_code = max((int(r.get("item_code") or 0) for r in bom_summary_out), default=0) + 1
        for brow in csv_bom_rows:
            if (brow.get("class") or "").strip().upper() == "SUPPORT":
                try:
                    qty_val = int(float(brow.get("qty") or 0))
                except (TypeError, ValueError):
                    qty_val = 0
                if qty_val <= 0:
                    continue
                b_desc = (brow.get("description") or "").strip()
                b_nps = (brow.get("nps") or "").strip()
                b_mat, b_sch = _lookup_host_pipe_meta(bom_summary_out, b_nps)
                bom_summary_out.append({
                    "item_code": next_item_code,
                    "class": "SUPPORT",
                    "description": b_desc,
                    "nps": b_nps,
                    "qty": qty_val,
                    "length_in": 0.0,
                    "material": b_mat or "CS",
                    "schedule_or_rating": b_sch or "STD",
                })
                next_item_code += 1

    width_px = page_meta.output_width_px
    height_px = page_meta.output_height_px
    norm_scale = 1000.0 / float(width_px)

    welds_truth: list[dict[str, Any]] = []
    for row, meta in matched:
        w_num = int(row["weld_number"])
        x_mm = float(row["x_mm"])
        y_mm = float(row["y_mm"])
        page_w_mm = float(row["page_width_mm"])
        page_h_mm = float(row["page_height_mm"])

        # Exact mm -> PDF points (top-left origin, y-down) -> affine degraded pixels
        x_pt = x_mm * (page_meta.source_width_pt / page_w_mm)
        y_pt = y_mm * (page_meta.source_height_pt / page_h_mm)
        x_px, y_px = transform_point(x_pt, y_pt, page_meta.pdf_pt_to_out_px)

        if not (0.0 <= x_px <= float(width_px) and 0.0 <= y_px <= float(height_px)):
            raise RuntimeError(
                f"Transformed weld #{w_num} out of bounds: ({x_px:.2f}, {y_px:.2f}) "
                f"for {width_px}x{height_px}px at level {lvl}"
            )

        x_norm = round(x_px * norm_scale, 2)
        y_norm = round(y_px * norm_scale, 2)

        welds_truth.append({
            "id": f"W{w_num:02d}",
            "weld_number": w_num,
            "x": x_norm,
            "y": y_norm,
            "x_px": round(x_px, 2),
            "y_px": round(y_px, 2),
            "joint_type": meta["joint_type"],
            "shop_or_field": meta["shop_or_field"],
            "pcf_label": meta["pcf_label"],
            "nps": meta["nps"],
            "schedule_or_rating": meta["schedule_or_rating"],
            "material": meta["material"],
            "world_xyz": [float(row["world_x"]), float(row["world_y"]), float(row["world_z"])],
            "description": meta["description"],
            "neighbors": row.get("neighbors", ""),
        })

    distractors_truth: list[dict[str, Any]] = []
    flange_tieins_truth: list[dict[str, Any]] = []
    if raw_distractors_doc is not None:
        d_pw = float(raw_distractors_doc.get("page_width_mm") or 0.0)
        d_ph = float(raw_distractors_doc.get("page_height_mm") or 0.0)
        if d_pw > 0.0 and d_ph > 0.0:
            for item in raw_distractors_doc.get("distractors") or []:
                dx_pt = float(item["x_mm"]) * (page_meta.source_width_pt / d_pw)
                dy_pt = float(item["y_mm"]) * (page_meta.source_height_pt / d_ph)
                dx_px, dy_px = transform_point(dx_pt, dy_pt, page_meta.pdf_pt_to_out_px)
                if 0.0 <= dx_px <= float(width_px) and 0.0 <= dy_px <= float(height_px):
                    distractors_truth.append({
                        "kind": str(item.get("kind") or ""),
                        "subtype": str(item.get("subtype") or ""),
                        "x": round(dx_px * norm_scale, 2),
                        "y": round(dy_px * norm_scale, 2),
                    })
            for item in raw_distractors_doc.get("flange_tieins") or []:
                fx_pt = float(item["x_mm"]) * (page_meta.source_width_pt / d_pw)
                fy_pt = float(item["y_mm"]) * (page_meta.source_height_pt / d_ph)
                fx_px, fy_px = transform_point(fx_pt, fy_pt, page_meta.pdf_pt_to_out_px)
                if 0.0 <= fx_px <= float(width_px) and 0.0 <= fy_px <= float(height_px):
                    flange_tieins_truth.append({
                        "weld_number": int(item.get("weld_number") or 0),
                        "x": round(fx_px * norm_scale, 2),
                        "y": round(fy_px * norm_scale, 2),
                        "joint": str(item.get("joint") or ""),
                        "reason": str(item.get("reason") or ""),
                    })

    truth_doc = {
        "schema_version": "spoollab-truth-v0.1",
        "seed": seed,
        "archetype": spool["archetype"],
        **({"regime": spool["regime"]} if "regime" in spool else {}),
        "project": spool["project"],
        "line_number": spool["line_number"],
        "drawing_number": spool["drawing_number"],
        "revision": spool["revision"],
        "piping_spec": spool["piping_spec"],
        "quality_level": lvl,
        "quality_level_name": LEVEL_NAMES[lvl],
        "show_iso_grid": bool(show_iso_grid),
        "hide_weld_symbols": bool(hide_weld_symbols),
        "add_weld_gaps": bool(add_weld_gaps),
        "sw_style": sw_style or "classic",
        "thin_pipe": bool(thin_pipe),
        "font_style": font_style or "helvetica",
        "tiein_flange_style": tiein_flange_style or "default",
        "degrade_no_weld_dots": bool(degrade_no_weld_dots),
        "bilevel_fax": bool(bilevel_fax),
        "multi_gen_copy": bool(multi_gen_copy),
        "qc_annotations": bool(qc_annotations),
        "hand_x_welds": bool(hand_x_welds),
        "pipe_item_boxes": bool(pipe_item_boxes),
        "detail_inset": bool(detail_inset),
        "mixed_stroke_redline": bool(mixed_stroke_redline),
        "welded_supports": str(welded_supports),
        "bolted_supports": str(bolted_supports),
        "decoy_line_prefix": bool(decoy_line_prefix),
        "applied_artifacts": list(page_meta.applied_artifacts),
        "coord_system": "width_normalized_1000",
        "norm_width": 1000.0,
        "norm_height": round(1000.0 * float(height_px) / float(width_px), 2),
        "width_px": width_px,
        "height_px": height_px,
        "weld_count": len(welds_truth),
        "welds": welds_truth,
        **({"distractors": distractors_truth, "flange_tieins": flange_tieins_truth} if emit_distractors else {}),
        "bom_summary": bom_summary_out,
        "bom_tally": build_bom_tally(welds_truth, bom_summary_out),
        "degradation": deg.to_dict(),
    }

    truth_json_path = out_root / f"{seed}.truth.json"
    truth_json_path.write_text(json.dumps(truth_doc, indent=2) + "\n", encoding="utf-8")

    truth_zipmap_path = out_root / f"{seed}.truth.zipmap"
    _write_truth_zipmap(
        truth_zipmap_path,
        png_path=final_png,
        width_px=width_px,
        height_px=height_px,
        spool_meta=spool,
        welds=welds_truth,
        bom_rows=csv_bom_rows,
        quality_level=lvl,
        applied_artifacts=page_meta.applied_artifacts,
        show_iso_grid=show_iso_grid,
        hide_weld_symbols=hide_weld_symbols,
        add_weld_gaps=add_weld_gaps,
        sw_style=sw_style,
        thin_pipe=thin_pipe,
        font_style=font_style,
        bilevel_fax=bilevel_fax,
        multi_gen_copy=multi_gen_copy,
        qc_annotations=qc_annotations,
        hand_x_welds=hand_x_welds,
        pipe_item_boxes=pipe_item_boxes,
        detail_inset=detail_inset,
        mixed_stroke_redline=mixed_stroke_redline,
        welded_supports=welded_supports,
        bolted_supports=bolted_supports,
        decoy_line_prefix=decoy_line_prefix,
    )

    return {
        "seed": seed,
        "archetype": spool["archetype"],
        **({"regime": spool["regime"]} if "regime" in spool else {}),
        "quality_level": lvl,
        "quality_level_name": LEVEL_NAMES[lvl],
        "show_iso_grid": bool(show_iso_grid),
        "hide_weld_symbols": bool(hide_weld_symbols),
        "add_weld_gaps": bool(add_weld_gaps),
        "sw_style": sw_style or "classic",
        "thin_pipe": bool(thin_pipe),
        "font_style": font_style or "helvetica",
        "bilevel_fax": bool(bilevel_fax),
        "multi_gen_copy": bool(multi_gen_copy),
        "qc_annotations": bool(qc_annotations),
        "hand_x_welds": bool(hand_x_welds),
        "pipe_item_boxes": bool(pipe_item_boxes),
        "detail_inset": bool(detail_inset),
        "mixed_stroke_redline": bool(mixed_stroke_redline),
        "welded_supports": str(welded_supports),
        "bolted_supports": str(bolted_supports),
        "decoy_line_prefix": bool(decoy_line_prefix),
        "applied_artifacts": list(page_meta.applied_artifacts),
        "weld_count": len(welds_truth),
        "bom_tally": truth_doc["bom_tally"],
        "width_px": width_px,
        "height_px": height_px,
        "pcf_path": str(pcf_path),
        "pdf_path": str(final_pdf),
        "png_path": str(final_png),
        "welds_csv_path": str(welds_csv_out),
        "bom_csv_path": str(bom_csv_out),
        "truth_json_path": str(truth_json_path),
        "truth_zipmap_path": str(truth_zipmap_path),
        "warnings": warnings,
    }


# ---------------------------------------------------------------------------
# Batch helper & CLI
# ---------------------------------------------------------------------------

def generate_practice_batch(
    out_dir: Path | str,
    *,
    count: int = 6,
    seed_prefix: str = "practice-spool",
    levels: tuple[int, ...] = (0, 1, 2, 3),
    pcf2iso_skill: Path | None = None,
    public_pack: bool = True,
    add_scan_artifacts: bool = False,
    decrease_contrast: bool = False,
    add_noise: bool = False,
    add_jpeg_artifacts: bool = False,
    bilevel_fax: bool = False,
    multi_gen_copy: bool = False,
    qc_annotations: bool = False,
    show_iso_grid: bool = False,
    hide_weld_symbols: bool = False,
    add_weld_gaps: bool = False,
    sw_style: str | None = None,
    thin_pipe: bool = False,
    font_style: str | None = None,
) -> dict[str, Any]:
    """Generate a stratified batch cycling through all 6 archetypes and quality levels."""
    if count < 1 or count > 500:
        raise ValueError("count must be between 1 and 500")
    validate_spool_seed(f"{seed_prefix}-01", public_pack=public_pack)

    out_root = Path(out_dir)
    out_root.mkdir(parents=True, exist_ok=True)
    items = []
    for i in range(count):
        arch = ARCHETYPES[i % len(ARCHETYPES)]
        lvl = levels[i % len(levels)]
        seed = f"{seed_prefix}-{i + 1:02d}"
        res = render_and_package_spool(
            seed,
            out_root / seed,
            level=lvl,
            archetype=arch,
            pcf2iso_skill=pcf2iso_skill,
            public_pack=public_pack,
            add_scan_artifacts=add_scan_artifacts,
            decrease_contrast=decrease_contrast,
            add_noise=add_noise,
            add_jpeg_artifacts=add_jpeg_artifacts,
            bilevel_fax=bilevel_fax,
            multi_gen_copy=multi_gen_copy,
            qc_annotations=qc_annotations,
            show_iso_grid=show_iso_grid,
            hide_weld_symbols=hide_weld_symbols,
            add_weld_gaps=add_weld_gaps,
            sw_style=sw_style,
            thin_pipe=thin_pipe,
            font_style=font_style,
        )
        items.append(res)

    summary = {
        "seed_prefix": seed_prefix,
        "count": len(items),
        "items": items,
    }
    (out_root / "batch_manifest.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="SpoolLab v0.1 synthetic piping isometric generator")
    p.add_argument("--seed", default=None, help="Deterministic seed string (e.g. practice-spool-01)")
    p.add_argument("--archetype", choices=list(ALL_ARCHETYPES), default=None, help="Optional explicit spool archetype")
    p.add_argument("--level", default="0", help="Quality level: 0..3 or digital-clean|raster-clean|scan-light|scan-bad")
    p.add_argument("--out-dir", type=Path, required=True, help="Output directory")
    p.add_argument("--pcf2iso-skill", type=Path, default=None, help="Path to pcf2isometric.skill (or unpacked folder)")
    p.add_argument("--public-pack", action="store_true", help="Enforce public pack seed guard (blocks holdout-* seeds)")
    p.add_argument("--add-scan-artifacts", action="store_true", help="Add scanner tilt, margin shift, copier streaks, uneven illumination, and 3-hole punch shadows")
    p.add_argument("--decrease-contrast", action="store_true", help="Lift blacks and compress dynamic range (washed-out photocopy look)")
    p.add_argument("--add-noise", action="store_true", help="Add paper grain and salt-and-pepper dust/speckle noise")
    p.add_argument("--add-jpeg-artifacts", action="store_true", help="Re-encode through heavy low-quality 4:2:0 JPEG compression")
    p.add_argument("--bilevel-fax", action="store_true", help="Apply 1-bit bi-level fax thresholding and CCITT-style line breakup")
    p.add_argument("--multi-gen-copy", action="store_true", help="Apply multi-generation print->copy->scan cascade with bleed-through ghost")
    p.add_argument("--qc-annotations", action="store_true", help="Overlay synthetic QC highlighter swipes, checkmark stamps, and margin notes")
    p.add_argument("--show-iso-grid", action="store_true", help="Forward --show-iso-grid to pcf2isometric render_iso.py")
    p.add_argument("--hide-weld-symbols", action="store_true", help="Forward --hide-weld-symbols to pcf2isometric render_iso.py")
    p.add_argument("--add-weld-gaps", action="store_true", help="Forward --sim-weld-gaps to pcf2isometric render_iso.py")
    p.add_argument("--sw-style", choices=list(SW_STYLES), default=None, help="Forward --sim-sw-style <style> to pcf2isometric render_iso.py when set and not 'classic'")
    p.add_argument("--thin-pipe", action="store_true", help="Forward --sim-thin-pipe to pcf2isometric render_iso.py")
    p.add_argument("--font-style", choices=list(FONT_STYLES), default=None, help="Forward --sim-font-style <style> to pcf2isometric render_iso.py when set and not 'helvetica'")
    p.add_argument("--hand-x-welds", action="store_true", help="Forward --sim-hand-x-welds to pcf2isometric render_iso.py")
    p.add_argument("--pipe-item-boxes", action="store_true", help="Forward --sim-pipe-item-boxes to pcf2isometric render_iso.py")
    p.add_argument("--detail-inset", action="store_true", help="Forward --sim-detail-inset to pcf2isometric render_iso.py")
    p.add_argument("--mixed-stroke-redline", action="store_true", help="Forward --sim-mixed-stroke-redline to pcf2isometric render_iso.py")
    p.add_argument("--welded-supports", choices=list(WELDED_SUPPORT_STYLES), default="none", help="Forward --sim-welded-supports <style> to pcf2isometric render_iso.py when not 'none'")
    p.add_argument("--bolted-supports", choices=list(BOLTED_SUPPORT_STYLES), default="none", help="Forward --sim-bolted-supports <style> to pcf2isometric render_iso.py when not 'none'")
    p.add_argument("--decoy-line-prefix", action="store_true", help="Format line number with a realistic unit/area prefix that does not match pipe NPS")
    p.add_argument("--batch-practice", action="store_true", help="Generate a multi-archetype practice batch")
    p.add_argument("--count", type=int, default=6, help="Number of spools for --batch-practice (default 6)")
    p.add_argument("--seed-prefix", default="practice-spool", help="Seed prefix for --batch-practice")
    p.add_argument("--levels", default="0,1,2,3", help="Comma-separated quality levels for --batch-practice")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)

    if args.batch_practice:
        lvls = tuple(parse_level(tok) for tok in args.levels.split(",") if tok.strip())
        if not lvls:
            raise SystemExit("--levels must contain at least one quality level")
        res = generate_practice_batch(
            args.out_dir,
            count=args.count,
            seed_prefix=args.seed_prefix,
            levels=lvls,
            pcf2iso_skill=args.pcf2iso_skill,
            public_pack=True,
            add_scan_artifacts=args.add_scan_artifacts,
            decrease_contrast=args.decrease_contrast,
            add_noise=args.add_noise,
            add_jpeg_artifacts=args.add_jpeg_artifacts,
            bilevel_fax=args.bilevel_fax,
            multi_gen_copy=args.multi_gen_copy,
            qc_annotations=args.qc_annotations,
            show_iso_grid=args.show_iso_grid,
            hide_weld_symbols=args.hide_weld_symbols,
            add_weld_gaps=args.add_weld_gaps,
            sw_style=args.sw_style,
            thin_pipe=args.thin_pipe,
            font_style=args.font_style,
        )
        print(json.dumps(res, indent=2))
        return 0

    if not args.seed:
        raise SystemExit("Provide --seed <seed> or use --batch-practice")

    res = render_and_package_spool(
        args.seed,
        args.out_dir,
        level=args.level,
        archetype=args.archetype,
        pcf2iso_skill=args.pcf2iso_skill,
        public_pack=args.public_pack,
        add_scan_artifacts=args.add_scan_artifacts,
        decrease_contrast=args.decrease_contrast,
        add_noise=args.add_noise,
        add_jpeg_artifacts=args.add_jpeg_artifacts,
        bilevel_fax=args.bilevel_fax,
        multi_gen_copy=args.multi_gen_copy,
        qc_annotations=args.qc_annotations,
        show_iso_grid=args.show_iso_grid,
        hide_weld_symbols=args.hide_weld_symbols,
        add_weld_gaps=args.add_weld_gaps,
        sw_style=args.sw_style,
        thin_pipe=args.thin_pipe,
        font_style=args.font_style,
        hand_x_welds=args.hand_x_welds,
        pipe_item_boxes=args.pipe_item_boxes,
        detail_inset=args.detail_inset,
        mixed_stroke_redline=args.mixed_stroke_redline,
        welded_supports=args.welded_supports,
        bolted_supports=args.bolted_supports,
        decoy_line_prefix=args.decoy_line_prefix,
    )
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
