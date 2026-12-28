"""Unit tests for the shared 4-level render & scan degradation pipeline."""
import json
from pathlib import Path
import tempfile
import unittest

import fitz
from fpdf import FPDF
import numpy as np
from PIL import Image

from generators.degrade import (
    ArtifactFlags,
    degrade_pdf,
    main as degrade_main,
    parse_level,
    parse_misoriented_scan,
    transform_point,
)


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

    def _assert_fiducials_accurate(
        self,
        meta,
        markers: list[tuple[float, float]],
        max_err_px: float = 2.5,
    ) -> None:
        gray = np.asarray(Image.open(meta.png_path).convert("L"), dtype=np.float32)
        for mx, my in markers:
            px, py = transform_point(mx, my, meta.pdf_pt_to_out_px)
            ix, iy = int(round(px)), int(round(py))
            r = 25
            patch = gray[iy - r : iy + r + 1, ix - r : ix + r + 1]
            # Use local darkest pixels (works even when contrast is heavily compressed)
            thresh = float(patch.min()) + max(18.0, (float(patch.max()) - float(patch.min())) * 0.22)
            ys, xs = np.where(patch <= thresh)
            self.assertGreater(len(xs), 5)
            cx = (ix - r) + float(xs.mean())
            cy = (iy - r) + float(ys.mean())
            err = float(np.hypot(cx - px, cy - py))
            self.assertLess(err, max_err_px, f"Marker error too large: {err:.2f}px")

    def test_granular_scan_artifacts_affine_and_determinism(self):
        markers = [(200.0, 300.0), (410.0, 510.0)]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "fiducials.pdf"
            _make_marker_pdf(src, markers)

            res_a = degrade_pdf(
                src,
                root / "scan_a.pdf",
                seed="practice-gran-scan",
                level=0,
                png_dir=root / "png_a",
                add_scan_artifacts=True,
            )
            res_b = degrade_pdf(
                src,
                root / "scan_b.pdf",
                seed="practice-gran-scan",
                level=0,
                png_dir=root / "png_b",
                add_scan_artifacts=True,
            )
            meta = res_a.pages[0]
            self.assertEqual(res_a.applied_artifacts, ["add_scan_artifacts"])
            self.assertEqual(meta.applied_artifacts, ["add_scan_artifacts"])
            self.assertEqual(meta.pdf_pt_to_out_px, res_b.pages[0].pdf_pt_to_out_px)
            self.assertEqual(Path(meta.png_path).read_bytes(), Path(res_b.pages[0].png_path).read_bytes())
            self.assertTrue(1.2 <= abs(meta.rotation_deg) <= 3.5)
            self.assertEqual(meta.dpi, 200)

            # Even at level=0, enabling any artifact rasterizes the output PDF
            doc = fitz.open(str(root / "scan_a.pdf"))
            try:
                self.assertEqual(doc[0].get_text().strip(), "")
            finally:
                doc.close()

            self._assert_fiducials_accurate(meta, markers)

            # Also stays exact when combined with Level 2 scan-light
            res_l2 = degrade_pdf(
                src,
                root / "scan_l2.pdf",
                seed="practice-gran-scan",
                level=2,
                png_dir=root / "png_l2",
                add_scan_artifacts=True,
            )
            self._assert_fiducials_accurate(res_l2.pages[0], markers)

    def test_granular_decrease_contrast(self):
        markers = [(200.0, 300.0), (410.0, 510.0)]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "contrast.pdf"
            _make_marker_pdf(src, markers)

            clean = degrade_pdf(src, root / "clean.pdf", seed="practice-contrast", level=0, png_dir=root / "clean_png")
            low_a = degrade_pdf(
                src,
                root / "low_a.pdf",
                seed="practice-contrast",
                level=0,
                png_dir=root / "low_a_png",
                decrease_contrast=True,
            )
            low_b = degrade_pdf(
                src,
                root / "low_b.pdf",
                seed="practice-contrast",
                level=0,
                png_dir=root / "low_b_png",
                decrease_contrast=True,
            )

            self.assertEqual(clean.applied_artifacts, [])
            self.assertEqual(low_a.applied_artifacts, ["decrease_contrast"])
            self.assertEqual(low_a.pages[0].applied_artifacts, ["decrease_contrast"])
            self.assertEqual(
                Path(low_a.pages[0].png_path).read_bytes(),
                Path(low_b.pages[0].png_path).read_bytes(),
            )

            clean_gray = np.asarray(Image.open(clean.pages[0].png_path).convert("L"), dtype=np.float32)
            low_gray = np.asarray(Image.open(low_a.pages[0].png_path).convert("L"), dtype=np.float32)

            clean_range = float(clean_gray.max() - clean_gray.min())
            low_range = float(low_gray.max() - low_gray.min())
            self.assertLess(low_range, clean_range - 60.0)
            self.assertTrue(54.0 <= float(low_gray.min()) <= 86.0)
            self.assertLess(float(np.median(low_gray)), 245.0)

    def test_granular_add_noise(self):
        markers = [(200.0, 300.0)]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "noise.pdf"
            _make_marker_pdf(src, markers)

            clean = degrade_pdf(src, root / "clean.pdf", seed="practice-noise", level=0, png_dir=root / "clean_png")
            noisy_a = degrade_pdf(
                src,
                root / "noisy_a.pdf",
                seed="practice-noise",
                level=0,
                png_dir=root / "noisy_a_png",
                add_noise=True,
            )
            noisy_b = degrade_pdf(
                src,
                root / "noisy_b.pdf",
                seed="practice-noise",
                level=0,
                png_dir=root / "noisy_b_png",
                add_noise=True,
            )

            self.assertEqual(noisy_a.applied_artifacts, ["add_noise"])
            self.assertEqual(
                Path(noisy_a.pages[0].png_path).read_bytes(),
                Path(noisy_b.pages[0].png_path).read_bytes(),
            )

            clean_gray = np.asarray(Image.open(clean.pages[0].png_path).convert("L"), dtype=np.float32)
            noisy_gray = np.asarray(Image.open(noisy_a.pages[0].png_path).convert("L"), dtype=np.float32)

            # Inspect blank bottom-right region where clean render is uniform white
            h, w = clean_gray.shape
            clean_roi = clean_gray[int(h * 0.65) :, int(w * 0.55) :]
            noisy_roi = noisy_gray[int(h * 0.65) :, int(w * 0.55) :]
            self.assertLess(float(clean_roi.std()), 0.5)
            self.assertGreater(float(noisy_roi.std()), 4.5)
            self.assertGreater(int((noisy_roi < 120.0).sum()), 10)

    def test_granular_add_jpeg_artifacts(self):
        markers = [(200.0, 300.0), (410.0, 510.0)]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "jpeg.pdf"
            _make_marker_pdf(src, markers)

            clean = degrade_pdf(src, root / "clean.pdf", seed="practice-jpeg", level=0, png_dir=root / "clean_png")
            jpg_a = degrade_pdf(
                src,
                root / "jpg_a.pdf",
                seed="practice-jpeg",
                level=0,
                png_dir=root / "jpg_a_png",
                add_jpeg_artifacts=True,
            )
            jpg_b = degrade_pdf(
                src,
                root / "jpg_b.pdf",
                seed="practice-jpeg",
                level=0,
                png_dir=root / "jpg_b_png",
                add_jpeg_artifacts=True,
            )

            meta = jpg_a.pages[0]
            self.assertEqual(jpg_a.applied_artifacts, ["add_jpeg_artifacts"])
            self.assertIsNotNone(meta.jpeg_quality)
            self.assertTrue(38 <= meta.jpeg_quality <= 52)
            self.assertEqual(
                Path(meta.png_path).read_bytes(),
                Path(jpg_b.pages[0].png_path).read_bytes(),
            )

            clean_arr = np.asarray(Image.open(clean.pages[0].png_path), dtype=np.float32)
            jpg_arr = np.asarray(Image.open(meta.png_path), dtype=np.float32)
            diff = np.abs(clean_arr - jpg_arr)
            self.assertGreater(float(diff.max()), 10.0)
            self.assertGreater(int((diff > 3.0).sum()), 200)

    def test_granular_all_combined_artifact_flags_and_cli(self):
        markers = [(200.0, 300.0), (410.0, 510.0)]
        expected_flags = [
            "add_scan_artifacts",
            "decrease_contrast",
            "add_noise",
            "add_jpeg_artifacts",
        ]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "combo.pdf"
            _make_marker_pdf(src, markers)

            out_cli = root / "cli_out.pdf"
            meta_json = root / "cli_meta.json"
            cli_png = root / "cli_png"
            degrade_main([
                str(src),
                str(out_cli),
                "--seed", "practice-combo-01",
                "--level", "0",
                "--png-dir", str(cli_png),
                "--meta-out", str(meta_json),
                "--add-scan-artifacts",
                "--decrease-contrast",
                "--add-noise",
                "--add-jpeg-artifacts",
            ])

            meta_doc = json.loads(meta_json.read_text(encoding="utf-8"))
            self.assertEqual(meta_doc["applied_artifacts"], expected_flags)
            self.assertEqual(meta_doc["pages"][0]["applied_artifacts"], expected_flags)
            self.assertTrue(1.2 <= abs(meta_doc["pages"][0]["rotation_deg"]) <= 3.5)
            self.assertTrue(38 <= meta_doc["pages"][0]["jpeg_quality"] <= 52)

            # Equivalent ArtifactFlags API call produces byte-identical PNG
            api_res = degrade_pdf(
                src,
                root / "api_out.pdf",
                seed="practice-combo-01",
                level=0,
                png_dir=root / "api_png",
                artifacts=ArtifactFlags(
                    add_scan_artifacts=True,
                    decrease_contrast=True,
                    add_noise=True,
                    add_jpeg_artifacts=True,
                ),
            )
            self.assertEqual(
                Path(meta_doc["pages"][0]["png_path"]).read_bytes(),
                Path(api_res.pages[0].png_path).read_bytes(),
            )
            self._assert_fiducials_accurate(api_res.pages[0], markers)

    def test_empirical_bilevel_fax(self):
        markers = [(200.0, 300.0), (410.0, 510.0)]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "fax.pdf"
            _make_marker_pdf(src, markers)

            res_a = degrade_pdf(src, root / "fax_a.pdf", seed="emp-fax-01", level=0, png_dir=root / "pa", bilevel_fax=True)
            res_b = degrade_pdf(src, root / "fax_b.pdf", seed="emp-fax-01", level=0, png_dir=root / "pb", bilevel_fax=True)

            meta = res_a.pages[0]
            self.assertEqual(res_a.applied_artifacts, ["bilevel_fax"])
            self.assertEqual(meta.applied_artifacts, ["bilevel_fax"])
            self.assertIsNotNone(meta.jpeg_quality)
            self.assertTrue(62 <= meta.jpeg_quality <= 76)
            self.assertEqual(Path(meta.png_path).read_bytes(), Path(res_b.pages[0].png_path).read_bytes())

            # Bimodal near-0 / near-255 pixel distribution (with minor JPEG ringing)
            gray = np.asarray(Image.open(meta.png_path).convert("L"), dtype=np.float32)
            extreme_frac = float(((gray < 40.0) | (gray > 215.0)).mean())
            self.assertGreater(extreme_frac, 0.92)
            self._assert_fiducials_accurate(meta, markers)

    def test_empirical_camera_photo(self):
        markers = [(200.0, 300.0), (410.0, 510.0)]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "cam.pdf"
            _make_marker_pdf(src, markers)

            res_a = degrade_pdf(src, root / "cam_a.pdf", seed="emp-cam-01", level=0, png_dir=root / "pa", camera_photo=True)
            res_b = degrade_pdf(src, root / "cam_b.pdf", seed="emp-cam-01", level=0, png_dir=root / "pb", camera_photo=True)

            meta = res_a.pages[0]
            self.assertEqual(res_a.applied_artifacts, ["camera_photo"])
            self.assertEqual(meta.applied_artifacts, ["camera_photo"])
            self.assertEqual(Path(meta.png_path).read_bytes(), Path(res_b.pages[0].png_path).read_bytes())

            arr = np.asarray(Image.open(meta.png_path), dtype=np.float32)
            h, w = arr.shape[:2]
            # Outer corners show the darker desk/workbench margin while center stays bright paper
            corner_mean = float(arr[:20, :20].mean())
            center_mean = float(arr[h // 2 - 40 : h // 2 + 40, w // 2 - 40 : w // 2 + 40].mean())
            self.assertLess(corner_mean, 150.0)
            self.assertGreater(center_mean, corner_mean + 60.0)

    def test_empirical_qc_annotations(self):
        markers = [(200.0, 300.0)]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "qc.pdf"
            _make_marker_pdf(src, markers)

            clean = degrade_pdf(src, root / "clean.pdf", seed="emp-qc-01", level=0, png_dir=root / "pc")
            res_a = degrade_pdf(src, root / "qc_a.pdf", seed="emp-qc-01", level=0, png_dir=root / "pa", qc_annotations=True)
            res_b = degrade_pdf(src, root / "qc_b.pdf", seed="emp-qc-01", level=0, png_dir=root / "pb", qc_annotations=True)

            self.assertEqual(res_a.applied_artifacts, ["qc_annotations"])
            self.assertEqual(Path(res_a.pages[0].png_path).read_bytes(), Path(res_b.pages[0].png_path).read_bytes())

            clean_arr = np.asarray(Image.open(clean.pages[0].png_path), dtype=np.float32)
            qc_arr = np.asarray(Image.open(res_a.pages[0].png_path), dtype=np.float32)
            diff = np.abs(qc_arr - clean_arr).max(axis=2)
            # Annotations add noticeable colored/inked strokes over the page
            self.assertGreater(int((diff > 30.0).sum()), 2500)
            # Colored ink (blue/red ballpoint, highlighter, or stamp) introduces chroma spread
            chroma = np.abs(qc_arr[:, :, 0] - qc_arr[:, :, 2])
            self.assertGreater(int((chroma > 40.0).sum()), 1000)

    def test_empirical_multi_gen_copy(self):
        markers = [(200.0, 300.0), (410.0, 510.0)]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "copy.pdf"
            _make_marker_pdf(src, markers)

            res_a = degrade_pdf(src, root / "mg_a.pdf", seed="emp-mg-01", level=0, png_dir=root / "pa", multi_gen_copy=True)
            res_b = degrade_pdf(src, root / "mg_b.pdf", seed="emp-mg-01", level=0, png_dir=root / "pb", multi_gen_copy=True)

            meta = res_a.pages[0]
            self.assertEqual(res_a.applied_artifacts, ["multi_gen_copy"])
            self.assertEqual(Path(meta.png_path).read_bytes(), Path(res_b.pages[0].png_path).read_bytes())
            gray = np.asarray(Image.open(meta.png_path).convert("L"), dtype=np.float32)
            # Lifted blacks & compressed contrast span around 110..145
            p1, p99 = float(np.percentile(gray, 0.5)), float(np.percentile(gray, 99.5))
            self.assertGreater(p1, 50.0)
            self.assertLess(p99 - p1, 175.0)
            self._assert_fiducials_accurate(meta, markers, max_err_px=3.5)

    def test_empirical_misoriented_scan_modes_and_validation(self):
        markers = [(200.0, 300.0), (410.0, 510.0)]
        with self.assertRaises(ValueError):
            parse_misoriented_scan("upside_down")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "mis.pdf"
            _make_marker_pdf(src, markers)
            base = degrade_pdf(src, root / "base.pdf", seed="emp-mis-01", level=0, png_dir=root / "pbase")
            bw = base.pages[0].output_width_px
            bh = base.pages[0].output_height_px

            for mode in ("rot90", "rot270", "half_ledger"):
                out_a = root / f"{mode}_a.pdf"
                out_b = root / f"{mode}_b.pdf"
                res_a = degrade_pdf(src, out_a, seed="emp-mis-01", level=0, png_dir=root / f"pa_{mode}", misoriented_scan=mode)
                res_b = degrade_pdf(src, out_b, seed="emp-mis-01", level=0, png_dir=root / f"pb_{mode}", misoriented_scan=mode)

                meta = res_a.pages[0]
                self.assertEqual(res_a.misoriented_scan, mode)
                self.assertEqual(meta.misoriented_scan, mode)
                self.assertEqual(res_a.applied_artifacts, [f"misoriented_scan:{mode}"])
                self.assertEqual(Path(meta.png_path).read_bytes(), Path(res_b.pages[0].png_path).read_bytes())

                doc = fitz.open(str(out_a))
                try:
                    rect = doc[0].rect
                    self.assertGreater(rect.width, rect.height)
                finally:
                    doc.close()

                if mode in ("rot90", "rot270"):
                    self.assertEqual(meta.output_width_px, bh)
                    self.assertEqual(meta.output_height_px, bw)
                    self.assertEqual(meta.rotation_deg, -90.0 if mode == "rot90" else 90.0)
                else:
                    # half_ledger: 17x11 landscape bed with portrait doc on left & blank white right half
                    self.assertGreater(meta.output_width_px, meta.output_height_px)
                    self.assertAlmostEqual(meta.output_width_px / meta.output_height_px, 17.0 / 11.0, delta=0.05)
                    gray = np.asarray(Image.open(meta.png_path).convert("L"), dtype=np.float32)
                    right_half = gray[:, int(meta.output_width_px * 0.56) :]
                    self.assertGreater(float(right_half.mean()), 240.0)

                self._assert_fiducials_accurate(meta, markers)

    def test_empirical_flags_combined_via_cli(self):
        markers = [(200.0, 300.0), (410.0, 510.0)]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "emp_cli.pdf"
            _make_marker_pdf(src, markers)

            out_pdf = root / "emp_out.pdf"
            meta_json = root / "emp_meta.json"
            degrade_main([
                str(src),
                str(out_pdf),
                "--seed", "emp-cli-01",
                "--level", "1",
                "--png-dir", str(root / "png"),
                "--meta-out", str(meta_json),
                "--bilevel-fax",
                "--camera-photo",
                "--qc-annotations",
                "--multi-gen-copy",
                "--misoriented-scan", "rot270",
            ])
            meta_doc = json.loads(meta_json.read_text(encoding="utf-8"))
            self.assertEqual(
                meta_doc["applied_artifacts"],
                ["bilevel_fax", "camera_photo", "qc_annotations", "multi_gen_copy", "misoriented_scan:rot270"],
            )
            self.assertEqual(meta_doc["misoriented_scan"], "rot270")
            self.assertTrue(Path(meta_doc["pages"][0]["png_path"]).is_file())


if __name__ == "__main__":
    unittest.main()
