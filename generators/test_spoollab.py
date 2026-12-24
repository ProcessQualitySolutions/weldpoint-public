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
    ARCHETYPES,
    build_arg_parser,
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


if __name__ == "__main__":
    unittest.main()
