"""Crop renderer PDF/page sidecar into an authentic hero and anchor JSON."""
import csv
import json
import math
from pathlib import Path

import pymupdf
from PIL import Image

root = Path(__file__).resolve().parent
stem = root / "hero-spool"
page = pymupdf.open(stem.with_suffix(".pdf"))[0]
clip = pymupdf.Rect(26, 63, 908, 597)  # PDF points, page 1, top-left origin
raster_scale = 2.0
pix = page.get_pixmap(matrix=pymupdf.Matrix(raster_scale, raster_scale), clip=clip,
                      alpha=False, colorspace=pymupdf.csGRAY)
dots = [d["rect"] for d in page.get_drawings()
        if d["fill"] == (0., 0., 0.) and abs(d["rect"].width - 1.8 * 72 / 25.4) < .03
        and sum(i[0] == "c" for i in d["items"]) == 4]
targets = []
pcf_points = []
for line in stem.with_suffix(".pcf").read_text().splitlines():
    if line.lstrip().startswith("CENTRE-POINT"):
        pcf_points.append(tuple(float(x) for x in line.split()[1:4]))
with stem.with_name(stem.name + "_welds.csv").open(newline="") as handle:
    for row in csv.DictReader(handle):
        wx, wy = (float(row[n]) * 72 / 25.4 for n in ("x_mm", "y_mm"))
        dot = min(dots, key=lambda d: math.hypot((d.x0+d.x1)/2-wx, (d.y0+d.y1)/2-wy))
        x = (dot.x0 + dot.x1) / 2
        y = (dot.y0 + dot.y1) / 2
        error_mm = math.hypot(x-wx, y-wy) * 25.4 / 72
        assert error_mm < .01
        assert row["joint"] == "BW"
        assert tuple(float(row[f"world_{axis}"]) for axis in "xyz") not in pcf_points
        rx, ry = x * raster_scale - pix.x, y * raster_scale - pix.y
        assert pix.pixel(round(rx), round(ry))[0] < 20
        targets.append({"id": f"W{int(row['weld_number']):02d}", "joint": row["joint"],
                        "joint_type": row["joint"], "x": round(rx, 3), "y": round(ry, 3),
                        "xNorm": round(rx/pix.width, 7), "yNorm": round(ry/pix.height, 7)})
assert len(targets) == len(dots) == 6
assert len({(t["x"], t["y"]) for t in targets}) == 6
Image.frombytes("L", (pix.width, pix.height), pix.samples).save(root / "hero.png", optimize=True)
(root / "hero-welds.json").write_text(json.dumps({"width": pix.width, "height": pix.height,
    "welds": targets}, indent=2) + "\n")
