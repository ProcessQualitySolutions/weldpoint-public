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


if __name__ == "__main__":
    unittest.main()
