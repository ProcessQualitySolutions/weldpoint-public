# WeldPoint Synthetic Generators

Public, deterministic, seed-derived synthetic data tooling with exact JSON
ground truth. Real client drawings and QC records are proprietary and never
belong here.

## Schemas & Generators

- Canonical JSON schemas live in `generators/schemas/` across all 11 QVD document types (`calibration`, `mtr`, `rt`, `wps`, `wpq`, `pwht`, `ut`, `pt_mt`, `pmi`, `hardness_ferrite`, `hydro_vt`).
- Anonymized layout & variance notes live in `generators/specs/shape-and-variance-v1.md`.
- **Calibration Certificate (`generators/calibration.py`):** 4 US shop/field metrology templates (`nist_formal`, `compact_tabular`, `qa_boxed`, `distributor_gauge` with Master Standard distractor):
  ```sh
  python -m generators.calibration --seed practice-cal-0001 --level scan-bad --out-dir tmp/cal_demo
  ```
- **Mill Test Report / MTR (`generators/mtr.py`):** 5 mill archetypes (`boxed_grid_cmtr`, `two_col_vertical`, `compact_forged`, `monospace_cmtr`, and `en10204_intl` bilingual European/Asian EN 10204 3.1 certificates with `MPa`/`N/mm2` + `PSI` mechanical units, metric `OD × WT`, and `PED 2014/68/EU` / `NACE MR0175` statements):
  ```sh
  python -m generators.mtr --seed practice-mtr-0001 --template en10204_intl --level scan-light --camera-photo --out-dir tmp/mtr_demo
  ```
- **Radiographic Testing / RT (`generators/rt.py`):** 3 NDE lab layouts (`matrix_sketch_form` with 8 source/film exposure diagrams `A–H`, `Ug` geometric unsharpness, `2.0–4.0` density range, and multi-view `0–1/1–2/2–0` sub-rows; `numbered_proc_in_code` with `IN CODE [Y|N]`; `landscape_digital` with QR badge & vertical sidebar):
  ```sh
  python -m generators.rt --seed practice-rt-0001 --level scan-bad --out-dir tmp/rt_demo
  ```
- **Welding Procedure Specification / WPS (`generators/wps.py`):** 2 ASME IX / AWS D1.1 layouts (`asme_ix_prowrite` 2-page tabular form + groove sketch, `aws_compact_single` 1-page summary):
  ```sh
  python -m generators.wps --seed practice-wps-0001 --level scan-bad --out-dir tmp/wps_demo
  ```
- **Welder Performance Qualification / WPQ (`generators/wpq.py`):** 3 ASME Section IX Form QW-484A layouts (`asme_qw484a_classic` official two-column Actual vs. Range Qualified form, `contractor_two_process` industrial dual-process `GTAW` root + `SMAW` fill/cap sheet with top-right stamp box, `ua_union_card_cert` testing-lab / union certificate with vector seal & wallet-card strip), supporting single-process (`GTAW`/`SMAW`/`FCAW`/`GMAW`), dual-process (`GTAW+SMAW`), and programmatic welder/WPS overrides:
  ```sh
  python -m generators.wpq --seed practice-wpq-0001 --level scan-light --out-dir tmp/wpq_demo
  ```
- **Post-Weld Heat Treatment / PWHT (`generators/pwht.py`):** 2 layouts (`strip_chart_packet` 2-page landscape thermal strip chart with 4–8 overlapping multi-color thermocouple traces, left-margin TC channel legend, and multi-weld cycle notes + portrait certificate/equipment log; `heat_treat_cert_with_plot` 1-page cert with embedded plot):
  ```sh
  python -m generators.pwht --seed practice-pwht-0001 --level scan-bad --out-dir tmp/pwht_demo
  ```
- **Ultrasonic Testing / UT / UTT / PAUT (`generators/ut.py`):** 3 templates (`utt_cml` borderless A-Scan CML thickness survey with `T/N/B/S` quadrants, `uts_shear_dac` numbered-field shear-wave report with vector `0–10` DAC screen grid, `paut_landscape` digital PAUT summary with 3-tier nested headers & line-number sub-banners):
  ```sh
  python -m generators.ut --seed practice-ut-0001 --level scan-light --out-dir tmp/ut_demo
  ```
