# 0001 · First WeldPoint Model Shortlist & Tight-Budget Baseline Plan

- **Date checked:** 2026-12-22
- **Assignment:** [ops/queue/0001-model-shortlist.md](../ops/queue/0001-model-shortlist.md)
- **Scope:** Desk research only — no weights downloaded, no inference run, no money spent, and no private datasets touched.
- **Evidence legend:** Every claim below is marked **documented** (verified from primary model cards / official docs), **measured** (observed on our hardware — none yet), or **unknown** (must be verified during practice preflight).

---

## 1. Executive Recommendation & Ordering

| Priority | Category | Candidate(s) | License (Documented) | Fits 1× RTX 3090 (24 GB) | Role in WeldPoint |
|---|---|---|---|---|---|
| **1 (Try first)** | Small VLM (1× 3090) | `Qwen/Qwen3-VL-8B-Instruct` (plus `Qwen/Qwen3-VL-4B-Instruct` sibling) | **Apache 2.0** (clean) | **Documented estimate:** Yes (BF16 / FP8 / INT4); **measured:** unknown | First local baseline across `WeldBench-OneShot`, `WeldBench-Grounding`, and `*-Extract`; primary **Hugging Face fine-tune base** |
| **2** | Small native point-grounder | `allenai/Molmo2-4B` / `allenai/Molmo2-8B` (and `allenai/Molmo-7B-D-0924`) | **Apache 2.0 weights, BUT upstream third-party dataset caveats** | **Documented estimate:** Yes (4B ~10–12 GB, 8B ~16–20 GB BF16, sensitive to crop count); **measured:** unknown | Benchmark baseline on `WeldBench-Grounding` (localization-only + BOM qualifier); **hold on commercial HF redistribution** until dataset rights are cleared |
| **3** | Larger open-weight VLM reference | `Qwen/Qwen3-VL-30B-A3B-Instruct` (MoE, ~3B active) & `Qwen/Qwen3-VL-32B-Instruct` (dense) | **Apache 2.0** (clean) | **Documented estimate:** 30B-A3B / 32B need 4-bit quant for 1× 3090, or 2–4× 3090 for FP8/BF16; **measured:** unknown | Open-weight ceiling reference (local multi-GPU or low-cost OpenRouter); 30B-A3B is a compelling low-active-FLOP specialist option |

**Why this order:**
1. **Start with `Qwen/Qwen3-VL-8B-Instruct` (and test `4B` beside it)** because it clears the **commercial + redistribution license gate cleanly** (pure Apache 2.0), natively outputs normalized **2D bounding boxes and points (`0–1000`)**, fuses multi-level ViT features (**DeepStack**) to preserve tiny weld symbols and item callouts, fits a single RTX 3090, and applies to **both** weld mapping and QC document extraction (`MTR`, `WPS`, `RT`, `PWHT`).
2. **Test `Molmo2-4B` / `Molmo2-8B` second** strictly on `WeldBench-Grounding` to measure whether a multi-crop native point-grounder beats Qwen3-VL on dense weld coordinate localization — while keeping its upstream dataset license caveat isolated from any commercial/redistributed Hugging Face specialist release.
3. **Use `Qwen/Qwen3-VL-30B-A3B-Instruct` (MoE) or `Qwen3-VL-32B-Instruct` third** as the open-weight ceiling reference (preferring Apache-2.0 Qwen3-VL over `Qwen/Qwen2.5-VL-72B-Instruct`, which uses the custom Qwen License with a 100M MAU commercial clause).

---

## 2. Detailed Candidate Comparison

### Candidate 1: `Qwen/Qwen3-VL-8B-Instruct` (and `Qwen/Qwen3-VL-4B-Instruct`)

