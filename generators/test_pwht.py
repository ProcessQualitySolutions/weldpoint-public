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

    def test_multi_tc_traces_legend_notes_and_degrade_flags(self):
        spec = synthesize_pwht("practice-pwht-tc-01", template="strip_chart_packet")
        self.assertTrue(4 <= len(spec.tc_channels) <= 8)
        self.assertEqual(spec.tc_channels[0].channel_id, "#10")
        self.assertTrue(any(ch.spike_u is not None for ch in spec.tc_channels))

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            meta = generate_pwht_document(
                "practice-pwht-tc-01",
                root / "clean",
                level="digital-clean",
                template="strip_chart_packet",
            )
            truth = json.loads(Path(meta["truth_path"]).read_text(encoding="utf-8"))
            doc = fitz.open(meta["pdf_path"])
            try:
                p1_text = doc[0].get_text()
                p2_text = doc[1].get_text()
            finally:
                doc.close()

            # Left-margin TC legend and comma-separated multi-weld list in notes box
            self.assertIn("TC CHANNELS", p1_text)
            self.assertIn("#10", p1_text)
            self.assertIn("#13", p1_text)
            comma_welds = ", ".join(truth["weld_numbers"])
            self.assertIn(comma_welds, p1_text)
            self.assertIn(comma_welds, p2_text)

            # Verify forwarding of the 5 empirical degrade flags
            meta_deg = generate_pwht_document(
                "practice-pwht-tc-deg",
                root / "deg",
                level="digital-clean",
                template="heat_treat_cert_with_plot",
                qc_annotations=True,
                multi_gen_copy=True,
                misoriented_scan="rot270",
            )
            applied = meta_deg["degradation"]["applied_artifacts"]
            self.assertIn("qc_annotations", applied)
            self.assertIn("multi_gen_copy", applied)
            self.assertIn("misoriented_scan:rot270", applied)
            doc_deg = fitz.open(meta_deg["pdf_path"])
            try:
                self.assertEqual(doc_deg[0].get_text().strip(), "")
                self.assertGreater(doc_deg[0].rect.width, doc_deg[0].rect.height)
            finally:
                doc_deg.close()


if __name__ == "__main__":
    unittest.main()