- **Liquid Penetrant & Magnetic Particle / PT & MT (`generators/pt_mt.py`):** 3 templates (`pt_consumables` dense checkbox matrix + 4-stage consumable batch table, `mt_yoke_matrix` 2D magnetization matrix + daily yoke lift/Gauss verification, `field_sketch_photo` hybrid field report with pipe-spool sketches or weld thumbnail frames):
  ```sh
  python -m generators.pt_mt --seed practice-ptmt-0001 --level scan-light --out-dir tmp/ptmt_demo
  ```
- **Positive Material Identification / PMI (`generators/pmi.py`):** 2 templates (`xrf_grid` landscape 11-element XRF chemistry grid with hatched `N/A` cells across `316L`/`304L`/`P11`/`P22`/`Alloy 20`/`Inconel 625`, `monospace_continuation` dense 22–32 row Courier multi-page continuation sheet):
  ```sh
  python -m generators.pmi --seed practice-pmi-0001 --level scan-light --out-dir tmp/pmi_demo
  ```
- **Brinell Hardness & Ferrite / HT & FT (`generators/hardness_ferrite.py`):** 2 templates (`brinell_ht` 3-point `HAZ / Weld / HAZ` BHN table, `ferrite_ft` dual-column side-by-side Feritscope `FN`/`%` reading table):
  ```sh
  python -m generators.hardness_ferrite --seed practice-htft-0001 --level scan-light --out-dir tmp/htft_demo
  ```
- **Hydrostatic Pressure Test & Visual/Borescope / HYDRO & VT (`generators/hydro_vt.py`):** 3 templates (`hydro_form` calibrated gauge/recorder pressure test record, `vt_inspection` VT/VTBS inspection report, `qr_digital_landscape` modern QR-coded digital landscape report with tablet blue-ink vector signature):
  ```sh
  python -m generators.hydro_vt --seed practice-hydro-0001 --level raster-clean --out-dir tmp/hydro_demo
  ```
- **Practice Pack ZIP Bundler (`generators/pack.py`):** Bundles balanced Level 0–3 `.zip` packs (or `--empirical-mix` 15/30/30/25 real-world stratification) for any of the 11 doc types (or `--doc-types all`) with separated `inputs/` and `truth/`, runner-ready `manifest.json`, `schema.json`, and hard guards blocking `holdout-*` seeds:
  ```sh
  python -m generators.pack --doc-type mtr --count 20 --empirical-mix --include-pngs --out tmp/practice-mtr.zip
  ```

## Shared 4-Level Quality Ladder & Empirical Degradations (`degrade.py`)

Every v1 generator (`SpoolLab` and all 11 QVD generators) produces a clean
vector text-readable PDF + JSON truth first, then passes through
`generators/degrade.py`:

| Level | Name | Description |
|---|---|---|
| `0` | `digital-clean` | Native vector PDF with selectable text layer |
| `1` | `raster-clean` | Crisp flattened image-only PDF (no selectable text) |
| `2` | `scan-light` | Slight tilt (±0.5°–2.0°), subtle paper grain, minor shift, light JPEG |
| `3` | `scan-bad` | Cheap jobsite scanner: heavier tilt (±2.0°–5.5°), streaks, speckle, uneven shadows, low contrast, 110–150 DPI |

Additional composable real-world field/scan flags (all opt-in, default off):

| Flag | Description |
|---|---|
| `--bilevel-fax` | 1-bit bi-level fax/copier binarization (adaptive Otsu + eroded/broken strokes + JPEG re-encode) |
| `--camera-photo` | Smartphone-on-desk perspective photo with dark desk margin, trapezoidal warp, and paper-curl shading |
| `--qc-annotations` | Reviewer ballpoint pen circles/checkmarks, cursive initials, translucent highlighter swipes, and rotated `REVIEWED` / `ACCEPTED` stamp |
| `--multi-gen-copy` | Multi-generation print→copy→scan cascade (2–3 downsample/blur/contrast passes + faint inverted bleed-through ghost) |
| `--misoriented-scan` | `rot90` (90° CCW), `rot270` (90° CW), or `half_ledger` (letter page pasted on one half of a 17×11 landscape scan) |

For isometric drawings, `degrade.py` emits exact `2×3` forward affine matrices
(`pdf_pt_to_out_px` and `raster_px_to_out_px`) so gold weld coordinates stay
sub-pixel exact even on tilted, low-DPI jobsite scans.

### Usage

```sh
python -m generators.degrade input.pdf output.pdf --seed practice-iso-0001 --level scan-bad --png-dir out_pngs --meta-out out_meta.json
python -m unittest discover -s generators -v
```
