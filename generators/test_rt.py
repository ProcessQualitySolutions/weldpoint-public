"""Unit tests for the seed-derived Radiographic Testing (RT) Report generator."""
import json
from pathlib import Path
import tempfile
import unittest

import fitz

from generators.rt import TEMPLATES, generate_rt_document, synthesize_rt

SCHEMA_PATH = Path(__file__).resolve().parent / "schemas/rt.schema.json"


class RtGeneratorTests(unittest.TestCase):
    def test_schema_parity_and_determinism(self):
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))["fields"]
        item_keys = set(schema["items_inspected"][0].keys())
        s1 = synthesize_rt("practice-rt-0001", template="matrix_sketch_form", num_items=4)
        s2 = synthesize_rt("practice-rt-0001", template="matrix_sketch_form", num_items=4)
        self.assertEqual(s1.truth, s2.truth)
        self.assertEqual(set(s1.truth.keys()), set(schema.keys()))
        self.assertEqual(len(s1.truth["items_inspected"]), 4)
        for row in s1.truth["items_inspected"]:
            self.assertEqual(set(row.keys()), item_keys)
            self.assertIn(row["pass_fail"], ("Pass", "Fail"))

    def test_all_three_templates_and_bad_scan(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for tpl in TEMPLATES:
                meta = generate_rt_document(f"practice-rt-{tpl}", root / tpl, level="digital-clean", template=tpl)
                truth = json.loads(Path(meta["truth_path"]).read_text(encoding="utf-8"))
                doc = fitz.open(meta["pdf_path"])
                try:
                    text = doc[0].get_text()
                    # Verify landscape_digital actually renders landscape!
                    if tpl == "landscape_digital":
                        self.assertGreater(doc[0].rect.width, doc[0].rect.height)
                finally:
                    doc.close()
                self.assertIn(truth["report_number"], text)
                self.assertIn(truth["inspector_name"], text)
                self.assertIn(truth["items_inspected"][0]["item_id"], text)

            meta_bad = generate_rt_document("practice-rt-bad", root / "bad", level="scan-bad")
            doc_bad = fitz.open(meta_bad["pdf_path"])
            try:
                self.assertEqual(doc_bad[0].get_text().strip(), "")
            finally:
                doc_bad.close()
            self.assertTrue(Path(meta_bad["degradation"]["pages"][0]["png_path"]).is_file())


if __name__ == "__main__":
    unittest.main()
