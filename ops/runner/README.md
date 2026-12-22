# WeldPoint Benchmark Runners

Public, stateless launchers and configuration examples. Never commit API keys,
official holdout documents/drawings, answer keys, or raw transcripts here.

## QC Document Extraction Runner (`run_extraction.py`)

Pure Python 3.9+ stdlib runner covering all 5 document extraction tracks
(`cal-extract`, `mtr-extract`, `rt-extract`, `wps-extract`, `pwht-extract`).
Reads only `manifest.json`, `schema.json`, and input PDFs/PNGs — never mounts
`truth/` or `weldpoint-hidden`.

### 1. Dry-run verification ($0, offline)

```sh
python -m generators.pack --doc-type calibration --count 8 --include-pngs --out tmp/practice-cal.zip
# Unzip to tmp/practice-cal/ (remove truth/ before handing to any worker)
python -m ops.runner.run_extraction --pack-dir tmp/practice-cal --out tmp/cal-dryrun.json --model dry-run --dry-run
```

### 2. Local OpenAI-compatible VLM preflight ($0 API spend)

```sh
python -m ops.runner.run_extraction \
  --pack-dir tmp/practice-cal \
  --out tmp/cal-qwen3vl8b.json \
  --model Qwen/Qwen3-VL-8B-Instruct \
  --endpoint http://127.0.0.1:8000/v1/chat/completions \
  --input-mode images
```

### 3. Spending-capped OpenRouter hosted run (max 2 frontier models in tight-budget phase)

```sh
python -m ops.runner.run_extraction \
  --pack-dir /private/holdout/cal-v1 \
  --out /private/runs/cal-sonnet.json \
  --model anthropic/claude-sonnet-4.5 \
  --input-mode pdf \
  --max-usd 5.00 \
  --resume
```

Score private prediction files offline inside `weldpoint-hidden/evaluator/score_extraction.py`,
then promote only human-reviewed allowlisted JSON via `benchmark/export_results.py`.

## WeldBench-Agents Runner (planned)

Isolated OpenCode launcher for piping isometric weld mapping. See
[../weldbench-agents-integrity.md](../weldbench-agents-integrity.md) for VM
isolation, OpenCode permission pinning, and anti-reconstruction rules.

## Run tests

```sh
python3 -m unittest discover -s ops/runner -v
```
