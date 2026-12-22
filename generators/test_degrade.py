"""Unit tests for the shared 4-level render & scan degradation pipeline."""
from pathlib import Path
import tempfile
import unittest

import fitz
from fpdf import FPDF
import numpy as np
from PIL import Image

from generators.degrade import degrade_pdf, parse_level, transform_point


def _make_marker_pdf(path: Path, markers_pt: list[tuple[float, float]]) -> None:
    """Create a 1-page vector PDF with text and black square fiducial markers at exact PDF points."""
    pdf = FPDF(unit="pt", format=(612, 792))
    pdf.set_auto_page_break(False)
    pdf.add_page()
    pdf.set_font("Helvetica", size=14)
    pdf.text(40, 50, "WELDPOINT SYNTHETIC TEST SHEET HEAT-99421")
    pdf.set_fill_color(0, 0, 0)
    for x, y in markers_pt:
        # 8x8 pt solid black square centered at (x, y)
        pdf.rect(x - 4, y - 4, 8, 8, style="F")
    pdf.output(str(path))


class DegradePipelineTests(unittest.TestCase):
    def test_level_parsing(self):
        self.assertEqual(parse_level(0), 0)
        self.assertEqual(parse_level("digital-clean"), 0)
        self.assertEqual(parse_level("raster-clean"), 1)
        self.assertEqual(parse_level("scan-light"), 2)
        self.assertEqual(parse_level("scan-bad"), 3)
        with self.assertRaises(ValueError):
            parse_level("hand-drawn")

    def test_all_four_levels_text_layer_and_determinism(self):
        markers = [(180.0, 260.0), (420.0, 520.0)]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "clean.pdf"
            _make_marker_pdf(src, markers)

            for lvl in (0, 1, 2, 3):
                out_a = root / f"out_a_L{lvl}.pdf"
                out_b = root / f"out_b_L{lvl}.pdf"
                png_a = root / f"png_a_L{lvl}"
                png_b = root / f"png_b_L{lvl}"

                res_a = degrade_pdf(src, out_a, seed="practice-test-001", level=lvl, png_dir=png_a)
                res_b = degrade_pdf(src, out_b, seed="practice-test-001", level=lvl, png_dir=png_b)

                self.assertEqual(res_a.pages[0].pdf_pt_to_out_px, res_b.pages[0].pdf_pt_to_out_px)
                self.assertEqual(res_a.pages[0].rotation_deg, res_b.pages[0].rotation_deg)

                # Byte-identical PNG renders for identical seeds
                img_a = Path(res_a.pages[0].png_path).read_bytes()
                img_b = Path(res_b.pages[0].png_path).read_bytes()
                self.assertEqual(img_a, img_b)

                # Level 0 preserves selectable text; Levels 1-3 are flattened image-only PDFs
                doc = fitz.open(str(out_a))
                try:
                    text = doc[0].get_text().strip()
                finally:
                    doc.close()
                if lvl == 0:
                    self.assertIn("HEAT-99421", text)
                else:
                    self.assertEqual(text, "")

                if lvl == 2:
                    self.assertTrue(0.5 <= abs(res_a.pages[0].rotation_deg) <= 2.0)
                if lvl == 3:
                    self.assertTrue(2.0 <= abs(res_a.pages[0].rotation_deg) <= 5.5)
                    self.assertTrue(110 <= res_a.pages[0].dpi <= 150)

    def test_affine_coordinate_tracking_matches_rendered_pixels(self):
        """Prove gold (x, y) transforms land on the exact rendered fiducial center across Levels 0..3."""
        markers = [(200.0, 300.0), (410.0, 510.0)]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "fiducials.pdf"
            _make_marker_pdf(src, markers)

            for lvl in (0, 1, 2, 3):
                out_pdf = root / f"fid_L{lvl}.pdf"
                png_dir = root / f"fid_png_L{lvl}"
                res = degrade_pdf(src, out_pdf, seed="practice-affine-check", level=lvl, png_dir=png_dir)
                meta = res.pages[0]
                gray = np.asarray(Image.open(meta.png_path).convert("L"), dtype=np.float32)

                for mx, my in markers:
                    px, py = transform_point(mx, my, meta.pdf_pt_to_out_px)
                    ix, iy = int(round(px)), int(round(py))
                    r = 25
                    patch = gray[iy - r : iy + r + 1, ix - r : ix + r + 1]
                    # Darkest cluster inside the local patch should center right on (px, py)
                    thresh = float(patch.min()) + 35.0
                    ys, xs = np.where(patch <= thresh)
                    self.assertGreater(len(xs), 5)
                    cx = (ix - r) + float(xs.mean())
                    cy = (iy - r) + float(ys.mean())
                    err = float(np.hypot(cx - px, cy - py))
                    self.assertLess(err, 2.5, f"Level {lvl} marker error too large: {err:.2f}px")


if __name__ == "__main__":
    unittest.main()
