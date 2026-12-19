# WeldBench-Agents run details and release boundary

A leaderboard row links to one static run page at
`/weldbench/agents/runs/<public-run-id>/`. The ID identifies a released result,
not a drawing, filename, private job ID or dataset location. The page and the
leaderboard must come from the same approved export. Keep design examples
visibly illustrative and separate from measured results. No endpoint for
interactive grading or resubmitting changes against the holdout.

## What a reader should learn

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
- **Run conditions:** dataset/protocol release, exact model and provider (or
  local runtime), mapping skill and OpenCode versions, drawings attempted
  and completed, retry count, elapsed time, settled billed total including
  failures/retries, and cost per 1,000 attempted drawings. Unknown cost is
  not zero. Include the supplied-BOM policy; table extraction is not scored.

Apply the frozen scoring policy to malformed/missing predictions, review
disposition and zero-weld sheets. Report review and execution failures
separately from weld predictions. A low placement score is not automatically
a joint-type failure, and an over-prediction can mask a missed weld in the
net count.

## What leaves the private evaluator

Publish only the approved run-level summary. Start at whole-suite resolution:
no per-sheet rows, IDs, counts, coordinates, crops, overlays, or predictions.
No gold, BOMs, drawing hashes, source or storage URLs, raw prompts, logs or
credentials. If breakdowns by scenario are useful later, fix broad buckets
before scoring, set a minimum cohort size, and check that published totals,
subtotals and version comparisons cannot reveal a small bucket by subtraction.
Don't release official diagnostics from the tiny development pilot. To
illustrate an error with a drawing, generate a separate public SpoolLab
practice specimen that was never in the holdout.

## How two repos keep the run blind

1. **Public operator repo:** runbook, input/output contracts, pinned public
   mapping skill, practice materials, research and site. Keep the official
   scorer out of this repo and out of the operator checkout. The laptop's
   Codex supervisor launches isolated OpenCode attempts; provide each attempt
   only its read-only image and BOM plus public instructions via a private,
   temporary handoff outside the Git checkout. It writes predictions to a
   separate private output location. Neither sees gold or private evaluator
   code, mounts, credentials or intermediate scores. Use no private repo
   credential on the laptop and no privileged Git identity in a model session.
2. **Private evaluator:** receive only the intended prediction and run
   metadata artifacts through a controlled handoff. Score offline against
   sealed gold in `weldpoint-hidden` or a private evaluator workspace. Verify
   usage and generate a new, strictly typed and allowlisted run-summary JSON
   from scratch in an empty staging directory. Ignore unknown input artifacts;
   never copy the run folder, follow artifact links or scrape a web page.
   Review the exact output before any public push. Reject extra fields and
   unexpected files, and review display text for private data. Do not provide
   per-case feedback or a live scoring interface to the operator.
3. **Public site:** accept only the approved export via a maintainer-reviewed
   PR, render the HTML and the leaderboard from it, and deploy only the
   intended static build directory. Public CI should never fetch official
   inputs or score a run. Keep public write/deploy credentials separate from
   blind execution. Treat preview URLs and unmerged branches as public.

`.gitignore` is a backup against accidentally staging untracked files, not an
access control: it doesn't cover tracked files, another uploader, past
commits or deployments. Don't rely on guess-resistant URLs, deleting files
after upload or cleaning a mixed run directory. Test the publication boundary
with a synthetic canary: extra keys, drawing files, links and paths outside
the export must never appear in the committed diff or delivered site.

References: [Git ignore semantics](https://git-scm.com/docs/gitignore) and
[Cloudflare Pages preview access](https://developers.cloudflare.com/pages/configuration/preview-deployments/).
