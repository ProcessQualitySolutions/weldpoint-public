# WeldPoint model research

Start with the smallest model that can reliably find and qualify pipe welds from a raster isometric and supplied BOM. Compare two approaches: a vision-language model that emits full weld records, and a lightweight grounder paired with a BOM-aware qualifier. Keep localization-only results separate from WeldBench-Agents full-record scores.

## What to record for each candidate

- Exact model and revision, source model card, and weights and code licenses. Link primary sources and record the date checked.
- Whether the model permits commercial use, fine-tuning, redistribution of adapters, merged weights and quantized weights, and free hosted inference. Record attribution, use restrictions and unclear terms separately. An open model card does not mean the weights are redistributable.
- Training-data and dependency provenance, plus any limits on distribution. Track rights separately for code, weights, generated data and examples. Do not use client PCFs or drawings.
- Image handling: effective input resolution, crops, point output and coordinate conventions. Verify small weld marks and item callouts survive preprocessing.
- Practical limits: measured peak VRAM, end-to-end seconds per drawing and, when available, wall energy per drawing. Start with one RTX 3090; assess adapter training on four RTX 3090s only after a candidate clears the quality and license gates.
- Quality: placement precision and recall, joint type, size and schedule/rating, and full-record F1. Include zero-weld sheets and nearly identical branches that require different answers from the supplied BOM.

Mark each result as **documented**, **measured**, or **unknown**. Cite the source for any licensing conclusion. Compare on public synthetic practice fixtures first; any official holdout is scored separately and never used to tune the model, prompt or thresholds. Release only after a maintainer verifies rights for the exact artifacts being shipped.

The first research assignment is in [the public operator queue](../ops/queue/0001-model-shortlist.md).
