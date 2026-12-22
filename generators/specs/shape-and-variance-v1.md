# Anonymized Industrial Document & Isometric Shape & Variance Spec (v1)

This specification captures structural layout archetypes, field-label variance,
distractor traps, and scan artifacts observed across a decade of industrial QC
documentation — **100% anonymized** (zero real client, vendor, mill, project,
person, PO, heat, or drawing identifiers).

Every WeldPoint synthetic generator (`generators/`) uses this spec to produce
realistic, domain-valid synthetic documents and isometrics from disjoint seeds
(`practice-*`, `train-*`, `holdout-*`) paired with exact JSON ground truth.

---

## 1. Cross-Document Scan, Paper & Annotation Artifacts

Beyond our shared 4-level degradation ladder (`digital-clean`, `raster-clean`,
`scan-light`, `scan-bad`), real jobsite scans frequently exhibit:

- **Colored highlighter swipes** (yellow or pink translucent bands) drawn directly
  over key IDs (`heat_number`, `material_description`, `weld_id`) by QC reviewers.
- **Handwritten ink checkmarks (`✓`) and marginalia** next to verified rows.
- **3-hole punch shadows** along the left (portrait) or top (landscape) edge.
- **Photocopier corner shadows & border framing** from slightly undersized or
  misaligned scan beds.
- **Faint/washed-out gray subheaders** that nearly vanish under high-contrast
  jobsite scanner thresholds.
- **Embedded 1D barcodes & QR codes** in header corners.
- **Mixed portrait & landscape orientations** within the same document family
  (e.g., portrait NDE/PWHT cover sheets paired with landscape thermal charts or
  hardness tables).
- **Date format variance** (`YYYY-MM-DD`, `MM/DD/YYYY`, `MM/DD/YY`,
  `DD/MM/YYYY`, `DD-Mon-YYYY`, `Month DD, YYYY`) — while `truth.json` always
  stores canonical `YYYY-MM-DD`.

---

## 2. Calibration Certificates (`cal-extract`, `calibration.schema.json`)

### Observed Layout Archetypes
1. **Formal ISO/IEC 17025 Metrology Lab Certificate** (already in `calibration.py` as `nist_formal`): Header banner, boxed dates/interval strip, 2-column instrument table, As-Found / As-Left tolerance table, ambient conditions, signature footer.
2. **Compact Monospace / Boxed QA Lab Sheet** (`compact_tabular`, `qa_boxed`).
3. **Multilingual Manufacturer Factory Test Certificate *(add in v0.2)*:**
   - Bilingual/trilingual field labels (e.g. English / French / German stacked under each label).
   - European date format (`DD/MM/YYYY`).
   - **Important edge case:** Often omits `calibration_term_months` and `calibration_expiration_date` entirely (`null` / blank in `truth.json`) — tests that models do not hallucinate a 12-month expiration when none is stated!
   - Includes a factory reference gauge serial number in prose (distractor trap!).
4. **Distributor / Vendor Gauge Certificate *(add in v0.2)*:**
   - Single wide item-description cell combining make, dial size, model, type, and connection (e.g. `4-1/2" #450SS... PRESSURE GAUGE 1/2" L.M.`).
   - Shorthand range notation (`1000#` + separate `P.S.I.G.` units cell instead of `0 to 1000 psi`).
   - Blank `TAG#` cell (tests null/blank `equipment_tracking_number`).
   - Adjacent **"STANDARD USED FOR INSPECTION"** sub-table listing a second Serial Number and second Range (`0-10,000 PSI`) — classic **distractor trap** testing whether the model extracts the calibrated instrument vs. the master reference standard!

---

## 3. Mill Test Reports (`mtr-extract`, `mtr.schema.json`)

### Observed Layout Archetypes
1. **Boxed Multi-Row Grid CMTR:**
   - Separate `Printed` date and `Certified` date at top (distractor trap: `test_date` should track certification/test date, not print timestamp).
   - Separate `Heat No` vs `Heat Code` fields.
   - Multi-row bordered chemical composition grid (`C, Mn, P, S, Si, Cu, Ni, Cr`, second row `Mo, V, Co, Al, Nb, N, Pb, Sn, Ta, Ti`) plus `C Eq. Long` and `Cr + Cu + Ni` summary boxes.
   - Mechanical table (`Tensile`, `Yield`, `Elong. %`, `R of A %`, `HBW`) plus an **empty Charpy impact table** (tests zero hallucination on blank tables).
   - Prose certification paragraph (EN 10204 3.1, NACE MR0175/MR0103, no weld repair, mercury-free, country of manufacture).
