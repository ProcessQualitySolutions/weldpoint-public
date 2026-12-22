# WeldPoint Synthetic Generators

Public, deterministic, seed-derived synthetic data tooling with exact JSON
ground truth. Real client drawings and QC records are proprietary and never
belong here.

## Schemas & Generators

- Canonical JSON schemas live in `generators/schemas/` (`mtr.schema.json`, `rt.schema.json`, `wps.schema.json`, `pwht.schema.json`, `calibration.schema.json`).
- **Calibration Certificate Generator (`generators/calibration.py`):** 3 distinct metrology lab templates (`nist_formal`, `compact_tabular`, `qa_boxed`), varied printed date styles normalized to `YYYY-MM-DD` in `truth.json`, wired through Levels 0–3 in `degrade.py`:

```sh
python -m generators.calibration --seed practice-cal-0001 --level scan-bad --out-dir tmp/cal_demo
```

## Shared 4-Level Quality Ladder (`degrade.py`)

Every v1 generator (`SpoolLab`, `MTR`, `WPS`, `RT-Report`, `PWHT`) produces
a clean vector text-readable PDF + JSON truth first, then passes through
`generators/degrade.py`:

| Level | Name | Description |
|---|---|---|
| `0` | `digital-clean` | Native vector PDF with selectable text layer |
| `1` | `raster-clean` | Crisp flattened image-only PDF (no selectable text) |
| `2` | `scan-light` | Slight tilt (±0.5°–2.0°), subtle paper grain, minor shift, light JPEG |
| `3` | `scan-bad` | Cheap jobsite scanner: heavier tilt (±2.0°–5.5°), streaks, speckle, uneven shadows, low contrast, 110–150 DPI |

For isometric drawings, `degrade.py` emits exact `2×3` forward affine matrices
(`pdf_pt_to_out_px` and `raster_px_to_out_px`) so gold weld coordinates stay
sub-pixel exact even on tilted, low-DPI jobsite scans.

### Usage

```sh
python -m generators.degrade input.pdf output.pdf --seed practice-iso-0001 --level scan-bad --png-dir out_pngs --meta-out out_meta.json
python -m unittest discover -s generators -v
```
