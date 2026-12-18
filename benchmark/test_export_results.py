import copy
from decimal import Decimal
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from export_results import export, read

ROOT = Path(__file__).resolve().parent
EXAMPLE = ROOT / "examples/illustrative-runs.json"


class PublishTests(unittest.TestCase):
    def setUp(self):
        self.doc = read(EXAMPLE)

    def real(self):
        d = copy.deepcopy(self.doc)
        d["status"] = "reviewed"
        return d

    def test_illustrative_opt_in(self):
        with self.assertRaises(ValueError):
            export(self.doc)
        d = export(self.doc, True)
        self.assertEqual(d["status"], "illustrative")
        self.assertIn("Mock", d["label"])

    def test_normalized_actual_zeros_and_unknown(self):
        rows = export(self.real())["charts"]
        self.assertEqual(rows[0]["billed_usd_per_1000"], 86.4)
        self.assertEqual(rows[1]["billed_usd"], 0)
        self.assertEqual(rows[1]["billed_usd_per_1000"], 0)
        self.assertIsNone(rows[2]["billed_usd"])
        self.assertIsNone(rows[2]["billed_usd_per_1000"])
        self.assertIsNone(rows[2]["full_record_f1"])

    def test_preserves_subcent_totals(self):
        d = self.real()
        d["runs"][0]["billed_usd"] = Decimal("0.0001")
        row = export(d)["charts"][0]
        self.assertEqual(row["billed_usd"], 0.0001)
        self.assertEqual(row["billed_usd_per_1000"], 0.0004)

    def test_private_data_and_unknown_keys_rejected(self):
        for field in ("gold", "answer_key", "raw_logs", "drawings", "images", "api_key"):
            for nested in (False, True):
                d = self.real()
                (d["runs"][0] if nested else d)[field] = "private"
                with self.assertRaises(ValueError):
                    export(d)

    def test_bad_inputs(self):
        for k,v in (("billed_usd", "-1"), ("billed_usd", -1), ("attempted_drawings", 0),
                    ("attempted_drawings", True), ("full_record_f1", 1.1), ("color", "<svg"),
                    ("name", "bad\nname")):
            d = self.real()
            d["runs"][0][k] = v
            with self.assertRaises(ValueError):
                export(d)

    def test_duplicate_names_and_json_keys(self):
        d = self.real()
        d["runs"].append(d["runs"][0])
        with self.assertRaises(ValueError):
            export(d)
        with tempfile.TemporaryDirectory() as temp:
            bad = Path(temp) / "bad.json"
            bad.write_text('{"status":"reviewed","status":"illustrative"}')
            with self.assertRaises(ValueError):
                read(bad)

    def test_cli_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "result.json"
            args = [sys.executable,str(ROOT/"export_results.py"),str(EXAMPLE),str(target)]
            self.assertNotEqual(subprocess.run(args,capture_output=True).returncode,0)
            self.assertFalse(target.exists())
            subprocess.run(args+["--allow-illustrative"],check=True)
            output=target.read_text()
            self.assertEqual(json.loads(output)["status"], "illustrative")
            self.assertNotEqual(subprocess.run(args+["--allow-illustrative"],capture_output=True).returncode,0)
            self.assertEqual(target.read_text(),output)

