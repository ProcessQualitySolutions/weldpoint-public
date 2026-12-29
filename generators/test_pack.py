"""Unit tests for the Practice Pack ZIP bundler and seed-hygiene guards."""
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from generators.pack import DOC_TYPES, build_pack, parse_doc_types, validate_seed_prefix


class PackBundlerTests(unittest.TestCase):
    def test_all_eleven_qvd_doc_types_registered(self):
        expected = {
            "calibration",
            "mtr",
            "rt",
            "wps",
            "wpq",
            "pwht",
            "ut",
            "pt_mt",
            "pmi",
            "hardness_ferrite",
            "hydro_vt",
        }
        self.assertEqual(set(DOC_TYPES.keys()), expected)
        self.assertEqual(set(parse_doc_types("all")), expected)
        self.assertEqual(parse_doc_types("wpq"), ["wpq"])
        self.assertEqual(parse_doc_types("wpq,wps"), ["wpq", "wps"])
        with self.assertRaises(ValueError):
            parse_doc_types("unknown_doc_type")

    def test_seed_hygiene_blocks_holdout_and_requires_practice_by_default(self):
        with self.assertRaises(ValueError):
            validate_seed_prefix("holdout-v1.0-mtr")
        with self.assertRaises(ValueError):
            validate_seed_prefix("holdout-v1.0-mtr", allow_non_practice=True)
        with self.assertRaises(ValueError):
            validate_seed_prefix("train-mtr")
        validate_seed_prefix("train-mtr", allow_non_practice=True)
        validate_seed_prefix("practice-mtr")

    def test_build_pack_separates_inputs_and_truth(self):
        with tempfile.TemporaryDirectory() as tmp:
            zpath = Path(tmp) / "practice-cal.zip"
            res = build_pack("calibration", zpath, count=4, include_pngs=True)
            self.assertEqual(res["count"], 4)
            self.assertEqual(res["track"], "cal-extract")

            with zipfile.ZipFile(zpath, "r") as zf:
                names = set(zf.namelist())
                self.assertIn("schema.json", names)
                self.assertIn("manifest.json", names)
                self.assertIn("truth/truth_manifest.json", names)
                self.assertIn("README.txt", names)

                manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
                self.assertEqual(len(manifest["items"]), 4)
                # Runner manifest must NOT expose truth paths
                for item in manifest["items"]:
                    self.assertNotIn("truth_json", item)
                    self.assertIn(item["input_pdf"], names)
                    self.assertTrue(len(item["input_pngs"]) >= 1)
                levels = [item["quality_level"] for item in manifest["items"]]
                self.assertEqual(levels, ["digital-clean", "raster-clean", "scan-light", "scan-bad"])

    def test_build_pack_new_nde_types_and_empirical_mix(self):
        with tempfile.TemporaryDirectory() as tmp:
            for dt in ("wpq", "ut", "pt_mt", "pmi", "hardness_ferrite", "hydro_vt"):
                zpath = Path(tmp) / f"practice-{dt}.zip"
                res = build_pack(dt, zpath, count=2, include_pngs=False)
                self.assertEqual(res["count"], 2)
                with zipfile.ZipFile(zpath, "r") as zf:
                    manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
                    self.assertEqual(len(manifest["items"]), 2)

            wpq_emp_zip = Path(tmp) / "practice-wpq-empirical.zip"
            build_pack("wpq", wpq_emp_zip, count=8, empirical_mix=True, include_pngs=False)
            with zipfile.ZipFile(wpq_emp_zip, "r") as zf:
                tm = json.loads(zf.read("truth/truth_manifest.json").decode("utf-8"))
                self.assertEqual(tm["track"], "wpq-extract")
                self.assertEqual(len(tm["items"]), 8)

            emp_zip = Path(tmp) / "practice-ut-empirical.zip"
            build_pack("ut", emp_zip, count=20, empirical_mix=True, include_pngs=False)
            with zipfile.ZipFile(emp_zip, "r") as zf:
                truth_manifest = json.loads(zf.read("truth/truth_manifest.json").decode("utf-8"))
                items = truth_manifest["items"]
                self.assertEqual(len(items), 20)
                all_artifacts = {a for it in items for a in it["applied_artifacts"]}
                self.assertIn("qc_annotations", all_artifacts)
                self.assertIn("bilevel_fax", all_artifacts)
                self.assertIn("multi_gen_copy", all_artifacts)
                self.assertIn("camera_photo", all_artifacts)
                self.assertIn("misoriented_scan:rot90", all_artifacts)
                # 15% clean L0 (3/20)
                self.assertEqual(sum(1 for it in items if it["quality_level"] == 0), 3)


if __name__ == "__main__":
    unittest.main()