2. **Two-Column Vertical Chemical/Mechanical MTR:**
   - Wide barcode in upper right; boxed `CUSTOMER P.O. / PART / HEAT NO.` and single-line `DESCRIPTION` + `ENGINEERING` / `HYDRO PRESSURE` / `HEAT TREAT` bands.
   - Left column: vertical full-word chemistry list (`Carbon`, `Manganese`, `Phosphorus`, ..., with `Country of Origin` tucked at the bottom of the Chemical column!).
   - Right column: vertical mechanical list (`Elongation`, `Hardness RB`, `Tensile`, `Yield`, `Tension: Pass`, `TG Face Bend: Pass`).
   - Dense multi-regulation disclaimer block (EN 10204 3.1, ISO 9001, PED, NAFTA, BAA/AIS, melt vs. manufacture origin) + cursive signature.
3. **Compact Alternating-Cell Forged-Fitting MTR:**
   - Alternating `[Element | Value]` cells packed across 3 tight rows (`C | 0.200 | MN | 0.970 | ...`), followed by single-line concatenated mechanical summary rows (`T/S(PSI) ... Y/S(PSI) ... EL(%) ... RA(%) ...` and `BRINELL HARDNESS 137, 137`).
   - Numbered certification clauses (`1..5`) + `"THIS DOCUMENT HAS BEEN ELECTRONICALLY SUBMITTED."` footer.
   - Frequently exhibits faded gray labels, highlighter over heat/lot ID, 3-hole punch marks, and 2–3° scan tilt.
4. **Monospace Typewriter CMTR:**
   - Courier/monospace body, abbreviated inline item description (`2X1 S160 PXT CSWG 316/L QTY: 1`), horizontal unbordered `CHEMICAL ANALYSIS` and `PHYSICAL ANALYSIS` columns (`YS`, `TS`, `%EL`, `%RA`, `HARDNESS`, `EDDY`, `CORRO`), explicit `Country of Origin` / `Country of Melt` line, uppercase multi-line PMI/NACE/REACH/no-weld-repair disclaimer, and electronic QA signature.

### Key MTR Edge Cases to Include
- Single-heat vs. multi-heat (2–6 `tested_items` rows on one sheet).
- `is_certified: true` (explicit CMTR / EN 10204 3.1 / certified statement) vs. `false` (informational / uncertified mill summary).
- Shorthand pipe/fitting descriptions (`NPS 2 SCH 40 BW 90 ELL`, `NPS 3 X 1 3000# THRD COUPLING`, `10" WELDED PIPE SCH 10S TP304/TP304L`).

---

## 4. Radiographic Testing Reports (`rt-extract`, `rt.schema.json`)

### Observed Layout Archetypes
1. **Multi-Column Procedure Matrix + Technique Sketch Form:**
   - Header with report/call #, date, customer, location, PO/WO, procedure & rev, governing code (ASME Sec. V), acceptance criteria (ASME B31.3 / API 1104), and summary counts (`Parts Inspected / Accepted / Rejected`).
   - Multi-column (`A | B | C | D`) technical parameter matrix (material, diameter, thickness, SOD/OFD, exposure time, IQI type/size, screens, film brand, processing time/temp, shot configuration).
   - Embedded **radiographic technique sketches (A–H)** showing `SWE/SWV`, `DWE/SWV`, `DWE/DWV` source/film geometry.
   - Checkboxes for `Ir 192`, `Co 60`, `Se`, `X-Ray` + densitometer serial & **calibration due date** (date distractor!).
   - Defect code legend (`C=Crack`, `SL=Slag`, `P=Porosity`, `IP=Insufficient Penetration`, `IF=Insufficient Fusion`, `EU/IU=Undercut`, `IC=Concavity`, `BT=Burn Through`, etc.).
   - Weld inspection table with **multiple view rows per weld** (`View 0` and `View 90`), density (`IQI/Base`, `Weld`), `Accept / Reject`, `List Indications`, and `Welder ID`.
2. **Numbered-Procedure Lab Form with `IN CODE [Y | N]` Checkmarks:**
   - Compact top table of numbered procedures (`Proc. # 6, 7, 11`) cross-referenced by a `Proc. #` column on each weld row.
   - `IN CODE` split into `Y` and `N` columns marked with `X` (rather than explicit `Pass`/`Fail` text!).
   - Numbered defect evaluation key (`1..19`) along bottom; checkboxes for manual/automatic processing and source type.
3. **Landscape Digital NDE Report with Right-Hand Technique Sidebar:**
   - Landscape table listing welds on the left with nested sub-views (`1: R porosity`, `2: A`, `3: A`), QR code in top-left, and a dense vertical sidebar on the right holding source, penetrameter, shim, film, and densitometer specs.

