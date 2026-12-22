"""Unit tests for the stateless document extraction benchmark runner."""
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from generators.pack import build_pack
from ops.runner.run_extraction import (
    parse_json_response,
    run_extraction,
    validate_against_schema_fields,
)

SCHEMAS = Path(__file__).resolve().parents[2] / "generators/schemas"


class RunnerTests(unittest.TestCase):
    def test_json_parsing_and_schema_validation(self):
        obj, clean = parse_json_response('{"a": 1}')
        self.assertEqual(obj, {"a": 1})
        self.assertTrue(clean)

        obj2, clean2 = parse_json_response('```json\n{"a": 1}\n```')
        self.assertEqual(obj2, {"a": 1})
        self.assertFalse(clean2)  # Salvaged fenced output is flagged non-clean

        cal_schema = json.loads((SCHEMAS / "calibration.schema.json").read_text(encoding="utf-8"))["fields"]
        valid_cal = {
            "calibration_certificate_number": "CAL-1",
            "calibration_date": "2026-01-01",
            "calibration_term_months": 12,
            "calibration_expiration_date": "2027-01-01",
            "equipment_tracking_number": "QA-1",
            "equipment_type": "Pressure Gauge",
            "equipment_make_model": "Ashcroft 1279",
            "equipment_serial_number": "SN123",
            "calibrated_operating_range": "0 to 600 psi",
        }
        self.assertTrue(validate_against_schema_fields(valid_cal, cal_schema))
        bad_type = {**valid_cal, "calibration_term_months": "twelve"}
        self.assertFalse(validate_against_schema_fields(bad_type, cal_schema))
        extra_key = {**valid_cal, "unexpected_key": "nope"}
        self.assertFalse(validate_against_schema_fields(extra_key, cal_schema))

    def test_dry_run_on_practice_pack(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            zpath = root / "cal.zip"
            build_pack("calibration", zpath, count=4, include_pngs=True)
            unpacked = root / "unpacked"
            with zipfile.ZipFile(zpath, "r") as zf:
                zf.extractall(unpacked)
            # Remove truth/ to prove the runner never touches or requires truth files
            for f in (unpacked / "truth").rglob("*"):
                if f.is_file():
                    f.unlink()

            out_json = root / "preds.json"
            res = run_extraction(
                unpacked,
                out_json,
                model="dry-run-local",
                input_mode="images",
                dry_run=True,
            )
            self.assertEqual(res["attempted_items"], 4)
            self.assertEqual(res["track"], "cal-extract")
            self.assertTrue(out_json.is_file())


if __name__ == "__main__":
    unittest.main()
