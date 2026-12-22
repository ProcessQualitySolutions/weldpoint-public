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
from generators.degrade import LEVEL_NAMES
from generators.mtr import generate_mtr_document
from generators.pwht import generate_pwht_document
from generators.rt import generate_rt_document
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
    "pwht": {
        "track": "pwht-extract",
        "schema_file": "pwht.schema.json",
        "fn": generate_pwht_document,
    },
}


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
) -> dict:
    """Build a deterministic ZIP pack containing inputs/, truth/, schema.json, and manifest.json."""
    if doc_type not in DOC_TYPES:
        raise ValueError(f"Unsupported doc_type {doc_type!r}; expected one of {list(DOC_TYPES)}")
    if count < 1 or count > 2000:
        raise ValueError("count must be between 1 and 2000")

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
                lvl = levels[idx % len(levels)]
                seed = f"{prefix}-{idx + 1:04d}"
                doc_id = f"{seed}_L{lvl}_{LEVEL_NAMES[lvl]}"
                meta = cfg["fn"](seed, work / doc_id, level=lvl, save_png=include_pngs)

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


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--doc-type", required=True, choices=list(DOC_TYPES))
    p.add_argument("--out", type=Path, required=True, help="Output .zip path")
    p.add_argument("--count", type=int, default=8, help="Number of documents (default 8 = 2 per level)")
    p.add_argument("--seed-prefix", default=None, help="Must start with 'practice-' for public packs")
    p.add_argument("--include-pngs", action="store_true", help="Also bundle per-page PNG renders in inputs_png/")
    p.add_argument("--allow-non-practice", action="store_true", help="Allow train-* prefix for private training")
    args = p.parse_args()
    res = build_pack(
        args.doc_type,
        args.out,
        count=args.count,
        seed_prefix=args.seed_prefix,
        include_pngs=args.include_pngs,
        allow_non_practice=args.allow_non_practice,
    )
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