---

## 5. Post-Weld Heat Treatment Packets (`pwht-extract`, `pwht.schema.json`)

### Observed Layout Archetypes
1. **Landscape Thermal Time-vs-Temperature Strip Chart:**
   - Top metadata strip (`Start`, `End`, `Line/ISO#`, comma-separated `Weld` list, `Material`, `PO#`, `WO#`, `Chart ID`).
   - Prominent boxed soak-temperature callout (e.g., `1350 DEG F`).
   - Grid plot (`°F` or `°C` on Y-axis, clock timestamps on X-axis) showing ramp-up, flat soak plateau, and controlled cool-down curve — directly testing `heat_treat_parameters.temperature_curve` extraction!
2. **Field Procedure Approval & Heat-Cycle Check-Sheet (Often Handwritten/Faxed):**
   - Checkboxes for job type (`PWHT Electric`, `PWHT Combustion`, `Shop Furnace`, `Preheat`), governing code (`B31.1`, `B31.3`, `Section VIII`, `API`), and base metal P-number (`P1`, `P3`, `P4`, `P5A`, `P5B`).
   - Structured `HEAT CYCLE` table (`Start Temp`, `Ramp Rate °F/Hr`, `Soak Temp`, `±Temp`, `Soak Duration`, `Rate of Cool °F/Hr`, `Target Cool Temp`) plus equipment/resources grid and multi-signature sign-off block.
3. **Companion Landscape Hardness (BHN) / Equipment Log:**
   - Typed weld/spool/material rows paired with per-zone hardness readings (`HAZ(a)`, `WELD`, `HAZ(b)`), test instrument & calibration status block, and 3-hole punch marks at top.

---

## 6. Welding Procedure Specifications (`wps-extract`, `wps.schema.json`)

### Observed Layout Archetypes
1. **Standard ASME Section IX / ProWrite Multi-Page Tabular Form (`Page 1 of 2`):**
   - Header: `WPS No.`, `Date`, `Rev. No.`, `Rev. Date`, `Supporting PQR(s)`, `Weld Type` (`Groove and fillet welds`).
   - Bordered sections with underlined fill-ins: `BASE METALS` (`P-No. X to P-No. Y`, `Thickness Range`), `PREHEAT` (`Minimum Preheat`, `Maximum Interpass`, `Preheat Maintenance`), `POSTWELD HEAT TREATMENT` (`Type`, `Temperature`, `Holding Time`).
   - Stacked process columns (`1st Process`, optional `2nd Process` for root + fill/cap) listing `Weld Process/Method`, `Position`, `Progression`, `AWS Classification`, `SFA Spec / F-No.`, `A-No.`, and **multi-column electrode diameter vs. electrical parameter grids** (`1/8 | 5/32 | 3/16` above `90-160 | 130-220 | 200-300`, with `n/r` and `Var.` shorthand).
   - `Page 2` continuation carrying joint geometry sketches (bevel angle, root gap, root face), shielding/backing gas compositions, and technique notes.

---

## 7. Piping Isometrics (`SpoolLab` / `WeldBench`)

### Observed Layout Variance Beyond Clean `pcf2iso` Renders
- **Resolution & aspect ratio:** Typical 11×17 landscape sheets at ~150–200 DPI (`1600×1033` to `3400×2200`).
- **Split Bill of Materials:** Separate `SHOP MATERIALS` and `FIELD MATERIALS` tables stacked on the right margin, rather than a single combined BOM.
- **Dense non-weld visual clutter near the spool:**
  - Tilted rectangular stamps (`REVISED FOR CONSTRUCTION`, `ISSUED FOR FABRICATION`).
  - Red/boxed `PREHEAT`, `HOLD POINTS`, `NDE REQUIREMENTS`, `Cost Code`, and `STRESS ANALYZED PIPING` boxes.
  - Adjacent **flange / gasket / bolt callout tags** (e.g. `F5 G10 B12`) visually close to butt/socket welds — prime false-positive traps for weld grounders!
  - Square item callout boxes (`[1]`, `[5]`, `[15]`) with leader arrows, continuation clouds (`CONT. ON ...`), and bottom **weld symbol legends** (`BUTT WELD`, `FIELD WELD`, `SOCKET WELD`, `SCREWED JOINT`).
- **Generator implication for `SpoolLab`:** Adding optional split Shop/Field BOMs, non-weld flange/bolt tags, revision stamps, and weld legends to synthetic sheets (on top of the 4-level degradation ladder) will dramatically close the synthetic-to-real gap before ever tackling a separate hand-drawn generator.
