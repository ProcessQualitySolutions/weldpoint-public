"""Unit tests for the seed-derived Brinell Hardness (HT) & Ferrite Test (FT) Report generator."""
import json
from pathlib import Path
import tempfile
import unittest

import fitz

from generators.hardness_ferrite import (
    TEMPLATES,
    generate_and_render,
    generate_hardness_ferrite_document,
    generate_hardness_ferrite_record,
    render_hardness_ferrite_pdf,
    synthesize_hardness_ferrite,
)

SCHEMA_PATH = Path(__file__).resolve().parent / "schemas/hardness_ferrite.schema.json"


class HardnessFerriteGeneratorTests(unittest.TestCase):
    def test_schema_parity_and_determinism(self):
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))["fields"]
        item_keys = set(schema["measurements"][0].keys())

        for tpl in TEMPLATES:
            s1 = synthesize_hardness_ferrite("practice-htft-0001", template=tpl)
            s2 = generate_hardness_ferrite_record("practice-htft-0001", template=tpl)
            self.assertEqual(s1.truth, s2.truth)
            self.assertEqual(set(s1.truth.keys()), set(schema.keys()))
            if tpl == "brinell_ht":
                self.assertGreaterEqual(len(s1.truth["measurements"]), 12)
                self.assertLessEqual(len(s1.truth["measurements"]), 22)
            for row in s1.truth["measurements"]:
                self.assertEqual(set(row.keys()), item_keys)
                self.assertIn(row["pass_fail"], ("Pass", "Fail"))
                if tpl == "brinell_ht":
                    self.assertIsNotNone(row["haz_1_bhn"])
                    self.assertIsNotNone(row["weld_bhn"])
                    self.assertIsNotNone(row["haz_2_bhn"])
                    self.assertIsNone(row["ferrite_value"])
                else:
                    self.assertIsNone(row["haz_1_bhn"])
                    self.assertIsNotNone(row["ferrite_value"])
                    self.assertIn(row["ferrite_unit"], ("FN", "%"))

        with self.assertRaises(ValueError):
            synthesize_hardness_ferrite("")
        with self.assertRaises(ValueError):
            synthesize_hardness_ferrite("practice-htft-bad", template="bad_tpl")

    def test_both_templates_and_degrade_forwarding(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for tpl in TEMPLATES:
                meta = generate_hardness_ferrite_document(
                    f"practice-htft-{tpl}",
                    root / tpl,
                    level="digital-clean",
                    template=tpl,
                )
                truth = json.loads(Path(meta["truth_path"]).read_text(encoding="utf-8"))
                doc = fitz.open(meta["pdf_path"])
                try:
                    self.assertEqual(len(doc), 1)
                    text = doc[0].get_text()
                    if tpl == "brinell_ht":
                        self.assertIn("HAZ 1 (BHN)", text)
                        self.assertIn("Weld (BHN)", text)
                        self.assertIn("HAZ 2 (BHN)", text)
                    else:
                        self.assertIn("FERRITE NUMBER (FT)", text)
                        self.assertIn("READING", text)
                        self.assertIn("WELD", text)
                finally:
                    doc.close()

                self.assertIn(truth["report_number"], text)
                self.assertIn(truth["inspector_name"], text)
                self.assertIn(truth["measurements"][0]["weld_id"], text)
                self.assertIn(truth["measurements"][-1]["weld_id"], text)

            rec = generate_hardness_ferrite_record("practice-htft-direct", template="brinell_ht", num_items=22)
            direct_pdf = render_hardness_ferrite_pdf(rec, root / "direct.pdf")
            self.assertTrue(direct_pdf.is_file())

            meta_bad = generate_and_render(
                "practice-htft-bad",
                root / "bad",
                level="scan-bad",
                add_jpeg_artifacts=True,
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
