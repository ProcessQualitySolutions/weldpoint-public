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
:root{color-scheme:light;--ink:#172135;--muted:#516075;--line:#e2e6ef;--paper:#fff;--canvas:#f6f7fa;--blue:#255cd0;--wine:#8d2053}
*{box-sizing:border-box}body{margin:0;background:var(--canvas);color:var(--ink);font:15px/1.58 Arial,Helvetica,sans-serif;-webkit-font-smoothing:antialiased}a{color:inherit}header{background:#fff;border-bottom:1px solid var(--line)}
.nav,.wrap{max-width:1240px;margin:0 auto;padding:0 40px}.nav{display:flex;align-items:center;gap:20px;justify-content:space-between}.nav a{text-decoration:none}.nav a:hover,footer a:hover{text-decoration:underline;text-underline-offset:3px}
.hero{padding:28px 0 26px}.eyebrow,.smallcaps{font-weight:700;font-size:.72rem;letter-spacing:.12em;color:var(--wine);text-transform:uppercase}.eyebrow a{text-decoration:none}.eyebrow a:hover{text-decoration:underline}
.hero h1{font-feature-settings:"kern";font:700 clamp(2.1rem,4.1vw,3.4rem)/1.05 Georgia,serif;letter-spacing:-.045em;margin:10px 0 12px}.hero p{margin:0;color:var(--muted);font-size:1rem;max-width:68ch}.hero p strong{color:var(--ink);font-weight:700}
.meta-line{margin-top:12px!important;font-size:.78rem!important;font-weight:700;letter-spacing:.05em;text-transform:uppercase;color:var(--muted)!important}
.panels{display:flex;flex-direction:column;gap:20px}.spec-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:18px}
.card{background:var(--paper);border:1px solid var(--line);border-radius:8px;padding:22px 24px;min-width:0}.card h2,.local h2{font:700 1.4rem/1.18 Georgia,serif;letter-spacing:-.03em;margin:6px 0 8px}.card p{margin:0;color:var(--muted);font-size:.92rem}
.card ul{margin:10px 0 0;padding-left:18px;color:var(--muted);font-size:.92rem}.card li{margin:6px 0}.card a.inline-link{display:inline-block;margin-top:14px;color:var(--blue);font-weight:700;font-size:.88rem;text-decoration:none}.card a.inline-link:hover{text-decoration:underline;text-underline-offset:3px}
.key{display:flex;gap:8px;align-items:center;margin:10px 0 0;color:var(--muted);font-size:12px}.dash{width:22px;border-top:2px dotted #536174}
.plot{margin-top:10px;display:block}.plot svg{width:100%;height:auto;display:block;overflow:visible;color:#4e5c71}.plot text{font:12px Arial;fill:#536174}.plot text.point{font-weight:700;fill:#22334d;stroke:white;stroke-linejoin:round;stroke-width:3px;paint-order:stroke fill}.plot text.axis{font-size:10px;font-weight:700;letter-spacing:1px}
.headflex{display:flex;justify-content:space-between;gap:8px;align-items:flex-start}.sort{margin-top:4px;border:1px solid #d4dbe8;border-radius:6px;padding:5px 8px;color:#384960;font:600 11px Arial;background:white}
table{border-collapse:collapse;width:100%;table-layout:fixed;margin-top:14px;font-variant-numeric:tabular-nums}th{text-align:left;color:var(--muted);font-size:10px;letter-spacing:.06em;text-transform:uppercase;padding:8px 0;border-bottom:1px solid var(--line)}th:nth-child(1){width:26%}th:nth-child(2){width:29%}th:nth-child(3){width:29%;padding-left:16px}th:nth-child(4){width:16%;text-align:right;padding-left:12px}td{font-size:13px;padding:12px 0;border-bottom:1px solid #edf0f5}td:nth-child(3){padding-left:16px}td:last-child{text-align:right;padding-left:12px}.name{white-space:nowrap;font-weight:700}.name a{color:var(--blue);text-decoration:none}.name a:hover{text-decoration:underline}.dot{display:inline-block;margin-right:7px;width:8px;height:8px;border-radius:50%;background:var(--c)}.measure{display:flex;gap:8px;align-items:center;justify-content:flex-end}.measure b{font-size:12.5px;min-width:52px;text-align:right}.time-cell{display:inline-flex;align-items:center;justify-content:flex-end;gap:7px}.time-cell b{min-width:34px;text-align:right;font-size:12.5px}.clock-svg{width:28px;height:28px;display:block;flex:none;overflow:visible}.track{display:block;min-width:20px;flex:1;height:7px;background:#edf0f5;border-radius:3px}.track i{display:block;height:100%;background:var(--c);border-radius:3px;min-width:2px}.track.cost i{opacity:.65}
.under{margin-top:14px!important;font-size:.84rem!important}.under strong{color:var(--ink)}
.runline{border-top:1px solid var(--line);padding-top:10px;color:var(--muted);margin-top:12px!important;font-size:.82rem!important}.runline a{color:var(--blue);font-weight:700;text-decoration:none}.runline a:hover{text-decoration:underline}
.local{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:20px;align-items:center;margin-top:18px;padding:20px 24px;background:var(--paper);border:1px solid var(--line);border-radius:8px}.local h2{font-size:1.25rem;margin:4px 0 6px}.local p{margin:0;color:var(--muted);font-size:.9rem;max-width:68ch}.status-tag{font-size:.74rem;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:var(--muted);white-space:nowrap}
.banner-planned{background:var(--paper);border:1px solid var(--line);border-radius:8px;padding:20px 24px;margin-bottom:18px}.banner-planned h2{font:700 1.3rem/1.2 Georgia,serif;letter-spacing:-.025em;margin:6px 0 6px}.banner-planned p{margin:0;color:var(--muted);font-size:.92rem;max-width:72ch}
footer{display:grid;grid-template-columns:1fr 1fr;gap:28px;border-top:1px solid var(--line);margin-top:26px;padding:20px 0 32px;color:var(--muted);font-size:.84rem}footer h3{margin:0 0 6px;color:var(--ink);font-size:.86rem}footer p{margin:0}footer a{font-weight:700;color:var(--blue);text-decoration:none}
@media (max-width:850px){.panels,.spec-grid{grid-template-columns:1fr}.nav,.wrap{padding:0 22px}}
@media (max-width:560px){.nav,.wrap{padding:0 16px}.hero{padding:20px 0 18px}.hero p{font-size:.94rem}.card{padding:18px 16px}.local{grid-template-columns:1fr;gap:8px;padding:16px}footer{grid-template-columns:1fr;gap:16px}.plot text{font-size:15px}.plot text.axis{font-size:12px}}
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
        '</div></header>'
    )


def build_scatter_svg(rows, unit, metric_label, is_illustrative):
    L, T, W, H = 56, 22, 870, 276
    cmax = max(20, 20 * math.ceil(max(r[2] for r in rows) / 20))
    fmin = max(0, min(95, 5 * math.floor(min(r[1] for r in rows) / 5)))
    px = lambda c: L + W * c / cmax
    py = lambda f: T + H * (100 - f) / (100 - fmin)
    s = []
    ytick = 5 if 100 - fmin <= 40 else 10
    for f in range(fmin, 101, ytick):
        y = py(f)
        s.append(f'<path d="M{L} {y}h{W}" stroke="#e2e5eb" stroke-dasharray="2 4"/><text x="44" y="{y+4}" text-anchor="end">{f}%</text>')
    step_c = max(1, int(round(cmax / 6 / 10) * 10) or max(1, cmax // 5))
    c_ticks = list(range(0, cmax + 1, step_c))
    if c_ticks[-1] != cmax:
        c_ticks.append(cmax)
    for c in c_ticks:
        x = px(c)
        s.append(f'<path d="M{x} {T}v{H}" stroke="#eceef2"/><text x="{x}" y="{T+H+22}" text-anchor="middle">${c}</text>')
    s.append(f'<path d="M{L} {T}v{H}h{W}" fill="none" stroke="#bdc4cf"/>')
    front = []
    for row in sorted(rows, key=lambda r: (r[2], -r[1])):
        if not front or row[1] > front[-1][1]:
            front.append(row)
    s.append(
        f'<polyline points="{" ".join(f"{px(c):.1f},{py(f):.1f}" for _, f, c, _, _ in front)}" '
        'fill="none" stroke="#536174" stroke-width="1.4" stroke-dasharray="4 5"/>'
    )
    # Place scatter point labels with simple vertical collision avoidance.
    placed_labels = []
    for _i, (name, f, c, color, med_s) in enumerate(sorted(rows, key=lambda r: -r[1])):
        n = escape(name)
        x, y = px(c), py(f)
        anchor = "end" if c > 0.78 * cmax else "start"
        tx = x + (-12 if anchor == "end" else 12)
        ty = y + 4
        for _ in range(8):
            conflict = any(abs(ty - py_prev) < 16 and abs(tx - px_prev) < 145 for px_prev, py_prev in placed_labels)
            if not conflict:
                break
            ty += 16 if ty <= T + H - 22 else -16
        placed_labels.append((tx, ty))
        speed_txt = f", {med_s:.0f}s median" if med_s is not None else ""
        s.append(
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="13" fill="{color}" fill-opacity=".12"/>'
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="6.5" fill="{color}" stroke="white" stroke-width="2">'
            f'<title>{n}: {f:.1f}% {escape(metric_label)}, ${c:.2f} per 1,000 attempted {escape(unit)}{speed_txt}</title></circle>'
            f'<text class="point" x="{tx:.1f}" y="{ty:.1f}" text-anchor="{anchor}">{n}</text>'
        )
    s.append(f'<text x="{L + W / 2:.0f}" y="{T + H + 46}" text-anchor="middle" class="axis">CLOUD API SPEND · USD / 1,000 {escape(unit.upper())}</text>')
    prefix = "Illustrative " if is_illustrative else ""
    desc_prefix = "Five fictional models. " if is_illustrative else ""
    svg = (
        f'<svg viewBox="0 0 960 356" role="img" aria-labelledby="plot-title plot-desc">'
        f'<title id="plot-title">{prefix}{escape(metric_label)} versus API spend</title>'
        f'<desc id="plot-desc">{desc_prefix}Higher {escape(metric_label)} and lower spending is better. '
        f'The dotted line connects the best trade-offs. Exact values follow in the comparison table below.</desc>'
        f'{"".join(s)}</svg>'
    )
    return svg, cmax


def load_track_rows(data):
    schema_version = data["schema_version"]
    assert data["status"] in ("illustrative", "reviewed")
    rows = []
    if schema_version == 1:
        for record in data["charts"]:
            required = {"name", "full_record_f1", "billed_usd", "attempted_drawings", "color"}
            allowed = required | {"median_seconds"}
            assert required <= set(record) <= allowed
            name, f1, cost, attempts, color = (
                record[k] for k in ("name", "full_record_f1", "billed_usd", "attempted_drawings", "color")
            )
            med_s = record.get("median_seconds")
            assert 0 <= f1 <= 1 and math.isfinite(cost) and cost >= 0 and type(attempts) is int and attempts > 0
            assert med_s is None or (math.isfinite(med_s) and med_s >= 0)
            assert re.fullmatch(r"#[a-fA-F0-9]{6}", color)
            rows.append((name, f1 * 100, cost / attempts * 1000, color, med_s))
    elif schema_version == 2:
        for record in data["charts"]:
            name = record["name"]
            score = record["primary_score"]
            cost = record["billed_usd"]
            attempts = record["attempted_items"]
            color = record["color"]
            med_s = record.get("median_seconds")
            if score is None or cost is None:
                continue
            assert 0 <= score <= 1 and math.isfinite(cost) and cost >= 0 and type(attempts) is int and attempts > 0
            assert med_s is None or (math.isfinite(med_s) and med_s >= 0)
            assert re.fullmatch(r"#[a-fA-F0-9]{6}", color)
            rows.append((name, score * 100, cost / attempts * 1000, color, med_s))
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
    meta_line = " · ".join(escape(c) for c in track["chips"])
    status_note = " <strong>Mock data only. No benchmark results yet.</strong>" if is_illustrative else ""
    example_name = track.get("example_run_name")
    example_href = track.get("example_run_href")
    example_run_note = ""
    if example_name and example_href:
        example_run_note = (
            f' · <a href="{escape(example_href)}">Inspect {escape(example_name)} run breakdown →</a>'
        )

    lead_idx = 0 if not is_illustrative else 1
    lead = data["charts"][lead_idx]
    lead_attempts = lead.get("attempted_drawings", lead.get("attempted_items"))
    lead_row = rows[lead_idx]
    runline_prefix = "Top run" if not is_illustrative else "Example"
    runline_text = (
        f'{escape(lead["name"])} costs ${lead["billed_usd"]:.2f} for {lead_attempts:,} {escape(unit)}, '
        f'or ${lead_row[2]:.2f} per 1,000.'
    )
    pareto_label = "Pareto frontier in this mockup" if is_illustrative else "Pareto frontier (best quality-cost trade-offs)"
    table_aria = "Illustrative hosted models" if is_illustrative else "Benchmarked hosted models"
    js_rows = json.dumps(rows).replace("<", r"\u003c")
    js_example_name = json.dumps(example_name) if example_name else "null"
    js_example_href = json.dumps(example_href) if example_href else "null"
    table_script = f"""
const rows={js_rows};
const exampleName={js_example_name};
const exampleHref={js_example_href};
function fmtSec(t){{return t===null||t===undefined?'—':(t<10?t.toFixed(1)+'s':Math.round(t)+'s');}}
function timeColor(t){{
if(t<=60)return '#15803d';
if(t>=300)return '#dc2626';
const u=(t-60)/240;
let r,g,b;
if(u<0.5){{const k=u*2;r=Math.round(21+(217-21)*k);g=Math.round(128+(119-128)*k);b=Math.round(61+(6-61)*k);}}
else{{const k=(u-0.5)*2;r=Math.round(217+(220-217)*k);g=Math.round(119+(38-119)*k);b=Math.round(6+(38-6)*k);}}
return `rgb(${{r}},${{g}},${{b}})`;
}}
function stopwatchSvg(t){{
if(t===null||t===undefined)return '';
const col=timeColor(t);
const cx=15,cy=16.5,rDial=11.5;
const turns=Math.min(5,Math.max(0.05,t/60));
const totalAng=turns*Math.PI*2;
const steps=Math.max(12,Math.ceil(turns*32));
const r0=2.6,rMax=10.0;
const spanR=Math.min(rMax-r0,Math.max(2.2,turns*1.52));
let d='',lx=cx,ly=cy-r0,px=lx,py=ly;
for(let i=0;i<=steps;i++){{
const f=i/steps;
const ang=-Math.PI/2+f*totalAng;
const rad=r0+f*spanR;
const x=cx+rad*Math.cos(ang),y=cy+rad*Math.sin(ang);
if(i===steps-1){{px=x;py=y;}}
if(i===steps){{lx=x;ly=y;}}
d+=(i===0?'M':'L')+x.toFixed(2)+' '+y.toFixed(2);
}}
const dir=Math.atan2(ly-py,lx-px);
const al=3.1,aw=0.58;
const a1x=lx-al*Math.cos(dir-aw),a1y=ly-al*Math.sin(dir-aw);
const a2x=lx-al*Math.cos(dir+aw),a2y=ly-al*Math.sin(dir+aw);
const laps=turns.toFixed(1);
return `<svg class="clock-svg" viewBox="0 0 30 30" aria-hidden="true"><title>${{Math.round(t)}}s (${{laps}} × 60s)</title><rect x="12.8" y="1.5" width="4.4" height="2" rx=".8" fill="#9aa6b8"/><line x1="15" y1="3.4" x2="15" y2="5" stroke="#9aa6b8" stroke-width="1.3"/><circle cx="${{cx}}" cy="${{cy}}" r="${{rDial}}" fill="#fff" stroke="#cfd7e3" stroke-width="1.2"/><path d="M15 6.4v1.4M15 25.2v1.4M4.9 16.5h1.4M23.7 16.5h1.4" stroke="#cfd7e3" stroke-width="1"/><path d="${{d}}" fill="none" stroke="${{col}}" stroke-width="1.35" stroke-linecap="round"/><path d="M${{a1x.toFixed(2)}} ${{a1y.toFixed(2)}}L${{lx.toFixed(2)}} ${{ly.toFixed(2)}}L${{a2x.toFixed(2)}} ${{a2y.toFixed(2)}}" fill="none" stroke="${{col}}" stroke-width="1.35" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
}}
function update(){{
const mode=document.querySelector('#sort').value;
document.querySelector('#list').innerHTML=[...rows].sort((a,b)=>{{
if(mode==='c')return a[2]-b[2];
if(mode==='t')return (a[4]??1e9)-(b[4]??1e9);
return b[1]-a[1];
}}).map(([n,f,c,k,t])=>{{
const label=(exampleName&&exampleHref&&n===exampleName)?`<a href="${{exampleHref}}">${{n}}</a>`:n;
const tCol=t===null||t===undefined?'':' style="color:'+timeColor(t)+'"';
return `<tr style="--c:${{k}}"><td class="name"><span class="dot"></span>${{label}}</td><td><div class="measure"><span class="track" aria-hidden="true"><i style="width:${{f}}%"></i></span><b>${{f.toFixed(1)}}%</b></div></td><td><div class="measure"><span class="track cost" aria-hidden="true"><i style="width:${{c/{cmax}*100}}%"></i></span><b>$${{c.toFixed(2)}}</b></div></td><td><div class="time-cell">${{stopwatchSvg(t)}}<b${{tCol}}>${{fmtSec(t)}}</b></div></td></tr>`;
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
<section class="hero">
<div class="eyebrow"><a href="/benchmarks/">Benchmarks</a> / {escape(track['suite_label'])}</div>
<h1>{escape(track['title'])}</h1>
<p>{escape(track['summary'])}{status_note}</p>
<p class="meta-line">{meta_line}</p>
</section>
<div class="panels" id="compare">
<section class="card"><div class="smallcaps">01 / Chart</div><h2>Quality vs. cost</h2><p>{escape(metric_label)} on the vertical axis. Higher and farther left is better.</p><div class="key"><span class="dash"></span>{pareto_label}</div><div class="plot">{svg}</div></section>
<section class="card"><div class="headflex"><div><div class="smallcaps">02 / Results table</div><h2>Scores, cost, and speed</h2></div><select id="sort" class="sort" aria-label="Sort models"><option value="f">Sort: quality</option><option value="c">Sort: cost</option><option value="t">Sort: speed</option></select></div><p>{escape(metric_label)}, cloud API spend per 1,000 {escape(unit)}, and typical seconds per drawing.</p><table aria-label="{table_aria}"><thead><tr><th>Model</th><th>F1 ↑</th><th>USD / 1K ↓</th><th>Time ↓</th></tr></thead><tbody id="list"></tbody></table><p class="under"><strong>Scored fields:</strong> weld location, weld type, pipe size, and schedule or rating.</p><p class="runline"><b>{runline_prefix}:</b> {runline_text}{example_run_note}</p></section>
</div>
<section class="local" id="local"><div><div class="smallcaps">Local inference</div><h2>{escape(track['local_title'])}</h2><p>{escape(track['local_body'])}</p></div><span class="status-tag">Not yet benchmarked</span></section>
<footer id="methods"><div><h3>Configuration</h3><p>{track['method_config']}</p></div><div><h3>Cost accounting</h3><p>{track['method_cost']}</p><p style="margin-top:8px">Synthetic source: <a href="{escape(track['generator_href'])}">{escape(track['generator_label'])}</a></p></div></footer>
</main>
<script>{table_script}</script>
<script defer src="/assets/section-index.js"></script>
</body></html>
"""
    return page


def render_planned_track(track):
    meta_line = " · ".join(["Planned"] + [escape(c) for c in track["chips"]])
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
<nav class="page-index" aria-label="On this page"><div class="wrap"><strong>On this page</strong><ul><li><a href="#spec">Overview</a></li><li><a href="#local">Local inference</a></li><li><a href="#methods">Methodology</a></li></ul></div></nav>
<main class="wrap" id="top">
<section class="hero">
<div class="eyebrow"><a href="/benchmarks/">Benchmarks</a> / {escape(track['suite_label'])}</div>
<h1>{escape(track['title'])}</h1>
<p>{escape(track['summary'])}</p>
<p class="meta-line">{meta_line}</p>
</section>
<section class="banner-planned" id="spec">
<div class="smallcaps">Status · Planned</div>
<h2>Coming soon</h2>
<p>Will report <strong>{escape(track['primary_metric_label'])}</strong>, real API cost per 1,000 {escape(track['unit'])}, speed, and local power use on private synthetic test files.</p>
</section>
<div class="spec-grid">
<section class="card">
<div class="smallcaps">01 / Inputs</div>
<h2>Model inputs</h2>
<p>{escape(track['inputs'])}</p>
<a class="inline-link" href="{escape(track['generator_href'])}">{escape(track['generator_label'])} →</a>
</section>
<section class="card">
<div class="smallcaps">02 / Scoring</div>
<h2>Scored fields</h2>
<ul>{scored_items}</ul>
</section>
</div>
<section class="local" id="local"><div><div class="smallcaps">Local &amp; specialist models</div><h2>{escape(track['local_title'])}</h2><p>{escape(track['local_body'])}</p></div><span class="status-tag">Not yet benchmarked</span></section>
<footer id="methods"><div><h3>Configuration</h3><p>{track['method_config']}</p></div><div><h3>Cost accounting</h3><p>{track['method_cost']}</p></div></footer>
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
            if track["slug"] == "weldbench-maploupe":
                # Keep legacy JSON feeds synced for backward compatibility.
                legacy_agents = ROOT / "dist/weldbench/agents"
                legacy_agents.mkdir(parents=True, exist_ok=True)
                (legacy_agents / "results.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
                (ROOT / "dist/weldbench/results.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
                legacy_bench_agents = ROOT / "dist/benchmarks/weldbench-agents"
                legacy_bench_agents.mkdir(parents=True, exist_ok=True)
                (legacy_bench_agents / "results.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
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
        (ROOT / "dist/weldbench/agents/index.html", "WeldBench-MapLoupe moved", "/benchmarks/weldbench-maploupe/",
         '<script>location.replace("/benchmarks/weldbench-maploupe/" + location.hash);</script>'),
        (ROOT / "dist/benchmarks/weldbench-agents/index.html", "WeldBench-Agents renamed to WeldBench-MapLoupe", "/benchmarks/weldbench-maploupe/",
         '<script>location.replace("/benchmarks/weldbench-maploupe/" + location.hash);</script>'),
        (ROOT / "dist/benchmarks/mtr-extract/index.html", "MTR-Extract renamed to QVDBench-MTR", "/benchmarks/qvdbench-mtr/",
         '<script>location.replace("/benchmarks/qvdbench-mtr/" + location.hash);</script>'),
        (ROOT / "dist/benchmarks/wps-extract/index.html", "WPS-Extract renamed to QVDBench-WPS", "/benchmarks/qvdbench-wps/",
         '<script>location.replace("/benchmarks/qvdbench-wps/" + location.hash);</script>'),
        (ROOT / "dist/benchmarks/rt-extract/index.html", "RT-Extract renamed to QVDBench-RT", "/benchmarks/qvdbench-rt/",
         '<script>location.replace("/benchmarks/qvdbench-rt/" + location.hash);</script>'),
        (ROOT / "dist/benchmarks/pwht-extract/index.html", "PWHT-Extract renamed to QVDBench-PWHT", "/benchmarks/qvdbench-pwht/",
         '<script>location.replace("/benchmarks/qvdbench-pwht/" + location.hash);</script>'),
        (ROOT / "dist/benchmarks/cal-extract/index.html", "Cal-Extract renamed to QVDBench-Cal", "/benchmarks/qvdbench-cal/",
         '<script>location.replace("/benchmarks/qvdbench-cal/" + location.hash);</script>'),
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
