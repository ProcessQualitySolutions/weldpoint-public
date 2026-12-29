"""Build deterministic Practice Pack ZIP bundles across Levels 0..3 with separated inputs and truth.

Every bundle separates ``inputs/`` (what you feed to an AI model) from
``truth/`` (sealed reference JSON for offline scoring), includes the canonical
``schema.json`` and a runner-ready ``manifest.json``, and enforces seed-namespace
hygiene so ``holdout-*`` seeds can never leak into a public practice pack.

Usage:
    python -m generators.pack --doc-type calibration --count 8 --out tmp/practice-cal-v1.zip
    python -m generators.pack --doc-type mtr --count 8 --out tmp/practice-mtr-v1.zip
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import tempfile
import zipfile

from generators.calibration import generate_calibration_document
from generators.degrade import (
    LEVEL_NAMES,
    MISORIENTED_SCAN_MODES,
    add_empirical_degrade_cli_args,
    parse_misoriented_scan,
)
from generators.hardness_ferrite import generate_hardness_ferrite_document
from generators.hydro_vt import generate_hydro_vt_document
from generators.mtr import generate_mtr_document
from generators.pmi import generate_pmi_document
from generators.pt_mt import generate_pt_mt_document
from generators.pwht import generate_pwht_document
from generators.rt import generate_rt_document
from generators.ut import generate_ut_document
from generators.wpq import generate_wpq_document
from generators.wps import generate_wps_document

SCHEMAS_DIR = Path(__file__).resolve().parent / "schemas"

DOC_TYPES = {
    "calibration": {
        "track": "cal-extract",
        "schema_file": "calibration.schema.json",
        "fn": generate_calibration_document,
    },
    "mtr": {
        "track": "mtr-extract",
        "schema_file": "mtr.schema.json",
        "fn": generate_mtr_document,
    },
    "rt": {
        "track": "rt-extract",
        "schema_file": "rt.schema.json",
        "fn": generate_rt_document,
    },
    "wps": {
        "track": "wps-extract",
        "schema_file": "wps.schema.json",
        "fn": generate_wps_document,
    },
    "wpq": {
        "track": "wpq-extract",
        "schema_file": "wpq.schema.json",
        "fn": generate_wpq_document,
    },
    "pwht": {
        "track": "pwht-extract",
        "schema_file": "pwht.schema.json",
        "fn": generate_pwht_document,
    },
    "ut": {
        "track": "ut-extract",
        "schema_file": "ut.schema.json",
        "fn": generate_ut_document,
    },
    "pt_mt": {
        "track": "pt-mt-extract",
        "schema_file": "pt_mt.schema.json",
        "fn": generate_pt_mt_document,
    },
    "pmi": {
        "track": "pmi-extract",
        "schema_file": "pmi.schema.json",
        "fn": generate_pmi_document,
    },
    "hardness_ferrite": {
        "track": "ht-ft-extract",
        "schema_file": "hardness_ferrite.schema.json",
        "fn": generate_hardness_ferrite_document,
    },
    "hydro_vt": {
        "track": "hydro-vt-extract",
        "schema_file": "hydro_vt.schema.json",
        "fn": generate_hydro_vt_document,
    },
}

# Interleaved 20-slot empirical calibration mix derived from real-world QC corpus audit:
#   3/20 (15%) digital-clean (L0)
#   6/20 (30%) raster-clean (L1)
#   6/20 (30%) scan-light (L2, half with qc_annotations)
#   5/20 (25%) stress-test tail (scan-bad, bilevel_fax, multi_gen_copy+qc, camera_photo, misoriented_scan)
_EMPIRICAL_MIX_SCHEDULE: tuple[tuple[int, dict[str, object]], ...] = (
    (0, {}),
    (1, {}),
    (2, {}),
    (3, {}),
    (1, {}),
    (2, {"qc_annotations": True}),
    (1, {"bilevel_fax": True}),
    (0, {}),
    (1, {}),
    (2, {}),
    (2, {"multi_gen_copy": True, "qc_annotations": True}),
    (1, {}),
    (2, {"qc_annotations": True}),
    (1, {"camera_photo": True}),
    (0, {}),
    (1, {}),
    (2, {}),
    (2, {"misoriented_scan": "CYCLE"}),
    (1, {}),
    (2, {"qc_annotations": True}),
)


def _empirical_profile_for_index(idx: int) -> tuple[int, dict[str, object]]:
    lvl, raw = _EMPIRICAL_MIX_SCHEDULE[idx % len(_EMPIRICAL_MIX_SCHEDULE)]
    flags = dict(raw)
    if flags.get("misoriented_scan") == "CYCLE":
        cycle_idx = idx // len(_EMPIRICAL_MIX_SCHEDULE)
        flags["misoriented_scan"] = MISORIENTED_SCAN_MODES[cycle_idx % len(MISORIENTED_SCAN_MODES)]
    return lvl, flags


def validate_seed_prefix(seed_prefix: str, *, allow_non_practice: bool = False) -> None:
    clean = seed_prefix.strip().lower()
    if not clean:
        raise ValueError("seed_prefix must not be empty")
    if clean.startswith("holdout"):
        raise ValueError("Refusing to bundle holdout-* seeds in a public pack; keep holdout seeds inside weldpoint-hidden.")
    if not allow_non_practice and not clean.startswith("practice-"):
        raise ValueError(
            f"Public packs require a 'practice-' seed prefix (got {seed_prefix!r}). "
            "Pass --allow-non-practice only for private training datasets."
        )


def build_pack(
    doc_type: str,
    out_zip: Path | str,
    *,
    count: int = 8,
    seed_prefix: str | None = None,
    levels: tuple[int, ...] = (0, 1, 2, 3),
    include_pngs: bool = False,
    allow_non_practice: bool = False,
    empirical_mix: bool = False,
    bilevel_fax: bool = False,
    camera_photo: bool = False,
    qc_annotations: bool = False,
    multi_gen_copy: bool = False,
    misoriented_scan: str | None = None,
) -> dict:
    """Build a deterministic ZIP pack containing inputs/, truth/, schema.json, and manifest.json."""
    if doc_type not in DOC_TYPES:
        raise ValueError(f"Unsupported doc_type {doc_type!r}; expected one of {list(DOC_TYPES)}")
    if count < 1 or count > 2000:
        raise ValueError("count must be between 1 and 2000")

    explicit_misorient = parse_misoriented_scan(misoriented_scan)
    cfg = DOC_TYPES[doc_type]
    prefix = seed_prefix or f"practice-{doc_type}"
    validate_seed_prefix(prefix, allow_non_practice=allow_non_practice)

    out_path = Path(out_zip)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    schema_path = SCHEMAS_DIR / cfg["schema_file"]
    schema_bytes = schema_path.read_bytes()

    entries = []
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("schema.json", schema_bytes)
            for idx in range(count):
                if empirical_mix:
                    lvl, item_flags = _empirical_profile_for_index(idx)
                else:
                    lvl = levels[idx % len(levels)]
                    item_flags = {}

                eff_bilevel = bool(bilevel_fax or item_flags.get("bilevel_fax", False))
                eff_camera = bool(camera_photo or item_flags.get("camera_photo", False))
                eff_qc = bool(qc_annotations or item_flags.get("qc_annotations", False))
                eff_multigen = bool(multi_gen_copy or item_flags.get("multi_gen_copy", False))
                eff_misorient = explicit_misorient or item_flags.get("misoriented_scan")

                seed = f"{prefix}-{idx + 1:04d}"
                doc_id = f"{seed}_L{lvl}_{LEVEL_NAMES[lvl]}"
                meta = cfg["fn"](
                    seed,
                    work / doc_id,
                    level=lvl,
                    save_png=include_pngs,
                    bilevel_fax=eff_bilevel,
                    camera_photo=eff_camera,
                    qc_annotations=eff_qc,
                    multi_gen_copy=eff_multigen,
                    misoriented_scan=eff_misorient,
                )

                pdf_src = Path(meta["pdf_path"])
                truth_src = Path(meta["truth_path"])
                pdf_arc = f"inputs/{doc_id}.pdf"
                truth_arc = f"truth/{doc_id}.truth.json"
                zf.write(pdf_src, pdf_arc)
                zf.write(truth_src, truth_arc)

                png_arcs: list[str] = []
                if include_pngs:
                    for page_meta in meta["degradation"]["pages"]:
                        p_path = page_meta.get("png_path")
                        if p_path:
                            p_file = Path(p_path)
                            arc = f"inputs_png/{doc_id}_p{page_meta['page_index'] + 1:02d}.png"
                            zf.write(p_file, arc)
                            png_arcs.append(arc)

                entries.append({
                    "doc_id": doc_id,
                    "seed": seed,
                    "track": cfg["track"],
                    "template": meta["template"],
                    "quality_level": lvl,
                    "quality_level_name": LEVEL_NAMES[lvl],
                    "applied_artifacts": list(meta["degradation"].get("applied_artifacts", [])),
                    "input_pdf": pdf_arc,
                    "input_pngs": png_arcs,
                    "truth_json": truth_arc,
                })

            # Runner manifest intentionally omits truth paths so workers never see truth
            runner_manifest = {
                "pack_version": 1,
                "doc_type": doc_type,
                "track": cfg["track"],
                "seed_prefix": prefix,
                "count": len(entries),
                "schema_file": "schema.json",
                "items": [
                    {
                        "doc_id": e["doc_id"],
                        "quality_level": e["quality_level_name"],
                        "input_pdf": e["input_pdf"],
                        "input_pngs": e["input_pngs"],
                    }
                    for e in entries
                ],
            }
            full_manifest = {
                "pack_version": 1,
                "doc_type": doc_type,
                "track": cfg["track"],
                "seed_prefix": prefix,
                "count": len(entries),
                "schema_file": "schema.json",
                "items": entries,
            }
            zf.writestr("manifest.json", json.dumps(runner_manifest, indent=2) + "\n")
            zf.writestr("truth/truth_manifest.json", json.dumps(full_manifest, indent=2) + "\n")
            readme = (
                f"WeldPoint Synthetic Pack ({cfg['track']})\n"
                f"Seed prefix: {prefix}\n"
                f"Documents: {len(entries)} (stratified across levels {[LEVEL_NAMES[l] for l in levels]})\n\n"
                "How to use safely:\n"
                "- Give your AI model ONLY files in inputs/ (or inputs_png/) and schema.json.\n"
                "- Keep truth/ separate from the model and score predictions offline.\n"
                "- All documents are 100% synthetic; not valid for fabrication or production QA.\n"
            )
            zf.writestr("README.txt", readme)

    return {"out_zip": str(out_path), "track": cfg["track"], "count": len(entries)}


def parse_doc_types(raw: str) -> list[str]:
    """Parse ``--doc-types`` value (``'all'`` or comma-separated doc type names)."""
    cleaned = raw.strip().lower()
    if cleaned == "all":
        return list(DOC_TYPES.keys())
    items = [tok.strip() for tok in cleaned.split(",") if tok.strip()]
    if not items:
        raise ValueError("doc_types must not be empty")
    invalid = [it for it in items if it not in DOC_TYPES]
    if invalid:
        raise ValueError(f"Unsupported doc_types {invalid!r}; expected 'all' or subset of {list(DOC_TYPES)}")
    # Preserve order while deduplicating
    return list(dict.fromkeys(items))


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__)
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--doc-type", choices=list(DOC_TYPES), help="Single QVD document type to bundle")
    group.add_argument(
        "--doc-types",
        help="Comma-separated doc types (e.g. 'wpq,wps') or 'all' to build packs across all 11 QVD types",
    )
    p.add_argument("--out", type=Path, required=True, help="Output .zip path (or output directory when bundling multiple doc types)")
    p.add_argument("--count", type=int, default=8, help="Number of documents (default 8 = 2 per level)")
    p.add_argument("--seed-prefix", default=None, help="Must start with 'practice-' for public packs")
    p.add_argument("--include-pngs", action="store_true", help="Also bundle per-page PNG renders in inputs_png/")
    p.add_argument("--allow-non-practice", action="store_true", help="Allow train-* prefix for private training")
    p.add_argument(
        "--empirical-mix",
        action="store_true",
        help="Use empirical 15/30/30/25 quality & stress-test stratification (digital/raster/scan+qc/stress tail)",
    )
    add_empirical_degrade_cli_args(p)
    args = p.parse_args(argv)

    targets = [args.doc_type] if args.doc_type else parse_doc_types(args.doc_types)
    if len(targets) == 1:
        res = build_pack(
            targets[0],
            args.out,
            count=args.count,
            seed_prefix=args.seed_prefix,
            include_pngs=args.include_pngs,
            allow_non_practice=args.allow_non_practice,
            empirical_mix=args.empirical_mix,
            bilevel_fax=args.bilevel_fax,
            camera_photo=args.camera_photo,
            qc_annotations=args.qc_annotations,
            multi_gen_copy=args.multi_gen_copy,
            misoriented_scan=args.misoriented_scan,
        )
        print(json.dumps(res, indent=2))
        return

    results = []
    out_is_zip = args.out.suffix.lower() == ".zip"
    for dt in targets:
        dt_out = (
            args.out.with_name(f"{args.out.stem}_{dt}.zip")
            if out_is_zip
            else args.out / f"practice-{dt}.zip"
        )
        dt_prefix = f"{args.seed_prefix}-{dt}" if args.seed_prefix else None
        results.append(
            build_pack(
                dt,
                dt_out,
                count=args.count,
                seed_prefix=dt_prefix,
                include_pngs=args.include_pngs,
                allow_non_practice=args.allow_non_practice,
                empirical_mix=args.empirical_mix,
                bilevel_fax=args.bilevel_fax,
                camera_photo=args.camera_photo,
                qc_annotations=args.qc_annotations,
                multi_gen_copy=args.multi_gen_copy,
                misoriented_scan=args.misoriented_scan,
            )
        )
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
