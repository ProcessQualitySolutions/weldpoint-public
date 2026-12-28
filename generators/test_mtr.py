"""Unit tests for the seed-derived Mill Test Report (MTR) generator."""
import json
from pathlib import Path
import tempfile
import unittest

import fitz

from generators.mtr import TEMPLATES, generate_mtr_document, synthesize_mtr

SCHEMA_PATH = Path(__file__).resolve().parent / "schemas/mtr.schema.json"


class MtrGeneratorTests(unittest.TestCase):
    def test_schema_parity_and_determinism(self):
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))["fields"]
        item_keys = set(schema["tested_items"][0].keys())
        s1 = synthesize_mtr("practice-mtr-0001", template="compact_forged", num_items=2)
        s2 = synthesize_mtr("practice-mtr-0001", template="compact_forged", num_items=2)
        self.assertEqual(s1.truth, s2.truth)
        self.assertEqual(set(s1.truth.keys()), set(schema.keys()))
        self.assertIsInstance(s1.truth["is_certified"], bool)
        self.assertEqual(len(s1.truth["tested_items"]), 2)
        for row in s1.truth["tested_items"]:
            self.assertEqual(set(row.keys()), item_keys)

    def test_all_four_templates_and_bad_scan(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for tpl in TEMPLATES:
                meta = generate_mtr_document(f"practice-mtr-{tpl}", root / tpl, level="digital-clean", template=tpl)
                truth = json.loads(Path(meta["truth_path"]).read_text(encoding="utf-8"))
                doc = fitz.open(meta["pdf_path"])
                try:
                    text = doc[0].get_text()
                finally:
                    doc.close()
                self.assertIn(truth["tested_items"][0]["heat_number"], text)
                self.assertIn(truth["country_of_origin"].upper(), text.upper())
                self.assertIn(truth["inspector_name"].upper(), text.upper())

            meta_bad = generate_mtr_document("practice-mtr-bad", root / "bad", level="scan-bad")
            doc_bad = fitz.open(meta_bad["pdf_path"])
            try:
                self.assertEqual(doc_bad[0].get_text().strip(), "")
            finally:
                doc_bad.close()
            self.assertTrue(Path(meta_bad["degradation"]["pages"][0]["png_path"]).is_file())

    def test_en10204_intl_template_and_empirical_degrade_flags(self):
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))["fields"]
        item_keys = set(schema["tested_items"][0].keys())
        self.assertIn("en10204_intl", TEMPLATES)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            meta = generate_mtr_document(
                "practice-mtr-en10204-01",
                root / "intl",
                level="digital-clean",
                template="en10204_intl",
                num_items=2,
            )
            truth = json.loads(Path(meta["truth_path"]).read_text(encoding="utf-8"))
            self.assertEqual(set(truth.keys()), set(schema.keys()))
            self.assertEqual(len(truth["tested_items"]), 2)
            for row in truth["tested_items"]:
                self.assertEqual(set(row.keys()), item_keys)

            doc = fitz.open(meta["pdf_path"])
            try:
                text = doc[0].get_text()
            finally:
                doc.close()

            self.assertIn("EN 10204 3.1", text)
            self.assertIn("MIN", text)
            self.assertIn("MAX", text)
            self.assertIn("RESULT", text)
            self.assertIn("-46 C", text)
            self.assertIn("PED 2014/68/EU", text)
            self.assertIn("NACE MR0175", text)
            self.assertIn("PREN", text)
            for row in truth["tested_items"]:
                self.assertIn(row["heat_number"], text)

            # Verify forwarding of the 5 empirical degrade flags
            meta_deg = generate_mtr_document(
                "practice-mtr-en10204-deg",
                root / "deg",
                level="digital-clean",
                template="en10204_intl",
                bilevel_fax=True,
                qc_annotations=True,
                misoriented_scan="rot90",
            )
            applied = meta_deg["degradation"]["applied_artifacts"]
            self.assertIn("bilevel_fax", applied)
            self.assertIn("qc_annotations", applied)
            self.assertIn("misoriented_scan:rot90", applied)
            doc_deg = fitz.open(meta_deg["pdf_path"])
            try:
                self.assertEqual(doc_deg[0].get_text().strip(), "")
                self.assertGreater(doc_deg[0].rect.width, doc_deg[0].rect.height)
            finally:
                doc_deg.close()


if __name__ == "__main__":
    unittest.main()
