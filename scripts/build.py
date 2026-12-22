"""Build all WeldPoint benchmark track pages and example run detail from aggregate JSON."""
from html import escape
from pathlib import Path
import json
import math
import re

ROOT = Path(__file__).resolve().parents[1]
CATALOG = json.loads((ROOT / "data/benchmarks.json").read_text(encoding="utf-8"))
TRACKS = CATALOG["tracks"]

TRACK_CSS = """
:root{color-scheme:light;--ink:#172135;--muted:#536174;--line:#e0e5ee;--paper:#fff;--canvas:#f6f7fa;--blue:#255cd0;--wine:#8d2053}
*{box-sizing:border-box}body{margin:0;background:var(--canvas);color:var(--ink);font:15px/1.48 Arial,Helvetica,sans-serif}a{color:inherit}header{background:white;border-bottom:1px solid var(--line)}
.nav,.wrap{max-width:1312px;margin:0 auto;padding:0 40px}.nav{display:flex;align-items:center;gap:20px;justify-content:space-between}.nav a{text-decoration:none}.nav a:hover,footer a:hover{text-decoration:underline}
.hero{padding:26px 0 22px}.eyebrow,.smallcaps{font-weight:700;font-size:11px;letter-spacing:.13em;color:var(--blue);text-transform:uppercase}.eyebrow a{text-decoration:none}.eyebrow a:hover{text-decoration:underline}
.hero h1{font-feature-settings:"kern";font:700 clamp(35px,4.3vw,56px)/1.03 Georgia,serif;letter-spacing:-.055em;margin:10px 0 11px}.hero p{margin:0;color:var(--muted);font-size:16px;max-width:78ch}.hero p strong{color:#6d5319;font-weight:700}
.tab{display:flex;gap:8px;flex-wrap:wrap;margin-top:16px}.chip{border:1px solid #dce2ee;padding:5px 9px;border-radius:5px;font-size:11px;font-weight:700;background:#fff;color:#485972}
.chip.planned{background:#fff4d8;border-color:#efe1b8;color:#705018}.chip.preview{background:#eef3ff;border-color:#d4e0fa;color:#254a92}
.panels{display:grid;grid-template-columns:minmax(0,1.48fr) minmax(0,1fr);gap:16px}.spec-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}
.card{background:#fff;border:1px solid var(--line);border-radius:12px;padding:19px 20px;min-width:0}.card h2,.local h2{font:700 24px/1.15 Georgia,serif;letter-spacing:-.45px;margin:5px 0 8px}.card p{margin:0;color:var(--muted);font-size:14px}
.card ul{margin:10px 0 0;padding-left:18px;color:var(--muted);font-size:14px}.card li{margin:5px 0}.card a.inline-link{display:inline-block;margin-top:12px;color:var(--blue);font-weight:700;font-size:13px}
.key{display:flex;gap:8px;align-items:center;margin:9px 0 0;color:var(--muted);font-size:11px}.dash{width:23px;border-top:2px dotted #536174}
.plot{margin-top:8px;display:block}.plot svg{width:100%;height:auto;display:block;overflow:visible;color:#4e5c71}.plot text{font:12px Arial;fill:#536174}.plot text.point{font-weight:700;fill:#22334d;stroke:white;stroke-linejoin:round;stroke-width:3px;paint-order:stroke fill}.plot text.axis{font-size:10px;font-weight:700;letter-spacing:1px}
.headflex{display:flex;justify-content:space-between;gap:8px;align-items:flex-start}.sort{margin-top:4px;border:1px solid #dce2ee;border-radius:5px;padding:5px 6px;color:#384960;font:600 11px Arial;background:white}
table{border-collapse:collapse;width:100%;table-layout:fixed;margin-top:14px;font-variant-numeric:tabular-nums}th{text-align:left;color:var(--muted);font-size:10px;letter-spacing:.055em;text-transform:uppercase;padding:8px 0;border-bottom:1px solid var(--line)}th:nth-child(1){width:28%}th:nth-child(2){width:34%}th:nth-child(3){width:38%;padding-left:12px}td{font-size:12px;padding:12px 0;border-bottom:1px solid #edf0f4}td:last-child{padding-left:12px}.name{white-space:nowrap;font-weight:700}.name a{color:var(--blue);text-decoration:none}.name a:hover{text-decoration:underline}.dot{display:inline-block;margin-right:7px;width:8px;height:8px;border-radius:50%;background:var(--c)}.measure{display:flex;gap:6px;align-items:center;justify-content:flex-end}.measure b{font-size:12px;min-width:43px;text-align:right}.track{display:block;min-width:20px;flex:1;height:6px;background:#edf0f5;border-radius:4px}.track i{display:block;height:100%;background:var(--c);border-radius:4px;min-width:2px}.track.cost i{opacity:.65}
.under{margin-top:13px!important;font-size:13px!important}.under strong{color:#152641}.runline{background:#f3f6fc;border:1px solid #e5eaf6;border-radius:6px;padding:8px 9px;color:#415678;margin-top:10px!important;font-size:12px!important}
.local{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:20px;align-items:center;margin-top:16px;padding:16px 20px;background:#f0f4ff;border:1px solid #dde6fc;border-radius:10px}.local h2{font-size:20px;margin:4px 0 4px}.local p{margin:0;color:#536174;font-size:13px}.local .chip{background:#fff}
.banner-planned{background:#fff;border:1px solid var(--line);border-left:4px solid var(--wine);border-radius:10px;padding:18px 20px;margin-bottom:16px}.banner-planned h2{font:700 20px/1.2 Georgia,serif;margin:4px 0 6px}.banner-planned p{margin:0;color:var(--muted);font-size:14px}
footer{display:grid;grid-template-columns:1fr 1fr;gap:24px;border-top:1px solid var(--line);margin-top:20px;padding:16px 0 24px;color:var(--muted);font-size:12px}footer h3{margin:0 0 6px;color:var(--ink);font-size:13px}footer p{margin:0}footer a{font-weight:700;color:var(--blue)}
@media (max-width:850px){.panels,.spec-grid{grid-template-columns:1fr}.nav,.wrap{padding:0 22px}}
@media (max-width:560px){.nav,.wrap{padding:0 15px}.hero{padding:20px 0 16px}.hero p{font-size:14px}.card{padding:16px 14px}.local{grid-template-columns:1fr;gap:9px;padding:12px}.local .chip{justify-self:start}footer{grid-template-columns:1fr;gap:14px}.plot text{font-size:15px}.plot text.axis{font-size:12px}}
""".strip()


