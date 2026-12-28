"""Unit tests for the seed-derived HYDRO Pressure Test & VT/VTBS Inspection Report generator."""
import json
from pathlib import Path
import tempfile
import unittest

import fitz

from generators.hydro_vt import (
    TEMPLATES,
    generate_and_render,
    generate_hydro_vt_document,
    generate_hydro_vt_record,
    render_hydro_vt_pdf,
    synthesize_hydro_vt,
)

SCHEMA_PATH = Path(__file__).resolve().parent / "schemas/hydro_vt.schema.json"


class HydroVtGeneratorTests(unittest.TestCase):
    def test_schema_parity_and_determinism(self):
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))["fields"]
        item_keys = set(schema["items_tested"][0].keys())

        for tpl in TEMPLATES:
            s1 = synthesize_hydro_vt("practice-hydrovt-0001", template=tpl, num_items=5)
            s2 = generate_hydro_vt_record("practice-hydrovt-0001", template=tpl, num_items=5)
            self.assertEqual(s1.truth, s2.truth)
            self.assertEqual(set(s1.truth.keys()), set(schema.keys()))
            self.assertEqual(len(s1.truth["items_tested"]), 5)
            for row in s1.truth["items_tested"]:
                self.assertEqual(set(row.keys()), item_keys)
                self.assertIn(row["pass_fail"], ("Pass", "Fail"))

        # Verify qr_digital_landscape supports both HYDRO and VT/VTBS
        for itype in ("HYDRO", "VT", "VTBS"):
            rec = synthesize_hydro_vt("practice-hydrovt-qr", template="qr_digital_landscape", inspection_type=itype)
            self.assertEqual(rec.truth["inspection_type"], itype)

        with self.assertRaises(ValueError):
            synthesize_hydro_vt("")
        with self.assertRaises(ValueError):
            synthesize_hydro_vt("practice-hydrovt-bad", template="bogus")
        with self.assertRaises(ValueError):
            synthesize_hydro_vt("practice-hydrovt-bad", inspection_type="RT")

    def test_all_three_templates_and_degrade_forwarding(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cases = [
                ("hydro_form", "HYDRO"),
                ("vt_inspection", "VTBS"),
                ("qr_digital_landscape", "HYDRO"),
                ("qr_digital_landscape", "VT"),
            ]
            for tpl, itype in cases:
                tag = f"{tpl}_{itype}"
                meta = generate_hydro_vt_document(
                    f"practice-hydrovt-{tag}",
                    root / tag,
                    level="digital-clean",
                    template=tpl,
                    inspection_type=itype,
                )
                truth = json.loads(Path(meta["truth_path"]).read_text(encoding="utf-8"))
                self.assertEqual(truth["inspection_type"], itype)
                doc = fitz.open(meta["pdf_path"])
                try:
                    self.assertEqual(len(doc), 1)
                    text = doc[0].get_text()
                    if tpl == "qr_digital_landscape":
                        self.assertGreater(doc[0].rect.width, doc[0].rect.height)
                        self.assertIn("Signed electronically by", text)
                    elif tpl == "hydro_form":
                        self.assertIn("PRESSURE TEST PARAMETERS", text)
                        self.assertIn("Pressure Gauge #1", text)
                    elif tpl == "vt_inspection":
                        self.assertIn("Lighting Intensity:", text)
                        self.assertIn("BORESCOPE", text)
                finally:
                    doc.close()

                self.assertIn(truth["report_number"], text)
                self.assertIn(truth["inspector_name"], text)
                self.assertIn(truth["items_tested"][0]["item_id"], text)

            rec = generate_hydro_vt_record("practice-hydrovt-direct", template="qr_digital_landscape", inspection_type="HYDRO")
            direct_pdf = render_hydro_vt_pdf(rec, root / "direct.pdf")
            self.assertTrue(direct_pdf.is_file())

            meta_bad = generate_and_render(
                "practice-hydrovt-bad",
                root / "bad",
                level="scan-bad",
                add_noise=True,
                camera_photo=True,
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
