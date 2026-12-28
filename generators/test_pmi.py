"""Unit tests for the seed-derived PMI / XRF Alloy Chemistry Report generator."""
import json
from pathlib import Path
import tempfile
import unittest

import fitz

from generators.pmi import (
    ELEMENTS,
    PRIMARY_GRADES,
    TEMPLATES,
    generate_and_render,
    generate_pmi_document,
    generate_pmi_record,
    render_pmi_pdf,
    synthesize_pmi,
)

SCHEMA_PATH = Path(__file__).resolve().parent / "schemas/pmi.schema.json"


class PmiGeneratorTests(unittest.TestCase):
    def test_schema_parity_and_determinism(self):
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))["fields"]
        item_keys = set(schema["readings"][0].keys())
        chem_keys = set(schema["readings"][0]["chemistry_wt_pct"].keys())
        self.assertEqual(chem_keys, set(ELEMENTS))

        for tpl in TEMPLATES:
            s1 = synthesize_pmi("practice-pmi-0001", template=tpl, alloy_grade="316L")
            s2 = generate_pmi_record("practice-pmi-0001", template=tpl, alloy_grade="316L")
            self.assertEqual(s1.truth, s2.truth)
            self.assertEqual(set(s1.truth.keys()), set(schema.keys()))
            if tpl == "monospace_continuation":
                self.assertGreaterEqual(len(s1.truth["readings"]), 22)
                self.assertLessEqual(len(s1.truth["readings"]), 32)
            for row in s1.truth["readings"]:
                self.assertEqual(set(row.keys()), item_keys)
                self.assertEqual(set(row["chemistry_wt_pct"].keys()), chem_keys)
                self.assertIn(row["pass_fail"], ("Pass", "Fail"))

        # Verify all primary alloy grades synthesize cleanly
        for grade in PRIMARY_GRADES:
            rec = synthesize_pmi(f"practice-pmi-grade-{grade}", template="xrf_grid", alloy_grade=grade)
            self.assertEqual(rec.truth["specified_alloy_grade"], grade)

        with self.assertRaises(ValueError):
            synthesize_pmi("")
        with self.assertRaises(ValueError):
            synthesize_pmi("practice-pmi-bad", template="invalid")
        with self.assertRaises(ValueError):
            synthesize_pmi("practice-pmi-bad", alloy_grade="Unobtainium")

    def test_both_templates_and_degrade_forwarding(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for tpl in TEMPLATES:
                meta = generate_pmi_document(
                    f"practice-pmi-{tpl}",
                    root / tpl,
                    level="digital-clean",
                    template=tpl,
                )
                truth = json.loads(Path(meta["truth_path"]).read_text(encoding="utf-8"))
                doc = fitz.open(meta["pdf_path"])
                try:
                    self.assertEqual(len(doc), 1)
                    text = doc[0].get_text()
                    if tpl == "xrf_grid":
                        self.assertGreater(doc[0].rect.width, doc[0].rect.height)
                        self.assertIn("Cr %", text)
                        self.assertIn("N/A", text)
                    else:
                        self.assertGreater(doc[0].rect.height, doc[0].rect.width)
                        self.assertIn("continued", text)
                        self.assertIn("Predominant Bal", text)
                finally:
                    doc.close()

                self.assertIn(truth["report_number"], text)
                self.assertIn(truth["inspector_name"], text)
                self.assertIn(truth["readings"][0]["pmi_id"], text)
                self.assertIn(truth["readings"][-1]["pmi_id"], text)

            rec = generate_pmi_record("practice-pmi-direct", template="xrf_grid", alloy_grade="Inconel 625")
            direct_pdf = render_pmi_pdf(rec, root / "direct.pdf")
            self.assertTrue(direct_pdf.is_file())

            meta_bad = generate_and_render(
                "practice-pmi-bad",
                root / "bad",
                level="scan-bad",
                decrease_contrast=True,
                bilevel_fax=False,
            )
            doc_bad = fitz.open(meta_bad["pdf_path"])
            try:
                self.assertEqual(doc_bad[0].get_text().strip(), "")
            finally:
                doc_bad.close()
            self.assertTrue(Path(meta_bad["degradation"]["pages"][0]["png_path"]).is_file())


if __name__ == "__main__":
    unittest.main()
