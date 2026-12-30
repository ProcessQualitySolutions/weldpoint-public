"""Unit tests for SpoolLab V9 realism upgrades (WeldPoint-9B v3 training).

Verifies:
  1. All 4 V9_ARCHETYPES (tight_cluster_flange_spool, multi_olet_drain_vent_spool,
     long_run_corner_cluster_spool, hand_sketch_steel_spool) determinism, domain rules,
     end-to-end rendering, valid .zipmap v1.1 output, and exact weld counts.
  2. welded_supports in ("pipe_shoe", "welded_shoe", "trunnion") each add >= 1 FW shop
     weld to welds_truth + .zipmap with valid degraded (x, y), nps, and schedule_or_rating,
     AND reflect FW in build_bom_tally(...) / truth["bom_tally"].
  3. bolted_supports in ("bolt_shoe", "ubolt", "clamp", "guide") each add strictly 0 extra
     welds compared to "none" and do not add FW to build_bom_tally(...).
  4. hand_x_welds=True, pipe_item_boxes=True, detail_inset=True, mixed_stroke_redline=True,
     and decoy_line_prefix=True forward cleanly only when enabled and render end-to-end
     without crashing.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

from generators.spoollab import (
    ALL_ARCHETYPES,
    ARCHETYPES,
    BOLTED_SUPPORT_STYLES,
    V6_ARCHETYPES,
    V7_ARCHETYPES,
    V8_ARCHETYPES,
    V9_ARCHETYPES,
    WELDED_SUPPORT_STYLES,
    build_arg_parser,
    build_bom_tally,
    default_pcf2iso_skill_path,
    generate_spool_pcf,
    render_and_package_spool,
)


def _pcf2iso_target() -> Path | None:
    here = Path(__file__).resolve()
    pcf2iso_dir = here.parents[2] / "pcf2iso"
    if (pcf2iso_dir / "scripts" / "render_iso.py").is_file():
        return pcf2iso_dir
    return default_pcf2iso_skill_path()


def _default_zipmaps_skill_path() -> Path | None:
    here = Path(__file__).resolve()
    cand = here.parents[2] / "qcdatabase.ai" / "skills_dist" / "zipmaps.skill"
    return cand if cand.is_file() else None


class SpoolLabV9PcfAndTallyTests(unittest.TestCase):
    def test_v9_exports_cli_and_backward_compat_defaults(self):
        self.assertEqual(
            V9_ARCHETYPES,
            (
                "tight_cluster_flange_spool",
                "multi_olet_drain_vent_spool",
                "long_run_corner_cluster_spool",
                "hand_sketch_steel_spool",
            ),
        )
        self.assertEqual(
            ALL_ARCHETYPES,
            ARCHETYPES + V6_ARCHETYPES + V7_ARCHETYPES + V8_ARCHETYPES + V9_ARCHETYPES,
        )
        self.assertEqual(WELDED_SUPPORT_STYLES, ("none", "pipe_shoe", "welded_shoe", "trunnion"))
        self.assertEqual(BOLTED_SUPPORT_STYLES, ("none", "bolt_shoe", "ubolt", "clamp", "guide"))

        parser = build_arg_parser()
        defaults = parser.parse_args(["--seed", "practice-v9-cli-def", "--out-dir", "tmp/out"])
        self.assertFalse(defaults.hand_x_welds)
        self.assertFalse(defaults.pipe_item_boxes)
        self.assertFalse(defaults.detail_inset)
        self.assertFalse(defaults.mixed_stroke_redline)
        self.assertEqual(defaults.welded_supports, "none")
        self.assertEqual(defaults.bolted_supports, "none")
        self.assertFalse(defaults.decoy_line_prefix)

        enabled = parser.parse_args([
            "--seed", "practice-v9-cli-en",
            "--archetype", "hand_sketch_steel_spool",
            "--out-dir", "tmp/out",
            "--hand-x-welds",
            "--pipe-item-boxes",
            "--detail-inset",
            "--mixed-stroke-redline",
            "--welded-supports", "trunnion",
            "--bolted-supports", "clamp",
            "--decoy-line-prefix",
        ])
        self.assertEqual(enabled.archetype, "hand_sketch_steel_spool")
        self.assertTrue(enabled.hand_x_welds)
        self.assertTrue(enabled.pipe_item_boxes)
        self.assertTrue(enabled.detail_inset)
        self.assertTrue(enabled.mixed_stroke_redline)
        self.assertEqual(enabled.welded_supports, "trunnion")
        self.assertEqual(enabled.bolted_supports, "clamp")
        self.assertTrue(enabled.decoy_line_prefix)

    def test_decoy_line_prefix_never_matches_pipe_nps_and_preserves_geometry(self):
        for i in range(25):
            seed = f"practice-v9-decoy-{i:02d}"
            base = generate_spool_pcf(seed, archetype="simple_l_spool", decoy_line_prefix=False)
            decoy = generate_spool_pcf(seed, archetype="simple_l_spool", decoy_line_prefix=True)

            # Geometry, welds, and BOM must be 100% unchanged!
            self.assertEqual(base["expected_welds_meta"], decoy["expected_welds_meta"])
            self.assertEqual(base["bom_summary"], decoy["bom_summary"])
            self.assertNotEqual(base["line_number"], decoy["line_number"])

            # Extract pipe NPS and compare to decoy prefix
            pipe_nps = base["bom_summary"][0]["nps"].replace('"', "")
            decoy_prefix = decoy["line_number"].split("-", 1)[0]
            self.assertTrue(decoy_prefix.isdigit(), f"Unexpected decoy prefix: {decoy['line_number']}")
            self.assertNotEqual(
                decoy_prefix,
                pipe_nps,
                f"Decoy line number {decoy['line_number']} matched pipe NPS {pipe_nps}",
            )
            self.assertNotAlmostEqual(float(decoy_prefix), float(pipe_nps))
            self.assertIn(f"PIPELINE-REFERENCE {decoy['line_number']}", decoy["pcf_text"])

    def test_v9_archetype_contracts_and_determinism(self):
        # 1) tight_cluster_flange_spool: both BW steel and SW small-bore, fitting-to-fitting clusters
        tc_regimes: set[str] = set()
        for i in range(20):
            seed = f"practice-v9-tc-{i:02d}"
            a = generate_spool_pcf(seed, archetype="tight_cluster_flange_spool")
            b = generate_spool_pcf(seed, archetype="tight_cluster_flange_spool")
            self.assertEqual(a["pcf_text"], b["pcf_text"])
            self.assertEqual(a["expected_welds_meta"], b["expected_welds_meta"])
            tc_regimes.add(a["regime"])

            body = a["pcf_text"].split("\nMATERIALS\n", 1)[0]
            comp_types = [
                ln.strip()
                for ln in body.splitlines()
                if ln and not ln.startswith(" ")
                and ln.strip() in (
                    "PIPE", "FLANGE", "ELBOW", "TEE",
                    "REDUCER-CONCENTRIC", "REDUCER-ECCENTRIC", "VALVE", "COUPLING",
                )
            ]
            # Must contain direct elbow->weld->flange seam
            has_ell_flg = any(
                comp_types[k] == "ELBOW" and comp_types[k + 1] == "COUPLING" and comp_types[k + 2] == "FLANGE"
                for k in range(len(comp_types) - 2)
            )
            self.assertTrue(has_ell_flg, f"{seed}: missing direct ELBOW->FLANGE seam")
            if a["regime"] == "sw_smallbore":
                self.assertEqual(comp_types[0:3], ["FLANGE", "COUPLING", "VALVE"])
                self.assertTrue(all(w["joint_type"] == "SW" for w in a["expected_welds_meta"]))
            else:
                self.assertEqual(comp_types[0:3], ["FLANGE", "COUPLING", "REDUCER-CONCENTRIC"])
                self.assertTrue(all(w["joint_type"] == "BW" for w in a["expected_welds_meta"]))
        self.assertEqual(tc_regimes, {"bw_steel", "sw_smallbore"})

        # 2) multi_olet_drain_vent_spool: 3"-12" BW steel header + 2-4 olets (WOL/SOL/TOL mix)
        saw_wol = saw_sol = saw_tol = saw_union = saw_valve = saw_sw_cap = False
        for i in range(20):
            seed = f"practice-v9-molet-{i:02d}"
            sp = generate_spool_pcf(seed, archetype="multi_olet_drain_vent_spool")
            welds = sp["expected_welds_meta"]
            bom = sp["bom_summary"]
            olet_qty = sum(r["qty"] for r in bom if r["class"] == "OLET")
            self.assertTrue(2 <= olet_qty <= 4, f"{seed}: expected 2..4 olets, got {olet_qty}")
            self.assertEqual(sum(1 for w in welds if w["joint_type"] == "OW"), olet_qty)
            self.assertIn("BW", {w["joint_type"] for w in welds})
            self.assertIn("SW", {w["joint_type"] for w in welds})
            for r in bom:
                du = r["description"].upper()
                if r["class"] == "OLET":
                    if "WELDOLET" in du:
                        saw_wol = True
                    elif "SOCKOLET" in du:
                        saw_sol = True
                    elif "THREDOLET" in du:
                        saw_tol = True
                elif r["class"] == "UNION":
                    saw_union = True
                elif r["class"] == "VALVE":
                    saw_valve = True
                elif r["class"] == "CAP" and "SW" in du:
                    saw_sw_cap = True
            tally = build_bom_tally(welds, bom)
            self.assertIn("(", tally.split(" -> ", 1)[0])
        self.assertTrue(saw_wol and saw_sol and saw_tol, "Expected WOL, SOL, and TOL across seeds")
        self.assertTrue(saw_union and saw_valve and saw_sw_cap, "Expected SW union, valve, and cap endings")

        # 3) long_run_corner_cluster_spool: steel BW/SW + HDPE, zero intermediate pipe welds, never conflate DR17
        lr_regimes: set[str] = set()
        for i in range(30):
            seed = f"practice-v9-lr-{i:02d}"
            sp = generate_spool_pcf(seed, archetype="long_run_corner_cluster_spool")
            reg = sp["regime"]
            lr_regimes.add(reg)
            welds = sp["expected_welds_meta"]
            bom = sp["bom_summary"]
            flg_qty = sum(r["qty"] for r in bom if r["class"] == "FLANGE")
            self.assertEqual(flg_qty, 2, f"{seed}: expected 2 end tie-point flanges")
            if reg == "hdpe_fusion":
                for w in welds:
                    self.assertEqual(w["joint_type"], "BW")
                    self.assertIn(w["schedule_or_rating"], ("DR11", "DR17"))
            else:
                self.assertNotIn("DR17", sp["pcf_text"])
                self.assertNotIn("DR11", sp["pcf_text"])
                for w in welds:
                    self.assertNotIn(w["schedule_or_rating"], ("DR11", "DR17"))
            # Verify ZERO pipe-to-pipe intermediate welds in PCF block sequence
            body = sp["pcf_text"].split("\nMATERIALS\n", 1)[0]
            blocks = [
                ln.strip()
                for ln in body.splitlines()
                if ln and not ln.startswith(" ")
                and ln.strip() in ("PIPE", "FLANGE", "ELBOW", "COUPLING")
            ]
            for k in range(len(blocks) - 2):
                self.assertFalse(
                    blocks[k] == "PIPE" and blocks[k + 1] == "COUPLING" and blocks[k + 2] == "PIPE",
                    f"{seed}: unexpected intermediate pipe-to-pipe weld on long straight run",
                )
        self.assertEqual(lr_regimes, {"bw_steel", "sw_smallbore", "hdpe_fusion"})

        # 4) hand_sketch_steel_spool: steel SCH40/STD/SCH80/SCH40S/SCH80S (NEVER DR17), 3..7 elbows/tees/flanges
        for i in range(20):
            seed = f"practice-v9-sketch-{i:02d}"
            sp = generate_spool_pcf(seed, archetype="hand_sketch_steel_spool")
            welds = sp["expected_welds_meta"]
            bom = sp["bom_summary"]
            self.assertNotIn("DR17", sp["pcf_text"])
            self.assertNotIn("DR11", sp["pcf_text"])
            for w in welds:
                self.assertEqual(w["joint_type"], "BW")
                self.assertIn(w["schedule_or_rating"], ("SCH40", "STD", "SCH80", "SCH40S", "SCH80S"))
            fit_count = sum(r["qty"] for r in bom if r["class"] in ("ELBOW", "TEE", "FLANGE"))
            self.assertTrue(3 <= fit_count <= 7, f"{seed}: expected 3..7 elbows/tees/flanges, got {fit_count}")

    def test_build_bom_tally_welded_vs_bolted_supports(self):
        base_bom = [
            {"class": "FLANGE", "description": "Weld Neck Flange RF SCH40 150#", "nps": '4"', "qty": 2},
            {"class": "ELBOW", "description": "Elbow 90 LR SCH40 (BW)", "nps": '4"', "qty": 1},
        ]
        base_welds = [{"joint_type": "BW"}] * 4

        # Welded supports: pipe_shoe, welded_shoe, trunnion -> add FW cleanly
        for desc, expected_lbl in (
            ("PIPE SHOE, CS", "welded pipe shoe"),
            ("WELDED PIPE SHOE, CS", "welded pipe shoe"),
            ("TRUNNION SUPPORT, SCH 80 PIPE", "trunnion support"),
        ):
            bom = base_bom + [{"class": "SUPPORT", "description": desc, "nps": '4"', "qty": 2}]
            welds = base_welds + [{"joint_type": "FW"}, {"joint_type": "FW"}]
            tally = build_bom_tally(welds, bom)
            self.assertIn(f'2x 4" {expected_lbl} (2 FW)', tally)
            self.assertTrue(tally.endswith("-> 4 BW, 2 FW"), tally)

        # Bolted supports: bolt_shoe, ubolt, clamp, guide -> strictly 0 welds, never in tally
        for desc in (
            "BOLT-ON PIPE SHOE, HDG",
            "U-BOLT GUIDE, CS",
            "PIPE CLAMP, 2-BOLT",
            "SLIDING GUIDE SUPPORT",
        ):
            bom = base_bom + [{"class": "SUPPORT", "description": desc, "nps": '4"', "qty": 3}]
            tally = build_bom_tally(base_welds, bom)
            self.assertNotIn("FW", tally)
            self.assertEqual(tally, '2x 4" BW flg (2 BW), 1x 4" BW 90-ell (2 BW) -> 4 BW')


class SpoolLabV9RenderAndZipmapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pcf2iso_target = _pcf2iso_target()
        cls.zipmaps_skill = _default_zipmaps_skill_path()

    def _validate_zipmap(self, zipmap_path: Path) -> None:
        if self.zipmaps_skill is None:
            return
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

    def test_v9_four_archetypes_render_cleanly_and_validate_zipmap(self):
        if self.pcf2iso_target is None:
            self.skipTest("pcf2iso renderer not available")

        # Find one BW and one SW seed for tight_cluster_flange_spool, and steel + HDPE for long_run
        tc_seeds: dict[str, str] = {}
        for i in range(40):
            s = f"practice-v9-rt-tc-{i:02d}"
            reg = generate_spool_pcf(s, archetype="tight_cluster_flange_spool")["regime"]
            tc_seeds.setdefault(reg, s)
            if len(tc_seeds) == 2:
                break
        self.assertEqual(set(tc_seeds), {"bw_steel", "sw_smallbore"})

        lr_seeds: dict[str, str] = {}
        for i in range(50):
            s = f"practice-v9-rt-lr-{i:02d}"
            reg = generate_spool_pcf(s, archetype="long_run_corner_cluster_spool")["regime"]
            lr_seeds.setdefault(reg, s)
            if {"bw_steel", "hdpe_fusion"}.issubset(lr_seeds):
                break
        self.assertTrue({"bw_steel", "hdpe_fusion"}.issubset(lr_seeds))

        cases = [
            ("tc_bw", tc_seeds["bw_steel"], "tight_cluster_flange_spool", 0, {}),
            ("tc_sw", tc_seeds["sw_smallbore"], "tight_cluster_flange_spool", 1, {}),
            ("molet", "practice-v9-rt-molet-01", "multi_olet_drain_vent_spool", 0, {}),
            ("lr_steel", lr_seeds["bw_steel"], "long_run_corner_cluster_spool", 0, {}),
            ("lr_hdpe", lr_seeds["hdpe_fusion"], "long_run_corner_cluster_spool", 1, {}),
            (
                "hand_sketch",
                "practice-v9-rt-sketch-01",
                "hand_sketch_steel_spool",
                2,
                {"hand_x_welds": True, "sheet_theme": "hand_drawn_grid", "blank_bom": True},
            ),
        ]

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for label, seed, arch, lvl, extra_kw in cases:
                out = root / label
                expected_n = len(generate_spool_pcf(seed, archetype=arch)["expected_welds_meta"])
                res = render_and_package_spool(
                    seed,
                    out,
                    level=lvl,
                    archetype=arch,
                    pcf2iso_skill=self.pcf2iso_target,
                    public_pack=True,
                    **extra_kw,
                )
                self.assertEqual(res["warnings"], [], f"{label} produced warnings: {res['warnings']}")
                self.assertEqual(res["weld_count"], expected_n, f"{label}: weld count mismatch")

                truth = json.loads(Path(res["truth_json_path"]).read_text(encoding="utf-8"))
                self.assertEqual(truth["archetype"], arch)
                self.assertEqual(truth["weld_count"], expected_n)
                self.assertEqual(truth["bom_tally"], build_bom_tally(truth["welds"], truth["bom_summary"]))

                for w in truth["welds"]:
                    self.assertTrue(0.0 <= w["x_px"] <= truth["width_px"])
                    self.assertTrue(0.0 <= w["y_px"] <= truth["height_px"])

                zipmap_path = Path(res["truth_zipmap_path"])
                with zipfile.ZipFile(zipmap_path, "r") as zf:
                    weld_json = json.loads(zf.read("img/weld.json").decode("utf-8"))
                    self.assertEqual(len(weld_json["items"]), expected_n)
                self._validate_zipmap(zipmap_path)

    def test_welded_supports_emit_fw_welds_in_truth_zipmap_and_bom_tally(self):
        if self.pcf2iso_target is None:
            self.skipTest("pcf2iso renderer not available")

        seed = "practice-v9-wsup-01"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            base_res = render_and_package_spool(
                seed,
                root / "none",
                level=0,
                archetype="simple_l_spool",
                pcf2iso_skill=self.pcf2iso_target,
                public_pack=True,
            )
            base_truth = json.loads(Path(base_res["truth_json_path"]).read_text(encoding="utf-8"))
            base_count = base_truth["weld_count"]
            self.assertEqual(sum(1 for w in base_truth["welds"] if w["joint_type"] == "FW"), 0)

            for idx, style in enumerate(("pipe_shoe", "welded_shoe", "trunnion")):
                lvl = 2 if style == "trunnion" else 0
                res = render_and_package_spool(
                    seed,
                    root / style,
                    level=lvl,
                    archetype="simple_l_spool",
                    pcf2iso_skill=self.pcf2iso_target,
                    public_pack=True,
                    welded_supports=style,
                )
                self.assertEqual(res["welded_supports"], style)
                self.assertEqual(res["warnings"], [], f"{style} warnings: {res['warnings']}")

                truth = json.loads(Path(res["truth_json_path"]).read_text(encoding="utf-8"))
                fw_welds = [w for w in truth["welds"] if w["joint_type"] == "FW"]
                self.assertGreaterEqual(len(fw_welds), 1, f"{style} must add >= 1 FW weld")
                self.assertEqual(truth["weld_count"], base_count + len(fw_welds))

                for fw in fw_welds:
                    self.assertEqual(fw["joint_type"], "FW")
                    self.assertEqual(fw["shop_or_field"], "shop")
                    self.assertTrue(fw["nps"])
                    self.assertTrue(fw["schedule_or_rating"])
                    self.assertTrue(0.0 <= fw["x_px"] <= truth["width_px"])
                    self.assertTrue(0.0 <= fw["y_px"] <= truth["height_px"])

                # build_bom_tally and truth["bom_tally"] must include FW cleanly
                expected_tally = build_bom_tally(truth["welds"], truth["bom_summary"])
                self.assertEqual(truth["bom_tally"], expected_tally)
                self.assertIn(f"{len(fw_welds)} FW", truth["bom_tally"])
                lhs, rhs = truth["bom_tally"].split(" -> ", 1)
                if style == "trunnion":
                    self.assertIn("trunnion support", lhs)
                else:
                    self.assertIn("welded pipe shoe", lhs)
                self.assertIn(f"{len(fw_welds)} FW", rhs)

                # .zipmap img/weld.json must preserve every FW weld with exact degraded (x, y)
                zipmap_path = Path(res["truth_zipmap_path"])
                with zipfile.ZipFile(zipmap_path, "r") as zf:
                    weld_json = json.loads(zf.read("img/weld.json").decode("utf-8"))
                    extracted = json.loads(zf.read("extracted_data.json").decode("utf-8"))
                zm_fw = [it for it in weld_json["items"] if it["joint_type"] == "FW"]
                self.assertEqual(len(zm_fw), len(fw_welds))
                for it, fw in zip(zm_fw, fw_welds):
                    self.assertEqual(it["x"], fw["x_px"])
                    self.assertEqual(it["y"], fw["y_px"])
                    self.assertEqual(it["shop_or_field"], "shop")
                    self.assertEqual(it["nps"], fw["nps"])
                    self.assertEqual(it["schedule_or_rating"], fw["schedule_or_rating"])
                self.assertEqual(extracted["welded_supports"], style)
                self._validate_zipmap(zipmap_path)

    def test_bolted_supports_add_zero_extra_welds(self):
        if self.pcf2iso_target is None:
            self.skipTest("pcf2iso renderer not available")

        seed = "practice-v9-bsup-01"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            base_res = render_and_package_spool(
                seed,
                root / "none",
                level=0,
                archetype="simple_l_spool",
                pcf2iso_skill=self.pcf2iso_target,
                public_pack=True,
            )
            base_truth = json.loads(Path(base_res["truth_json_path"]).read_text(encoding="utf-8"))

            for style in ("bolt_shoe", "ubolt", "clamp", "guide"):
                res = render_and_package_spool(
                    seed,
                    root / style,
                    level=0,
                    archetype="simple_l_spool",
                    pcf2iso_skill=self.pcf2iso_target,
                    public_pack=True,
                    bolted_supports=style,
                )
                self.assertEqual(res["bolted_supports"], style)
                self.assertEqual(res["warnings"], [], f"{style} warnings: {res['warnings']}")

                truth = json.loads(Path(res["truth_json_path"]).read_text(encoding="utf-8"))
                self.assertEqual(
                    truth["weld_count"],
                    base_truth["weld_count"],
                    f"bolted_supports={style} must add 0 extra welds",
                )
                self.assertEqual(sum(1 for w in truth["welds"] if w["joint_type"] == "FW"), 0)
                self.assertEqual(truth["bom_tally"], base_truth["bom_tally"])
                self.assertNotIn("FW", truth["bom_tally"])
                # Support BOM row is present in bom_summary, yet contributes 0 welds
                self.assertTrue(
                    any(r["class"] == "SUPPORT" for r in truth["bom_summary"]),
                    f"Expected non-welded SUPPORT BOM row for bolted_supports={style}",
                )
                self._validate_zipmap(Path(res["truth_zipmap_path"]))

    def test_v9_all_simulation_flags_forwarded_and_render_end_to_end(self):
        if self.pcf2iso_target is None:
            self.skipTest("pcf2iso renderer not available")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Invalid support choices raise ValueError immediately
            with self.assertRaises(ValueError):
                render_and_package_spool(
                    "practice-v9-bad-ws",
                    root / "bad_ws",
                    pcf2iso_skill=self.pcf2iso_target,
                    welded_supports="invalid_shoe",
                )
            with self.assertRaises(ValueError):
                render_and_package_spool(
                    "practice-v9-bad-bs",
                    root / "bad_bs",
                    pcf2iso_skill=self.pcf2iso_target,
                    bolted_supports="invalid_clamp",
                )

            real_run = subprocess.run
            recorded_cmds: list[list[str]] = []

            def spy_run(cmd, *args, **kwargs):
                recorded_cmds.append(list(cmd))
                return real_run(cmd, *args, **kwargs)

            with mock.patch("generators.spoollab.subprocess.run", side_effect=spy_run):
                res_def = render_and_package_spool(
                    "practice-v9-flags-def",
                    root / "def",
                    level=0,
                    archetype="simple_l_spool",
                    pcf2iso_skill=self.pcf2iso_target,
                    public_pack=True,
                )
                res_all = render_and_package_spool(
                    "practice-v9-flags-all",
                    root / "all",
                    level=1,
                    archetype="tight_cluster_flange_spool",
                    pcf2iso_skill=self.pcf2iso_target,
                    public_pack=True,
                    hand_x_welds=True,
                    pipe_item_boxes=True,
                    detail_inset=True,
                    mixed_stroke_redline=True,
                    welded_supports="welded_shoe",
                    bolted_supports="ubolt",
                    decoy_line_prefix=True,
                    emit_distractors=True,
                )

            self.assertEqual(len(recorded_cmds), 2)
            # Defaults must NOT forward any V9 flags
            for flag in (
                "--sim-hand-x-welds",
                "--sim-pipe-item-boxes",
                "--sim-detail-inset",
                "--sim-mixed-stroke-redline",
                "--sim-welded-supports",
                "--sim-bolted-supports",
                "--emit-welds",
            ):
                self.assertNotIn(flag, recorded_cmds[0])

            # Enabled run must forward all 6 V9 flags + --emit-welds
            cmd_all = recorded_cmds[1]
            self.assertIn("--sim-hand-x-welds", cmd_all)
            self.assertIn("--sim-pipe-item-boxes", cmd_all)
            self.assertIn("--sim-detail-inset", cmd_all)
            self.assertIn("--sim-mixed-stroke-redline", cmd_all)
            self.assertIn("--emit-welds", cmd_all)
            self.assertEqual(cmd_all[cmd_all.index("--sim-welded-supports") + 1], "welded_shoe")
            self.assertEqual(cmd_all[cmd_all.index("--sim-bolted-supports") + 1], "ubolt")

            truth_def = json.loads(Path(res_def["truth_json_path"]).read_text(encoding="utf-8"))
            self.assertFalse(truth_def["hand_x_welds"])
            self.assertFalse(truth_def["pipe_item_boxes"])
            self.assertFalse(truth_def["detail_inset"])
            self.assertFalse(truth_def["mixed_stroke_redline"])
            self.assertEqual(truth_def["welded_supports"], "none")
            self.assertEqual(truth_def["bolted_supports"], "none")
            self.assertFalse(truth_def["decoy_line_prefix"])

            truth_all = json.loads(Path(res_all["truth_json_path"]).read_text(encoding="utf-8"))
            self.assertTrue(truth_all["hand_x_welds"])
            self.assertTrue(truth_all["pipe_item_boxes"])
            self.assertTrue(truth_all["detail_inset"])
            self.assertTrue(truth_all["mixed_stroke_redline"])
            self.assertEqual(truth_all["welded_supports"], "welded_shoe")
            self.assertEqual(truth_all["bolted_supports"], "ubolt")
            self.assertTrue(truth_all["decoy_line_prefix"])
            self.assertGreaterEqual(
                sum(1 for w in truth_all["welds"] if w["joint_type"] == "FW"),
                1,
            )
            self.assertIn("FW", truth_all["bom_tally"])
            # Distractors from pipe_item_boxes, detail_inset, and bolted_supports recorded cleanly
            dist_kinds = {d["kind"] for d in truth_all.get("distractors", [])}
            self.assertIn("pipe_item_box", dist_kinds)
            self.assertIn("detail_inset", dist_kinds)
            self.assertIn("pipe_support", dist_kinds)
            # Decoy line prefix must not equal the main pipe NPS
            first_pipe = next(r for r in truth_all["bom_summary"] if r["class"] == "PIPE")
            self.assertNotEqual(
                truth_all["line_number"].split("-", 1)[0],
                first_pipe["nps"].replace('"', ""),
            )
            self._validate_zipmap(Path(res_all["truth_zipmap_path"]))


if __name__ == "__main__":
    unittest.main()
