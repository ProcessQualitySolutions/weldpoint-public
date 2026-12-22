# WeldPoint Synthetic Generators

Public, deterministic, seed-derived synthetic data tooling with exact JSON
ground truth. Real client drawings and QC records are proprietary and never
belong here.

## Schemas & Generators

- Canonical JSON schemas live in `generators/schemas/` (`mtr.schema.json`, `rt.schema.json`, `wps.schema.json`, `pwht.schema.json`, `calibration.schema.json`).
- Anonymized layout & variance notes live in `generators/specs/shape-and-variance-v1.md`.
- **Calibration Certificate Generator (`generators/calibration.py`):** 4 US shop/field metrology templates (`nist_formal`, `compact_tabular`, `qa_boxed`, `distributor_gauge` with Master Standard distractor), wired through Levels 0–3:
  ```sh
  python -m generators.calibration --seed practice-cal-0001 --level scan-bad --out-dir tmp/cal_demo
  ```
- **MTR Generator (`generators/mtr.py`):** 4 mill layout archetypes (`boxed_grid_cmtr` with empty Charpy table, `two_col_vertical` with barcode & Country of Origin inside Chemical, `compact_forged`, `monospace_cmtr`), multi-heat support, optional highlighter swipes, wired through Levels 0–3:
  ```sh
  python -m generators.mtr --seed practice-mtr-0001 --level scan-bad --out-dir tmp/mtr_demo
  ```
- **RT-Report Generator (`generators/rt.py`):** 3 NDE lab layouts (`matrix_sketch_form` with SWE/DWE diagrams, `numbered_proc_in_code` with `IN CODE [Y|N]` checkmarks, `landscape_digital` with QR badge & vertical sidebar), densitometer cal-date distractors, wired through Levels 0–3:
  ```sh
  python -m generators.rt --seed practice-rt-0001 --level scan-bad --out-dir tmp/rt_demo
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
