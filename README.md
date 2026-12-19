# WeldPoint design preview

This is the public source for the WeldPoint website preview. All benchmark
values are fictional. The
site contains no proprietary data, images from the blind pilot, or answer keys.

- Overview/splash: `dist/index.html`
- SpoolLab: `dist/spoollab/index.html`, a guide to synthetic test drawings.
- WeldBench track index: `dist/weldbench/index.html`.
- WeldBench-Agents: `dist/weldbench/agents/index.html`; illustrative data at
  `dist/weldbench/agents/results.json`. Keep this track path stable if another
  approach is featured later. `/weldbench/results.json` is the old mock feed;
  no actual scores have been published.
- Renderer walkthrough: `dist/renderer/index.html`, with original synthetic comparison crops.
- Open locally with `python3 -m http.server 8000 --directory dist`.
- Rebuild the chart and leaderboard with `python3 scripts/build.py`.
  The builder reads the mock aggregate JSON and embeds the exact same values in
  both visuals. Its guard intentionally accepts only illustrative results.

The live build can stay static. A private grader should accept predictions and
access sealed gold, then export a reviewed aggregate JSON artifact. The public
site may ship the scorer code and synthetic unit fixtures, but not official
answer keys, raw sessions, prompts, pricing credentials, or provider logs.

## Runner contract to implement before an official run

Freeze the benchmark, mapping skill, input manifest, prediction schema, review
policy, and limits. Start one fresh isolated OpenCode session for each drawing
attempt. Provide one image, its PCF-derived BOM, the pinned instructions and
skill, and schema; never mount hidden gold or other cases. Don’t resume sessions.
Restrict the working directory and available tools. A clean OpenCode session is
not a filesystem sandbox. Pin the OpenCode version and test its actual flags
before spending money. Local runs also use OpenCode, with a local model endpoint.

For a manual pilot, the agent can write only its attempt’s
`output/predictions.json`. For official runs, the runner should own file writes,
validate schema, and persist failed attempts. It should generate a run card
(session ID, input/skill hashes, model/provider, versions, settings, elapsed
time, retries, and outcome) and preserve raw events privately. Reconcile every
hosted request, including retries, against provider billing or generation
records; mark unverifiable costs unknown. Local runs report wall-meter
Wh/drawing, hardware, and the electricity rate separately.

[OpenCode CLI](https://opencode.ai/docs/cli/commands) ·
[OpenCode permissions](https://opencode.ai/docs/permissions/) ·
[OpenRouter generation records](https://openrouter.ai/docs/api/api-reference/generations/get-generation)

## Splash drawing

The homepage uses an original non-benchmark PCF, `src/hero/hero-spool.pcf`,
rendered with `pcf2iso` at `f441e690ad889c1f34ae88b90fc0e35a6aa61f19`.
Each of its six labeled butt welds is the shared endpoint of a pipe and
an elbow tangent. The crop helper takes the renderer PDF and weld CSV;
only the drawing and exported anchors are used by the live page.

From the source folder with the renderer and its dependencies available:

```sh
mkdir -p /tmp/weldpoint-hero
cp src/hero/hero-spool.pcf src/hero/crop_hero.py /tmp/weldpoint-hero/
python /path/to/pcf2iso/scripts/render_iso.py /tmp/weldpoint-hero/hero-spool.pcf --hide-weld-summary --out-dir /tmp/weldpoint-hero
python /tmp/weldpoint-hero/crop_hero.py
python scripts/assemble_hero.py /tmp/weldpoint-hero src/hero/label-offsets.json
python scripts/check.py
```

The canvas reveals the labels once when the drawing enters view. Each white tag
opens away from its leader and has two beveled attachment-side corners. Reduced
motion shows the completed overlay without animation. The demo marks known
welds, not model predictions.

## Operator queue and model research

- [Operator workflow and isolation](ops/README.md)
- [Proposed research assignment](ops/queue/0001-model-shortlist.md)
- [Model research and license checklist](research/README.md)

## Public benchmark files

This clean seed contains the site source, public synthetic demonstrations, and
an offline results exporter at `benchmark/`. It has no scored results or blind
benchmark package. Keep the public practice-pack builder, schemas and openly
licensed practice fixtures here. Run any builder that consumes official holdout
material in the private workspace. An agent may prepare public-safe changes in
a staging checkout; a maintainer reviews before publishing or updating the
default branch. The preview build intentionally accepts only mock data; see
`benchmark/README.md` for the reviewed aggregate export format. Settled billed
costs go into the export, not raw provider events or session transcripts.
