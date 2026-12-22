# Benchmark run details and release boundary

A leaderboard row links to one static run page at
`/benchmarks/<track>/runs/<public-run-id>/`. The ID identifies a released
result, not a drawing, document, filename, private job ID or dataset location.
The page and the leaderboard must come from the same approved export. Keep
design examples visibly illustrative and separate from measured results. No
endpoint for interactive grading or resubmitting changes against the holdout.

## What a reader should learn

### WeldBench tracks (`weldbench-agents`, `weldbench-oneshot`, `weldbench-grounding`)

- **Count:** show expected vs. proposed welds in aggregate. Once the release
  cohort is large enough, show the share of completed drawings with exact,
  under, and over counts. Report failed attempts separately; never silently
  drop them from headline scoring or cost. A model can have the right count
  even when its points are in the wrong places.
- **Location:** placement precision/recall and F1, with unmatched predictions
  and missed gold joints. This tests location even when count looks right.
  Describe it as placement error, not proof of what the model reasoned.
- **Weld details:** among uniquely location-matched points from a fixed,
  deterministic, location-only assignment, show joint-type accuracy and
  separate NPS and schedule/rating accuracy where verified gold exists.
  Show the denominators and null/unavailable values. Multiple attribute
  errors can belong to the same matched point; don't sum them as unique
  failures. Keep the official full-record F1 and its scorer unchanged.

### Document Extraction tracks (`mtr-extract`, `wps-extract`, `rt-extract`, `pwht-extract`)

- **Validity & coverage:** JSON validity rate, schema validity rate,
  truncation rate, and failed/unparseable document attempts (kept in the
  cost and attempt denominators).
- **Field & table accuracy:** normalized scalar accuracy, list set-F1,
  keyed table-row matching precision/recall/F1 (e.g., heat/chemistry rows on
  MTRs, weld disposition rows on RT reports), and per-critical-field accuracy.
- **Exact vs. normalized:** report normalized match (case, whitespace, unit/quote
  normalization) alongside exact match to distinguish semantic errors from
  formatting drift.

### Shared run conditions (all 7 tracks)

- Dataset/protocol release, exact model and provider (or local runtime),
  skill/prompt and runner versions, items attempted and completed, retry count,
  median/p90 elapsed seconds per item, settled billed total including
  failures/retries, and cost per 1,000 attempted items. Unknown cost is not
  zero. For local runs, report hardware, electricity rate, and measured
  Wh/item separately from hosted API spend.

Apply the frozen scoring policy to malformed/missing predictions, review
disposition and zero-weld sheets. Report review and execution failures
separately from predictions.

## What leaves the private evaluator

Publish only the approved run-level summary. Start at whole-suite resolution:
no per-sheet or per-document rows, IDs, counts, coordinates, crops, overlays,
or predictions. No gold, BOMs, document hashes, source or storage URLs, raw
prompts, logs or credentials. If breakdowns by scenario or difficulty tier
(e.g., CAD render vs. scanned vs. hand-drawn) are useful later, fix broad
buckets before scoring, set a minimum cohort size, and check that published
totals, subtotals and version comparisons cannot reveal a small bucket by
subtraction. To illustrate an error, generate a separate public `practice-*`
specimen that was never in the holdout.

## How two repos keep the run blind

1. **Public operator repo (`weldpoint-public`):** runbooks, input/output
   contracts, pinned public skills/prompts, public `practice-*` generators,
   research notes, and the static site. Keep the official scorers and holdout
   seeds out of this repo and out of operator checkouts.
2. **Private evaluator (`weldpoint-hidden`):** sealed `holdout-*` generator
   seeds, frozen manifests, answer keys, offline scorers, and review staging.
   Receive only prediction and run metadata artifacts through a controlled
   handoff. Verify usage and generate a new, strictly typed and allowlisted
   run-summary JSON from scratch in an empty staging directory. Ignore unknown
   input artifacts; never copy the run folder, follow artifact links or scrape
   a web page. Review the exact output before any public push. Reject extra
   fields and unexpected files, and review display text for private data.
3. **Public site:** accept only the approved export via a maintainer-reviewed
   PR, render the HTML and leaderboards from it via `scripts/build.py`, verify
   via `scripts/check.py`, and deploy only `dist/`. Public CI should never
   fetch official inputs or score a run.

`.gitignore` is a backup against accidentally staging untracked files, not an
access control. Test the publication boundary with a synthetic canary: extra
keys, drawing/document files, links and paths outside the export must never
appear in the committed diff or delivered site.

References: [Git ignore semantics](https://git-scm.com/docs/gitignore) and
[Cloudflare Pages preview access](https://developers.cloudflare.com/pages/configuration/preview-deployments/).
