"""Unit tests for the seed-derived Calibration Certificate generator."""
from datetime import date
import json
from pathlib import Path
import tempfile
import unittest

import fitz

from generators.calibration import (
    TEMPLATES,
    generate_calibration_document,
    synthesize_calibration,
)

SCHEMA_PATH = Path(__file__).resolve().parent / "schemas/calibration.schema.json"


class CalibrationGeneratorTests(unittest.TestCase):
    def test_schema_field_parity_and_determinism(self):
        schema_fields = set(json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))["fields"].keys())
        s1 = synthesize_calibration("practice-cal-0001")
        s2 = synthesize_calibration("practice-cal-0001")
        self.assertEqual(s1.truth, s2.truth)
        self.assertEqual(set(s1.truth.keys()), schema_fields)
        self.assertIsInstance(s1.truth["calibration_term_months"], int)
        cal_d = date.fromisoformat(s1.truth["calibration_date"])
        exp_d = date.fromisoformat(s1.truth["calibration_expiration_date"])
        self.assertGreater(exp_d, cal_d)

    def test_all_templates_and_quality_levels(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for tpl in TEMPLATES:
                meta0 = generate_calibration_document(
                    f"practice-cal-{tpl}", root / tpl, level="digital-clean", template=tpl
                )
                doc = fitz.open(meta0["pdf_path"])
                try:
                    text = doc[0].get_text()
                finally:
                    doc.close()
                truth = json.loads(Path(meta0["truth_path"]).read_text(encoding="utf-8"))
                self.assertIn(truth["calibration_certificate_number"], text)
                self.assertIn(truth["equipment_serial_number"], text)
                self.assertIn(truth["equipment_tracking_number"], text)

            # Verify Level 3 bad jobsite scan produces flattened image-only PDF + PNG + truth
            meta3 = generate_calibration_document("practice-cal-bad", root / "bad", level="scan-bad")
            doc3 = fitz.open(meta3["pdf_path"])
            try:
                self.assertEqual(doc3[0].get_text().strip(), "")
            finally:
                doc3.close()
            self.assertTrue(Path(meta3["degradation"]["pages"][0]["png_path"]).is_file())


if __name__ == "__main__":
    unittest.main()
