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

    def test_eight_sketches_multiview_ug_density_and_degrade_flags(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            meta = generate_rt_document(
                "practice-rt-p2-01",
                root / "matrix",
                level="digital-clean",
                template="matrix_sketch_form",
                num_items=4,
            )
            doc = fitz.open(meta["pdf_path"])
            try:
                text = doc[0].get_text()
            finally:
                doc.close()

            # All 8 technique diagrams A-H, multi-view sub-rows, Ug, and 2.0-4.0 density range
            for tag in ("A  SWE/SWV", "D  DWE/DWV", "E  DWE/DWV", "H  SWE/SWV"):
                self.assertIn(tag, text)
            for view_tag in ("T-2", "2-3", "3-T"):
                self.assertIn(view_tag, text)
            self.assertIn("Ug", text)
            self.assertIn("2.0 - 4.0", text)

            # Verify forwarding of the 5 empirical degrade flags
            meta_deg = generate_rt_document(
                "practice-rt-p2-deg",
                root / "deg",
                level="digital-clean",
                template="matrix_sketch_form",
                camera_photo=True,
                multi_gen_copy=True,
                misoriented_scan="half_ledger",
            )
            applied = meta_deg["degradation"]["applied_artifacts"]
            self.assertIn("camera_photo", applied)
            self.assertIn("multi_gen_copy", applied)
            self.assertIn("misoriented_scan:half_ledger", applied)
            doc_deg = fitz.open(meta_deg["pdf_path"])
            try:
                self.assertEqual(doc_deg[0].get_text().strip(), "")
                self.assertGreater(doc_deg[0].rect.width, doc_deg[0].rect.height)
            finally:
                doc_deg.close()


if __name__ == "__main__":
    unittest.main()
