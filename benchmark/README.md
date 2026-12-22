# WeldPoint publication starter

Offline Python 3.9+ exporter. No inference, network, deployment, or dependencies.

```sh
python3 -m unittest -v
python3 export_results.py examples/illustrative-runs.json /tmp/weldbench-demo.json --allow-illustrative
python3 export_results.py /private/staging/reviewed-runs.json /tmp/weldbench-reviewed.json
```

Choose a fresh output filename: the CLI refuses to overwrite an existing file.
Nothing is copied into a site automatically. The supplied example and its
export are explicitly marked illustrative, contain invented numbers, and must
not be promoted as live results.

For the proposed per-run diagnostic page and release checks, see
[WeldBench run details](run-details.md). This exporter is not the official scorer.

## Ownership and promotion

- **Private evaluator repo/workspace:** frozen inputs and manifest, answer
  keys, predictions, raw CLI/usage logs, reviewer records, and evaluator.
  Match and score there. Aggregate and confirm the billed provider ledger,
  then have a person review the complete allowlisted batch.
- **Public `weldpoint-public` repo:** static splash page and WeldBench page;
  the charts load only a reviewed aggregate export in `data/results.json`.
  This exporter and mock fixtures may live in the public repo if wanted.
  Keep the current illustrative dataset separate from reviewed data.
- **Boundary:** only promote the exporter output after a human verifies
  numbers, provenance, and display names. Do not put credentials, raw logs,
  answer keys, per-drawing metrics/truth/images, hidden IDs, or private
  artifacts in the public repo, site build, or site CI. The allowlist rejects
  extra fields at every level; it cannot authenticate reviewer approval or
  tell whether a display name is sensitive. Set `status: reviewed` only as
  part of the private approval step. Do not use the public deploy to grade.

## Reviewed input contract

Strict JSON; see `examples/illustrative-runs.json` for exact keys. One batch
identifies a benchmark version and track: `agents` or `controlled_bom`.
One row per candidate/workflow display label. `full_record_f1` is 0–1 or
`null` (undefined or withheld), not a percentage string. `billed_usd` is the
**actual billed USD** summed across all model requests, including retries,
failed attempts, or auxiliary requests in the recorded run. Use `null` if
the total cannot be reconciled, not zero. Use numeric `0` only for confirmed
zero bill; local electricity estimates are not provider charges and are not
accepted here. `attempted_drawings` is the number of drawings begun in that
run, including failed drawings, not API call count or only successful draws.
`billed_usd_per_1000` is computed from billed USD × 1,000 / attempted drawings.
The output preserves the unrounded billed total and rounds the normalized
figure to six decimal places, half up. Site rendering should leave unknown
cost blank or label it unknown and exclude unknown-cost or unknown-F1 rows
from the cost-vs-quality plot; do not coerce null into zero. No conversion or
energy calculation is performed.

The output follows the existing site's aggregate chart shape (top-level
metric/currency and `charts` list) and adds the version and the explicit
normalized cost field. The current preview was not changed.

