"""Build unified filterable WeldBench & QVDBench pages and legacy redirects from aggregate JSON."""
from html import escape
from pathlib import Path
import json
import math
import re

ROOT = Path(__file__).resolve().parents[1]
CATALOG = json.loads((ROOT / "data/benchmarks.json").read_text(encoding="utf-8"))
SUITES = CATALOG["suites"]
TRACKS = CATALOG["tracks"]

TRACK_CSS = """
:root{color-scheme:light;--ink:#172135;--muted:#516075;--line:#e2e6ef;--paper:#fff;--canvas:#f6f7fa;--blue:#255cd0;--wine:#8d2053}
*{box-sizing:border-box}body{margin:0;background:var(--canvas);color:var(--ink);font:15px/1.58 Arial,Helvetica,sans-serif;-webkit-font-smoothing:antialiased}a{color:inherit}header{background:#fff;border-bottom:1px solid var(--line)}
.nav,.wrap{max-width:1240px;margin:0 auto;padding:0 40px}.nav{display:flex;align-items:center;gap:20px;justify-content:space-between}.nav a{text-decoration:none}.nav a:hover,footer a:hover{text-decoration:underline;text-underline-offset:3px}
.hero{padding:28px 0 22px}.eyebrow,.smallcaps{font-weight:700;font-size:.72rem;letter-spacing:.12em;color:var(--wine);text-transform:uppercase}.eyebrow a{text-decoration:none}.eyebrow a:hover{text-decoration:underline}
.hero h1{font-feature-settings:"kern";font:700 clamp(2.1rem,4.1vw,3.4rem)/1.05 Georgia,serif;letter-spacing:-.045em;margin:10px 0 12px}.hero p{margin:0;color:var(--muted);font-size:1rem;max-width:70ch}.hero p strong{color:var(--ink);font-weight:700}
.filter-bar{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:12px 16px;background:var(--paper);border:1px solid var(--line);border-radius:8px;padding:12px 16px;margin-bottom:18px}
.pill-group{display:flex;flex-wrap:wrap;gap:6px;align-items:center}
.pill-label{font-size:11px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:var(--muted);margin-right:4px}
.pill{appearance:none;border:1px solid #d4dbe8;background:#fff;color:#33445c;border-radius:999px;padding:6px 13px;font:600 12.5px/1.1 Arial,Helvetica,sans-serif;cursor:pointer;transition:background .12s,border-color .12s,color .12s}
.pill:hover{border-color:#9eb2d4;color:var(--ink)}
.pill[aria-pressed="true"]{background:var(--ink);border-color:var(--ink);color:#fff}
.pill.empty{color:#7c8aa0;border-style:dashed}
.pill.empty[aria-pressed="true"]{background:#475569;border-color:#475569;border-style:solid;color:#fff}
.controls-right{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.select-wrap{display:inline-flex;align-items:center;gap:6px}
.select-wrap label{font-size:11px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:var(--muted)}
.sort{border:1px solid #d4dbe8;border-radius:6px;padding:6px 10px;color:#27364c;font:600 12px Arial,Helvetica,sans-serif;background:#fff;cursor:pointer}
.reset-btn{appearance:none;border:none;background:none;color:var(--blue);font:600 12px Arial,Helvetica,sans-serif;cursor:pointer;padding:4px 6px;display:none}
.reset-btn:hover{text-decoration:underline;text-underline-offset:3px}
.panels{display:flex;flex-direction:column;gap:20px}
.card{background:var(--paper);border:1px solid var(--line);border-radius:8px;padding:22px 24px;min-width:0}.card h2,.local h2{font:700 1.4rem/1.18 Georgia,serif;letter-spacing:-.03em;margin:6px 0 8px}.card p{margin:0;color:var(--muted);font-size:.92rem}
.card ul{margin:10px 0 0;padding-left:18px;color:var(--muted);font-size:.92rem}.card li{margin:6px 0}.card a.inline-link{display:inline-block;margin-top:12px;color:var(--blue);font-weight:700;font-size:.88rem;text-decoration:none}.card a.inline-link:hover{text-decoration:underline;text-underline-offset:3px}
.key{display:flex;flex-wrap:wrap;gap:14px;align-items:center;margin:10px 0 0;color:var(--muted);font-size:12px}.key-item{display:inline-flex;align-items:center;gap:6px}.dash{width:22px;border-top:2px dotted #536174;display:inline-block}
.plot{margin-top:10px;display:block}.plot svg{width:100%;height:auto;display:block;overflow:visible;color:#4e5c71}.plot text{font:12px Arial;fill:#536174}.plot text.point{font-weight:700;fill:#22334d;stroke:white;stroke-linejoin:round;stroke-width:3px;paint-order:stroke fill}.plot text.axis{font-size:10px;font-weight:700;letter-spacing:1px}
.headflex{display:flex;justify-content:space-between;gap:12px;align-items:flex-start;flex-wrap:wrap}
table{border-collapse:collapse;width:100%;table-layout:fixed;margin-top:12px;font-variant-numeric:tabular-nums;font-size:.8em}
th{text-align:left;color:var(--muted);font-size:.85em;letter-spacing:.06em;text-transform:uppercase;padding:6px 0;border-bottom:1px solid var(--line)}
th:nth-child(1){width:24%}th:nth-child(2){width:14%}th:nth-child(3){width:24%;padding-right:16px}th:nth-child(4){width:24%;padding-left:8px;padding-right:12px}th:nth-child(5){width:14%;text-align:right;padding-left:8px}
td{padding:7px 0;border-bottom:1px solid #edf0f5;vertical-align:middle}
td:nth-child(3){padding-right:16px}td:nth-child(4){padding-left:8px;padding-right:12px}td:last-child{text-align:right;padding-left:8px}
.name{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-weight:700}
.model-btn{appearance:none;border:none;background:none;padding:0;font:inherit;color:inherit;cursor:pointer;text-align:left}
.model-btn:hover{color:var(--blue);text-decoration:underline;text-underline-offset:3px}
.dot{display:inline-block;margin-right:6px;width:7px;height:7px;border-radius:50%;background:var(--c);vertical-align:middle}
.method-pill{display:inline-block;font-size:.86em;font-weight:700;color:#33445c;background:#f0f3f9;border:1px solid #dde3ee;border-radius:4px;padding:1px 6px;white-space:nowrap}
.measure{display:flex;flex-direction:column;gap:4px;align-items:stretch}.measure b{font-size:1em;line-height:1.15;text-align:left}
.time-cell{display:inline-flex;align-items:center;justify-content:flex-end;gap:6px}.time-cell b{min-width:28px;text-align:right;font-size:1em}.clock-svg{width:24px;height:24px;display:block;flex:none;overflow:visible}
.track{display:block;width:100%;height:5px;background:#edf0f5;border-radius:3px}.track i{display:block;height:100%;background:var(--c);border-radius:3px;min-width:2px}.track.cost i{opacity:.65}
.empty-box{background:#f8f9fc;border:1px dashed #cfd7e6;border-radius:8px;padding:22px 24px;margin-top:14px}
.empty-box h3{font:700 1.1rem/1.2 Georgia,serif;margin:0 0 6px;color:var(--ink)}
.empty-box p{margin:0 0 8px;color:var(--muted);font-size:.92rem;max-width:72ch}
.empty-box ul{margin:8px 0 0;padding-left:18px;color:var(--muted);font-size:.88rem}
.empty-box li{margin:4px 0}
.under{margin-top:14px!important;font-size:.84rem!important}.under strong{color:var(--ink)}
.runline{border-top:1px solid var(--line);padding-top:10px;color:var(--muted);margin-top:12px!important;font-size:.82rem!important}.runline a{color:var(--blue);font-weight:700;text-decoration:none}.runline a:hover{text-decoration:underline}
.local{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:20px;align-items:center;margin-top:18px;padding:20px 24px;background:var(--paper);border:1px solid var(--line);border-radius:8px}.local h2{font-size:1.25rem;margin:4px 0 6px}.local p{margin:0;color:var(--muted);font-size:.9rem;max-width:68ch}.status-tag{font-size:.74rem;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:var(--muted);white-space:nowrap}
footer{display:grid;grid-template-columns:1fr 1fr;gap:28px;border-top:1px solid var(--line);margin-top:26px;padding:20px 0 32px;color:var(--muted);font-size:.84rem}footer h3{margin:0 0 6px;color:var(--ink);font-size:.86rem}footer p{margin:0}footer a{font-weight:700;color:var(--blue);text-decoration:none}
.mobile-name-row{display:none}
@media (max-width:850px){.nav,.wrap{padding:0 22px}th:nth-child(2),td:nth-child(2){width:16%}}
@media (max-width:640px){.nav,.wrap{padding:0 16px}.hero{padding:20px 0 16px}.hero p{font-size:.94rem}.card{padding:18px 14px}.local{grid-template-columns:1fr;gap:8px;padding:16px}footer{grid-template-columns:1fr;gap:16px}.plot text{font-size:15px}.plot text.axis{font-size:12px}.filter-bar{padding:10px 12px}thead th:nth-child(1),tr.data-row td:nth-child(1),thead th:nth-child(2),tr.data-row td:nth-child(2){display:none}thead th:nth-child(3),tr.data-row td:nth-child(3){width:38%;padding-right:12px}thead th:nth-child(4),tr.data-row td:nth-child(4){width:38%;padding-left:6px;padding-right:10px}thead th:nth-child(5),tr.data-row td:nth-child(5){width:24%;padding-left:6px}.mobile-name-row{display:table-row}.mobile-name-row td{display:table-cell;width:auto;padding:9px 0 2px;border-bottom:none}.mobile-name-wrap{display:flex;align-items:center;justify-content:space-between;gap:8px}.mobile-name-row+tr.data-row td{padding-top:3px;padding-bottom:9px}}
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
            rows.append({
                "name": name,
                "score": round(f1 * 100, 4),
                "cost_1k": round(cost / attempts * 1000, 4),
                "billed_usd": round(cost, 6),
                "attempts": attempts,
                "color": color,
                "median_s": med_s,
            })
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
            rows.append({
                "name": name,
                "score": round(score * 100, 4),
                "cost_1k": round(cost / attempts * 1000, 4),
                "billed_usd": round(cost, 6),
                "attempts": attempts,
                "color": color,
                "median_s": med_s,
            })
    else:
        raise AssertionError(f"Unsupported schema_version: {schema_version}")
    assert len(rows) == len({r["name"] for r in rows})
    return rows


def render_unified_suite_page(suite_cfg, suite_tracks, combined_rows, tracks_meta):
    suite_slug = suite_cfg["slug"]
    is_weld = suite_slug == "weldbench"
    filter_param = "benchmark" if is_weld else "doc"
    filter_title = "Benchmark" if is_weld else "Doc type"
    all_label = "All benchmarks" if is_weld else "All doc types"
    col2_label = "Benchmark" if is_weld else "Doc type"
    unit = suite_cfg["unit"]
    metric_label = suite_cfg["primary_metric_label"]

    # Default filter: MapFlashCard on WeldBench when populated (else first populated filter, or default_filter if none populated).
    populated_keys = [m["key"] for m in tracks_meta if m["count"] > 0]
    pref = suite_cfg.get("default_filter", "all")
    if pref == "all":
        initial_filter = "all"
    elif pref in populated_keys:
        initial_filter = pref
    elif populated_keys:
        initial_filter = populated_keys[0]
    else:
        initial_filter = pref

    # Build filter pills
    pills_html = []
    if not is_weld:
        pills_html.append(
            f'<button type="button" class="pill" data-filter="all" aria-pressed="false">{escape(all_label)}</button>'
        )
    for m in tracks_meta:
        empty_cls = " empty" if m["count"] == 0 else ""
        pills_html.append(
            f'<button type="button" class="pill{empty_cls}" data-filter="{escape(m["key"])}" aria-pressed="false">'
            f'{escape(m["label"])}</button>'
        )
    if is_weld:
        pills_html.append(
            f'<button type="button" class="pill" data-filter="all" aria-pressed="false">{escape(all_label)}</button>'
        )

    models_sorted = sorted({r["name"] for r in combined_rows})
    model_opts = ['<option value="all">All models</option>'] + [
        f'<option value="{escape(m)}">{escape(m)}</option>' for m in models_sorted
    ]

    payload = {
        "suite": suite_slug,
        "unit": unit,
        "metricLabel": metric_label,
        "filterParam": filter_param,
        "allLabel": all_label,
        "initialFilter": initial_filter,
        "preferredDefault": pref,
        "tracks": tracks_meta,
        "rows": combined_rows,
    }
    js_payload = json.dumps(payload).replace("<", r"\u003c")

    ui_script = f"""
