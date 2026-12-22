# WeldPoint

Public source for **weldpoint.ai** — industrial QC AI benchmarks, seed-derived synthetic data generators with JSON ground truth, and open-weight specialist model research by the [qcdatabase.ai](https://qcdatabase.ai) team.

All benchmark values currently in this preview are fictional (`status: illustrative` or `status: planned`). This repository contains no proprietary client drawings, client QC documents, blind holdout images, or answer keys.

## Site architecture

Top-level navigation is organized into three sections:

- **Home** (`dist/index.html`): Weld mapping demo overlay, dual-path strategy (frontier workflows + small energy-efficient Hugging Face specialist models), and quick links to Benchmarks and Generators.
- **Benchmarks** (`dist/benchmarks/index.html`): Seven separate benchmark tracks driven from `data/benchmarks.json`:
  - **Piping Isometric Weld Mapping:**
    - `WeldBench-Agents` (`dist/benchmarks/weldbench-agents/index.html`, example run at `runs/example/index.html`)
    - `WeldBench-OneShot` (`dist/benchmarks/weldbench-oneshot/index.html`)
    - `WeldBench-Grounding` (`dist/benchmarks/weldbench-grounding/index.html`)
  - **QC Document Data Extraction:**
    - `MTR-Extract` (`dist/benchmarks/mtr-extract/index.html`)
    - `WPS-Extract` (`dist/benchmarks/wps-extract/index.html`)
    - `RT-Extract` (`dist/benchmarks/rt-extract/index.html`)
    - `PWHT-Extract` (`dist/benchmarks/pwht-extract/index.html`)
    - `Cal-Extract` (`dist/benchmarks/cal-extract/index.html`)
- **Generators** (`dist/generators/index.html`):
  - **SpoolLab** (`dist/generators/spoollab/index.html`): Seed-derived synthetic PCF files, rendered isometric drawings (CAD -> scanned -> hand-drawn tiers), and weld JSON truth.
  - **pcf2iso** (`dist/generators/pcf2iso/index.html`): Deterministic Python PCF-to-isometric PDF renderer (zero AI tokens), with original condensate header showcase.
  - **QC Document Generators** (`dist/generators/documents/index.html`): Seed-derived synthetic MTR, WPS, RT-Report, and PWHT PDFs/scans with paired JSON ground truth.
- **Legacy route redirects:** `dist/weldbench/`, `dist/weldbench/agents/`, `dist/spoollab/`, and `dist/renderer/` redirect cleanly to the new structure.

## Local preview and verification

```sh
python3 scripts/build.py
python3 scripts/check.py
node scripts/check-animation.cjs
python3 -m unittest discover -s benchmark -v
python3 -m http.server 8000 --directory dist
```

## Synthetic data & three-way seed partitioning

Real industrial drawings and QC records are proprietary and cannot be used for training or public benchmarking. Every synthetic generator uses deterministic seeds partitioned into three disjoint namespaces:

1. `practice-*` — public self-test packs for our team, clients, and clients' clients.
2. `train-*` — large-scale synthetic training data for compact, energy-efficient specialist models.
3. `holdout-v<major>.<minor>-*` — sealed exclusively inside `weldpoint-hidden` for blind leaderboard scoring.

## Runner contract & integrity

Freeze the benchmark version, skill/prompt, input manifest, prediction schema, review policy, and limits before any official run.

- **WeldBench-Agents:** Start one fresh isolated OpenCode session per drawing with one image, its supplied BOM, pinned instructions/skill, and schema; never mount hidden gold, source PCFs, or `pcf2iso`. See [WeldBench-Agents integrity rules](ops/weldbench-agents-integrity.md).
- **WeldBench-OneShot & Document Extract (`MTR/WPS/RT/PWHT-Extract`):** Single stateless structured-output request per item with pinned prompt/schema.
- **WeldBench-Grounding:** Direct visual point/box grounding models or lightweight grounder + qualifier pipelines, separating localization-only F1 from full-record F1.
- **Cost, speed, and energy:** Reconcile every hosted request (including retries and failed items) against provider billing records; mark unverifiable costs `null` (unknown). Report median/p90 latency and, for local hardware runs, measured wall-meter Wh/item separately from hosted API pricing.

[OpenCode CLI](https://opencode.ai/docs/cli/commands) ·
[OpenCode permissions](https://opencode.ai/docs/permissions/) ·
[OpenRouter generation records](https://openrouter.ai/docs/api/api-reference/generations/get-generation)

## Splash drawing

The homepage uses an original non-benchmark PCF, `src/hero/hero-spool.pcf`,
rendered with `pcf2iso` at `f441e690ad889c1f34ae88b90fc0e35a6aa61f19`.
Each of its six labeled butt welds is the shared endpoint of a pipe and
an elbow tangent.

```sh
mkdir -p /tmp/weldpoint-hero
cp src/hero/hero-spool.pcf src/hero/crop_hero.py /tmp/weldpoint-hero/
python /path/to/pcf2iso/scripts/render_iso.py /tmp/weldpoint-hero/hero-spool.pcf --hide-weld-summary --out-dir /tmp/weldpoint-hero
python /tmp/weldpoint-hero/crop_hero.py
python scripts/assemble_hero.py /tmp/weldpoint-hero src/hero/label-offsets.json
python scripts/check.py
```

## Operator queue, research, and publication contracts

- [Operator workflow and isolation](ops/README.md)
- [WeldBench-Agents integrity and disqualification rules](ops/weldbench-agents-integrity.md)
- [Benchmark export contract](benchmark/README.md)
- [Run detail and release boundary](benchmark/run-details.md)
- [Proposed research assignment 0001](ops/queue/0001-model-shortlist.md)
- [Model research and license checklist](research/README.md)