- **Primary sources (checked 2026-12-22):**
  - Model cards: [huggingface.co/Qwen/Qwen3-VL-8B-Instruct](https://huggingface.co/Qwen/Qwen3-VL-8B-Instruct), [huggingface.co/Qwen/Qwen3-VL-4B-Instruct](https://huggingface.co/Qwen/Qwen3-VL-4B-Instruct)
  - Exact Git commit SHA revision: **unknown** (pin exact HF commit SHA at download/preflight time before running any official benchmark or training).
- **Licensing & redistribution:**
  - Weights & code license: **Apache 2.0** (**documented**).
  - Commercial use, LoRA/full fine-tuning, redistribution of adapters, merged weights, GGUF/FP8 quantized weights, and hosted inference: **Permitted under Apache 2.0** with standard attribution/notice (**documented**).
  - Unclear terms / blockers: None identified on the model card; still verify exact tokenizer/code dependencies and training dataset provenance (our fine-tuning data will be 100% synthetic `train-*` seeds).
- **Image handling & coordinate conventions:**
  - Dynamic resolution splitting images into `32×32` visual patches with configurable `min_pixels` and `max_pixels` (**documented**).
  - **DeepStack** multi-level ViT feature fusion and **Interleaved-MRoPE** designed to preserve fine-grained layout, small text, and spatial alignment across high-resolution inputs (**documented**).
  - Native 2D grounding outputs bounding boxes (`bbox_2d`) and points (`point_2d`) on a **normalized integer `0–1000` grid** independent of original image aspect ratio; map back to pixel coordinates via `x_px = (x / 1000) * W`, `y_px = (y / 1000) * H` (**documented**).
  - **Preflight check needed:** Verify exact `[x, y]` vs `[y, x]` ordering for the pinned Transformers/vLLM prompt template and confirm whether 6–8 pt item callouts and socket-weld dots on `2204×1426` / `1764×1068` sheets survive default `max_pixels` or require raising `max_pixels` / tiled cropping (**unknown**).
- **Practical limits & hardware:**
  - 1× RTX 3090 (24 GB VRAM) inference: **Documented estimate** fits in BF16 (~16–18 GB weights for 8B; ~9–10 GB for 4B) and leaves generous KV/vision-token headroom in FP8/INT4; **measured** peak VRAM, seconds/drawing, and Wh/drawing are **unknown**.
  - 4× RTX 3090 (96 GB total) adapter training: **Documented estimate** feasible for LoRA/QLoRA fine-tuning of 8B (and full or high-resolution LoRA for 4B) with gradient checkpointing; **measured** throughput and VRAM are **unknown**.

### Candidate 2: `allenai/Molmo2-4B` / `allenai/Molmo2-8B` (and `allenai/Molmo-7B-D-0924`)

- **Primary sources (checked 2026-12-22):**
  - Model cards: [huggingface.co/allenai/Molmo2-4B](https://huggingface.co/allenai/Molmo2-4B), [huggingface.co/allenai/Molmo2-8B](https://huggingface.co/allenai/Molmo2-8B), [huggingface.co/allenai/Molmo-7B-D-0924](https://huggingface.co/allenai/Molmo-7B-D-0924)
  - Exact Git commit SHA revision: **unknown** (pin exact SHA before preflight).
- **Licensing & redistribution (IMPORTANT CAVEAT):**
  - Repository license tag: **Apache 2.0** (**documented**).
  - **Licensing risk called out:** Ai2's model cards state the models are intended for **research and educational use** under Ai2 Responsible Use Guidelines and note that **some underlying third-party training datasets carry academic / non-commercial research restrictions** (**documented**).
  - **Action:** Acceptable to evaluate as an open **benchmark reference** on `WeldBench-Grounding`; **do not ship commercial weights or redistributed Hugging Face fine-tunes derived from Molmo** unless a maintainer audits and clears every upstream dataset restriction.
- **Image handling & coordinate conventions:**
  - Uses a **global view + dynamic high-resolution local multi-crop** strategy (**documented**), which is attractive for dense isometric sheets with tiny weld symbols.
  - Native pointing outputs normalized coordinates (`0–100` percentage or `0–1000` grid depending on Molmo v1 vs Molmo2 parser — **verify exact scale during preflight**; **documented**).
  - Visual token count scales with `n_crops × n_patches`, so high-resolution 11×17 sheets can spike KV-cache VRAM (**documented**).
- **Practical limits & hardware:**
  - 1× RTX 3090 (24 GB VRAM): `Molmo2-4B` (~10–12 GB BF16) and `Molmo2-8B` (~16–20 GB BF16) should fit for single-image inference (**documented estimate**), though high crop counts may require limiting `max_crops` or using 4-bit quantization. Peak VRAM, seconds/drawing, and Wh/drawing are **unknown**.
  - 4× RTX 3090 adapter training: Feasible technically for 4B/8B LoRA, but **blocked on license gate** above.

### Candidate 3: Larger Open-Weight Reference — `Qwen/Qwen3-VL-30B-A3B-Instruct` (MoE) & `Qwen/Qwen3-VL-32B-Instruct` (Dense)

- **Primary sources (checked 2026-12-22):**
  - Model cards: [huggingface.co/Qwen/Qwen3-VL-30B-A3B-Instruct](https://huggingface.co/Qwen/Qwen3-VL-30B-A3B-Instruct), [huggingface.co/Qwen/Qwen3-VL-32B-Instruct](https://huggingface.co/Qwen/Qwen3-VL-32B-Instruct), [huggingface.co/Qwen/Qwen3-VL-32B-Instruct-FP8](https://huggingface.co/Qwen/Qwen3-VL-32B-Instruct-FP8)
  - Note on older reference: `Qwen/Qwen2.5-VL-72B-Instruct` ([model card](https://huggingface.co/Qwen/Qwen2.5-VL-72B-Instruct)) uses the **custom Qwen License** (includes a >100M MAU commercial restriction clause — **documented**), whereas both Qwen3-VL 30B-A3B and 32B are clean **Apache 2.0** (**documented**).
  - Exact Git commit SHA revisions: **unknown** (pin at preflight).
- **Why both matter:**
  - `Qwen3-VL-30B-A3B-Instruct` is a sparse MoE (~31B total, **~3B active parameters per token** — **documented**) with 2D/3D grounding and 32-language OCR. It offers high accuracy with small-model active compute and is also available cheaply on OpenRouter (`qwen/qwen3-vl-30b-a3b-instruct`).
  - `Qwen3-VL-32B-Instruct` is the dense high-capacity reference (~65–70 GB BF16, ~35–40 GB official FP8, ~18–25 GB 4-bit GGUF — **documented estimates**).
- **Practical limits & hardware:**
  - 1× RTX 3090: Requires 4-bit quantization (GGUF/EXL2/AWQ) with constrained context/resolution (**documented estimate**; **measured:** unknown).
  - 2–4× RTX 3090 (48–96 GB): Cleanly runs FP8 or BF16 tensor-parallel inference and QLoRA fine-tuning (**documented estimate**; **measured:** unknown).

---

## 3. Tight Token Budget Plan (Max 2 Frontier Hosted Models)

Until Net-60 year-start client license renewals clear, hosted API spend is capped at **at most 2 frontier models** via OpenRouter. Both selections are aligned with native-PDF models already curated in `qcdatabase.ai` so initial results immediately help customers choose extraction models:

| Frontier Slot | Recommended Model Class (Pin exact OpenRouter ID before run) | Why This Slot |
|---|---|---|
| **Frontier #1 (Accuracy / Agent Anchor)** | **Claude Sonnet** (`anthropic/claude-sonnet-4.5` or current `anthropic/claude-sonnet-5`) | Native PDF + high-res vision; strong on dense tables, handwriting, and multi-step `WeldBench-Agents` tool workflows. Sets the high-accuracy frontier bar. |
| **Frontier #2 (Value / Speed Anchor)** | **Gemini Flash** (`google/gemini-3.5-flash` or current `qcdatabase.ai` Auto default; alternative: `gpt-4.1-mini`) | Native PDF + 1M context at fraction-of-a-cent per document cost. Sets the low-cost / fast frontier bar that local open-weight models and future WeldPoint Hugging Face specialists must beat on cost, speed, and Wh/item. |

### Cost-Control Rules for the Tight-Budget Phase

1. **$0 preflight on local hardware first:** Debug prompts, JSON schemas, image resolutions, and offline evaluators strictly on public `practice-*` fixtures using local `Qwen3-VL-8B-Instruct` / `Qwen3-VL-4B-Instruct` before spending a single hosted API dollar.
2. **Ship `MTR-Extract` and `RT-Extract` before multi-turn `WeldBench-Agents`:** Single-turn document extraction costs roughly 10–50× less per item than multi-turn agentic isometric loops and immediately answers customer questions on `qcdatabase.ai`.
3. **Cap initial holdout cohort sizes wisely:** Freeze a statistically solid `v1.0.0` holdout (e.g., 100 synthetic docs per extraction track, 50–100 synthetic sheets for `WeldBench-OneShot`/`Agents`) with a dedicated spending-capped OpenRouter key per run, reconciling exact billed spend against OpenRouter generation records.
4. **Deferred expansion (post Net-60 renewals):** Add GPT-5.x, Claude Opus, Gemini Pro, Mistral, and `Qwen3-VL-235B-A22B` on the exact same frozen `v1.0.0` holdout manifests without invalidating earlier scores.

---

## 4. What Practice Preflight Must Verify First

Before downloading large training sets or running any official holdout:

1. **Coordinate convention sanity check (synthetic 6-weld hero / `practice-*` sheets):** Confirm exact `[x, y]` axis order, `0–1000` denormalization accuracy, and whether 1-pixel/sub-percent rounding introduces systematic offset on `1764×1068` and `2204×1426` sheets.
2. **Resolution sweep (`max_pixels` vs. recall & VRAM):** Measure on 1× RTX 3090 whether tiny socket-weld dots, leader arrows, and 6–8 pt item tags survive single-pass resizing at `1280×32×32` vs. higher `max_pixels` vs. 2×2 overlapping tiles — recording **measured** peak VRAM, seconds/drawing, and wall-meter Wh/drawing.
3. **Zero-weld & near-identical branch tests:** Verify false-positive rate on zero-weld control sheets and whether the model actually uses the supplied BOM when two geometrically similar branches carry different schedules or ratings.
4. **Exact revision pinning:** Record the exact Hugging Face commit SHA, Transformers/vLLM version, quantization format, and OpenRouter model version ID in every preflight log.