const DATA={js_payload};
const SHAPES=['circle','square','diamond','triangle','hex'];
const trackByKey=Object.fromEntries(DATA.tracks.map((t,i)=>[t.key,{{...t,shape:SHAPES[i%SHAPES.length]}}]));
const state={{filter:DATA.initialFilter,lastSingleFilter:DATA.initialFilter==='all'?(DATA.tracks[0]?.key||'all'):DATA.initialFilter,model:'all',sort:'f'}};

function readUrlState(){{
  try{{
    const sp=new URLSearchParams(window.location.search);
    const f=sp.get(DATA.filterParam);
    if(f&&(f==='all'||trackByKey[f])){{
      state.filter=f;
      if(f!=='all')state.lastSingleFilter=f;
    }}
    const m=sp.get('model');
    if(m&&(m==='all'||DATA.rows.some(r=>r.name===m))){{
      state.model=m;
    }}
  }}catch(_e){{}}
}}

function syncUrlState(){{
  try{{
    const sp=new URLSearchParams();
    if(state.filter!==DATA.initialFilter)sp.set(DATA.filterParam,state.filter);
    if(state.model!=='all')sp.set('model',state.model);
    const qs=sp.toString();
    const next=window.location.pathname+(qs?'?'+qs:'')+window.location.hash;
    window.history.replaceState(null,'',next);
  }}catch(_e){{}}
}}

