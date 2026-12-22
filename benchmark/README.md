# WeldPoint publication starter

Offline Python 3.9+ allowlisted exporter. No inference, network, deployment, or dependencies.

```sh
python3 -m unittest discover -s benchmark -v
python3 benchmark/export_results.py benchmark/examples/illustrative-runs.json /tmp/weldbench-v1-demo.json --allow-illustrative
python3 benchmark/export_results.py benchmark/examples/illustrative-v2-runs.json /tmp/mtr-v2-demo.json --allow-illustrative
python3 benchmark/export_results.py /private/staging/reviewed-runs.json /tmp/reviewed-export.json
```

Choose a fresh output filename: the CLI refuses to overwrite an existing file.
Nothing is copied into a site automatically. Illustrative examples contain
invented numbers and must never be promoted as live results.

## Ownership and promotion

- **Private evaluator repo (`weldpoint-hidden`):** sealed `holdout-*` generator
  seeds, frozen manifests, answer keys, predictions, raw CLI/usage logs,
  reviewer records, and offline scorers for all seven tracks. Match, score,
  reconcile provider billing, and stage the allowlisted batch there.
- **Public repo (`weldpoint-public`):** static site, `scripts/build.py`,
  `scripts/check.py`, `data/benchmarks.json`, and reviewed aggregate JSON
  exports. Keep illustrative mockups strictly separate from reviewed results.
- **Boundary:** only promote exporter output after a human verifies numbers,
  provenance, and display names. Do not put credentials, raw logs, answer keys,
  per-item metrics/truth/images/documents, hidden IDs, or proprietary files in
  the public repo or site build. See [run-details.md](run-details.md) for the
  aggregate run-detail page contract.

## Reviewed input contracts

Strict JSON allowlists reject unknown or private keys at every level.

### Schema version 2 (canonical for all 7 tracks)

See `examples/illustrative-v2-runs.json`. Supported tracks:

- Weld mapping (`unit: "drawings"`): `weldbench-agents` (`full_record_f1`),
  `weldbench-oneshot` (`full_record_f1`), `weldbench-grounding` (`placement_f1`)
- QC document extraction (`unit: "documents"`): `mtr-extract`, `wps-extract`,
  `rt-extract`, `pwht-extract`, `cal-extract` (all `extraction_f1`)

Required per-run fields: `name`, `primary_score` (`0..1` or `null`),
`billed_usd` (actual settled USD including retries/failures, or `null` — never
coerced to zero), `attempted_items` (integer >= 1, including failed items),
and `color` (`#RRGGBB`). Optional allowlisted fields: `median_seconds`,
`runtime_type` (`"hosted"` | `"local"`), `wh_per_item` (only allowed when
`runtime_type == "local"`), and `run_id` (URL slug for `/benchmarks/<track>/runs/<run_id>/`).

### Schema version 1 (legacy compatibility)

Retained for existing `examples/illustrative-runs.json` (`agents`, `controlled_bom`)
with `full_record_f1` and `attempted_drawings`.
