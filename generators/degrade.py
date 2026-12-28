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
from PIL import Image, ImageDraw, ImageFilter, ImageFont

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

MISORIENTED_SCAN_MODES = ("rot90", "rot270", "half_ledger")


def parse_misoriented_scan(mode: str | None) -> str | None:
    if mode is None:
        return None
    key = str(mode).strip().lower()
    if not key or key == "none":
        return None
    if key in MISORIENTED_SCAN_MODES:
        return key
    raise ValueError(
        f"Unsupported misoriented_scan mode {mode!r}; expected None or one of {MISORIENTED_SCAN_MODES}"
    )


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
    bilevel_fax: bool = False
    camera_photo: bool = False
    qc_annotations: bool = False
    multi_gen_copy: bool = False
    misoriented_scan: str | None = None

    def any_enabled(self) -> bool:
        return (
            self.add_scan_artifacts
            or self.decrease_contrast
            or self.add_noise
            or self.add_jpeg_artifacts
            or self.bilevel_fax
            or self.camera_photo
            or self.qc_annotations
            or self.multi_gen_copy
            or (self.misoriented_scan is not None)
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
        if self.bilevel_fax:
            names.append("bilevel_fax")
        if self.camera_photo:
            names.append("camera_photo")
        if self.qc_annotations:
            names.append("qc_annotations")
        if self.multi_gen_copy:
            names.append("multi_gen_copy")
        if self.misoriented_scan is not None:
            names.append(f"misoriented_scan:{self.misoriented_scan}")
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
    misoriented_scan: str | None = None


@dataclass
class DegradeResult:
    seed: str
    level: int
    level_name: str
    input_pdf: str
    output_pdf: str
    pages: list[PageDegradeMeta]
    applied_artifacts: list[str] = field(default_factory=list)
    misoriented_scan: str | None = None

    def to_dict(self) -> dict:
        return {
            "seed": self.seed,
            "level": self.level,
            "level_name": self.level_name,
            "input_pdf": self.input_pdf,
            "output_pdf": self.output_pdf,
            "applied_artifacts": list(self.applied_artifacts),
            "misoriented_scan": self.misoriented_scan,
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


def _otsu_threshold(gray: np.ndarray) -> float:
    """Compute classic Otsu global binarization threshold for a 0..255 grayscale array."""
    hist, _ = np.histogram(np.clip(gray, 0, 255).astype(np.uint8), bins=256, range=(0, 256))
    total = float(hist.sum())
    if total <= 0.0:
        return 175.0
    bins = np.arange(256, dtype=np.float64)
    prob = hist.astype(np.float64) / total
    w0 = np.cumsum(prob)
    w1 = 1.0 - w0
    mu = np.cumsum(prob * bins)
    mu_t = mu[-1]
    denom = w0 * w1
    valid = denom > 1e-12
    var_between = np.zeros(256, dtype=np.float64)
    var_between[valid] = ((mu_t * w0[valid] - mu[valid]) ** 2) / denom[valid]
    return float(np.argmax(var_between))


def _apply_bilevel_fax(img: Image.Image, rng: np.random.Generator) -> tuple[Image.Image, int]:
    """1-bit bi-level copier/fax binarization -> RGB -> medium-quality JPEG (Q=62-76)."""
    blurred = img.filter(ImageFilter.GaussianBlur(radius=float(rng.uniform(0.35, 0.68))))
    gray_img = blurred.convert("L")
    gray = np.asarray(gray_img, dtype=np.float32)

    otsu = float(np.clip(_otsu_threshold(gray), 145.0, 212.0))
    local_mean = np.asarray(gray_img.filter(ImageFilter.BoxBlur(radius=14)), dtype=np.float32)
    jitter = float(rng.uniform(-6.0, 6.0))
    thresh = 0.78 * (otsu + jitter) + 0.22 * np.clip(local_mean - 14.0, 115.0, 225.0)
    bw = np.where(gray < thresh, 0, 255).astype(np.uint8)

    # Subtle 1-bit fax/copier speckle (dark toner dots + tiny white dropouts)
    h, w = bw.shape
    dark_speckles = int(max(60, (w * h) * float(rng.uniform(0.00018, 0.00045))))
    ys = rng.integers(0, h, size=dark_speckles)
    xs = rng.integers(0, w, size=dark_speckles)
    bw[ys, xs] = 0

    ink_ys, ink_xs = np.where(bw == 0)
    if len(ink_xs) > 20:
        n_drop = max(1, int(len(ink_xs) * float(rng.uniform(0.0006, 0.0018))))
        drop_idx = rng.integers(0, len(ink_xs), size=n_drop)
        bw[ink_ys[drop_idx], ink_xs[drop_idx]] = 255

    rgb = Image.fromarray(bw, mode="L").convert("RGB")
    quality = int(rng.integers(62, 77))
    buf = io.BytesIO()
    rgb.save(buf, format="JPEG", quality=quality, subsampling=1)
    buf.seek(0)
    compressed = Image.open(buf).convert("RGB")
    return compressed, quality


def _solve_perspective_coeffs(
    dst_pts: Sequence[tuple[float, float]],
    src_pts: Sequence[tuple[float, float]],
) -> tuple[float, ...]:
    """Solve 8-coefficient PIL PERSPECTIVE transform mapping output (dst) -> input (src)."""
    matrix = []
    rhs = []
    for (x, y), (u, v) in zip(dst_pts, src_pts):
        matrix.append([x, y, 1.0, 0.0, 0.0, 0.0, -u * x, -u * y])
        rhs.append(u)
        matrix.append([0.0, 0.0, 0.0, x, y, 1.0, -v * x, -v * y])
        rhs.append(v)
    coeffs = np.linalg.solve(np.asarray(matrix, dtype=np.float64), np.asarray(rhs, dtype=np.float64))
    return tuple(float(c) for c in coeffs)


def _fit_affine_2x3(
    src_pts: Sequence[tuple[float, float]],
    dst_pts: Sequence[tuple[float, float]],
) -> np.ndarray:
    """Compute least-squares 3x3 homogeneous affine approximation mapping src -> dst."""
    a_mat = np.array([[x, y, 1.0] for x, y in src_pts], dtype=np.float64)
    bx = np.array([u for u, _v in dst_pts], dtype=np.float64)
    by = np.array([v for _u, v in dst_pts], dtype=np.float64)
    px, *_ = np.linalg.lstsq(a_mat, bx, rcond=None)
    py, *_ = np.linalg.lstsq(a_mat, by, rcond=None)
    return np.array(
        [
            [float(px[0]), float(px[1]), float(px[2])],
            [float(py[0]), float(py[1]), float(py[2])],
            [0.0, 0.0, 1.0],
        ],
        dtype=np.float64,
    )


def _apply_camera_photo(img: Image.Image, rng: np.random.Generator) -> tuple[Image.Image, np.ndarray]:
    """Simulate a phone-on-desk perspective photo with desk margin, curl shading, and optional smudge."""
    w, h = img.size
    pad_x = w * float(rng.uniform(0.032, 0.060))
    pad_y = h * float(rng.uniform(0.030, 0.056))
    top_inset = w * float(rng.uniform(0.016, 0.042))
    bot_inset = w * float(rng.uniform(-0.008, 0.014))
    skew_x = w * float(rng.uniform(-0.018, 0.018))
    skew_y = h * float(rng.uniform(-0.014, 0.014))

    src_pts = [(0.0, 0.0), (float(w), 0.0), (float(w), float(h)), (0.0, float(h))]
    dst_pts = [
        (pad_x + top_inset + max(0.0, skew_x), pad_y + max(0.0, skew_y)),
        (w - pad_x - top_inset + min(0.0, skew_x), pad_y + max(0.0, -skew_y)),
        (w - pad_x - max(0.0, bot_inset), h - pad_y - max(0.0, skew_y)),
        (pad_x + max(0.0, bot_inset), h - pad_y - max(0.0, -skew_y)),
    ]
    coeffs = _solve_perspective_coeffs(dst_pts, src_pts)
    approx_fwd = _fit_affine_2x3(src_pts, dst_pts)

    # Darker workbench / desk surface with subtle directional grain
    base_tone = np.array(
        [
            float(rng.uniform(76.0, 118.0)),
            float(rng.uniform(68.0, 108.0)),
            float(rng.uniform(58.0, 96.0)),
        ],
        dtype=np.float32,
    )
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    xn = xx / max(1.0, float(w - 1)) - 0.5
    yn = yy / max(1.0, float(h - 1)) - 0.5
    desk = np.broadcast_to(base_tone[None, None, :], (h, w, 3)).copy()
    wood_wave = np.sin(yn * float(rng.uniform(22.0, 42.0)) + xn * 3.0) * float(rng.uniform(3.5, 7.5))
    desk += wood_wave[:, :, None]
    desk += rng.normal(0.0, 3.2, size=(h, w, 3)).astype(np.float32)
    desk = np.clip(desk, 20, 180)

    # Warp document and alpha mask via PERSPECTIVE
    warped_doc = img.transform((w, h), Image.Transform.PERSPECTIVE, coeffs, resample=Image.Resampling.BICUBIC)
    mask_src = Image.new("L", (w, h), 255)
    warped_mask = mask_src.transform((w, h), Image.Transform.PERSPECTIVE, coeffs, resample=Image.Resampling.BILINEAR)

    # Soft drop shadow behind page onto desk
    sh_dx = int(rng.integers(5, 11))
    sh_dy = int(rng.integers(6, 12))
    shadow_mask = Image.new("L", (w, h), 0)
    shadow_mask.paste(warped_mask, (sh_dx, sh_dy))
    shadow_mask = shadow_mask.filter(ImageFilter.GaussianBlur(radius=6.0))
    sh_alpha = (np.asarray(shadow_mask, dtype=np.float32) / 255.0) * 0.42
    desk = desk * (1.0 - sh_alpha[:, :, None])

    doc_arr = np.asarray(warped_doc, dtype=np.float32)
    # Gentle paper-curl shading gradient + warm overhead camera lighting
    curl_phase = float(rng.uniform(0.0, math.pi))
    curl = float(rng.uniform(8.0, 17.0)) * np.cos(xn * math.pi * 1.6 + curl_phase)
    lamp_gx = float(rng.uniform(-16.0, 16.0))
    lamp_gy = float(rng.uniform(-18.0, 14.0))
    vignette = -float(rng.uniform(8.0, 18.0)) * (xn * xn + yn * yn)
    shading = (curl + lamp_gx * xn + lamp_gy * yn + vignette)[:, :, None]
    warmth = np.array([1.0, rng.uniform(0.985, 1.0), rng.uniform(0.955, 0.99)], dtype=np.float32)
    doc_arr = np.clip(doc_arr * warmth + shading, 0, 255)

    # Optional soft smudge (light thumb/lens haze that keeps text readable)
    if rng.random() < 0.65:
        sx_c = float(rng.uniform(0.22, 0.78) * w)
        sy_c = float(rng.uniform(0.22, 0.78) * h)
        rx = max(14.0, float(rng.uniform(0.032, 0.062) * w))
        ry = max(12.0, float(rng.uniform(0.022, 0.048) * h))
        dist2 = ((xx - sx_c) / rx) ** 2 + ((yy - sy_c) / ry) ** 2
        smudge_w = np.exp(-1.8 * dist2) * float(rng.uniform(0.10, 0.20))
        soft_blur = np.asarray(
            Image.fromarray(doc_arr.astype(np.uint8), mode="RGB").filter(ImageFilter.GaussianBlur(radius=3.5)),
            dtype=np.float32,
        )
        smudge_tint = np.array([196.0, 192.0, 184.0], dtype=np.float32)
        blended_smudge = 0.75 * soft_blur + 0.25 * smudge_tint[None, None, :]
        doc_arr = doc_arr * (1.0 - smudge_w[:, :, None]) + blended_smudge * smudge_w[:, :, None]

    # Composite paper onto desk
    alpha = (np.asarray(warped_mask, dtype=np.float32) / 255.0)[:, :, None]
    comp = doc_arr * alpha + desk * (1.0 - alpha)
    comp += rng.normal(0.0, 2.2, size=comp.shape).astype(np.float32)
    out = Image.fromarray(np.clip(comp, 0, 255).astype(np.uint8), mode="RGB")
    return out, approx_fwd


def _load_stamp_font(size: int) -> ImageFont.ImageFont:
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _apply_qc_annotations(img: Image.Image, rng: np.random.Generator) -> Image.Image:
    """Overlay realistic QC field markups: ballpoint circles, cursive signature, highlighter, rotated stamp."""
    w, h = img.size
    arr = np.asarray(img, dtype=np.float32)

    # 1. Optional fluorescent yellow or pink translucent highlighter swipe (multiply blend preserves ink!)
    if rng.random() < 0.80:
        hl_color = (
            np.array([255.0, 248.0, 72.0], dtype=np.float32)
            if rng.random() < 0.65
            else np.array([255.0, 138.0, 196.0], dtype=np.float32)
        )
        n_swipes = int(rng.integers(1, 3))
        for _ in range(n_swipes):
            x0 = int(rng.uniform(0.10, 0.50) * w)
            sw = int(rng.uniform(0.22, 0.40) * w)
            y0 = int(rng.uniform(0.18, 0.66) * h)
            sh = max(12, int(rng.uniform(0.015, 0.026) * h))
            x1 = min(w, x0 + sw)
            y1 = min(h, y0 + sh)
            alpha = float(rng.uniform(0.55, 0.72))
            roi = arr[y0:y1, x0:x1]
            arr[y0:y1, x0:x1] = roi * ((1.0 - alpha) + alpha * (hl_color / 255.0))

    base = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="RGB").convert("RGBA")
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    pen_w = max(2, int(round(min(w, h) * 0.0022)))

    # 2. 1-2 hand-drawn blue/red ballpoint ellipses/circles
    n_circles = int(rng.integers(1, 3))
    for _ in range(n_circles):
        ink = (18, 52, 172, 224) if rng.random() < 0.55 else (190, 26, 36, 224)
        cx = float(rng.uniform(0.20, 0.78) * w)
        cy = float(rng.uniform(0.18, 0.70) * h)
        rx = float(rng.uniform(0.048, 0.115) * w)
        ry = float(rng.uniform(0.016, 0.036) * h)
        p1 = float(rng.uniform(0.0, 2.0 * math.pi))
        p2 = float(rng.uniform(0.0, 2.0 * math.pi))
        a1 = float(rng.uniform(0.04, 0.10))
        a2 = float(rng.uniform(0.02, 0.06))
        tilt = float(rng.uniform(-0.18, 0.18))
        ct, st = math.cos(tilt), math.sin(tilt)
        pts = []
        n_steps = 72
        theta_end = float(rng.uniform(2.05, 2.24) * math.pi)
        for k in range(n_steps + 1):
            th = (k / n_steps) * theta_end
            wob = 1.0 + a1 * math.sin(2.0 * th + p1) + a2 * math.cos(3.0 * th + p2)
            lx = rx * wob * math.cos(th)
            ly = ry * wob * math.sin(th)
            px = cx + lx * ct - ly * st
            py = cy + lx * st + ly * ct
            pts.append((px, py))
        draw.line(pts, fill=ink, width=pen_w, joint="curve")

    # 3. Sweeping blue/black cursive-style signature stroke crossing table rules
    sig_ink = (16, 46, 158, 232) if rng.random() < 0.70 else (24, 28, 36, 228)
    sx0 = float(rng.uniform(0.32, 0.58) * w)
    sy0 = float(rng.uniform(0.62, 0.84) * h)
    sig_w = float(rng.uniform(0.18, 0.30) * w)
    sig_h = float(rng.uniform(0.022, 0.042) * h)
    n_loops = int(rng.integers(5, 9))
    sig_pts = []
    # Initial tall capital loop + undulating cursive middle + sweeping underline tail
    for k in range(140):
        u = k / 139.0
        if u < 0.18:
            t = u / 0.18
            px = sx0 + sig_w * (0.10 * t - 0.04 * math.sin(t * math.pi * 2.0))
            py = sy0 - sig_h * 1.15 * math.sin(t * math.pi) + sig_h * 0.25 * t
        elif u < 0.80:
            t = (u - 0.18) / 0.62
            px = sx0 + sig_w * (0.10 + 0.72 * t + 0.015 * math.sin(t * n_loops * 2.0 * math.pi))
            env = 0.65 + 0.35 * math.sin(t * 3.1 * math.pi)
            py = sy0 + sig_h * 0.45 * env * math.sin(t * n_loops * 2.0 * math.pi) - sig_h * 0.12 * t
        else:
            t = (u - 0.80) / 0.20
            px = sx0 + sig_w * (0.82 + 0.22 * t)
            py = sy0 + sig_h * (0.12 - 0.28 * math.sin(t * math.pi * 0.7))
        sig_pts.append((px, py))
    draw.line(sig_pts, fill=sig_ink, width=max(2, pen_w), joint="curve")

    # 4. Optional vertical 90-degree-rotated left-margin distributor traceability stamp
    if rng.random() < 0.80:
        st_w = max(240, int(round(h * 0.24)))
        st_h = max(46, int(round(w * 0.042)))
        stamp = Image.new("RGBA", (st_w, st_h), (0, 0, 0, 0))
        sdraw = ImageDraw.Draw(stamp)
        st_rgb = (28, 56, 146) if rng.random() < 0.55 else (168, 34, 42)
        st_col = (*st_rgb, 192)
        sdraw.rectangle([2, 2, st_w - 3, st_h - 3], outline=st_col, width=2)
        sdraw.rectangle([5, 5, st_w - 6, st_h - 6], outline=(*st_rgb, 130), width=1)
        lot_id = f"TR-{int(rng.integers(10000, 99999))}"
        f_sz = max(10, int(st_h * 0.28))
        font = _load_stamp_font(f_sz)
        sdraw.text((10, max(5, int(st_h * 0.14))), "QA TRACEABILITY VERIFIED", fill=st_col, font=font)
        sdraw.text((10, max(16, int(st_h * 0.52))), f"DIST LOT {lot_id}  |  DOC CTRL", fill=st_col, font=font)

        # Slightly distressed rubber-stamp ink texture
        st_arr = np.asarray(stamp, dtype=np.float32)
        ink_mod = rng.uniform(0.68, 1.0, size=(st_h, st_w)).astype(np.float32)
        st_arr[:, :, 3] = st_arr[:, :, 3] * ink_mod
        stamp_rot = Image.fromarray(np.clip(st_arr, 0, 255).astype(np.uint8), mode="RGBA").rotate(
            90, expand=True
        )
        px_st = max(4, int(w * float(rng.uniform(0.008, 0.022))))
        py_st = int(h * float(rng.uniform(0.24, max(0.26, 0.85 - stamp_rot.height / max(1.0, float(h))))))
        overlay.alpha_composite(stamp_rot, dest=(px_st, py_st))

    out = Image.alpha_composite(base, overlay).convert("RGB")
    return out


def _apply_multi_gen_copy(img: Image.Image, dpi: int, rng: np.random.Generator) -> tuple[Image.Image, int]:
    """Print->copy->scan cascade: ~120 DPI downsample, 110-145 contrast span, bleed-through ghost, unsharp/JPEG."""
    w, h = img.size
    target_dpi = float(rng.uniform(112.0, 128.0))
    scale = min(0.85, target_dpi / max(72.0, float(dpi)))
    low_w = max(64, int(round(w * scale)))
    low_h = max(64, int(round(h * scale)))
    cascaded = img.resize((low_w, low_h), resample=Image.Resampling.BILINEAR).resize(
        (w, h), resample=Image.Resampling.BICUBIC
    )

    arr = np.asarray(cascaded, dtype=np.float32)
    # Lift blacks and compress contrast to 110..145 ink contrast span
    black_lift = float(rng.uniform(62.0, 92.0))
    contrast_span = float(rng.uniform(110.0, 145.0))
    white_cap = min(244.0, black_lift + contrast_span)
    arr = arr * ((white_cap - black_lift) / 255.0) + black_lift

    # Faint reverse-side bleed-through ghost (horizontally mirrored + slight shift)
    ghost_img = cascaded.transpose(Image.Transpose.FLIP_LEFT_RIGHT).filter(ImageFilter.GaussianBlur(radius=1.1))
    ghost_arr = np.asarray(ghost_img, dtype=np.float32)
    shift_x = int(rng.integers(-12, 13))
    shift_y = int(rng.integers(-12, 13))
    ghost_arr = np.roll(ghost_arr, shift=(shift_y, shift_x), axis=(0, 1))
    bleed_strength = float(rng.uniform(0.055, 0.095))
    arr = arr - bleed_strength * (255.0 - ghost_arr)

    # Fine copier toner grain
    arr += rng.normal(0.0, float(rng.uniform(2.4, 4.2)), size=arr.shape).astype(np.float32)
    out = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="RGB")

    # Copier edge sharpening halo + JPEG re-encode
    out = out.filter(ImageFilter.UnsharpMask(radius=1.1, percent=90, threshold=4))
    quality = int(rng.integers(58, 74))
    buf = io.BytesIO()
    out.save(buf, format="JPEG", quality=quality, subsampling=1)
    buf.seek(0)
    compressed = Image.open(buf).convert("RGB")
    return compressed, quality