function esc(s){{return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');}}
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
  return `<svg class="clock-svg" viewBox="0 0 30 30" aria-hidden="true"><title>${{Math.round(t)}}s (${{turns.toFixed(1)}} × 60s)</title><rect x="12.8" y="1.5" width="4.4" height="2" rx=".8" fill="#9aa6b8"/><line x1="15" y1="3.4" x2="15" y2="5" stroke="#9aa6b8" stroke-width="1.3"/><circle cx="${{cx}}" cy="${{cy}}" r="${{rDial}}" fill="#fff" stroke="#cfd7e3" stroke-width="1.2"/><path d="M15 6.4v1.4M15 25.2v1.4M4.9 16.5h1.4M23.7 16.5h1.4" stroke="#cfd7e3" stroke-width="1"/><path d="${{d}}" fill="none" stroke="${{col}}" stroke-width="1.35" stroke-linecap="round"/><path d="M${{a1x.toFixed(2)}} ${{a1y.toFixed(2)}}L${{lx.toFixed(2)}} ${{ly.toFixed(2)}}L${{a2x.toFixed(2)}} ${{a2y.toFixed(2)}}" fill="none" stroke="${{col}}" stroke-width="1.35" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
}}

function markerSvg(shape,x,y,col,titleTxt){{
  const halo=`<circle cx="${{x.toFixed(1)}}" cy="${{y.toFixed(1)}}" r="13" fill="${{col}}" fill-opacity=".12"/>`;
  if(shape==='square')return halo+`<rect x="${{(x-5.8).toFixed(1)}}" y="${{(y-5.8).toFixed(1)}}" width="11.6" height="11.6" rx="1.6" fill="${{col}}" stroke="white" stroke-width="2"><title>${{titleTxt}}</title></rect>`;
  if(shape==='diamond')return halo+`<polygon points="${{x.toFixed(1)}},${{(y-7.6).toFixed(1)}} ${{(x+7.6).toFixed(1)}},${{y.toFixed(1)}} ${{x.toFixed(1)}},${{(y+7.6).toFixed(1)}} ${{(x-7.6).toFixed(1)}},${{y.toFixed(1)}}" fill="${{col}}" stroke="white" stroke-width="2"><title>${{titleTxt}}</title></polygon>`;
  if(shape==='triangle')return halo+`<polygon points="${{x.toFixed(1)}},${{(y-7.4).toFixed(1)}} ${{(x+7.2).toFixed(1)}},${{(y+5.8).toFixed(1)}} ${{(x-7.2).toFixed(1)}},${{(y+5.8).toFixed(1)}}" fill="${{col}}" stroke="white" stroke-width="2"><title>${{titleTxt}}</title></polygon>`;
  return halo+`<circle cx="${{x.toFixed(1)}}" cy="${{y.toFixed(1)}}" r="6.5" fill="${{col}}" stroke="white" stroke-width="2"><title>${{titleTxt}}</title></circle>`;
}}

function legendIcon(shape){{
  if(shape==='square')return '<svg width="11" height="11" viewBox="0 0 12 12" aria-hidden="true"><rect x="2" y="2" width="8" height="8" rx="1.2" fill="#384960"/></svg>';
  if(shape==='diamond')return '<svg width="11" height="11" viewBox="0 0 12 12" aria-hidden="true"><polygon points="6,1 11,6 6,11 1,6" fill="#384960"/></svg>';
  if(shape==='triangle')return '<svg width="11" height="11" viewBox="0 0 12 12" aria-hidden="true"><polygon points="6,1.5 11,10.5 1,10.5" fill="#384960"/></svg>';
  return '<svg width="11" height="11" viewBox="0 0 12 12" aria-hidden="true"><circle cx="6" cy="6" r="4.2" fill="#384960"/></svg>';
}}

function getFilteredRows(){{
  return DATA.rows.filter(r=>{{
    if(state.filter!=='all'&&r.filter_key!==state.filter)return false;
    if(state.model!=='all'&&r.name!==state.model)return false;
    return true;
  }});
}}

function renderEmptyInfo(targetEl){{
  if(state.filter!=='all'&&trackByKey[state.filter]){{
    const t=trackByKey[state.filter];
    const items=(t.scored_fields||[]).map(s=>`<li>${{esc(s)}}</li>`).join('');
    const liveKeys=DATA.tracks.filter(x=>x.count>0);
    const hint=liveKeys.length?` Switch to <strong>${{esc(liveKeys.map(x=>x.label).join(', '))}}</strong> above to view published results.`:'';
    targetEl.innerHTML=`<div class="empty-box"><h3>${{esc(t.title)}} — coming soon</h3><p>${{esc(t.summary)}}${{hint}}</p>${{items?`<ul>${{items}}</ul>`:''}}<a class="inline-link" href="${{esc(t.generator_href)}}">${{esc(t.generator_label)}} →</a></div>`;
  }}else{{
    const items=DATA.tracks.map(t=>`<li><strong>${{esc(t.label)}}</strong>: ${{esc(t.summary)}}</li>`).join('');
    targetEl.innerHTML=`<div class="empty-box"><h3>No published results yet for this selection</h3><p>Benchmarks will publish here once synthetic test runs and billing audits complete.</p><ul>${{items}}</ul></div>`;
  }}
}}

function renderChart(rows){{
  const plotEl=document.querySelector('#plot');
  const keyEl=document.querySelector('#chart-key');
  if(!rows.length){{
    keyEl.innerHTML='';
    renderEmptyInfo(plotEl);
    return 100;
  }}
  const L=56,T=22,W=870,H=276;
  const maxC=Math.max(...rows.map(r=>r.cost_1k));
  const cmax=Math.max(20,20*Math.ceil((maxC*1.08)/20));
  const minF=Math.min(...rows.map(r=>r.score));
  const fmin=Math.max(0,Math.min(90,5*Math.floor(minF/5)));
  const px=c=>L+W*c/cmax;
  const py=f=>T+H*(100-f)/(100-fmin);
  const s=[];
  const ytick=(100-fmin)<=40?5:10;
  for(let f=fmin;f<=100;f+=ytick){{
    const y=py(f);
    s.push(`<path d="M${{L}} ${{y.toFixed(1)}}h${{W}}" stroke="#e2e5eb" stroke-dasharray="2 4"/><text x="44" y="${{(y+4).toFixed(1)}}" text-anchor="end">${{f}}%</text>`);
  }}
  const stepC=Math.max(1,Math.round(cmax/6/10)*10||Math.max(1,Math.floor(cmax/5)));
  const cTicks=[];
  for(let c=0;c<=cmax;c+=stepC)cTicks.push(c);
  if(cTicks[cTicks.length-1]!==cmax)cTicks.push(cmax);
  for(const c of cTicks){{
    const x=px(c);
    s.push(`<path d="M${{x.toFixed(1)}} ${{T}}v${{H}}" stroke="#eceef2"/><text x="${{x.toFixed(1)}}" y="${{T+H+22}}" text-anchor="middle">$${{c}}</text>`);
  }}
  s.push(`<path d="M${{L}} ${{T}}v${{H}}h${{W}}" fill="none" stroke="#bdc4cf"/>`);

  const singleModel=state.model!=='all';
  const multiMethod=new Set(rows.map(r=>r.filter_key)).size>1;

  if(rows.length>=2){{
    if(singleModel){{
      const ordered=[...rows].sort((a,b)=>a.cost_1k-b.cost_1k);
      s.push(`<polyline points="${{ordered.map(r=>`${{px(r.cost_1k).toFixed(1)}},${{py(r.score).toFixed(1)}}`).join(' ')}}" fill="none" stroke="${{ordered[0].color}}" stroke-opacity=".55" stroke-width="1.8" stroke-dasharray="5 4"/>`);
    }}else{{
      const front=[];
      for(const r of [...rows].sort((a,b)=>a.cost_1k-b.cost_1k||b.score-a.score)){{
        if(!front.length||r.score>front[front.length-1].score)front.push(r);
      }}
      s.push(`<polyline points="${{front.map(r=>`${{px(r.cost_1k).toFixed(1)}},${{py(r.score).toFixed(1)}}`).join(' ')}}" fill="none" stroke="#536174" stroke-width="1.4" stroke-dasharray="4 5"/>`);
    }}
  }}

  const placed=[];
  for(const r of [...rows].sort((a,b)=>b.score-a.score)){{
    const x=px(r.cost_1k),y=py(r.score);
    const anchor=r.cost_1k>0.78*cmax?'end':'start';
    const tx=x+(anchor==='end'?-12:12);
    let ty=y+4;
    for(let k=0;k<8;k++){{
      const conflict=placed.some(([ox,oy])=>Math.abs(ty-oy)<16&&Math.abs(tx-ox)<145);
      if(!conflict)break;
      ty+=(ty<=T+H-22)?16:-16;
    }}
    placed.push([tx,ty]);
    const tm=trackByKey[r.filter_key]||{{label:r.filter_label,shape:'circle'}};
    const ptLabel=singleModel?tm.label:(multiMethod?`${{r.name}} (${{tm.label}})`:r.name);
    const speedTxt=r.median_s!==null&&r.median_s!==undefined?`, ${{Math.round(r.median_s)}}s median`:'';
    const tip=esc(`${{r.name}} · ${{tm.label}}: ${{r.score.toFixed(1)}}% ${{DATA.metricLabel}}, $${{r.cost_1k.toFixed(2)}} per 1,000 ${{DATA.unit}}${{speedTxt}}`);
    s.push(markerSvg(multiMethod?tm.shape:'circle',x,y,r.color,tip)+`<text class="point" x="${{tx.toFixed(1)}}" y="${{ty.toFixed(1)}}" text-anchor="${{anchor}}">${{esc(ptLabel)}}</text>`);
  }}
  s.push(`<text x="${{(L+W/2).toFixed(0)}}" y="${{T+H+46}}" text-anchor="middle" class="axis">CLOUD API SPEND · USD / 1,000 ${{esc(DATA.unit.toUpperCase())}}</text>`);
  plotEl.innerHTML=`<svg viewBox="0 0 960 356" role="img" aria-label="${{esc(DATA.metricLabel)}} versus API spend">${{s.join('')}}</svg>`;

  const keys=[];
  if(rows.length>=2){{
    keys.push(`<span class="key-item"><span class="dash"></span>${{singleModel?'Same model across benchmarks':'Pareto frontier (best quality-cost trade-offs)'}}</span>`);
  }}
  if(multiMethod){{
    const visibleKeys=[...new Set(rows.map(r=>r.filter_key))];
    for(const k of visibleKeys){{
      const tm=trackByKey[k];
      if(tm)keys.push(`<span class="key-item">${{legendIcon(tm.shape)}}${{esc(tm.label)}}</span>`);
    }}
  }}
  keyEl.innerHTML=keys.join('');
  return cmax;
}}

function update(){{
  document.querySelectorAll('.pill[data-filter]').forEach(btn=>{{
    btn.setAttribute('aria-pressed',btn.dataset.filter===state.filter?'true':'false');
  }});
  const mSel=document.querySelector('#model-filter');
  if(mSel)mSel.value=state.model;
  const sSel=document.querySelector('#sort');
  if(sSel)sSel.value=state.sort;
  const resetBtn=document.querySelector('#reset-filters');
  if(resetBtn){{
    resetBtn.style.display=(state.model!=='all'||state.filter!==DATA.initialFilter)?'inline-block':'none';
  }}

  const rows=getFilteredRows();
  const cmax=renderChart(rows);
  const tbody=document.querySelector('#list');
  const tableEl=document.querySelector('#results-table');
  const emptyTbl=document.querySelector('#table-empty');
  const runline=document.querySelector('#runline');

  if(!rows.length){{
    tableEl.style.display='none';
    emptyTbl.style.display='block';
    emptyTbl.innerHTML='<p class="under">No benchmark rows match this filter yet.</p>';
    runline.textContent='';
    return;
  }}
  tableEl.style.display='';
  emptyTbl.style.display='none';
  const sorted=[...rows].sort((a,b)=>{{
    if(state.sort==='c')return a.cost_1k-b.cost_1k;
    if(state.sort==='t')return (a.median_s??1e9)-(b.median_s??1e9);
    return b.score-a.score;
  }});
  tbody.innerHTML=sorted.map(r=>{{
    const tCol=(r.median_s===null||r.median_s===undefined)?'':` style="color:${{timeColor(r.median_s)}}"`;
    return `<tr class="mobile-name-row" style="--c:${{r.color}}"><td colspan="3" class="name"><div class="mobile-name-wrap"><span><span class="dot"></span><button type="button" class="model-btn" data-model="${{esc(r.name)}}" title="Filter all benchmarks for ${{esc(r.name)}}">${{esc(r.name)}}</button></span><span class="method-pill">${{esc(r.filter_label)}}</span></div></td></tr><tr class="data-row" style="--c:${{r.color}}"><td class="name"><span class="dot"></span><button type="button" class="model-btn" data-model="${{esc(r.name)}}" title="Filter all benchmarks for ${{esc(r.name)}}">${{esc(r.name)}}</button></td><td><span class="method-pill">${{esc(r.filter_label)}}</span></td><td><div class="measure"><b>${{r.score.toFixed(1)}}%</b><span class="track" aria-hidden="true"><i style="width:${{Math.min(100,r.score)}}%"></i></span></div></td><td><div class="measure"><b>$${{r.cost_1k.toFixed(2)}}</b><span class="track cost" aria-hidden="true"><i style="width:${{Math.min(100,r.cost_1k/cmax*100)}}%"></i></span></div></td><td><div class="time-cell">${{stopwatchSvg(r.median_s)}}<b${{tCol}}>${{fmtSec(r.median_s)}}</b></div></td></tr>`;
  }}).join('');

  const top=sorted[0];
  runline.innerHTML=`<b>Showing ${{sorted.length}} run${{sorted.length===1?'':'s'}}:</b> Top row is ${{esc(top.name)}} (${{esc(top.filter_label)}}) at ${{top.score.toFixed(1)}}% ${{esc(DATA.metricLabel)}}, $${{top.cost_1k.toFixed(2)}} per 1,000 ${{esc(DATA.unit)}} (${{fmtSec(top.median_s)}} median).`;
}}

document.querySelectorAll('.pill[data-filter]').forEach(btn=>{{
  btn.addEventListener('click',()=>{{
    state.filter=btn.dataset.filter;
    if(state.filter!=='all')state.lastSingleFilter=state.filter;
    syncUrlState();
    update();
  }});
}});
document.querySelector('#model-filter').addEventListener('change',e=>{{
  const val=e.target.value;
  state.model=val;
  if(val!=='all'){{
    state.filter='all';
  }}else{{
    state.filter=state.lastSingleFilter||DATA.initialFilter;
  }}
  syncUrlState();
  update();
}});
document.querySelector('#sort').addEventListener('change',e=>{{
  state.sort=e.target.value;
  update();
}});
document.querySelector('#list').addEventListener('click',e=>{{
  const btn=e.target.closest('.model-btn');
  if(!btn)return;
  const name=btn.dataset.model;
  if(state.model===name){{
    state.model='all';
    state.filter=state.lastSingleFilter||DATA.initialFilter;
  }}else{{
    state.model=name;
    state.filter='all';
  }}
  syncUrlState();
  update();
}});
document.querySelector('#reset-filters').addEventListener('click',()=>{{
  state.model='all';
  state.filter=DATA.initialFilter;
  state.lastSingleFilter=DATA.initialFilter==='all'?(DATA.tracks[0]?.key||'all'):DATA.initialFilter;
  syncUrlState();
  update();
}});

readUrlState();
update();
""".strip()

    scored_summary = (
        "weld location, weld type, pipe size, and schedule or rating."
        if is_weld
        else "document headers, tables, heat/weld numbers, and pass/fail or calibration ranges."
    )

    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="description" content="{escape(suite_cfg['summary'])}">
<link rel="icon" type="image/svg+xml" href="/assets/weldpoint.svg">
<title>{escape(suite_cfg['title'])} | WeldPoint Benchmarks</title>
<style>{TRACK_CSS}</style>
<link rel="stylesheet" href="/assets/navigation.css"></head>
<body>
{site_header("benchmarks")}
<nav class="page-index" aria-label="On this page"><div class="wrap"><strong>On this page</strong><ul><li><a href="#compare">Chart and table</a></li><li><a href="#local">Local inference</a></li><li><a href="#methods">Methodology</a></li></ul></div></nav>
<main class="wrap" id="top">
<section class="hero">
<div class="eyebrow"><a href="/benchmarks/">Benchmarks</a> / {escape(suite_cfg['suite_label'])}</div>
<h1>{escape(suite_cfg['title'])}</h1>
<p>{escape(suite_cfg['summary'])}</p>
</section>
<div class="filter-bar" role="region" aria-label="Benchmark filters" id="compare">
<div class="pill-group" role="group" aria-label="{escape(filter_title)} filter"><span class="pill-label">{escape(filter_title)}</span>{"".join(pills_html)}</div>
<div class="controls-right">
<span class="select-wrap"><label for="model-filter">Model</label><select id="model-filter" class="sort" aria-label="Filter by model">{"".join(model_opts)}</select></span>
<span class="select-wrap"><label for="sort">Sort</label><select id="sort" class="sort" aria-label="Sort results"><option value="f">Quality</option><option value="c">Cost</option><option value="t">Speed</option></select></span>
<button type="button" id="reset-filters" class="reset-btn">Reset</button>
</div>
</div>
<div class="panels">
<section class="card"><div class="smallcaps">01 / Chart</div><h2>Quality vs. cost</h2><p>{escape(metric_label)} on the vertical axis. Higher and farther left is better.</p><div class="key" id="chart-key"></div><div class="plot" id="plot"></div></section>
<section class="card"><div class="headflex"><div><div class="smallcaps">02 / Results table</div><h2>Scores, cost, and speed</h2></div></div><p>{escape(metric_label)}, cloud API spend per 1,000 {escape(unit)}, and typical seconds per item. Click any model name to compare it across all benchmarks.</p><table id="results-table" aria-label="{escape(suite_cfg['title'])} results"><thead><tr><th>Model</th><th>{escape(col2_label)}</th><th>F1 ↑</th><th>USD / 1K ↓</th><th>Time ↓</th></tr></thead><tbody id="list"></tbody></table><div id="table-empty" style="display:none"></div><p class="under"><strong>Scored fields:</strong> {escape(scored_summary)}</p><p class="runline" id="runline"></p></section>
</div>
<section class="local" id="local"><div><div class="smallcaps">Local inference</div><h2>{escape(suite_cfg['local_title'])}</h2><p>{escape(suite_cfg['local_body'])}</p></div><span class="status-tag">Not yet benchmarked</span></section>
<footer id="methods"><div><h3>Configuration</h3><p>{suite_cfg['method_config']}</p></div><div><h3>Cost accounting</h3><p>{suite_cfg['method_cost']}</p><p style="margin-top:8px">Synthetic source: <a href="{escape(suite_cfg['generator_href'])}">{escape(suite_cfg['generator_label'])}</a></p></div></footer>
</main>
<script>{ui_script}</script>
<script defer src="/assets/section-index.js"></script>
</body></html>
"""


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
    # Load per-track datasets and write backward-compatible results.json feeds
    track_rows_map = {}
    for track in TRACKS:
        out_dir = ROOT / "dist/benchmarks" / track["slug"]
        out_dir.mkdir(parents=True, exist_ok=True)
        if "data_file" in track and (ROOT / track["data_file"]).is_file():
            data = json.loads((ROOT / track["data_file"]).read_text(encoding="utf-8"))
            rows = load_track_rows(data)
            track_rows_map[track["slug"]] = rows
            (out_dir / "results.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
            if track["slug"] == "weldbench-maploupe":
                for legacy_dir in (ROOT / "dist/weldbench/agents", ROOT / "dist/weldbench", ROOT / "dist/benchmarks/weldbench-agents"):
                    legacy_dir.mkdir(parents=True, exist_ok=True)
                    (legacy_dir / "results.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        else:
            track_rows_map[track["slug"]] = []
            planned_meta = {
                "schema_version": 2,
                "status": "planned",
                "suite": track["suite"],
                "track": track["slug"],
                "unit": track["unit"],
                "metric": track["primary_metric_label"],
                "label": "Planned benchmark, no published results yet",
                "charts": [],
            }
            (out_dir / "results.json").write_text(json.dumps(planned_meta, indent=2) + "\n", encoding="utf-8")

    # Build the two unified single-page suite views: /benchmarks/weldbench/ and /benchmarks/qvdbench/
    for suite_slug, suite_cfg in SUITES.items():
        suite_tracks = [t for t in TRACKS if t["suite"] == suite_slug]
        combined_rows = []
        tracks_meta = []
        for t in suite_tracks:
            rows = track_rows_map.get(t["slug"], [])
            tracks_meta.append({
                "slug": t["slug"],
                "key": t["filter_key"],
                "label": t["filter_label"],
                "title": t["title"],
                "summary": t["summary"],
                "scored_fields": t["scored_fields"],
                "generator_href": t["generator_href"],
                "generator_label": t["generator_label"],
                "count": len(rows),
            })
            for r in rows:
                combined_rows.append({
                    **r,
                    "track": t["slug"],
                    "filter_key": t["filter_key"],
                    "filter_label": t["filter_label"],
                })

        suite_dir = ROOT / "dist/benchmarks" / suite_slug
        suite_dir.mkdir(parents=True, exist_ok=True)
        html = render_unified_suite_page(suite_cfg, suite_tracks, combined_rows, tracks_meta)
        (suite_dir / "index.html").write_text(html, encoding="utf-8")
        (suite_dir / "results.json").write_text(
            json.dumps({
                "schema_version": 2,
                "suite": suite_slug,
                "unit": suite_cfg["unit"],
                "metric": suite_cfg["primary_metric_label"],
                "tracks": [t["slug"] for t in suite_tracks],
                "rows": combined_rows,
            }, indent=2) + "\n",
            encoding="utf-8",
        )

    # Render illustrative run detail page
    run_example_dir = ROOT / "dist/benchmarks/weldbench-agents/runs/example"
    run_example_dir.mkdir(parents=True, exist_ok=True)
    run_example_html = (ROOT / "src/weldbench-run-example.html").read_text(encoding="utf-8")
    (run_example_dir / "index.html").write_text(run_example_html, encoding="utf-8")

    # Redirects from per-benchmark slugs and legacy URLs to unified filter views
    redirects = [
        (ROOT / "dist/weldbench/index.html", "WeldBench moved", "/benchmarks/weldbench/",
         '<script src="/assets/legacy-weldbench-links.js"></script>'),
        (ROOT / "dist/weldbench/agents/index.html", "WeldBench-MapLoupe moved", "/benchmarks/weldbench/?benchmark=maploupe",
         '<script>location.replace("/benchmarks/weldbench/?benchmark=maploupe" + location.hash);</script>'),
        (ROOT / "dist/benchmarks/weldbench-agents/index.html", "WeldBench-MapLoupe moved", "/benchmarks/weldbench/?benchmark=maploupe",
         '<script>location.replace("/benchmarks/weldbench/?benchmark=maploupe" + location.hash);</script>'),
        (ROOT / "dist/benchmarks/weldbench-mapflashcard/index.html", "WeldBench-MapFlashCard", "/benchmarks/weldbench/?benchmark=mapflashcard",
         '<script>location.replace("/benchmarks/weldbench/?benchmark=mapflashcard" + location.hash);</script>'),
        (ROOT / "dist/benchmarks/weldbench-maploupe/index.html", "WeldBench-MapLoupe", "/benchmarks/weldbench/?benchmark=maploupe",
         '<script>location.replace("/benchmarks/weldbench/?benchmark=maploupe" + location.hash);</script>'),
        (ROOT / "dist/benchmarks/weldbench-oneshot/index.html", "WeldBench-OneShot", "/benchmarks/weldbench/?benchmark=oneshot",
         '<script>location.replace("/benchmarks/weldbench/?benchmark=oneshot" + location.hash);</script>'),
        (ROOT / "dist/benchmarks/weldbench-grounding/index.html", "WeldBench-Grounding", "/benchmarks/weldbench/?benchmark=grounding",
         '<script>location.replace("/benchmarks/weldbench/?benchmark=grounding" + location.hash);</script>'),
        (ROOT / "dist/benchmarks/qvdbench-mtr/index.html", "QVDBench-MTR", "/benchmarks/qvdbench/?doc=mtr",
         '<script>location.replace("/benchmarks/qvdbench/?doc=mtr" + location.hash);</script>'),
        (ROOT / "dist/benchmarks/qvdbench-wps/index.html", "QVDBench-WPS", "/benchmarks/qvdbench/?doc=wps",
         '<script>location.replace("/benchmarks/qvdbench/?doc=wps" + location.hash);</script>'),
        (ROOT / "dist/benchmarks/qvdbench-rt/index.html", "QVDBench-RT", "/benchmarks/qvdbench/?doc=rt",
         '<script>location.replace("/benchmarks/qvdbench/?doc=rt" + location.hash);</script>'),
        (ROOT / "dist/benchmarks/qvdbench-pwht/index.html", "QVDBench-PWHT", "/benchmarks/qvdbench/?doc=pwht",
         '<script>location.replace("/benchmarks/qvdbench/?doc=pwht" + location.hash);</script>'),
        (ROOT / "dist/benchmarks/qvdbench-cal/index.html", "QVDBench-Cal", "/benchmarks/qvdbench/?doc=cal",
         '<script>location.replace("/benchmarks/qvdbench/?doc=cal" + location.hash);</script>'),
        (ROOT / "dist/benchmarks/mtr-extract/index.html", "MTR-Extract moved to QVDBench", "/benchmarks/qvdbench/?doc=mtr",
         '<script>location.replace("/benchmarks/qvdbench/?doc=mtr" + location.hash);</script>'),
        (ROOT / "dist/benchmarks/wps-extract/index.html", "WPS-Extract moved to QVDBench", "/benchmarks/qvdbench/?doc=wps",
         '<script>location.replace("/benchmarks/qvdbench/?doc=wps" + location.hash);</script>'),
        (ROOT / "dist/benchmarks/rt-extract/index.html", "RT-Extract moved to QVDBench", "/benchmarks/qvdbench/?doc=rt",
         '<script>location.replace("/benchmarks/qvdbench/?doc=rt" + location.hash);</script>'),
        (ROOT / "dist/benchmarks/pwht-extract/index.html", "PWHT-Extract moved to QVDBench", "/benchmarks/qvdbench/?doc=pwht",
         '<script>location.replace("/benchmarks/qvdbench/?doc=pwht" + location.hash);</script>'),
        (ROOT / "dist/benchmarks/cal-extract/index.html", "Cal-Extract moved to QVDBench", "/benchmarks/qvdbench/?doc=cal",
         '<script>location.replace("/benchmarks/qvdbench/?doc=cal" + location.hash);</script>'),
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
