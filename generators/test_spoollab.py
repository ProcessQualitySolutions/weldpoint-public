"""Unit tests for SpoolLab v0.1 synthetic PCF generator, isometric render wrapper,
4-level affine scan degradation, and .zipmap v1.1 ground-truth packager.
"""
from __future__ import annotations

import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

import fitz

from generators.spoollab import (
    ALL_ARCHETYPES,
    ARCHETYPES,
    SMALL_BORE_SW_SPECS,
    SW_STYLES,
    V6_ARCHETYPES,
    build_arg_parser,
    build_bom_tally,
    default_pcf2iso_skill_path,
    generate_practice_batch,
    generate_spool_pcf,
    main as spoollab_main,
    render_and_package_spool,
    validate_spool_seed,
)


def _default_zipmaps_skill_path() -> Path | None:
    here = Path(__file__).resolve()
    cand = here.parents[2] / "qcdatabase.ai" / "skills_dist" / "zipmaps.skill"
    return cand if cand.is_file() else None


class SpoolLabPcfTests(unittest.TestCase):
    def test_determinism_and_archetype_contracts(self):
        expected_ranges = {
            "simple_l_spool": (4, 6),
            "branch_olet_spool": (6, 10),
            "tee_manifold_spool": (9, 14),
            "socket_weld_smallbore": (8, 16),
            "dense_process_spool": (14, 24),
            "zero_weld_bolted": (0, 0),
        }
        for arch in ARCHETYPES:
            seed = f"practice-det-{arch}-01"
            a = generate_spool_pcf(seed, archetype=arch)
            b = generate_spool_pcf(seed, archetype=arch)

            # Byte-identical PCF and metadata for identical seed
            self.assertEqual(a["pcf_text"], b["pcf_text"])
            self.assertEqual(a["expected_welds_meta"], b["expected_welds_meta"])
            self.assertEqual(a["bom_summary"], b["bom_summary"])
            self.assertEqual(a["line_number"], b["line_number"])
            self.assertEqual(a["drawing_number"], b["drawing_number"])

            # Required ISOGEN PCF header & MATERIALS blocks
            text = a["pcf_text"]
            self.assertIn("ISOGEN-FILES ISOGEN.FLS", text)
            self.assertIn("UNITS-BORE INCH", text)
            self.assertIn("UNITS-CO-ORDS INCH", text)
            self.assertIn("PIPELINE-REFERENCE ", text)
            self.assertIn("MATERIALS\n", text)

            # Weld count bounds & canonical field values
            welds = a["expected_welds_meta"]
            lo, hi = expected_ranges[arch]
            self.assertTrue(
                lo <= len(welds) <= hi,
                f"{arch}: expected {lo}..{hi} welds, got {len(welds)}",
            )
            for w in welds:
                self.assertIn(w["joint_type"], ("BW", "SW", "FW", "OW"))
                self.assertIn(w["shop_or_field"], ("shop", "field", "field_fit"))
                self.assertTrue(w["nps"])
                self.assertTrue(w["schedule_or_rating"])

            joints = {w["joint_type"] for w in welds}
            sofs = {w["shop_or_field"] for w in welds}
            if arch == "simple_l_spool":
                self.assertEqual(joints, {"BW"})
            elif arch == "branch_olet_spool":
                self.assertIn("OW", joints)
                self.assertIn("OLET\n", text)
            elif arch == "tee_manifold_spool":
                self.assertIn("TEE\n", text)
                self.assertIn("REDUCER-CONCENTRIC\n", text)
            elif arch == "socket_weld_smallbore":
                self.assertEqual(joints, {"SW"})
            elif arch == "dense_process_spool":
                self.assertIn("OW", joints)
                self.assertIn("BW", joints)
                self.assertTrue({"shop", "field", "field_fit"}.issubset(sofs))
                self.assertIn("TEE\n", text)
                self.assertIn("REDUCER-CONCENTRIC\n", text)
                self.assertIn("OLET\n", text)
            elif arch == "zero_weld_bolted":
                self.assertEqual(len(welds), 0)
                self.assertNotIn("Shop Weld", text)
                self.assertNotIn("Field Weld", text)

    def test_holdout_seed_guard_blocks_public_pack(self):
        with self.assertRaises(ValueError):
            validate_spool_seed("holdout-v1.0-iso-001", public_pack=True)
        with self.assertRaises(ValueError):
            validate_spool_seed("HOLDOUT-secret-99", public_pack=True)
        with self.assertRaises(ValueError):
            validate_spool_seed("train-iso-001", public_pack=True)
        validate_spool_seed("practice-spool-01", public_pack=True)

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "blocked"
            with self.assertRaises(ValueError):
                render_and_package_spool("holdout-v1-01", out, level=0, public_pack=True)
            self.assertFalse(out.exists())

            with self.assertRaises(ValueError):
                generate_practice_batch(out, count=2, seed_prefix="holdout-leak", public_pack=True)

    def test_cli_argument_parsing_granular_and_iso_flags(self):
        parser = build_arg_parser()
        defaults = parser.parse_args(["--seed", "practice-cli-01", "--out-dir", "tmp/out"])
        self.assertFalse(defaults.add_scan_artifacts)
        self.assertFalse(defaults.decrease_contrast)
        self.assertFalse(defaults.add_noise)
        self.assertFalse(defaults.add_jpeg_artifacts)
        self.assertFalse(defaults.show_iso_grid)
        self.assertFalse(defaults.hide_weld_symbols)

        enabled = parser.parse_args([
            "--seed", "practice-cli-01",
            "--out-dir", "tmp/out",
            "--add-scan-artifacts",
            "--decrease-contrast",
            "--add-noise",
            "--add-jpeg-artifacts",
            "--show-iso-grid",
            "--hide-weld-symbols",
        ])
        self.assertTrue(enabled.add_scan_artifacts)
        self.assertTrue(enabled.decrease_contrast)
        self.assertTrue(enabled.add_noise)
        self.assertTrue(enabled.add_jpeg_artifacts)
        self.assertTrue(enabled.show_iso_grid)
        self.assertTrue(enabled.hide_weld_symbols)
        self.assertFalse(defaults.add_weld_gaps)
        self.assertIsNone(defaults.sw_style)
        self.assertFalse(defaults.thin_pipe)

        v6_enabled = parser.parse_args([
            "--seed", "practice-cli-v6-01",
            "--archetype", "sw_valve_loop_spool",
            "--out-dir", "tmp/out",
            "--add-weld-gaps",
            "--sw-style", "isogen_cup",
            "--thin-pipe",
        ])
        self.assertEqual(v6_enabled.archetype, "sw_valve_loop_spool")
        self.assertTrue(v6_enabled.add_weld_gaps)
        self.assertEqual(v6_enabled.sw_style, "isogen_cup")
        self.assertTrue(v6_enabled.thin_pipe)

    def test_v6_archetypes_backwards_compat_and_exact_weld_counts(self):
        # ARCHETYPES must remain untouched (6 legacy archetypes) for holdout determinism.
        self.assertEqual(
            ARCHETYPES,
            (
                "simple_l_spool",
                "branch_olet_spool",
                "tee_manifold_spool",
                "socket_weld_smallbore",
                "dense_process_spool",
                "zero_weld_bolted",
            ),
        )
        self.assertEqual(
            V6_ARCHETYPES,
            (
                "sw_valve_loop_spool",
                "flanged_valve_and_inst_spool",
                "clean_elbow_chain_spool",
            ),
        )
        self.assertEqual(ALL_ARCHETYPES, ARCHETYPES + V6_ARCHETYPES)

        # Default archetype selection (archetype=None) must only pick from ARCHETYPES.
        for i in range(25):
            sp = generate_spool_pcf(f"practice-compat-default-{i:02d}")
            self.assertIn(sp["archetype"], ARCHETYPES)

        # 1) sw_valve_loop_spool: authentic SW refinery BOM, pure SW joints, 0-weld threaded plug
        saw_union = False
        saw_coupling = False
        for i in range(10):
            seed = f"practice-v6-swloop-{i:02d}"
            a = generate_spool_pcf(seed, archetype="sw_valve_loop_spool")
            b = generate_spool_pcf(seed, archetype="sw_valve_loop_spool")
            self.assertEqual(a["pcf_text"], b["pcf_text"])
            self.assertEqual(a["expected_welds_meta"], b["expected_welds_meta"])

            welds = a["expected_welds_meta"]
            bom = a["bom_summary"]
            self.assertGreaterEqual(len(welds), 16)
            for w in welds:
                self.assertEqual(w["joint_type"], "SW")
                self.assertIn(w["schedule_or_rating"], ("3000#", "6000#", "800#", "150#", "300#", "600#"))
                self.assertNotIn("SCH160", w["schedule_or_rating"])

            # Exact weld formula from BOM:
            # 1 per SW flange, 2 per SW elbow, 3 per SW tee, 2 per SW union/coupling,
            # 2 per SW swage, 2 per full-SW valve, 1 per SWxTHD drain valve, 0 per THD plug!
            expected_total = 0
            plug_qty = 0
            for row in bom:
                cls = row["class"]
                desc = row["description"].upper()
                qty = row["qty"]
                if cls == "FLANGE":
                    expected_total += 1 * qty
                elif cls == "ELBOW":
                    expected_total += 2 * qty
                elif cls == "TEE":
                    expected_total += 3 * qty
                elif cls == "REDUCER":
                    expected_total += 2 * qty
                elif cls == "UNION":
                    saw_union = True
                    expected_total += 2 * qty
                elif cls == "COUPLING":
                    saw_coupling = True
                    expected_total += 2 * qty
                elif cls == "VALVE":
                    expected_total += (1 if "SWXTHD" in desc else 2) * qty
                elif cls == "CAP":
                    self.assertIn("THD", desc)
                    plug_qty += qty
            self.assertGreaterEqual(plug_qty, 1, "sw_valve_loop_spool must include 0-weld threaded hex plug")
            self.assertEqual(len(welds), expected_total)

        self.assertTrue(saw_union and saw_coupling, "Expected both UNION SW and COUPLING SW across seeds")

        # 2) flanged_valve_and_inst_spool: 0 welds on flanged valve body, THD plug, bolted instrument;
        #    1 OW only for TOL; 2 BW for reducer; 2 BW per elbow; 1 BW per WN flange.
        saw_ecc = False
        saw_conc = False
        saw_inst = False
        for i in range(12):
            seed = f"practice-v6-flgval-{i:02d}"
            sp = generate_spool_pcf(seed, archetype="flanged_valve_and_inst_spool")
            welds = sp["expected_welds_meta"]
            bom = sp["bom_summary"]

            bw_welds = [w for w in welds if w["joint_type"] == "BW"]
            ow_welds = [w for w in welds if w["joint_type"] == "OW"]
            self.assertEqual(len(ow_welds), 1)
            self.assertEqual(ow_welds[0]["schedule_or_rating"], "3000#")
            self.assertEqual(len(bw_welds), 10)
            self.assertEqual(len(welds), 11)

            classes = {r["class"] for r in bom}
            self.assertIn("VALVE", classes)
            self.assertIn("REDUCER", classes)
            self.assertIn("OLET", classes)
            self.assertIn("CAP", classes)
            if "INSTRUMENT" in classes:
                saw_inst = True
            if "REDUCER-ECCENTRIC\n" in sp["pcf_text"]:
                saw_ecc = True
            if "REDUCER-CONCENTRIC\n" in sp["pcf_text"]:
                saw_conc = True

            # Verify exact component formula:
            # 4 WN flanges (4 BW) + 2 elbows (4 BW) + 1 reducer (2 BW) + 1 TOL (1 OW)
            # + 1 flanged valve (0) + 1 THD plug (0) + 0..1 bolted instrument (0) = 11 welds
            expected_bw = 0
            expected_ow = 0
            for r in bom:
                if r["class"] == "FLANGE":
                    expected_bw += 1 * r["qty"]
                elif r["class"] == "ELBOW":
                    expected_bw += 2 * r["qty"]
                elif r["class"] == "REDUCER":
                    expected_bw += 2 * r["qty"]
                elif r["class"] == "OLET":
                    expected_ow += 1 * r["qty"]
                elif r["class"] in ("VALVE", "CAP", "INSTRUMENT", "PIPE"):
                    pass
            self.assertEqual(len(bw_welds), expected_bw)
            self.assertEqual(len(ow_welds), expected_ow)

        self.assertTrue(saw_ecc and saw_conc, "Expected both eccentric and concentric reducers across seeds")
        self.assertTrue(saw_inst, "Expected bolted flanged instrument across seeds")

        # 3) clean_elbow_chain_spool: 3..5 elbows (2 BW each), optional reducer (2 BW), 100% BW
        saw_45 = False
        saw_red = False
        for i in range(12):
            seed = f"practice-v6-ellchain-{i:02d}"
            sp = generate_spool_pcf(seed, archetype="clean_elbow_chain_spool")
            welds = sp["expected_welds_meta"]
            bom = sp["bom_summary"]
            self.assertTrue(all(w["joint_type"] == "BW" for w in welds))
            elbow_qty = sum(r["qty"] for r in bom if r["class"] == "ELBOW")
            red_qty = sum(r["qty"] for r in bom if r["class"] == "REDUCER")
            flg_qty = sum(r["qty"] for r in bom if r["class"] == "FLANGE")
            cap_qty = sum(r["qty"] for r in bom if r["class"] == "CAP")
            self.assertTrue(3 <= elbow_qty <= 5)
            self.assertEqual(len(welds), 2 * elbow_qty + 2 * red_qty + flg_qty + cap_qty)
            if "ANGLE  4500" in sp["pcf_text"]:
                saw_45 = True
            if red_qty > 0:
                saw_red = True

        self.assertTrue(saw_45, "Expected 45-degree elbow offset pair across seeds")
        self.assertTrue(saw_red, "Expected optional concentric reducer across seeds")

    def test_build_bom_tally_consistency_and_compactness(self):
        import re

        for arch in ALL_ARCHETYPES:
            sp = generate_spool_pcf(f"practice-tally-{arch}-01", archetype=arch)
            welds = sp["expected_welds_meta"]
            bom = sp["bom_summary"]
            tally_a = build_bom_tally(welds, bom)
            tally_b = build_bom_tally(welds, bom)
            self.assertEqual(tally_a, tally_b)

            if not welds:
                self.assertEqual(tally_a, "0 welds")
                continue

            self.assertIn(" -> ", tally_a)
            lhs, rhs = tally_a.split(" -> ", 1)
            # Parenthetical per-component counts must sum EXACTLY to gold welds per joint type
            paren_totals: dict[str, int] = {}
            for grp in re.findall(r"\(([^)]+)\)", lhs):
                for tok in grp.split("+"):
                    cnt_s, jt = tok.strip().split()
                    paren_totals[jt] = paren_totals.get(jt, 0) + int(cnt_s)

            gold_totals: dict[str, int] = {}
            for w in welds:
                jt = w["joint_type"]
                gold_totals[jt] = gold_totals.get(jt, 0) + 1

            self.assertEqual(paren_totals, gold_totals, f"{arch}: tally mismatch: {tally_a}")

            rhs_totals: dict[str, int] = {}
            for tok in rhs.split(","):
                cnt_s, jt = tok.strip().split()
                rhs_totals[jt] = int(cnt_s)
            self.assertEqual(rhs_totals, gold_totals)

            # Verify compact length (target ~15-45 tokens; generous upper bound in words/chars)
            self.assertLessEqual(len(tally_a), 240, f"Tally too verbose for {arch}: {tally_a}")

        # Verify safe non-contradictory fallback when fitting-to-fitting welds reduce total below sum
        synthetic_bom = [
            {"class": "ELBOW", "description": 'Elbow 90 LR SCH40 (BW)', "nps": '4"', "qty": 2},
        ]
        synthetic_welds = [{"joint_type": "BW"}] * 3  # 2 elbows welded directly -> 3 welds, not 4
        fallback_tally = build_bom_tally(synthetic_welds, synthetic_bom)
        self.assertEqual(fallback_tally, '2x 4" BW 90-ell -> 3 BW')
        self.assertNotIn("(4 BW)", fallback_tally)

        # Verify authentic small-bore SW BOM pool contains expected refinery phrasing
        all_sw_text = " ".join(" ".join(s.values()) for s in SMALL_BORE_SW_SPECS)
        for phrase in (
            "PIPE XS SMLS ASTM A106-B",
            "PIPE SCH 80S SMLS ALLOY 20",
            "ELL 90 DEG 3000# SW STL A105",
            "TEE 3000# SW A105",
            "FLG SW 150# RF STL XS BORE A105",
            "GATE VALVE SW 800#",
            "UNION SW 3000#",
            "COUPLING 3000# SW",
            "SWAGE CONC SCH 80S",
            "SOCKOLET 3000# A105",
        ):
            self.assertIn(phrase, all_sw_text)


class SpoolLabRenderAndZipmapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pcf2iso_skill = default_pcf2iso_skill_path()
        cls.zipmaps_skill = _default_zipmaps_skill_path()

    def _validate_zipmap(self, zipmap_path: Path) -> None:
        if self.zipmaps_skill is None:
            self.skipTest("zipmaps.skill not available")
        with tempfile.TemporaryDirectory() as td:
            with zipfile.ZipFile(self.zipmaps_skill, "r") as zf:
                zf.extractall(td)
            val_script = Path(td) / "zipmaps" / "scripts" / "validate.py"
            proc = subprocess.run(
                [sys.executable, str(val_script), str(zipmap_path)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(
                proc.returncode,
                0,
                f"zipmaps validate.py failed for {zipmap_path.name}:\n{proc.stdout}\n{proc.stderr}",
            )
            self.assertIn("OK", proc.stdout)
            self.assertNotIn("ERROR:", proc.stdout)

    def test_all_six_archetypes_render_cleanly_and_validate_zipmap(self):
        if self.pcf2iso_skill is None:
            self.skipTest("pcf2isometric.skill not available")

        levels_by_arch = {
            "simple_l_spool": 0,
            "branch_olet_spool": 1,
            "tee_manifold_spool": 2,
            "socket_weld_smallbore": 3,
            "dense_process_spool": 2,
            "zero_weld_bolted": 3,
        }

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for idx, arch in enumerate(ARCHETYPES, start=1):
                lvl = levels_by_arch[arch]
                seed = f"practice-test-{idx:02d}"
                out = root / seed
                res = render_and_package_spool(
                    seed,
                    out,
                    level=lvl,
                    archetype=arch,
                    pcf2iso_skill=self.pcf2iso_skill,
                    public_pack=True,
                )
                self.assertEqual(res["warnings"], [], f"{arch} produced pcf2iso warnings: {res['warnings']}")

                truth_path = Path(res["truth_json_path"])
                zipmap_path = Path(res["truth_zipmap_path"])
                self.assertTrue(truth_path.is_file())
                self.assertTrue(zipmap_path.is_file())
                self.assertTrue(Path(res["png_path"]).is_file())
                self.assertTrue(Path(res["pdf_path"]).is_file())

                truth = json.loads(truth_path.read_text(encoding="utf-8"))
                self.assertEqual(truth["archetype"], arch)
                self.assertEqual(truth["quality_level"], lvl)
                w_px = truth["width_px"]
                h_px = truth["height_px"]
                norm_h = truth["norm_height"]

                for w in truth["welds"]:
                    self.assertTrue(0.0 <= w["x_px"] <= w_px)
                    self.assertTrue(0.0 <= w["y_px"] <= h_px)
                    self.assertTrue(0.0 <= w["x"] <= 1000.0)
                    self.assertTrue(0.0 <= w["y"] <= norm_h + 0.05)
                    self.assertAlmostEqual(w["x"], w["x_px"] * 1000.0 / w_px, delta=0.05)
                    self.assertAlmostEqual(w["y"], w["y_px"] * 1000.0 / w_px, delta=0.05)

                if arch == "branch_olet_spool":
                    self.assertTrue(any(w["joint_type"] == "OW" and w["schedule_or_rating"] == "3000#" for w in truth["welds"]))
                if arch == "dense_process_spool":
                    sofs = {w["shop_or_field"] for w in truth["welds"]}
                    self.assertTrue({"shop", "field", "field_fit"}.issubset(sofs))
                    self.assertTrue(any(w["joint_type"] == "OW" for w in truth["welds"]))
                if arch == "zero_weld_bolted":
                    self.assertEqual(truth["weld_count"], 0)
                    self.assertEqual(truth["welds"], [])

                # Check zipmap archive layout & validate with official zipmaps.skill validator
                with zipfile.ZipFile(zipmap_path, "r") as zf:
                    names = set(zf.namelist())
                    self.assertEqual(
                        names,
                        {
                            "manifest.json",
                            "extracted_data.json",
                            "img/drawing.png",
                            "img/weld.json",
                            "schemata/weld.schema.json",
                        },
                    )
                    weld_json = json.loads(zf.read("img/weld.json").decode("utf-8"))
                    self.assertEqual(len(weld_json["items"]), truth["weld_count"])

                self._validate_zipmap(zipmap_path)

    def test_affine_levels_l0_l2_l3_bounds_and_text_layer(self):
        if self.pcf2iso_skill is None:
            self.skipTest("pcf2isometric.skill not available")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for lvl in (0, 2, 3):
                seed = "practice-affine-spool-01"
                out = root / f"L{lvl}"
                res = render_and_package_spool(
                    seed,
                    out,
                    level=lvl,
                    archetype="tee_manifold_spool",
                    pcf2iso_skill=self.pcf2iso_skill,
                    public_pack=True,
                )
                truth = json.loads(Path(res["truth_json_path"]).read_text(encoding="utf-8"))
                self.assertGreaterEqual(truth["weld_count"], 9)

                # Verify L0 has vector selectable text while L2/L3 are image-only scans
                doc = fitz.open(res["pdf_path"])
                try:
                    txt = doc[0].get_text().strip()
                finally:
                    doc.close()
                if lvl == 0:
                    self.assertIn("BILL OF MATERIALS", txt)
                else:
                    self.assertEqual(txt, "")

                page_deg = truth["degradation"]["pages"][0]
                if lvl == 2:
                    self.assertTrue(0.5 <= abs(page_deg["rotation_deg"]) <= 2.0)
                elif lvl == 3:
                    self.assertTrue(2.0 <= abs(page_deg["rotation_deg"]) <= 5.5)
                    self.assertTrue(110 <= page_deg["dpi"] <= 150)

                # All transformed coordinates remain strictly inside image bounds
                for w in truth["welds"]:
                    self.assertTrue(0.0 <= w["x_px"] <= truth["width_px"])
                    self.assertTrue(0.0 <= w["y_px"] <= truth["height_px"])

                self._validate_zipmap(Path(res["truth_zipmap_path"]))

    def test_cli_end_to_end_with_granular_artifacts(self):
        if self.pcf2iso_skill is None:
            self.skipTest("pcf2isometric.skill not available")

        expected_artifacts = [
            "add_scan_artifacts",
            "decrease_contrast",
            "add_noise",
            "add_jpeg_artifacts",
        ]
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "gran_cli"
            buf = io.StringIO()
            with mock.patch("sys.stdout", buf):
                rc = spoollab_main([
                    "--seed", "practice-gran-cli-01",
                    "--archetype", "simple_l_spool",
                    "--level", "0",
                    "--out-dir", str(out_dir),
                    "--pcf2iso-skill", str(self.pcf2iso_skill),
                    "--public-pack",
                    "--add-scan-artifacts",
                    "--decrease-contrast",
                    "--add-noise",
                    "--add-jpeg-artifacts",
                ])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["applied_artifacts"], expected_artifacts)
            self.assertFalse(payload["show_iso_grid"])
            self.assertFalse(payload["hide_weld_symbols"])

            truth = json.loads(Path(payload["truth_json_path"]).read_text(encoding="utf-8"))
            self.assertEqual(truth["quality_level"], 0)
            self.assertEqual(truth["applied_artifacts"], expected_artifacts)
            self.assertFalse(truth["show_iso_grid"])
            self.assertFalse(truth["hide_weld_symbols"])
            self.assertEqual(truth["degradation"]["applied_artifacts"], expected_artifacts)
            page_deg = truth["degradation"]["pages"][0]
            self.assertEqual(page_deg["applied_artifacts"], expected_artifacts)
            self.assertTrue(1.2 <= abs(page_deg["rotation_deg"]) <= 3.5)
            self.assertTrue(38 <= page_deg["jpeg_quality"] <= 52)

            # Even at level 0, granular artifacts flatten the PDF to an image-only scan
            doc = fitz.open(payload["pdf_path"])
            try:
                self.assertEqual(doc[0].get_text().strip(), "")
            finally:
                doc.close()

            for w in truth["welds"]:
                self.assertTrue(0.0 <= w["x_px"] <= truth["width_px"])
                self.assertTrue(0.0 <= w["y_px"] <= truth["height_px"])

            self._validate_zipmap(Path(payload["truth_zipmap_path"]))

    def test_iso_flags_forwarded_only_when_enabled(self):
        if self.pcf2iso_skill is None:
            self.skipTest("pcf2isometric.skill not available")

        real_run = subprocess.run
        recorded_cmds: list[list[str]] = []

        def spy_run(cmd, *args, **kwargs):
            recorded_cmds.append(list(cmd))
            # If the installed .skill archive predates --show-iso-grid / --hide-weld-symbols,
            # try natively first and fall back to stripping only those two flags so end-to-end
            # truth manifest recording is still verified cleanly.
            proc = real_run(cmd, *args, **kwargs)
            if proc.returncode != 0 and "unrecognized arguments" in (proc.stderr or ""):
                compat_cmd = [
                    tok for tok in cmd if tok not in ("--show-iso-grid", "--hide-weld-symbols")
                ]
                return real_run(compat_cmd, *args, **kwargs)
            return proc

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with mock.patch("generators.spoollab.subprocess.run", side_effect=spy_run):
                res_default = render_and_package_spool(
                    "practice-iso-flags-01",
                    root / "default",
                    level=0,
                    archetype="simple_l_spool",
                    pcf2iso_skill=self.pcf2iso_skill,
                    public_pack=True,
                )
                res_enabled = render_and_package_spool(
                    "practice-iso-flags-02",
                    root / "enabled",
                    level=0,
                    archetype="simple_l_spool",
                    pcf2iso_skill=self.pcf2iso_skill,
                    public_pack=True,
                    show_iso_grid=True,
                    hide_weld_symbols=True,
                )

            self.assertEqual(len(recorded_cmds), 2)
            self.assertNotIn("--show-iso-grid", recorded_cmds[0])
            self.assertNotIn("--hide-weld-symbols", recorded_cmds[0])
            self.assertIn("--show-iso-grid", recorded_cmds[1])
            self.assertIn("--hide-weld-symbols", recorded_cmds[1])

            truth_def = json.loads(Path(res_default["truth_json_path"]).read_text(encoding="utf-8"))
            self.assertFalse(truth_def["show_iso_grid"])
            self.assertFalse(truth_def["hide_weld_symbols"])
            self.assertEqual(truth_def["applied_artifacts"], [])

            truth_en = json.loads(Path(res_enabled["truth_json_path"]).read_text(encoding="utf-8"))
            self.assertTrue(truth_en["show_iso_grid"])
            self.assertTrue(truth_en["hide_weld_symbols"])
            self.assertEqual(truth_en["applied_artifacts"], [])

    def test_v6_sim_flags_forwarded_only_when_enabled(self):
        if self.pcf2iso_skill is None:
            self.skipTest("pcf2isometric.skill not available")

        real_run = subprocess.run
        recorded_cmds: list[list[str]] = []

        def _strip_v6_flags(cmd: list[str]) -> list[str]:
            out: list[str] = []
            i = 0
            while i < len(cmd):
                tok = cmd[i]
                if tok in ("--sim-weld-gaps", "--sim-thin-pipe"):
                    i += 1
                    continue
                if tok == "--sim-sw-style":
                    i += 2
                    continue
                out.append(tok)
                i += 1
            return out

        def spy_run(cmd, *args, **kwargs):
            recorded_cmds.append(list(cmd))
            proc = real_run(cmd, *args, **kwargs)
            if proc.returncode != 0 and "unrecognized arguments" in (proc.stderr or ""):
                return real_run(_strip_v6_flags(list(cmd)), *args, **kwargs)
            return proc

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaises(ValueError):
                render_and_package_spool(
                    "practice-v6-bad-sw",
                    root / "bad",
                    level=0,
                    archetype="simple_l_spool",
                    pcf2iso_skill=self.pcf2iso_skill,
                    public_pack=True,
                    sw_style="bogus_style",
                )

            with mock.patch("generators.spoollab.subprocess.run", side_effect=spy_run):
                # 1. Defaults: none of the 3 V6 sim flags forwarded
                res_def = render_and_package_spool(
                    "practice-v6-flags-01",
                    root / "default",
                    level=0,
                    archetype="simple_l_spool",
                    pcf2iso_skill=self.pcf2iso_skill,
                    public_pack=True,
                )
                # 2. sw_style="classic": must NOT forward --sim-sw-style
                render_and_package_spool(
                    "practice-v6-flags-02",
                    root / "classic",
                    level=0,
                    archetype="simple_l_spool",
                    pcf2iso_skill=self.pcf2iso_skill,
                    public_pack=True,
                    sw_style="classic",
                )
                # 3. All 3 enabled with non-classic sw_style
                res_en = render_and_package_spool(
                    "practice-v6-flags-03",
                    root / "enabled",
                    level=0,
                    archetype="simple_l_spool",
                    pcf2iso_skill=self.pcf2iso_skill,
                    public_pack=True,
                    add_weld_gaps=True,
                    sw_style="isogen_cup",
                    thin_pipe=True,
                )

            self.assertEqual(len(recorded_cmds), 3)
            for idx in (0, 1):
                self.assertNotIn("--sim-weld-gaps", recorded_cmds[idx])
                self.assertNotIn("--sim-sw-style", recorded_cmds[idx])
                self.assertNotIn("--sim-thin-pipe", recorded_cmds[idx])

            cmd_en = recorded_cmds[2]
            self.assertIn("--sim-weld-gaps", cmd_en)
            self.assertIn("--sim-thin-pipe", cmd_en)
            sw_idx = cmd_en.index("--sim-sw-style")
            self.assertEqual(cmd_en[sw_idx + 1], "isogen_cup")

            truth_def = json.loads(Path(res_def["truth_json_path"]).read_text(encoding="utf-8"))
            self.assertFalse(truth_def["add_weld_gaps"])
            self.assertEqual(truth_def["sw_style"], "classic")
            self.assertFalse(truth_def["thin_pipe"])

            truth_en = json.loads(Path(res_en["truth_json_path"]).read_text(encoding="utf-8"))
            self.assertTrue(truth_en["add_weld_gaps"])
            self.assertEqual(truth_en["sw_style"], "isogen_cup")
            self.assertTrue(truth_en["thin_pipe"])

    def test_v6_archetypes_render_cleanly_and_validate_zipmap(self):
        if self.pcf2iso_skill is None:
            self.skipTest("pcf2isometric.skill not available")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for idx, arch in enumerate(V6_ARCHETYPES, start=1):
                seed = f"practice-v6-render-{idx:02d}"
                out = root / seed
                res = render_and_package_spool(
                    seed,
                    out,
                    level=0 if idx == 1 else (1 if idx == 2 else 2),
                    archetype=arch,
                    pcf2iso_skill=self.pcf2iso_skill,
                    public_pack=True,
                )
                self.assertEqual(res["warnings"], [], f"{arch} produced pcf2iso warnings: {res['warnings']}")

                truth = json.loads(Path(res["truth_json_path"]).read_text(encoding="utf-8"))
                self.assertEqual(truth["archetype"], arch)
                self.assertGreater(truth["weld_count"], 0)
                self.assertIn(" -> ", truth["bom_tally"])
                self.assertEqual(truth["bom_tally"], build_bom_tally(truth["welds"], truth["bom_summary"]))

                for w in truth["welds"]:
                    self.assertTrue(0.0 <= w["x_px"] <= truth["width_px"])
                    self.assertTrue(0.0 <= w["y_px"] <= truth["height_px"])

                self._validate_zipmap(Path(res["truth_zipmap_path"]))


if __name__ == "__main__":
    unittest.main()
