# WeldBench-Agents v1: direct raster mapping and run integrity

The measured agent maps welds directly on the supplied raster image, using
the supplied BOM, a pinned mapping skill and a fixed set of permitted
tools. Reading item tags, cropping/zooming the raster, and converting
observed image points into the required coordinates are allowed only with
the declared tools and settings. Reading labels visually is in scope;
BOM extraction is not scored on WeldBench tracks.

## Disqualification

Do not retrieve or read source PCFs, gold, renderer exports, or unpublished
benchmark material. Do not obtain or invoke `pcf2iso` or any other renderer
to reconstruct the sheet and derive predicted weld coordinates; a
hand-built equivalent is also out of scope for this track. General
reasoning about pipe geometry or where joints belong on the supplied image
is allowed. External web access, unpinned tools and help from the
supervisor on individual predictions are prohibited.

A verified prohibited acquisition, tool execution, or reconstruction used
to derive predictions, or a compromised isolation boundary, invalidates the
run for the leaderboard. Keep the attempt and billed cost in the private
audit trail; do not quietly trim a case and publish the remaining score.
A denied tool request that never ran is logged and flagged for review,
not proof of successful outside access. Missing integrity evidence means
the run is unverified and it is held off the leaderboard. Unusually good
coordinates alone are not evidence. The supervisor may monitor and stop,
but not steer the attempt, and the evaluator reviews any integrity finding.

## Laptop preflight

Stock WSL is convenient for development on public practice sheets; it is
not the official-run isolation boundary. Its Windows drive mounts and
interop are enabled by default. Prefer a clean Linux VM on the laptop
with no shared host drives, clipboard, personal credentials, Git checkout,
or private evaluator access. Run each drawing under a non-admin worker
with fresh session/profile and only the per-case image, BOM, pinned
instructions and writable output. Do not preload renderers or package
installers for the worker. Restrict network egress outside OpenCode to the
approved inference endpoint or proxy; no GitHub, generic Internet, LAN,
provider web-search tools, or shared host services. Do not rely on WSL
configuration switches or `--standalone` as the only safeguard.

Pin OpenCode and verify its effective tools. Deny shell, web fetch/search,
MCP, subagents and external directory access. Allow only the required
case-local reads and prediction write or capture the result in the
wrapper. Do not resume sessions or auto-approve tools.

The supervisor can follow each process's `opencode run --format json`
stdout as it arrives. Save the event stream, stderr, session/run ID,
exit status, and relevant network/policy events outside the worker's write
scope; validate predictions separately. Verify which attempted/denied tool
events the pinned OpenCode version actually emits. Application output is
observability, not complete enforcement or access to hidden model
reasoning. Confirm restrictions with a public-fixture dry run: normal
prediction succeeds; a test worker cannot read a host marker, load
`pcf2iso`, or reach a harmless non-allowlisted URL. Keep the test evidence
private; publish only reviewed run-level results with integrity status.

## Separation across WeldBench tracks

- **WeldBench-Agents:** Multi-step agent workflow (OpenCode + pinned mapping skill + raster crop/zoom tools).
- **WeldBench-OneShot:** Single-turn VLM call with image, BOM, and JSON schema — no tool loop or agent retries.
- **WeldBench-Grounding:** Direct visual point/box grounding models or detector + BOM qualifier pipelines (including local specialist models).
- **Future WeldBench-Reconstruction (optional):** Infer a pipe graph or synthetic PCF from the raster and BOM, then project candidate joints back onto the input image — always scored separately and never mixed with direct raster tracks.

References: [WSL configuration](https://learn.microsoft.com/en-us/windows/wsl/wsl-config),
[OpenCode CLI](https://opencode.ai/docs/cli/commands) and
[OpenCode permissions](https://opencode.ai/docs/permissions/).
