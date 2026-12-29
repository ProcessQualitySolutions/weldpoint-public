"""Unit tests for the seed-derived ASME Section IX Form QW-484A WPQ generator."""
import json
from pathlib import Path
import tempfile
import unittest

import fitz
import jsonschema

from generators.wpq import (
    TEMPLATES,
    generate_wpq,
    generate_wpq_document,
    render_wpq_pdf,
    synthesize_wpq,
)

SCHEMA_PATH = Path(__file__).resolve().parent / "schemas/wpq.schema.json"


class WpqGeneratorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        jsonschema.Draft202012Validator.check_schema(cls.schema)

    def test_determinism_and_json_schema_validation(self):
        fields_keys = set(self.schema["fields"].keys())
        for idx, tpl in enumerate(TEMPLATES):
            seed = f"practice-wpq-det-{idx:02d}"
            s1 = synthesize_wpq(seed, template=tpl)
            s2 = synthesize_wpq(seed, template=tpl)
            self.assertEqual(s1.truth, s2.truth)
            self.assertEqual(s1.template, tpl)
            self.assertEqual(set(s1.truth.keys()), fields_keys)
            jsonschema.validate(instance=s1.truth, schema=self.schema)

        with self.assertRaises(ValueError):
            synthesize_wpq("")
        with self.assertRaises(ValueError):
            synthesize_wpq("practice-wpq-bad-tpl", template="nonexistent_tpl")

    def test_all_three_templates_render_single_page_and_text_integrity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for tpl in TEMPLATES:
                meta = generate_wpq_document(
                    f"practice-wpq-{tpl}",
                    root / tpl,
                    level="digital-clean",
                    template=tpl,
                )
                truth = json.loads(Path(meta["truth_path"]).read_text(encoding="utf-8"))
                jsonschema.validate(instance=truth, schema=self.schema)
                self.assertEqual(meta["truth"], truth)
                self.assertEqual(len(meta["png_paths"]), 1)
                self.assertTrue(Path(meta["png_paths"][0]).is_file())

                doc = fitz.open(meta["pdf_path"])
                try:
                    self.assertEqual(len(doc), 1)
                    text = doc[0].get_text()
                finally:
                    doc.close()

                self.assertIn(truth["wpq_number"], text)
                self.assertIn(truth["welder"]["full_name"], text)
                self.assertIn(truth["welder"]["stamp_symbol"], text)
                self.assertIn(truth["wps_followed"], text)
                for proc in truth["processes"]:
                    self.assertIn(proc["process"], text)
                    self.assertIn(proc["filler_aws_class"], text)

    def test_single_process_and_dual_process_qualifications(self):
        # Classic dual-process refinery qualification: GTAW root + SMAW fill/cap
        dual_spec = synthesize_wpq(
            "practice-wpq-dual",
            template="contractor_two_process",
            processes=["GTAW", "SMAW"],
            test_type="Both",
        )
        jsonschema.validate(instance=dual_spec.truth, schema=self.schema)
        self.assertEqual(len(dual_spec.truth["processes"]), 2)
        self.assertEqual([p["process"] for p in dual_spec.truth["processes"]], ["GTAW", "SMAW"])
        self.assertEqual(dual_spec.truth["processes"][0]["pass_role"], "Root")
        self.assertEqual(dual_spec.truth["processes"][1]["pass_role"], "Fill & Cap")
        self.assertIsNotNone(dual_spec.truth["examination"]["rt_report_no"])
        self.assertGreaterEqual(len(dual_spec.truth["examination"]["bend_tests"]), 2)

        # Single-process qualifications for all 4 supported processes
        for proc_name in ("GTAW", "SMAW", "FCAW", "GMAW"):
            single_spec = synthesize_wpq(
                f"practice-wpq-single-{proc_name}",
                template="asme_qw484a_classic",
                processes=[proc_name],
                test_type="Guided Bend" if proc_name != "SMAW" else "Radiography (RT)",
            )
            jsonschema.validate(instance=single_spec.truth, schema=self.schema)
            self.assertEqual(len(single_spec.truth["processes"]), 1)
            self.assertEqual(single_spec.truth["processes"][0]["process"], proc_name)
            if proc_name == "SMAW":
                self.assertIsNotNone(single_spec.truth["examination"]["rt_report_no"])
                self.assertEqual(single_spec.truth["examination"]["bend_tests"], [])
            else:
                self.assertIsNone(single_spec.truth["examination"]["rt_report_no"])
                self.assertGreaterEqual(len(single_spec.truth["examination"]["bend_tests"]), 2)

    def test_programmatic_overrides_for_project_pipeline(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            meta = generate_wpq(
                "practice-wpq-override-01",
                root,
                level="digital-clean",
                template="ua_union_card_cert",
                welder_name="Jordan K. Mercer",
                stamp_symbol="JKM-9",
                welder_id="W-009",
                badge_number="UA-99104",
                wps_number="WPS-CS-GT-SM-01 Rev. 3",
                processes="GTAW+SMAW",
                company_name="Apex Synthetic Mechanical Corp.",
                project_name="Demo Hydrocracker Tie-In",
                wpq_number="WPQ-DEMO-009",
                test_date="2025-04-15",
            )
            truth = meta["truth"]
            jsonschema.validate(instance=truth, schema=self.schema)
            self.assertEqual(truth["welder"]["full_name"], "Jordan K. Mercer")
            self.assertEqual(truth["welder"]["stamp_symbol"], "JKM-9")
            self.assertEqual(truth["welder"]["welder_id"], "W-009")
            self.assertEqual(truth["welder"]["badge_number"], "UA-99104")
            self.assertEqual(truth["wps_followed"], "WPS-CS-GT-SM-01 Rev. 3")
            self.assertEqual(truth["company_name"], "Apex Synthetic Mechanical Corp.")
            self.assertEqual(truth["welder"]["employer"], "Apex Synthetic Mechanical Corp.")
            self.assertEqual(truth["project_name"], "Demo Hydrocracker Tie-In")
            self.assertEqual(truth["wpq_number"], "WPQ-DEMO-009")
            self.assertEqual(truth["test_date"], "2025-04-15")
            self.assertEqual(truth["expiration_date"], "2025-10-15")
            self.assertEqual([p["process"] for p in truth["processes"]], ["GTAW", "SMAW"])

            doc = fitz.open(meta["pdf_path"])
            try:
                text = doc[0].get_text()
            finally:
                doc.close()
            self.assertIn("Jordan K. Mercer", text)
            self.assertIn("JKM-9", text)
            self.assertIn("WPS-CS-GT-SM-01 Rev. 3", text)
            self.assertIn("WPQ-DEMO-009", text)

            # Direct PDF render helper check
            direct_pdf = render_wpq_pdf(synthesize_wpq("practice-wpq-direct"), root / "direct.pdf")
            self.assertTrue(direct_pdf.is_file())

    def test_empirical_degradation_flags_and_scan_levels(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            meta = generate_wpq_document(
                "practice-wpq-deg-01",
                root / "deg",
                level="scan-light",
                template="contractor_two_process",
                qc_annotations=True,
                multi_gen_copy=True,
                misoriented_scan="rot90",
            )
            truth = json.loads(Path(meta["truth_path"]).read_text(encoding="utf-8"))
            jsonschema.validate(instance=truth, schema=self.schema)
            applied = meta["degradation"]["applied_artifacts"]
            self.assertIn("qc_annotations", applied)
            self.assertIn("multi_gen_copy", applied)
            self.assertIn("misoriented_scan:rot90", applied)
            self.assertEqual(truth["degradation"]["quality_level"], 2)
            self.assertEqual(truth["degradation"]["quality_level_name"], "scan-light")
            self.assertEqual(truth["degradation"]["applied_artifacts"], applied)

            doc = fitz.open(meta["pdf_path"])
            try:
                self.assertEqual(len(doc), 1)
                self.assertEqual(doc[0].get_text().strip(), "")
                # rot90 flips portrait page into landscape dimensions
                self.assertGreater(doc[0].rect.width, doc[0].rect.height)
            finally:
                doc.close()

            # Check bilevel_fax and camera_photo flags independently
            meta_fax = generate_wpq_document(
                "practice-wpq-fax-01",
                root / "fax",
                level="raster-clean",
                template="asme_qw484a_classic",
                bilevel_fax=True,
            )
            self.assertIn("bilevel_fax", meta_fax["degradation"]["applied_artifacts"])

            meta_cam = generate_wpq_document(
                "practice-wpq-cam-01",
                root / "cam",
                level="raster-clean",
                template="ua_union_card_cert",
                camera_photo=True,
            )
            self.assertIn("camera_photo", meta_cam["degradation"]["applied_artifacts"])


if __name__ == "__main__":
    unittest.main()
