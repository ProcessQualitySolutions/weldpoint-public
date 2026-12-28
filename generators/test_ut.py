"""Unit tests for the seed-derived Ultrasonic Testing (UT / UTT / PAUT) Report generator."""
import json
from pathlib import Path
import tempfile
import unittest

import fitz

from generators.ut import (
    TEMPLATES,
    generate_and_render,
    generate_ut_document,
    generate_ut_record,
    render_ut_pdf,
    synthesize_ut,
)

SCHEMA_PATH = Path(__file__).resolve().parent / "schemas/ut.schema.json"


class UtGeneratorTests(unittest.TestCase):
    def test_schema_parity_and_determinism(self):
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))["fields"]
        item_keys = set(schema["readings_or_indications"][0].keys())

        for tpl in TEMPLATES:
            s1 = synthesize_ut("practice-ut-0001", template=tpl, num_items=5)
            s2 = generate_ut_record("practice-ut-0001", template=tpl, num_items=5)
            self.assertEqual(s1.truth, s2.truth)
            self.assertEqual(set(s1.truth.keys()), set(schema.keys()))
            self.assertEqual(len(s1.truth["readings_or_indications"]), 5)
            for row in s1.truth["readings_or_indications"]:
                self.assertEqual(set(row.keys()), item_keys)
                self.assertIn(row["pass_fail"], ("Pass", "Fail"))

        with self.assertRaises(ValueError):
            synthesize_ut("")
        with self.assertRaises(ValueError):
            synthesize_ut("practice-ut-bad-tpl", template="unknown_tpl")

    def test_all_three_templates_and_degrade_forwarding(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for tpl in TEMPLATES:
                meta = generate_ut_document(
                    f"practice-ut-{tpl}",
                    root / tpl,
                    level="digital-clean",
                    template=tpl,
                )
                truth = json.loads(Path(meta["truth_path"]).read_text(encoding="utf-8"))
                doc = fitz.open(meta["pdf_path"])
                try:
                    self.assertEqual(len(doc), 1)
                    text = doc[0].get_text()
                    if tpl == "paut_landscape":
                        self.assertGreater(doc[0].rect.width, doc[0].rect.height)
                        self.assertIn("INDICATION DETAILS", text)
                        self.assertIn("LINE NUMBER:", text)
                    elif tpl == "utt_cml":
                        self.assertIn("Survey Mode:", text)
                        self.assertIn("T (12)", text)
                        self.assertIn("B (6)", text)
                    elif tpl == "uts_shear_dac":
                        self.assertIn("DISTANCE AMPLITUDE CORRECTION (DAC)", text)
                        self.assertIn("% DAC", text)
                finally:
                    doc.close()

                self.assertIn(truth["report_number"], text)
                self.assertIn(truth["inspector_name"], text)
                self.assertIn(truth["readings_or_indications"][0]["item_id"], text)

            # Direct render_ut_pdf + generate_and_render with scan-bad & future degrade kwargs
            rec = generate_ut_record("practice-ut-direct", template="uts_shear_dac")
            direct_pdf = render_ut_pdf(rec, root / "direct.pdf")
            self.assertTrue(direct_pdf.is_file())

            meta_bad = generate_and_render(
                "practice-ut-bad",
                root / "bad",
                level="scan-bad",
                add_noise=True,
                bilevel_fax=False,
                camera_photo=False,
                qc_annotations=False,
            )
            doc_bad = fitz.open(meta_bad["pdf_path"])
            try:
                self.assertEqual(doc_bad[0].get_text().strip(), "")
            finally:
                doc_bad.close()
            self.assertTrue(Path(meta_bad["degradation"]["pages"][0]["png_path"]).is_file())


if __name__ == "__main__":
    unittest.main()