def _draw_left_edge_three_hole_punches(arr: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """Draw 3-hole binder punch marks strictly along the left edge (used on half_ledger scans)."""
    h, w = arr.shape[:2]
    radius = max(8.0, h * 0.0125)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    centers = [(max(radius * 1.45, h * 0.022), h * f) for f in (0.16, 0.50, 0.84)]
    for cx, cy in centers:
        cx_j = cx + float(rng.uniform(-2.5, 2.5))
        cy_j = cy + float(rng.uniform(-2.5, 2.5))
        dist = np.hypot(xx - cx_j, yy - cy_j)
        ring = (dist >= radius * 0.76) & (dist <= radius * 1.18)
        inner = dist < radius * 0.76
        arr[ring] = arr[ring] * 0.68
        arr[inner] = arr[inner] * 0.82 + 28.0
    return arr


def _apply_misoriented_scan(
    img: Image.Image,
    mode: str,
    src_width_pt: float,
    src_height_pt: float,
    rng: np.random.Generator,
) -> tuple[Image.Image, np.ndarray, float, float, float]:
    """Apply sideways rotation ('rot90'/'rot270') or 17x11 'half_ledger' scanner bed placement."""
    w, h = img.size
    if mode == "rot90":
        # 90 deg CCW: (x, y) -> (y, w - 1 - x)
        out = img.transpose(Image.Transpose.ROTATE_90)
        fwd = np.array(
            [
                [0.0, 1.0, 0.0],
                [-1.0, 0.0, float(w - 1)],
                [0.0, 0.0, 1.0],
            ],
            dtype=np.float64,
        )
        return out, fwd, -90.0, src_height_pt, src_width_pt

    if mode == "rot270":
        # 90 deg CW: (x, y) -> (h - 1 - y, x)
        out = img.transpose(Image.Transpose.ROTATE_270)
        fwd = np.array(
            [
                [0.0, -1.0, float(h - 1)],
                [1.0, 0.0, 0.0],
                [0.0, 0.0, 1.0],
            ],
            dtype=np.float64,
        )
        return out, fwd, 90.0, src_height_pt, src_width_pt

    if mode == "half_ledger":
        # 17x11 landscape ledger bed: portrait sheet on left half, blank white right half, 3-hole punches on left edge
        canvas_h = h
        canvas_w = max(int(round(h * (17.0 / 11.0))), 2 * w)
        half_w = canvas_w // 2
        if w > half_w:
            scale_fit = half_w / float(w)
            new_w = max(1, int(round(w * scale_fit)))
            new_h = max(1, int(round(h * scale_fit)))
            placed = img.resize((new_w, new_h), resample=Image.Resampling.BICUBIC)
            sx_fit = new_w / float(w)
            sy_fit = new_h / float(h)
        else:
            placed = img
            sx_fit = 1.0
            sy_fit = 1.0

        bg_val = int(rng.integers(246, 253))
        canvas = Image.new("RGB", (canvas_w, canvas_h), (bg_val, bg_val, max(240, bg_val - 2)))
        paste_x = int(rng.uniform(0.0, 0.008) * canvas_w)
        paste_y = max(0, (canvas_h - placed.height) // 2)
        canvas.paste(placed, (paste_x, paste_y))

        arr = np.asarray(canvas, dtype=np.float32)
        # Subtle scanner platen edge shadow right where the portrait page meets the blank right half
        seam_x = min(canvas_w - 4, paste_x + placed.width)
        arr[:, seam_x : min(canvas_w, seam_x + 3), :] *= 0.86
        # Left-edge 3-hole binder punches
        arr = _draw_left_edge_three_hole_punches(arr, rng)
        arr += rng.normal(0.0, 1.2, size=arr.shape).astype(np.float32)
        out = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="RGB")

        fwd = _matmul3(_translate(float(paste_x), float(paste_y)), _scale(sx_fit, sy_fit))
        out_h_pt = src_height_pt
        out_w_pt = max(src_height_pt * (17.0 / 11.0), 2.0 * src_width_pt)
        return out, fwd, 0.0, out_w_pt, out_h_pt

    raise ValueError(f"Unsupported misoriented_scan mode {mode!r}")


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
    bilevel_fax: bool = False,
    camera_photo: bool = False,
    qc_annotations: bool = False,
    multi_gen_copy: bool = False,
    misoriented_scan: str | None = None,
    artifacts: ArtifactFlags | None = None,
) -> DegradeResult:
    """Apply deterministic quality level 0..3 and optional granular artifacts to a PDF."""
    lvl = parse_level(level)
    level_name = LEVEL_NAMES[lvl]
    misorient = parse_misoriented_scan(
        misoriented_scan if misoriented_scan is not None else (artifacts.misoriented_scan if artifacts else None)
    )
    flags = ArtifactFlags(
        add_scan_artifacts=bool(add_scan_artifacts or (artifacts.add_scan_artifacts if artifacts else False)),
        decrease_contrast=bool(decrease_contrast or (artifacts.decrease_contrast if artifacts else False)),
        add_noise=bool(add_noise or (artifacts.add_noise if artifacts else False)),
        add_jpeg_artifacts=bool(add_jpeg_artifacts or (artifacts.add_jpeg_artifacts if artifacts else False)),
        bilevel_fax=bool(bilevel_fax or (artifacts.bilevel_fax if artifacts else False)),
        camera_photo=bool(camera_photo or (artifacts.camera_photo if artifacts else False)),
        qc_annotations=bool(qc_annotations or (artifacts.qc_annotations if artifacts else False)),
        multi_gen_copy=bool(multi_gen_copy or (artifacts.multi_gen_copy if artifacts else False)),
        misoriented_scan=misorient,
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

            # Independently toggleable granular visual artifacts (100% no-op when all False/None)
            out_w_pt = float(page.rect.width)
            out_h_pt = float(page.rect.height)

            if flags.qc_annotations:
                qc_rng = np.random.default_rng(_seed_uint32_tag(seed, i, lvl, "qc_annotations"))
                final_img = _apply_qc_annotations(final_img, qc_rng)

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

            if flags.multi_gen_copy:
                mg_rng = np.random.default_rng(_seed_uint32_tag(seed, i, lvl, "multi_gen_copy"))
                final_img, mg_quality = _apply_multi_gen_copy(final_img, dpi, mg_rng)
                if quality is None or mg_quality < quality:
                    quality = mg_quality

            if flags.bilevel_fax:
                fax_rng = np.random.default_rng(_seed_uint32_tag(seed, i, lvl, "bilevel_fax"))
                final_img, fax_quality = _apply_bilevel_fax(final_img, fax_rng)
                if not flags.add_jpeg_artifacts:
                    quality = fax_quality

            if flags.camera_photo:
                cam_rng = np.random.default_rng(_seed_uint32_tag(seed, i, lvl, "camera_photo"))
                final_img, fwd_cam = _apply_camera_photo(final_img, cam_rng)
                fwd_raster = _matmul3(fwd_cam, fwd_raster)

            if flags.misoriented_scan is not None:
                mis_rng = np.random.default_rng(_seed_uint32_tag(seed, i, lvl, "misoriented_scan"))
                final_img, fwd_mis, mis_angle, out_w_pt, out_h_pt = _apply_misoriented_scan(
                    final_img, flags.misoriented_scan, out_w_pt, out_h_pt, mis_rng
                )
                fwd_raster = _matmul3(fwd_mis, fwd_raster)
                angle += mis_angle

            pdf_to_px = _matmul3(fwd_raster, base_scale)
            png_saved: str | None = None
            if png_out is not None:
                p_file = png_out / f"{in_path.stem}_p{i + 1:02d}_{level_name}.png"
                final_img.save(p_file, format="PNG")
                png_saved = str(p_file)

            if out_doc is not None:
                # Wrap degraded raster into an image-only PDF matching output page size (points).
                img_buf = io.BytesIO()
                if quality is not None:
                    if flags.add_jpeg_artifacts:
                        final_img.save(img_buf, format="JPEG", quality=quality, subsampling=2)
                    else:
                        final_img.save(img_buf, format="JPEG", quality=quality)
                else:
                    final_img.save(img_buf, format="PNG")
                pdf_page = out_doc.new_page(width=out_w_pt, height=out_h_pt)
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
                    misoriented_scan=flags.misoriented_scan,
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
        misoriented_scan=flags.misoriented_scan,
    )