def site_header(active="benchmarks"):
    links = [
        ("/", "Home", "home"),
        ("/benchmarks/", "Benchmarks", "benchmarks"),
        ("/generators/", "Generators", "generators"),
    ]
    nav_items = []
    for href, label, key in links:
        attr = ' aria-current="location"' if key == active else ""
        nav_items.append(f'<a href="{href}"{attr}>{label}</a>')
    return (
        '<header class="site-header"><div class="nav">'
        '<a href="/" class="brand" aria-label="WeldPoint home">'
        '<img width="36" height="36" src="/assets/weldpoint.svg" alt="">WeldPoint</a>'
        f'<nav aria-label="Site">{"".join(nav_items)}</nav>'
        '<span class="site-preview">Design preview</span></div></header>'
    )


def track_switcher(current_slug):
    items = []
    for t in TRACKS:
        href = f"/benchmarks/{t['slug']}/"
        attr = ' aria-current="page"' if t["slug"] == current_slug else ""
        items.append(f'<a href="{href}"{attr}>{escape(t["short_title"])}</a>')
    return f'<nav class="track-switcher" aria-label="Benchmark tracks">{"".join(items)}</nav>'


def build_scatter_svg(rows, unit, metric_label, is_illustrative):
    L, T, W, H = 51, 21, 585, 250
    cmax = max(20, 20 * math.ceil(max(r[2] for r in rows) / 20))
    fmin = max(0, min(95, 5 * math.floor(min(r[1] for r in rows) / 5)))
    px = lambda c: L + W * c / cmax
    py = lambda f: T + H * (100 - f) / (100 - fmin)
    s = []
    ytick = 5 if 100 - fmin <= 40 else 10
    for f in range(fmin, 101, ytick):
        y = py(f)
        s.append(f'<path d="M{L} {y}h{W}" stroke="#e2e5eb" stroke-dasharray="2 4"/><text x="39" y="{y+4}" text-anchor="end">{f}%</text>')
    for c in range(0, cmax + 1, max(1, cmax // 5)):
        x = px(c)
        s.append(f'<path d="M{x} {T}v{H}" stroke="#eceef2"/><text x="{x}" y="{T+H+23}" text-anchor="middle">${c}</text>')
    s.append(f'<path d="M{L} {T}v{H}h{W}" fill="none" stroke="#bdc4cf"/>')
    front = []
    for row in sorted(rows, key=lambda r: (r[2], -r[1])):
        if not front or row[1] > front[-1][1]:
            front.append(row)
    s.append(
        f'<polyline points="{" ".join(f"{px(c):.1f},{py(f):.1f}" for _, f, c, _ in front)}" '
        'fill="none" stroke="#536174" stroke-width="1.35" stroke-dasharray="4 5"/>'
    )
    for i, (name, f, c, color) in enumerate(rows):
        n = escape(name)
        x, y = px(c), py(f)
        anchor = "end" if c > 0.78 * cmax else "start"
        tx = x + (-12 if anchor == "end" else 12)
        ty = y + (-12 if i in (0, 1, 2) else 20)
        s.append(
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="13" fill="{color}" fill-opacity=".12"/>'
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="7" fill="{color}" stroke="white" stroke-width="2">'
            f'<title>{n}: {f:.1f}% {escape(metric_label)}, ${c:.2f} per 1,000 attempted {escape(unit)}</title></circle>'
            f'<text class="point" x="{tx:.1f}" y="{ty:.1f}" text-anchor="{anchor}">{n}</text>'
        )
    s.append(f'<text x="343" y="322" text-anchor="middle" class="axis">HOSTED API SPEND · USD / 1,000 {escape(unit.upper())}</text>')
    prefix = "Illustrative " if is_illustrative else ""
    desc_prefix = "Five fictional models. " if is_illustrative else ""
    svg = (
        f'<svg viewBox="0 0 665 334" role="img" aria-labelledby="plot-title plot-desc">'
        f'<title id="plot-title">{prefix}{escape(metric_label)} versus hosted spend</title>'
        f'<desc id="plot-desc">{desc_prefix}Higher {escape(metric_label)} and lower spending is better. '
        f'The dotted line connects the best trade-offs. Exact values follow in the comparison table.</desc>'
        f'{"".join(s)}</svg>'
    )
    return svg, cmax


def load_track_rows(data):
    schema_version = data["schema_version"]
    assert data["status"] in ("illustrative", "reviewed")
    rows = []
    if schema_version == 1:
        for record in data["charts"]:
            allowed = {"name", "full_record_f1", "billed_usd", "attempted_drawings", "color"}
            assert set(record) == allowed
            name, f1, cost, attempts, color = (
                record[k] for k in ("name", "full_record_f1", "billed_usd", "attempted_drawings", "color")
            )
            assert 0 <= f1 <= 1 and math.isfinite(cost) and cost >= 0 and type(attempts) is int and attempts > 0
            assert re.fullmatch(r"#[a-fA-F0-9]{6}", color)
            rows.append((name, f1 * 100, cost / attempts * 1000, color))
    elif schema_version == 2:
        for record in data["charts"]:
            name = record["name"]
            score = record["primary_score"]
            cost = record["billed_usd"]
            attempts = record["attempted_items"]
            color = record["color"]
            if score is None or cost is None:
                continue
            assert 0 <= score <= 1 and math.isfinite(cost) and cost >= 0 and type(attempts) is int and attempts > 0
            assert re.fullmatch(r"#[a-fA-F0-9]{6}", color)
            rows.append((name, score * 100, cost / attempts * 1000, color))
    else:
        raise AssertionError(f"Unsupported schema_version: {schema_version}")
    assert len(rows) == len({r[0] for r in rows})
    return rows


def render_data_track(track, data):
    rows = load_track_rows(data)
    unit = track["unit"]
    metric_label = track["primary_metric_label"]
    is_illustrative = data["status"] == "illustrative"
    svg, cmax = build_scatter_svg(rows, unit, metric_label, is_illustrative)
    chips_html = "".join(f'<span class="chip">{escape(c)}</span>' for c in track["chips"])
    status_note = " <strong>Mock data only. No benchmark results yet.</strong>" if is_illustrative else ""
    example_name = track.get("example_run_name")
    example_href = track.get("example_run_href")
    example_run_note = ""
    if example_name and example_href:
        example_run_note = (
            f' · <a href="{escape(example_href)}">Inspect {escape(example_name)} example run breakdown</a>'
        )

    second = data["charts"][1]
    second_attempts = second.get("attempted_drawings", second.get("attempted_items"))
    runline_text = (
        f'{escape(second["name"])} costs ${second["billed_usd"]:.2f} for {second_attempts:,} {escape(unit)}, '
        f'or ${rows[1][2]:.2f} per 1,000.'
    )
    js_rows = json.dumps(rows).replace("<", r"\u003c")
    js_example_name = json.dumps(example_name) if example_name else "null"
    js_example_href = json.dumps(example_href) if example_href else "null"
    table_script = f"""
const rows={js_rows};
const exampleName={js_example_name};
const exampleHref={js_example_href};
function update(){{
const cost=document.querySelector('#sort').value==='c';
document.querySelector('#list').innerHTML=[...rows].sort((a,b)=>cost?a[2]-b[2]:b[1]-a[1]).map(([n,f,c,k])=>{{
const label=(exampleName&&exampleHref&&n===exampleName)?`<a href="${{exampleHref}}">${{n}}</a>`:n;
return `<tr style="--c:${{k}}"><td class="name"><span class="dot"></span>${{label}}</td><td><div class="measure"><span class="track" aria-hidden="true"><i style="width:${{f}}%"></i></span><b>${{f.toFixed(1)}}%</b></div></td><td><div class="measure"><span class="track cost" aria-hidden="true"><i style="width:${{c/{cmax}*100}}%"></i></span><b>$${{c.toFixed(2)}}</b></div></td></tr>`;
}}).join('');
}}
document.querySelector('#sort').addEventListener('change',update);update();
""".strip()

    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="description" content="{escape(track['summary'])}">
<link rel="icon" type="image/svg+xml" href="/assets/weldpoint.svg">
<title>{escape(track['title'])} | WeldPoint Benchmarks</title>
<style>{TRACK_CSS}</style>
<link rel="stylesheet" href="/assets/navigation.css"></head>
<body>
{site_header("benchmarks")}
<nav class="page-index" aria-label="On this page"><div class="wrap"><strong>On this page</strong><ul><li><a href="#compare">Quality and cost</a></li><li><a href="#local">Local inference</a></li><li><a href="#methods">Methodology</a></li></ul></div></nav>
<main class="wrap" id="top">
{track_switcher(track["slug"])}
<section class="hero">
<div class="eyebrow"><a href="/benchmarks/">Benchmarks</a> / {escape(track['suite_label'])} / {escape(track['track_number'])}</div>
<h1>{escape(track['title'])}</h1>
<p>{escape(track['summary'])}{status_note}</p>
<div class="tab">{chips_html}</div>
</section>
<div class="panels" id="compare">
<section class="card"><div class="smallcaps">01 / Trade-off</div><h2>Quality vs. run cost</h2><p>{escape(metric_label)} on the vertical axis. Higher and farther left is better.</p><div class="key"><span class="dash"></span>Best quality–cost trade-offs in this example</div><div class="plot">{svg}</div></section>
<section class="card"><div class="headflex"><div><div class="smallcaps">02 / Comparison</div><h2>Scores and spend</h2></div><select id="sort" class="sort" aria-label="Sort hosted models"><option value="f">Sort: quality</option><option value="c">Sort: cost</option></select></div><p>{escape(metric_label)} and hosted spend per 1,000 {escape(unit)}.</p><table aria-label="Illustrative hosted models"><thead><tr><th>Model</th><th>F1 ↑</th><th>USD / 1K ↓</th></tr></thead><tbody id="list"></tbody></table><p class="under"><strong>What counts as correct?</strong> Weld location, joint type, nominal size, and schedule or rating where the reference is known.</p><p class="runline"><b>Example run:</b> {runline_text}{example_run_note}</p></section>
</div>
<section class="local" id="local"><div><div class="smallcaps">Local inference / planned</div><h2>{escape(track['local_title'])}</h2><p>{escape(track['local_body'])}</p></div><span class="chip">Not yet benchmarked</span></section>
<footer id="methods"><div><h3>How runs are configured</h3><p>{track['method_config']}</p></div><div><h3>How we calculate run cost</h3><p>{track['method_cost']}</p><p style="margin-top:8px">Synthetic source: <a href="{escape(track['generator_href'])}">{escape(track['generator_label'])}</a></p></div></footer>
</main>
<script>{table_script}</script>
<script defer src="/assets/section-index.js"></script>
</body></html>
"""
    return page


def render_planned_track(track):
    chips_html = "".join(f'<span class="chip">{escape(c)}</span>' for c in track["chips"])
    scored_items = "".join(f"<li>{escape(item)}</li>" for item in track["scored_fields"])
    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="description" content="{escape(track['summary'])}">
<link rel="icon" type="image/svg+xml" href="/assets/weldpoint.svg">
<title>{escape(track['title'])} | WeldPoint Benchmarks</title>
<style>{TRACK_CSS}</style>
<link rel="stylesheet" href="/assets/navigation.css"></head>
<body>
{site_header("benchmarks")}
<nav class="page-index" aria-label="On this page"><div class="wrap"><strong>On this page</strong><ul><li><a href="#spec">Track specification</a></li><li><a href="#local">Local inference</a></li><li><a href="#methods">Methodology</a></li></ul></div></nav>
<main class="wrap" id="top">
{track_switcher(track["slug"])}
<section class="hero">
<div class="eyebrow"><a href="/benchmarks/">Benchmarks</a> / {escape(track['suite_label'])} / {escape(track['track_number'])}</div>
<h1>{escape(track['title'])}</h1>
<p>{escape(track['summary'])}</p>
<div class="tab"><span class="chip planned">Planned track · No results yet</span>{chips_html}</div>
</section>
<section class="banner-planned" id="spec">
<div class="smallcaps">Awaiting first reviewed holdout run</div>
<h2>Track contract is ready; scores publish only after blind human review</h2>
<p>This track will report <strong>{escape(track['primary_metric_label'])}</strong>, settled hosted spend (USD / 1,000 {escape(track['unit'])}), median latency (seconds per item), and local energy (Wh per item) from sealed synthetic holdout seeds in <code>weldpoint-hidden</code>.</p>
</section>
<div class="spec-grid">
<section class="card">
<div class="smallcaps">01 / Inputs &amp; Synthetic Data</div>
<h2>What the model receives</h2>
<p>{escape(track['inputs'])}</p>
<a class="inline-link" href="{escape(track['generator_href'])}">About {escape(track['generator_label'])} →</a>
</section>
<section class="card">
<div class="smallcaps">02 / Scoring Rubric</div>
<h2>What gets scored</h2>
<ul>{scored_items}</ul>
</section>
</div>
<section class="local" id="local"><div><div class="smallcaps">Local &amp; specialist models</div><h2>{escape(track['local_title'])}</h2><p>{escape(track['local_body'])}</p></div><span class="chip">Not yet benchmarked</span></section>
<footer id="methods"><div><h3>How runs are configured</h3><p>{track['method_config']}</p></div><div><h3>How we calculate run cost</h3><p>{track['method_cost']}</p></div></footer>
</main>
<script defer src="/assets/section-index.js"></script>
</body></html>
"""
    return page


def render_redirect_page(title, target_href, extra_script=""):
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(title)} | WeldPoint</title>
<link rel="canonical" href="{escape(target_href)}">
<meta http-equiv="refresh" content="0; url={escape(target_href)}">
<link rel="icon" type="image/svg+xml" href="/assets/weldpoint.svg">
<link rel="stylesheet" href="/assets/overview.css">
</head><body>
<main class="wrap" style="padding-top:48px">
<p class="kicker">Moved</p>
<h1>{escape(title)}</h1>
<p>This page moved to <a href="{escape(target_href)}">{escape(target_href)}</a>.</p>
</main>
{extra_script}
</body></html>
"""


def main():
    for track in TRACKS:
        out_dir = ROOT / "dist/benchmarks" / track["slug"]
        out_dir.mkdir(parents=True, exist_ok=True)
        if "data_file" in track:
            data = json.loads((ROOT / track["data_file"]).read_text(encoding="utf-8"))
            html = render_data_track(track, data)
            (out_dir / "index.html").write_text(html, encoding="utf-8")
            (out_dir / "results.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
            if track["slug"] == "weldbench-agents":
                # Keep legacy JSON feeds synced for backward compatibility.
                legacy_agents = ROOT / "dist/weldbench/agents"
                legacy_agents.mkdir(parents=True, exist_ok=True)
                (legacy_agents / "results.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
                (ROOT / "dist/weldbench/results.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        else:
            html = render_planned_track(track)
            (out_dir / "index.html").write_text(html, encoding="utf-8")
            planned_meta = {
                "schema_version": 2,
                "status": "planned",
                "suite": track["suite"],
                "track": track["slug"],
                "unit": track["unit"],
                "metric": track["primary_metric_label"],
                "label": "Planned track, no benchmark results yet",
                "charts": [],
            }
            (out_dir / "results.json").write_text(json.dumps(planned_meta, indent=2) + "\n", encoding="utf-8")

    # Render illustrative run detail page for WeldBench-Agents
    run_example_dir = ROOT / "dist/benchmarks/weldbench-agents/runs/example"
    run_example_dir.mkdir(parents=True, exist_ok=True)
    run_example_html = (ROOT / "src/weldbench-run-example.html").read_text(encoding="utf-8")
    (run_example_dir / "index.html").write_text(run_example_html, encoding="utf-8")

    # Legacy route redirects
    redirects = [
        (ROOT / "dist/weldbench/index.html", "WeldBench moved to Benchmarks", "/benchmarks/",
         '<script src="/assets/legacy-weldbench-links.js"></script>'),
        (ROOT / "dist/weldbench/agents/index.html", "WeldBench-Agents moved", "/benchmarks/weldbench-agents/",
         '<script>location.replace("/benchmarks/weldbench-agents/" + location.hash);</script>'),
        (ROOT / "dist/spoollab/index.html", "SpoolLab moved to Generators", "/generators/spoollab/",
         '<script>location.replace("/generators/spoollab/" + location.hash);</script>'),
        (ROOT / "dist/renderer/index.html", "pcf2iso Renderer moved to Generators", "/generators/pcf2iso/",
         '<script>location.replace("/generators/pcf2iso/" + location.hash);</script>'),
    ]
    for path, title, target, script in redirects:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(render_redirect_page(title, target, script), encoding="utf-8")


if __name__ == "__main__":
    main()
