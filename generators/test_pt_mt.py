"""Unit tests for the seed-derived PT & MT Examination Report generator."""
import json
from pathlib import Path
import tempfile
import unittest

import fitz

from generators.pt_mt import (
    TEMPLATES,
    generate_and_render,
    generate_pt_mt_document,
    generate_pt_mt_record,
    render_pt_mt_pdf,
    synthesize_pt_mt,
)

SCHEMA_PATH = Path(__file__).resolve().parent / "schemas/pt_mt.schema.json"


class PtMtGeneratorTests(unittest.TestCase):
    def test_schema_parity_and_determinism(self):
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))["fields"]
        item_keys = set(schema["welds_inspected"][0].keys())

        for tpl in TEMPLATES:
            s1 = synthesize_pt_mt("practice-ptmt-0001", template=tpl, num_items=5)
            s2 = generate_pt_mt_record("practice-ptmt-0001", template=tpl, num_items=5)
            self.assertEqual(s1.truth, s2.truth)
            self.assertEqual(set(s1.truth.keys()), set(schema.keys()))
            self.assertEqual(len(s1.truth["welds_inspected"]), 5)
            for row in s1.truth["welds_inspected"]:
                self.assertEqual(set(row.keys()), item_keys)
                self.assertIn(row["pass_fail"], ("Pass", "Fail"))

        # Verify method selection on field_sketch_photo
        s_pt = synthesize_pt_mt("practice-ptmt-m1", template="field_sketch_photo", method="PT")
        s_mt = synthesize_pt_mt("practice-ptmt-m1", template="field_sketch_photo", method="MT")
        self.assertEqual(s_pt.truth["nde_method"], "PT")
        self.assertEqual(s_mt.truth["nde_method"], "MT")

        with self.assertRaises(ValueError):
            synthesize_pt_mt("   ")
        with self.assertRaises(ValueError):
            synthesize_pt_mt("practice-ptmt-bad", method="RT")
        with self.assertRaises(ValueError):
            synthesize_pt_mt("practice-ptmt-bad", template="bogus")

    def test_all_three_templates_sketch_and_photo_and_degrade(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for tpl in TEMPLATES:
                meta = generate_pt_mt_document(
                    f"practice-ptmt-{tpl}",
                    root / tpl,
                    level="digital-clean",
                    template=tpl,
                )
                truth = json.loads(Path(meta["truth_path"]).read_text(encoding="utf-8"))
                doc = fitz.open(meta["pdf_path"])
                try:
                    self.assertEqual(len(doc), 1)
                    text = doc[0].get_text()
                    if tpl == "pt_consumables":
                        self.assertEqual(truth["nde_method"], "PT")
                        self.assertIn("Cleaner", text)
                        self.assertIn("Penetrant", text)
                        self.assertIn("Emulsifier", text)
                        self.assertIn("Developer", text)
                    elif tpl == "mt_yoke_matrix":
                        self.assertEqual(truth["nde_method"], "MT")
                        self.assertIn("MAGNETIZATION TECHNIQUE MATRIX", text)
                        self.assertIn("Daily Lift Weight Check:", text)
                        self.assertIn("Gauss Meter S/N:", text)
                    elif tpl == "field_sketch_photo":
                        self.assertIn("SKETCH / PHOTO FRAME", text)
                finally:
                    doc.close()

                self.assertIn(truth["report_number"], text)
                self.assertIn(truth["inspector_name"], text)
                self.assertIn(truth["welds_inspected"][0]["weld_id"], text)

            # Force both sketch and photo visual modes on field_sketch_photo
            seen_modes = set()
            for idx in range(20):
                rec = synthesize_pt_mt(f"practice-ptmt-vis-{idx}", template="field_sketch_photo")
                if rec.field_visual_mode not in seen_modes:
                    seen_modes.add(rec.field_visual_mode)
                    out_p = render_pt_mt_pdf(rec, root / f"vis_{rec.field_visual_mode}.pdf")
                    self.assertTrue(out_p.is_file())
                    doc = fitz.open(str(out_p))
                    try:
                        if rec.field_visual_mode == "photo":
                            self.assertGreaterEqual(len(doc[0].get_images()), 1)
                        else:
                            self.assertIn("PIPE SPOOL ISOMETRIC SKETCH", doc[0].get_text())
                    finally:
                        doc.close()
                if len(seen_modes) == 2:
                    break
            self.assertEqual(seen_modes, {"sketch", "photo"})

            meta_bad = generate_and_render(
                "practice-ptmt-bad",
                root / "bad",
                level="scan-bad",
                add_scan_artifacts=True,
                multi_gen_copy=True,
                misoriented_scan=None,
            )
            doc_bad = fitz.open(meta_bad["pdf_path"])
            try:
                self.assertEqual(doc_bad[0].get_text().strip(), "")
            finally:
                doc_bad.close()
            self.assertTrue(Path(meta_bad["degradation"]["pages"][0]["png_path"]).is_file())


if __name__ == "__main__":
    unittest.main()
