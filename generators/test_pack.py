"""Unit tests for the Practice Pack ZIP bundler and seed-hygiene guards."""
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from generators.pack import build_pack, validate_seed_prefix


class PackBundlerTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