def add_empirical_degrade_cli_args(p: argparse.ArgumentParser) -> None:
    """Register the 5 empirical real-world degradation flags on any generator CLI parser."""
    p.add_argument(
        "--bilevel-fax",
        action="store_true",
        help="Apply 1-bit bi-level copier/fax binarization with medium JPEG re-encode",
    )
    p.add_argument(
        "--camera-photo",
        action="store_true",
        help="Simulate phone-on-desk perspective photo with desk margin and paper-curl shading",
    )
    p.add_argument(
        "--qc-annotations",
        action="store_true",
        help="Overlay QC reviewer ballpoint circles, signature stroke, highlighter, and rotated stamp",
    )
    p.add_argument(
        "--multi-gen-copy",
        action="store_true",
        help="Simulate multi-generation print->copy->scan cascade with bleed-through ghost",
    )
    p.add_argument(
        "--misoriented-scan",
        default=None,
        choices=MISORIENTED_SCAN_MODES,
        help="Simulate sideways scan ('rot90' CCW, 'rot270' CW) or 17x11 'half_ledger' scan",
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
    add_empirical_degrade_cli_args(p)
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
        bilevel_fax=args.bilevel_fax,
        camera_photo=args.camera_photo,
        qc_annotations=args.qc_annotations,
        multi_gen_copy=args.multi_gen_copy,
        misoriented_scan=args.misoriented_scan,
    )
    if args.meta_out is not None:
        args.meta_out.parent.mkdir(parents=True, exist_ok=True)
        args.meta_out.write_text(json.dumps(res.to_dict(), indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
