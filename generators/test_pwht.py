"""Unit tests for the seed-derived Post-Weld Heat Treatment (PWHT) generator."""
import json
from pathlib import Path
import tempfile
import unittest

import fitz

from generators.pwht import TEMPLATES, generate_pwht_document, synthesize_pwht

SCHEMA_PATH = Path(__file__).resolve().parent / "schemas/pwht.schema.json"


class PwhtGeneratorTests(unittest.TestCase):
    def test_schema_parity_and_determinism(self):
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))["fields"]
        s1 = synthesize_pwht("practice-pwht-0001")
        s2 = synthesize_pwht("practice-pwht-0001")
        self.assertEqual(s1.truth, s2.truth)
        self.assertEqual(set(s1.truth.keys()), set(schema.keys()))
        self.assertEqual(set(s1.truth["heat_treat_parameters"].keys()), set(schema["heat_treat_parameters"].keys()))
        self.assertEqual(set(s1.truth["personnel"].keys()), set(schema["personnel"].keys()))
        self.assertGreaterEqual(len(s1.truth["heat_treat_parameters"]["temperature_curve"]), 5)
        self.assertEqual(set(s1.truth["equipment"][0].keys()), set(schema["equipment"][0].keys()))

    def test_both_templates_mixed_orientation_and_bad_scan(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for tpl in TEMPLATES:
                meta = generate_pwht_document(f"practice-pwht-{tpl}", root / tpl, level="digital-clean", template=tpl)
                truth = json.loads(Path(meta["truth_path"]).read_text(encoding="utf-8"))
                doc = fitz.open(meta["pdf_path"])
                try:
                    full_text = "\n".join(p.get_text() for p in doc)
                    if tpl == "strip_chart_packet":
                        self.assertEqual(len(doc), 2)
                        # Page 1 landscape chart, Page 2 portrait certificate
                        self.assertGreater(doc[0].rect.width, doc[0].rect.height)
                        self.assertGreater(doc[1].rect.height, doc[1].rect.width)
                finally:
                    doc.close()
                self.assertIn(truth["report_number"], full_text)
                self.assertIn(truth["weld_numbers"][0], full_text)
                self.assertIn(truth["personnel"]["technician_name"], full_text)

            meta_bad = generate_pwht_document("practice-pwht-bad", root / "bad", level="scan-bad", template="strip_chart_packet")
            doc_bad = fitz.open(meta_bad["pdf_path"])
            try:
                self.assertEqual(len(doc_bad), 2)
                self.assertEqual(doc_bad[0].get_text().strip(), "")
            finally:
                doc_bad.close()


if __name__ == "__main__":
    unittest.main()
