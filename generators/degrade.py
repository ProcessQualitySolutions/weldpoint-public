"""Deterministic 4-level PDF/image render & scan degradation pipeline with exact affine tracking.

Shared across all WeldPoint synthetic generators (SpoolLab isometrics and
MTR / WPS / RT-Report / PWHT QC documents):

- Level 0 (``digital-clean``): Clean text-readable vector PDF (pass-through),
  plus reference PNG render and exact coordinate mapping.
- Level 1 (``raster-clean``): Crisp rasterized pages wrapped as an image-only
  PDF (no selectable text layer).
- Level 2 (``scan-light``): Slightly tilted office scan (±0.5°..2.0°), subtle
  paper tint/grain, minor margin shift, light JPEG compression.
- Level 3 (``scan-bad``): Cheap jobsite scanner simulation — heavier tilt
  (±2.0°..5.5°), vertical scanner streaks, dust/speckle, uneven illumination /
  shadow gradients, low contrast, low DPI (110..150), and heavy JPEG artifacts.

Every degraded page records an exact 2x3 forward affine matrix mapping source
PDF points (top-left origin, y-down) to output image pixels so weld anchors and
bounding boxes stay mathematically exact even on tilted, low-DPI jobsite scans.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, asdict, field
import hashlib
import io
import json
import math
from pathlib import Path
import shutil
from typing import Iterable, Sequence

import fitz  # PyMuPDF
import numpy as np
from PIL import Image, ImageFilter

LEVEL_ALIASES = {
    "0": 0,
    "digital-clean": 0,
    "1": 1,
    "raster-clean": 1,
    "2": 2,
    "scan-light": 2,
    "3": 3,
    "scan-bad": 3,
}

LEVEL_NAMES = {
    0: "digital-clean",
    1: "raster-clean",
    2: "scan-light",
    3: "scan-bad",
}


def parse_level(level: int | str) -> int:
    if isinstance(level, int) and level in LEVEL_NAMES:
        return level
    key = str(level).strip().lower()
    if key in LEVEL_ALIASES:
        return LEVEL_ALIASES[key]
    raise ValueError(f"Unsupported quality level {level!r}; expected 0..3 or {list(LEVEL_NAMES.values())}")


def _seed_uint32(seed: str, page_index: int, level: int) -> int:
    digest = hashlib.sha256(f"{seed}|page={page_index}|level={level}".encode("utf-8")).digest()
    return int.from_bytes(digest[:4], "big")


def _seed_uint32_tag(seed: str, page_index: int, level: int, tag: str) -> int:
    digest = hashlib.sha256(f"{seed}|page={page_index}|level={level}|tag={tag}".encode("utf-8")).digest()
    return int.from_bytes(digest[:4], "big")


@dataclass(frozen=True)
class ArtifactFlags:
    """Granular, independently toggleable visual scan/degradation artifact flags."""

    add_scan_artifacts: bool = False
    decrease_contrast: bool = False
    add_noise: bool = False
    add_jpeg_artifacts: bool = False

    def any_enabled(self) -> bool:
        return (
            self.add_scan_artifacts
            or self.decrease_contrast
            or self.add_noise
            or self.add_jpeg_artifacts
        )

    def active_names(self) -> list[str]:
        names: list[str] = []
        if self.add_scan_artifacts:
            names.append("add_scan_artifacts")
        if self.decrease_contrast:
            names.append("decrease_contrast")
        if self.add_noise:
            names.append("add_noise")
        if self.add_jpeg_artifacts:
            names.append("add_jpeg_artifacts")
        return names


def _matmul3(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return a @ b


def _translate(dx: float, dy: float) -> np.ndarray:
    return np.array([[1.0, 0.0, dx], [0.0, 1.0, dy], [0.0, 0.0, 1.0]], dtype=np.float64)


def _scale(sx: float, sy: float) -> np.ndarray:
    return np.array([[sx, 0.0, 0.0], [0.0, sy, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64)


def _rotate_deg(angle_deg: float) -> np.ndarray:
    rad = math.radians(angle_deg)
    c, s = math.cos(rad), math.sin(rad)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64)


def transform_point(x: float, y: float, matrix_2x3: Sequence[Sequence[float]]) -> tuple[float, float]:
    """Apply a 2x3 forward affine matrix to a 2D point (x, y)."""
    a, b, tx = matrix_2x3[0]
    c, d, ty = matrix_2x3[1]
    return (a * x + b * y + tx, c * x + d * y + ty)


def transform_points(
    points: Iterable[tuple[float, float]],
    matrix_2x3: Sequence[Sequence[float]],
) -> list[tuple[float, float]]:
    """Apply a 2x3 forward affine matrix to a sequence of (x, y) points."""
    return [transform_point(x, y, matrix_2x3) for x, y in points]


@dataclass
class PageDegradeMeta:
    page_index: int
    level: int
    level_name: str
    dpi: int
    source_width_pt: float
    source_height_pt: float
    output_width_px: int
    output_height_px: int
    rotation_deg: float
    shift_x_px: float
    shift_y_px: float
    jpeg_quality: int | None
    # 2x3 forward affine matrix: source PDF points (x_pt, y_pt) -> output pixels (x_px, y_px)
    pdf_pt_to_out_px: list[list[float]]
    # 2x3 forward affine matrix: clean raster pixels -> output degraded pixels
    raster_px_to_out_px: list[list[float]]
    png_path: str | None = None
    applied_artifacts: list[str] = field(default_factory=list)


@dataclass
class DegradeResult:
    seed: str
    level: int
    level_name: str
    input_pdf: str
    output_pdf: str
    pages: list[PageDegradeMeta]
    applied_artifacts: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "seed": self.seed,
            "level": self.level,
            "level_name": self.level_name,
            "input_pdf": self.input_pdf,
            "output_pdf": self.output_pdf,
            "applied_artifacts": list(self.applied_artifacts),
            "pages": [asdict(p) for p in self.pages],
        }


def draw_highlighter_swipe(
    pdf,
    x: float,
    y: float,
    w: float,
    h: float,
    color: str = "yellow",
) -> None:
    """Draw a subtle translucent-looking highlighter band behind text on an FPDF page.

    Call *before* rendering the text on that cell so vector text stays crisp at
    Level 0 while looking like a real QC reviewer's yellow/pink highlighter swipe.
    """
    palette = {
        "yellow": (255, 246, 150),
        "pink": (255, 206, 224),
        "green": (205, 248, 195),
    }
    r, g, b = palette.get(color, palette["yellow"])
    pdf.set_fill_color(r, g, b)
    pdf.rect(x, y, w, h, style="F")


def _draw_three_hole_punches(arr: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """Add subtle realistic 3-hole binder punch shadows along left (portrait) or top (landscape) edge."""
    h, w = arr.shape[:2]
    is_landscape = w > h
    radius = max(7.0, min(h, w) * 0.0125)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)

    if is_landscape:
        centers = [(w * f, max(radius * 1.4, h * 0.025)) for f in (0.16, 0.50, 0.84)]
    else:
        centers = [(max(radius * 1.4, w * 0.025), h * f) for f in (0.16, 0.50, 0.84)]

    for cx, cy in centers:
        cx_j = cx + float(rng.uniform(-3.0, 3.0))
        cy_j = cy + float(rng.uniform(-3.0, 3.0))
        dist = np.hypot(xx - cx_j, yy - cy_j)
        # Soft dark ring + light-gray punch interior
        ring = (dist >= radius * 0.78) & (dist <= radius * 1.15)
        inner = dist < radius * 0.78
        arr[ring] = arr[ring] * 0.76
        arr[inner] = arr[inner] * 0.88 + 20.0
    return arr


def _apply_scan_light(img: Image.Image, rng: np.random.Generator) -> tuple[Image.Image, np.ndarray, float, float, float, int]:
    w, h = img.size
    angle = float(rng.choice([-1.0, 1.0]) * rng.uniform(0.5, 2.0))
    dx = float(rng.uniform(-0.01, 0.01) * w)
    dy = float(rng.uniform(-0.01, 0.01) * h)

    cx, cy = w / 2.0, h / 2.0
    fwd = _matmul3(_translate(cx + dx, cy + dy), _matmul3(_rotate_deg(angle), _translate(-cx, -cy)))
    inv = np.linalg.inv(fwd)
    pil_coeffs = (
        float(inv[0, 0]), float(inv[0, 1]), float(inv[0, 2]),
        float(inv[1, 0]), float(inv[1, 1]), float(inv[1, 2]),
    )
    bg = (int(rng.integers(246, 253)), int(rng.integers(244, 252)), int(rng.integers(239, 249)))
    warped = img.transform((w, h), Image.Transform.AFFINE, pil_coeffs, resample=Image.Resampling.BICUBIC, fillcolor=bg)

    arr = np.asarray(warped, dtype=np.float32)
    # Subtle warm/cool paper tint + fine scanner grain
    tint = np.array([
        rng.uniform(0.97, 1.0),
        rng.uniform(0.96, 1.0),
        rng.uniform(0.94, 0.99),
    ], dtype=np.float32)
    arr = arr * tint
    if rng.random() < 0.35:
        arr = _draw_three_hole_punches(arr, rng)
    noise = rng.normal(0.0, 3.2, size=arr.shape).astype(np.float32)
    arr = np.clip(arr + noise, 0, 255).astype(np.uint8)
    out = Image.fromarray(arr, mode="RGB")

    quality = int(rng.integers(82, 91))
    buf = io.BytesIO()
    out.save(buf, format="JPEG", quality=quality, subsampling=1)
    buf.seek(0)
    compressed = Image.open(buf).convert("RGB")
    return compressed, fwd, angle, dx, dy, quality


def _apply_scan_bad(img: Image.Image, rng: np.random.Generator) -> tuple[Image.Image, np.ndarray, float, float, float, int]:
    w, h = img.size
    angle = float(rng.choice([-1.0, 1.0]) * rng.uniform(2.0, 5.5))
    dx = float(rng.uniform(-0.022, 0.022) * w)
    dy = float(rng.uniform(-0.022, 0.022) * h)

    cx, cy = w / 2.0, h / 2.0
    fwd = _matmul3(_translate(cx + dx, cy + dy), _matmul3(_rotate_deg(angle), _translate(-cx, -cy)))
    inv = np.linalg.inv(fwd)
    pil_coeffs = (
        float(inv[0, 0]), float(inv[0, 1]), float(inv[0, 2]),
        float(inv[1, 0]), float(inv[1, 1]), float(inv[1, 2]),
    )
    bg_val = int(rng.integers(212, 232))
    bg = (bg_val, bg_val - int(rng.integers(0, 5)), bg_val - int(rng.integers(2, 10)))
    warped = img.transform((w, h), Image.Transform.AFFINE, pil_coeffs, resample=Image.Resampling.BILINEAR, fillcolor=bg)

    # Cheap scanner optical softness
    if rng.random() < 0.85:
        warped = warped.filter(ImageFilter.GaussianBlur(radius=float(rng.uniform(0.45, 0.9))))

    arr = np.asarray(warped, dtype=np.float32)

    # Low contrast / washed-out black level & dulled white level
    contrast = float(rng.uniform(0.62, 0.80))
    black_lift = float(rng.uniform(22.0, 46.0))
    arr = arr * contrast + black_lift

    # Uneven illumination / shadow gradient across the sheet
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    xn = xx / max(1.0, float(w - 1)) - 0.5
    yn = yy / max(1.0, float(h - 1)) - 0.5
    gx = float(rng.uniform(-24.0, 24.0))
    gy = float(rng.uniform(-24.0, 24.0))
    vignette = -float(rng.uniform(14.0, 32.0)) * (xn * xn + yn * yn)
    illum = (gx * xn + gy * yn + vignette)[:, :, None]
    arr = arr + illum

    # Vertical jobsite scanner glass streaks (1 to 4 thin vertical lines)
    n_streaks = int(rng.integers(1, 5))
    for _ in range(n_streaks):
        sx = int(rng.integers(max(1, w // 20), max(2, w - w // 20)))
        width_px = int(rng.integers(1, 4))
        delta = float(rng.choice([-1.0, 1.0]) * rng.uniform(14.0, 34.0))
        arr[:, sx:min(w, sx + width_px), :] += delta

    # Optional 3-hole punch shadows & copier edge shadow
    if rng.random() < 0.55:
        arr = _draw_three_hole_punches(arr, rng)
    if rng.random() < 0.5:
        edge_w = max(4, int(w * rng.uniform(0.008, 0.018)))
        if rng.random() < 0.5:
            arr[:, :edge_w, :] *= 0.45
        else:
            arr[:, -edge_w:, :] *= 0.45

    # Sensor noise + dust/speckle
    arr += rng.normal(0.0, float(rng.uniform(7.5, 13.0)), size=arr.shape).astype(np.float32)
    speckle_count = int(max(60, (w * h) * float(rng.uniform(0.00025, 0.0007))))
    ys = rng.integers(0, h, size=speckle_count)
    xs = rng.integers(0, w, size=speckle_count)
    dark_mask = rng.random(speckle_count) < 0.75
    arr[ys[dark_mask], xs[dark_mask], :] = rng.uniform(35.0, 95.0, size=(int(dark_mask.sum()), 1))
    arr[ys[~dark_mask], xs[~dark_mask], :] = rng.uniform(225.0, 250.0, size=(int((~dark_mask).sum()), 1))

    arr = np.clip(arr, 0, 255).astype(np.uint8)
    out = Image.fromarray(arr, mode="RGB")

    # Heavy JPEG compression artifacts
    quality = int(rng.integers(36, 56))
    buf = io.BytesIO()
    out.save(buf, format="JPEG", quality=quality, subsampling=2)
    buf.seek(0)
    compressed = Image.open(buf).convert("RGB")
    return compressed, fwd, angle, dx, dy, quality


def _apply_scan_artifacts(
    img: Image.Image,
    rng: np.random.Generator,
) -> tuple[Image.Image, np.ndarray, float, float, float]:
    """Apply scanner geometry & hardware artifacts (tilt, shift, streaks, illumination, 3-hole punches)."""
    w, h = img.size
    angle = float(rng.choice([-1.0, 1.0]) * rng.uniform(1.2, 3.5))
    dx = float(rng.uniform(-0.012, 0.012) * w)
    dy = float(rng.uniform(-0.012, 0.012) * h)

    cx, cy = w / 2.0, h / 2.0
    fwd = _matmul3(_translate(cx + dx, cy + dy), _matmul3(_rotate_deg(angle), _translate(-cx, -cy)))
    inv = np.linalg.inv(fwd)
    pil_coeffs = (
        float(inv[0, 0]), float(inv[0, 1]), float(inv[0, 2]),
        float(inv[1, 0]), float(inv[1, 1]), float(inv[1, 2]),
    )
    bg = (int(rng.integers(236, 248)), int(rng.integers(234, 246)), int(rng.integers(228, 242)))
    warped = img.transform((w, h), Image.Transform.AFFINE, pil_coeffs, resample=Image.Resampling.BICUBIC, fillcolor=bg)

    arr = np.asarray(warped, dtype=np.float32)

    # Uneven illumination / shadow gradient across the sheet
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    xn = xx / max(1.0, float(w - 1)) - 0.5
    yn = yy / max(1.0, float(h - 1)) - 0.5
    gx = float(rng.uniform(-18.0, 18.0))
    gy = float(rng.uniform(-18.0, 18.0))
    vignette = -float(rng.uniform(10.0, 22.0)) * (xn * xn + yn * yn)
    arr = arr + (gx * xn + gy * yn + vignette)[:, :, None]

    # Vertical copier/scanner glass streaks (2 to 4 thin vertical lines)
    n_streaks = int(rng.integers(2, 5))
    for _ in range(n_streaks):
        sx = int(rng.integers(max(1, w // 20), max(2, w - w // 20)))
        width_px = int(rng.integers(1, 3))
        delta = float(rng.choice([-1.0, 1.0]) * rng.uniform(12.0, 28.0))
        arr[:, sx:min(w, sx + width_px), :] += delta

    # 3-hole punch shadows + subtle copier edge shadow
    arr = _draw_three_hole_punches(arr, rng)
    edge_w = max(4, int(w * rng.uniform(0.006, 0.014)))
    if rng.random() < 0.5:
        arr[:, :edge_w, :] *= 0.55
    else:
        arr[:, -edge_w:, :] *= 0.55

    out = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="RGB")
    return out, fwd, angle, dx, dy


def _apply_decrease_contrast(img: Image.Image, rng: np.random.Generator) -> Image.Image:
    """Lift blacks (~55-85 gray) and compress dynamic range for a washed-out photocopy look."""
    arr = np.asarray(img, dtype=np.float32)
    black_lift = float(rng.uniform(55.0, 85.0))
    white_cap = float(rng.uniform(226.0, 242.0))
    scale = (white_cap - black_lift) / 255.0
    arr = arr * scale + black_lift
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="RGB")


def _apply_noise(img: Image.Image, rng: np.random.Generator) -> Image.Image:
    """Add realistic paper grain plus salt-and-pepper dust/speckle noise."""
    arr = np.asarray(img, dtype=np.float32)
    h, w = arr.shape[:2]
    luma_grain = rng.normal(0.0, float(rng.uniform(5.5, 9.5)), size=(h, w, 1)).astype(np.float32)
    chroma_grain = rng.normal(0.0, float(rng.uniform(2.0, 4.0)), size=arr.shape).astype(np.float32)
    arr = arr + luma_grain + chroma_grain

    speckle_count = int(max(120, (w * h) * float(rng.uniform(0.0004, 0.0010))))
    ys = rng.integers(0, h, size=speckle_count)
    xs = rng.integers(0, w, size=speckle_count)
    dark_mask = rng.random(speckle_count) < 0.72
    arr[ys[dark_mask], xs[dark_mask], :] = rng.uniform(25.0, 90.0, size=(int(dark_mask.sum()), 1))
    arr[ys[~dark_mask], xs[~dark_mask], :] = rng.uniform(225.0, 255.0, size=(int((~dark_mask).sum()), 1))
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="RGB")


def _apply_jpeg_artifacts(img: Image.Image, rng: np.random.Generator) -> tuple[Image.Image, int]:
    """Re-encode through heavy low-quality 4:2:0 JPEG compression (quality 38-52)."""
    quality = int(rng.integers(38, 53))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality, subsampling=2)
    buf.seek(0)
    compressed = Image.open(buf).convert("RGB")
    return compressed, quality


def _render_page_rgb(page: fitz.Page, dpi: int) -> tuple[Image.Image, float, float]:
    zoom = dpi / 72.0
    pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
    img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    sx = pix.width / float(page.rect.width)
    sy = pix.height / float(page.rect.height)
    return img, sx, sy


def degrade_pdf(
    input_pdf: Path | str,
    output_pdf: Path | str,
    *,
    seed: str,
    level: int | str,
    png_dir: Path | str | None = None,
    dpi_override: int | None = None,
    add_scan_artifacts: bool = False,
    decrease_contrast: bool = False,
    add_noise: bool = False,
    add_jpeg_artifacts: bool = False,
    artifacts: ArtifactFlags | None = None,
) -> DegradeResult:
    """Apply deterministic quality level 0..3 and optional granular artifacts to a PDF."""
    lvl = parse_level(level)
    level_name = LEVEL_NAMES[lvl]
    flags = ArtifactFlags(
        add_scan_artifacts=bool(add_scan_artifacts or (artifacts.add_scan_artifacts if artifacts else False)),
        decrease_contrast=bool(decrease_contrast or (artifacts.decrease_contrast if artifacts else False)),
        add_noise=bool(add_noise or (artifacts.add_noise if artifacts else False)),
        add_jpeg_artifacts=bool(add_jpeg_artifacts or (artifacts.add_jpeg_artifacts if artifacts else False)),
    )
    active_artifacts = flags.active_names()
    rasterize_output = (lvl > 0) or flags.any_enabled()

    in_path = Path(input_pdf)
    out_path = Path(output_pdf)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    png_out = Path(png_dir) if png_dir is not None else None
    if png_out is not None:
        png_out.mkdir(parents=True, exist_ok=True)

    src_doc = fitz.open(str(in_path))
    pages_meta: list[PageDegradeMeta] = []
    out_doc = fitz.open() if rasterize_output else None

    try:
        for i, page in enumerate(src_doc):
            rng = np.random.default_rng(_seed_uint32(seed, i, lvl))
            if dpi_override is not None:
                dpi = int(dpi_override)
            elif lvl in (0, 1):
                dpi = 200
            elif lvl == 2:
                dpi = int(rng.choice([180, 200]))
            else:
                dpi = int(rng.integers(110, 151))

            img, sx, sy = _render_page_rgb(page, dpi)
            base_scale = _scale(sx, sy)

            if lvl in (0, 1):
                fwd_raster = np.eye(3, dtype=np.float64)
                angle, dx, dy, quality = 0.0, 0.0, 0.0, None
                final_img = img
            elif lvl == 2:
                final_img, fwd_raster, angle, dx, dy, quality = _apply_scan_light(img, rng)
            else:
                final_img, fwd_raster, angle, dx, dy, quality = _apply_scan_bad(img, rng)

            # Independently toggleable granular visual artifacts (100% no-op when all False)
            if flags.add_scan_artifacts:
                scan_rng = np.random.default_rng(_seed_uint32_tag(seed, i, lvl, "scan_artifacts"))
                final_img, fwd_extra, extra_angle, extra_dx, extra_dy = _apply_scan_artifacts(final_img, scan_rng)
                fwd_raster = _matmul3(fwd_extra, fwd_raster)
                angle += extra_angle
                dx += extra_dx
                dy += extra_dy

            if flags.decrease_contrast:
                contrast_rng = np.random.default_rng(_seed_uint32_tag(seed, i, lvl, "decrease_contrast"))
                final_img = _apply_decrease_contrast(final_img, contrast_rng)

            if flags.add_noise:
                noise_rng = np.random.default_rng(_seed_uint32_tag(seed, i, lvl, "add_noise"))
                final_img = _apply_noise(final_img, noise_rng)

            if flags.add_jpeg_artifacts:
                jpeg_rng = np.random.default_rng(_seed_uint32_tag(seed, i, lvl, "add_jpeg_artifacts"))
                final_img, quality = _apply_jpeg_artifacts(final_img, jpeg_rng)

            pdf_to_px = _matmul3(fwd_raster, base_scale)
            png_saved: str | None = None
            if png_out is not None:
                p_file = png_out / f"{in_path.stem}_p{i + 1:02d}_{level_name}.png"
                final_img.save(p_file, format="PNG")
                png_saved = str(p_file)

            if out_doc is not None:
                # Wrap degraded raster into an image-only PDF matching original page size (points).
                img_buf = io.BytesIO()
                if quality is not None:
                    if flags.add_jpeg_artifacts:
                        final_img.save(img_buf, format="JPEG", quality=quality, subsampling=2)
                    else:
                        final_img.save(img_buf, format="JPEG", quality=quality)
                else:
                    final_img.save(img_buf, format="PNG")
                pdf_page = out_doc.new_page(width=page.rect.width, height=page.rect.height)
                pdf_page.insert_image(pdf_page.rect, stream=img_buf.getvalue())

            pages_meta.append(
                PageDegradeMeta(
                    page_index=i,
                    level=lvl,
                    level_name=level_name,
                    dpi=dpi,
                    source_width_pt=float(page.rect.width),
                    source_height_pt=float(page.rect.height),
                    output_width_px=final_img.width,
                    output_height_px=final_img.height,
                    rotation_deg=round(angle, 4),
                    shift_x_px=round(dx, 4),
                    shift_y_px=round(dy, 4),
                    jpeg_quality=quality,
                    pdf_pt_to_out_px=[[float(v) for v in row] for row in pdf_to_px[:2]],
                    raster_px_to_out_px=[[float(v) for v in row] for row in fwd_raster[:2]],
                    png_path=png_saved,
                    applied_artifacts=list(active_artifacts),
                )
            )

        if not rasterize_output:
            if in_path.resolve() != out_path.resolve():
                shutil.copyfile(in_path, out_path)
        else:
            assert out_doc is not None
            out_doc.save(str(out_path), deflate=True)
    finally:
        src_doc.close()
        if out_doc is not None:
            out_doc.close()

    return DegradeResult(
        seed=seed,
        level=lvl,
        level_name=level_name,
        input_pdf=str(in_path),
        output_pdf=str(out_path),
        pages=pages_meta,
        applied_artifacts=list(active_artifacts),
    )


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input_pdf", type=Path)
    p.add_argument("output_pdf", type=Path)
    p.add_argument("--seed", required=True, help="Deterministic seed (e.g. practice-mtr-0001)")
    p.add_argument("--level", required=True, help="Quality level: 0/digital-clean, 1/raster-clean, 2/scan-light, 3/scan-bad")
    p.add_argument("--png-dir", type=Path, default=None, help="Optional directory to save per-page PNG renders")
    p.add_argument("--meta-out", type=Path, default=None, help="Optional path to write JSON affine/degradation metadata")
    p.add_argument("--dpi", type=int, default=None, help="Optional explicit DPI override")
    p.add_argument("--add-scan-artifacts", action="store_true", help="Add scanner tilt, margin shift, copier streaks, uneven illumination, and 3-hole punch shadows")
    p.add_argument("--decrease-contrast", action="store_true", help="Lift blacks and compress dynamic range (washed-out photocopy look)")
    p.add_argument("--add-noise", action="store_true", help="Add paper grain and salt-and-pepper dust/speckle noise")
    p.add_argument("--add-jpeg-artifacts", action="store_true", help="Re-encode through heavy low-quality 4:2:0 JPEG compression")
    return p


def main(argv: list[str] | None = None) -> None:
    args = build_arg_parser().parse_args(argv)
    res = degrade_pdf(
        args.input_pdf,
        args.output_pdf,
        seed=args.seed,
        level=args.level,
        png_dir=args.png_dir,
        dpi_override=args.dpi,
        add_scan_artifacts=args.add_scan_artifacts,
        decrease_contrast=args.decrease_contrast,
        add_noise=args.add_noise,
        add_jpeg_artifacts=args.add_jpeg_artifacts,
    )
    if args.meta_out is not None:
        args.meta_out.parent.mkdir(parents=True, exist_ok=True)
        args.meta_out.write_text(json.dumps(res.to_dict(), indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
