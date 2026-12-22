"""Unit tests for the seed-derived Welding Procedure Specification (WPS) generator."""
import json
from pathlib import Path
import tempfile
import unittest

import fitz

from generators.wps import TEMPLATES, generate_wps_document, synthesize_wps

SCHEMA_PATH = Path(__file__).resolve().parent / "schemas/wps.schema.json"


class WpsGeneratorTests(unittest.TestCase):
    def test_schema_parity_and_determinism(self):
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))["fields"]
        s1 = synthesize_wps("practice-wps-0001")
        s2 = synthesize_wps("practice-wps-0001")
        self.assertEqual(s1.truth, s2.truth)
        self.assertEqual(set(s1.truth.keys()), set(schema.keys()))
        for nested in ("joint_limits", "dimensional_limits", "electrode_groupings", "preheat_and_interpass_temperatures"):
            self.assertEqual(set(s1.truth[nested].keys()), set(schema[nested].keys()))

    def test_both_templates_multipage_and_bad_scan(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for tpl in TEMPLATES:
                meta = generate_wps_document(f"practice-wps-{tpl}", root / tpl, level="digital-clean", template=tpl)
                truth = json.loads(Path(meta["truth_path"]).read_text(encoding="utf-8"))
                doc = fitz.open(meta["pdf_path"])
                try:
                    full_text = "\n".join(p.get_text() for p in doc)
                    if tpl == "asme_ix_prowrite":
                        self.assertEqual(len(doc), 2)
                finally:
                    doc.close()
                self.assertIn(truth["procedure_name"], full_text)
                self.assertIn(truth["welding_process"], full_text)
                self.assertIn(truth["joint_limits"]["gap_range"], full_text)

            meta_bad = generate_wps_document("practice-wps-bad", root / "bad", level="scan-bad", template="asme_ix_prowrite")
            doc_bad = fitz.open(meta_bad["pdf_path"])
            try:
                self.assertEqual(len(doc_bad), 2)
                self.assertEqual(doc_bad[0].get_text().strip(), "")
            finally:
                doc_bad.close()


if __name__ == "__main__":
    unittest.main()
