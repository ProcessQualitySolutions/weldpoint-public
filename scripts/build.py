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
.hero{padding:26px 0 18px}.eyebrow,.smallcaps{font-weight:700;font-size:.72rem;letter-spacing:.12em;color:var(--wine);text-transform:uppercase}.eyebrow a{text-decoration:none}.eyebrow a:hover{text-decoration:underline}
.hero h1{font-feature-settings:"kern";font:700 clamp(2.1rem,4.1vw,3.3rem)/1.05 Georgia,serif;letter-spacing:-.045em;margin:10px 0 10px}.hero p{margin:0;color:var(--muted);font-size:1rem;max-width:72ch}
.filter-bar{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:10px 14px;background:var(--paper);border:1px solid var(--line);border-radius:8px;padding:10px 14px;margin-bottom:18px}
.pill-group{display:flex;flex-wrap:wrap;gap:6px;align-items:center}
.pill-label{font-size:11px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:var(--muted);margin-right:4px}
.pill{appearance:none;border:1px solid #d4dbe8;background:#fff;color:#33445c;border-radius:999px;padding:5px 12px;font:600 12px/1.1 Arial,Helvetica,sans-serif;cursor:pointer;transition:background .12s,border-color .12s,color .12s}
.pill:hover{border-color:#9eb2d4;color:var(--ink)}
.pill[aria-pressed="true"]{background:var(--ink);border-color:var(--ink);color:#fff}
.pill .cnt{opacity:.72;font-weight:500;margin-left:3px}
.pill.empty{color:#7c8aa0}
.controls-right{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.modal-trigger{appearance:none;border:1px solid #c5d1e5;background:#f7f9fd;color:var(--ink);border-radius:6px;padding:6px 11px;font:600 12px Arial,Helvetica,sans-serif;cursor:pointer}
.modal-trigger:hover{border-color:var(--blue);color:var(--blue);background:#fff}
.arch-toggle{display:inline-flex;align-items:center;gap:5px;font:600 11.5px Arial,Helvetica,sans-serif;color:var(--muted);cursor:pointer;padding:4px 6px;border-radius:5px;user-select:none}
.arch-toggle input{margin:0;accent-color:var(--ink);cursor:pointer}
.select-wrap{display:inline-flex;align-items:center;gap:5px}
.select-wrap label{font-size:11px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:var(--muted)}
.sort{border:1px solid #d4dbe8;border-radius:6px;padding:5px 9px;color:#27364c;font:600 12px Arial,Helvetica,sans-serif;background:#fff;cursor:pointer}
.reset-btn{appearance:none;border:none;background:none;color:var(--blue);font:600 12px Arial,Helvetica,sans-serif;cursor:pointer;padding:4px 6px;display:none}
.reset-btn:hover{text-decoration:underline;text-underline-offset:3px}
.axis-toggle{display:inline-flex;border:1px solid #d4dbe8;border-radius:6px;overflow:hidden;background:#f7f9fc}
.axis-btn{appearance:none;border:none;background:transparent;color:#475870;padding:5px 11px;font:600 11.5px Arial,Helvetica,sans-serif;cursor:pointer}
.axis-btn[aria-pressed="true"]{background:var(--ink);color:#fff}
.panels{display:flex;flex-direction:column;gap:20px}
.card{background:var(--paper);border:1px solid var(--line);border-radius:8px;padding:20px 24px;min-width:0}.card h2{font:700 1.35rem/1.18 Georgia,serif;letter-spacing:-.03em;margin:5px 0 6px}.card p{margin:0;color:var(--muted);font-size:.9rem}
.key{display:flex;flex-wrap:wrap;gap:14px;align-items:center;margin:10px 0 0;color:var(--muted);font-size:11.5px}.key-item{display:inline-flex;align-items:center;gap:6px}.dash{width:22px;border-top:2px dotted #536174;display:inline-block}
.plot{margin-top:8px;display:block}.plot svg{width:100%;height:auto;display:block;overflow:visible;color:#4e5c71}.plot text{font:11.5px Arial;fill:#536174}.plot text.point{fill:#1f304a;stroke:white;stroke-linejoin:round;stroke-width:3px;paint-order:stroke fill}.plot tspan.pt-name{font-weight:700;font-size:11.5px;fill:#172135}.plot tspan.pt-think{font-weight:400;font-size:10.5px;fill:#66758c}.plot tspan.pt-sub{font-weight:400;font-size:10px;fill:#64748b}.plot text.axis{font-size:10px;font-weight:700;letter-spacing:1px}
.headflex{display:flex;justify-content:space-between;gap:12px;align-items:flex-start;flex-wrap:wrap}
table{border-collapse:collapse;width:100%;table-layout:fixed;margin-top:12px;font-variant-numeric:tabular-nums;font-size:.8em}
th{text-align:left;color:var(--muted);font-size:.85em;letter-spacing:.06em;text-transform:uppercase;padding:6px 0;border-bottom:1px solid var(--line)}
th:nth-child(1){width:30%}th:nth-child(2){width:24%;padding-right:16px}th:nth-child(3){width:24%;padding-left:8px;padding-right:16px}th:nth-child(4){width:22%;padding-left:8px}
td{padding:7px 0;border-bottom:1px solid #edf0f5;vertical-align:middle}
td:nth-child(2){padding-right:16px}td:nth-child(3){padding-left:8px;padding-right:16px}td:nth-child(4){padding-left:8px}
tr.data-row{cursor:pointer;transition:background .1s}
tr.data-row:hover,tr.mobile-name-row:hover{background:#f7f9fd}
tr.is-pinned{background:#eef4ff}
tr.is-dimmed{opacity:.55}
.name-cell{min-width:0}
.name-top{display:flex;align-items:baseline;gap:5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.model-btn{appearance:none;border:none;background:none;padding:0;font:inherit;color:inherit;cursor:pointer;text-align:left;display:inline-flex;align-items:baseline;gap:5px;max-width:100%;overflow:hidden;text-overflow:ellipsis}
.model-btn b{font-weight:700;color:var(--ink)}
.thinking{font-weight:400;color:#6c7b91;font-size:.92em}
.method-sub{font-size:.88em;color:#64748b;margin-top:1px;padding-left:13px;line-height:1.2;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.arch-badge{font-size:.8em;color:#8d2053;background:#fdf2f7;border:1px solid #f0c9dc;border-radius:3px;padding:0 4px;font-weight:600}
.dot{display:inline-block;margin-right:6px;width:7px;height:7px;border-radius:50%;background:var(--c);vertical-align:middle;flex:none}
.measure{display:flex;flex-direction:column;gap:4px;align-items:stretch}.measure b{font-size:1em;line-height:1.15;text-align:left}
.time-cell{display:flex;align-items:center;justify-content:space-between;gap:8px;width:100%}.time-cell b{font-size:1em;text-align:left;white-space:nowrap}.clock-tip{display:inline-flex;align-items:center;flex:none}.clock-svg{width:24px;height:24px;display:block;overflow:visible}
.track{display:block;width:100%;height:5px;background:#edf0f5;border-radius:3px}.track i{display:block;height:100%;background:var(--c);border-radius:3px;min-width:2px}.track.cost i{opacity:.65}
.cost-na{color:#8a97ab;font-weight:600}
.switch-axis-link{appearance:none;border:none;background:none;color:var(--blue);font:600 11.5px Arial,Helvetica,sans-serif;cursor:pointer;padding:0;text-decoration:underline;text-underline-offset:2px}
.skill-stats{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;margin:12px 0 4px}
.skill-stat{background:#f8f9fc;border:1px solid var(--line);border-radius:6px;padding:10px 12px}
.skill-stat .st-lbl{font-size:10.5px;font-weight:700;letter-spacing:.07em;text-transform:uppercase;color:var(--muted)}
.skill-stat .st-val{font:700 1.25rem/1.2 Georgia,serif;color:var(--ink);margin-top:2px;font-variant-numeric:tabular-nums}
.skill-stat .st-sub{font-size:11.5px;color:#15803d;font-weight:600;margin-top:2px}
.skill-stat .st-sub.muted{color:var(--muted);font-weight:500}
.skill-plot{margin-top:10px;display:block}.skill-plot svg{width:100%;height:auto;display:block;overflow:visible}
.skill-plot text{font:11.5px Arial,Helvetica,sans-serif;fill:#536174}
.skill-plot text.sp-model{font-weight:700;fill:#172135;font-size:11.5px}
.skill-plot text.sp-rt{font-weight:400;fill:#64748b;font-size:10px}
.skill-plot text.sp-lift{font-weight:700;font-size:11px;font-variant-numeric:tabular-nums}
.skill-plot text.sp-axis{font-size:10px;font-weight:700;letter-spacing:.8px;fill:#64748b}
.under{margin-top:12px!important;font-size:.84rem!important}.under strong{color:var(--ink)}
.runline{border-top:1px solid var(--line);padding-top:10px;color:var(--muted);margin-top:10px!important;font-size:.82rem!important}
.pin-note{color:var(--blue);font-weight:600;margin-left:8px;cursor:pointer;text-decoration:underline;background:none;border:none;font-size:inherit;padding:0}
.doc-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;margin-top:14px}
.doc-item{background:#f8f9fc;border:1px solid var(--line);border-radius:6px;padding:14px 16px;display:flex;flex-direction:column;gap:6px}
.doc-item h3{margin:0;font:700 1.02rem/1.22 Georgia,serif;color:var(--ink)}
.doc-item p{margin:0;font-size:.86rem;color:var(--muted)}
.doc-item ul{margin:2px 0 0;padding-left:18px;color:var(--muted);font-size:.83rem;line-height:1.45}
.doc-item a.doc-filter-link{margin-top:auto;padding-top:6px;font-size:.82rem;font-weight:700;color:var(--blue);text-decoration:none}
.doc-item a.doc-filter-link:hover{text-decoration:underline;text-underline-offset:3px}
.method-grid{display:grid;grid-template-columns:1fr 1fr;gap:20px 28px;margin-top:14px}
.method-block h3{margin:0 0 6px;color:var(--ink);font-size:.92rem;font-weight:700}
.method-block p{margin:0;color:var(--muted);font-size:.87rem;line-height:1.58}
.method-block p+p{margin-top:8px}
.method-block a{font-weight:700;color:var(--blue);text-decoration:none}
.method-block a:hover{text-decoration:underline;text-underline-offset:3px}
.method-block code{font-size:.9em;color:var(--ink);background:#f1f4f9;padding:1px 4px;border-radius:3px}
.method-safety{margin-top:10px;padding:10px 12px;background:#f8f9fc;border:1px solid var(--line);border-left:3px solid var(--wine);border-radius:4px;font-size:.84rem;color:var(--muted)}
.method-safety strong{color:var(--ink)}
footer.site-foot{display:flex;flex-wrap:wrap;align-items:center;gap:10px 18px;border-top:1px solid var(--line);margin-top:24px;padding:18px 0 32px;color:var(--muted);font-size:.84rem}
footer.site-foot b{color:var(--ink)}
footer.site-foot p{margin:0}
footer.site-foot p a{color:inherit;font-weight:600;text-decoration:underline;text-underline-offset:2px}
.foot-links{margin-left:auto;display:flex;flex-wrap:wrap;gap:14px}
.foot-links a{font-weight:700;color:var(--blue);text-decoration:none}
.foot-links a:hover{text-decoration:underline;text-underline-offset:3px}
/* Comparison Modal */
dialog.compare-modal{border:1px solid var(--line);border-radius:10px;padding:0;width:min(760px,94vw);max-height:85vh;background:#fff;color:var(--ink);box-shadow:0 22px 60px rgba(15,23,42,.22)}
dialog.compare-modal::backdrop{background:rgba(15,23,42,.45)}
.modal-head{display:flex;align-items:center;justify-content:space-between;padding:14px 18px;border-bottom:1px solid var(--line)}
.modal-head h2{margin:0;font:700 1.12rem/1.2 Georgia,serif}
.modal-close{appearance:none;border:1px solid #d4dbe8;background:#fff;border-radius:6px;padding:4px 10px;font:600 13px Arial;cursor:pointer;color:var(--muted)}
.modal-close:hover{color:var(--ink);border-color:var(--ink)}
.modal-tools{display:flex;flex-wrap:wrap;gap:8px;align-items:center;padding:12px 18px;background:#f8f9fc;border-bottom:1px solid var(--line)}
.modal-search{flex:1;min-width:180px;border:1px solid #cdd6e4;border-radius:6px;padding:6px 10px;font:13px Arial,Helvetica,sans-serif;background:#fff;color:var(--ink)}
.modal-act{appearance:none;border:1px solid #d4dbe8;background:#fff;color:#33445c;border-radius:6px;padding:5px 10px;font:600 11.5px Arial;cursor:pointer}
.modal-act:hover{border-color:var(--blue);color:var(--blue)}
.modal-body{padding:10px 18px 14px;overflow:auto;max-height:52vh}
table.matrix{margin:0;font-size:12.5px;table-layout:auto}
table.matrix th{font-size:10.5px;padding:7px 8px;text-align:center;width:auto!important;white-space:nowrap}
table.matrix th:first-child{text-align:left;padding-left:0}
table.matrix td{padding:7px 8px;text-align:center;border-bottom:1px solid #edf0f5}
table.matrix td:first-child{text-align:left;padding-left:0;white-space:nowrap}
table.matrix input[type=checkbox]{width:15px;height:15px;accent-color:var(--ink);cursor:pointer;vertical-align:middle}
.m-row-label{display:inline-flex;align-items:center;gap:7px;cursor:pointer}
.modal-foot{display:flex;align-items:center;justify-content:space-between;padding:11px 18px;border-top:1px solid var(--line);background:#f8f9fc;font-size:12.5px;color:var(--muted)}
.modal-done{appearance:none;border:1px solid var(--ink);background:var(--ink);color:#fff;border-radius:6px;padding:6px 16px;font:600 12.5px Arial;cursor:pointer}
.mobile-name-row{display:none}
@media (max-width:850px){.nav,.wrap{padding:0 22px}.doc-grid,.method-grid{grid-template-columns:1fr}}
@media (max-width:640px){.nav,.wrap{padding:0 16px}.hero{padding:20px 0 14px}.hero p{font-size:.94rem}.card{padding:16px 14px}.foot-links{margin-left:0}.plot text{font-size:14px}.plot text.axis{font-size:12px}.skill-stats{grid-template-columns:1fr;gap:8px}.skill-plot text.sp-model{font-size:13px}.filter-bar{padding:10px 12px}thead th:nth-child(1),tr.data-row td:nth-child(1){display:none}thead th:nth-child(2),tr.data-row td:nth-child(2){width:34%;padding-right:10px}thead th:nth-child(3),tr.data-row td:nth-child(3){width:34%;padding-left:4px;padding-right:10px}thead th:nth-child(4),tr.data-row td:nth-child(4){width:32%;padding-left:4px}.mobile-name-row{display:table-row;cursor:pointer}.mobile-name-row td{display:table-cell;width:auto;padding:9px 0 2px;border-bottom:none}.mobile-name-row+tr.data-row td{padding-top:3px;padding-bottom:9px}}
""".strip()


def site_header(active="weldbench"):
    links = [
        ("/", "Home", "home"),
        ("/weldbench/", "WeldBench", "weldbench"),
        ("/qvdbench/", "QVDBench", "qvdbench"),
    ]
    nav_items = []
    for href, label, key in links:
        attr = ' aria-current="page"' if key == active else ""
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
    if schema_version == 2:
        for record in data["charts"]:
            name = record["name"]
            score = record["primary_score"]
            cost = record["billed_usd"]
            attempts = record["attempted_items"]
            color = record["color"]
            med_s = record.get("median_seconds")
            if score is None:
                continue
            assert 0 <= score <= 1 and type(attempts) is int and attempts > 0
            assert cost is None or (math.isfinite(cost) and cost >= 0)
            assert med_s is None or (math.isfinite(med_s) and med_s >= 0)
            assert re.fullmatch(r"#[a-fA-F0-9]{6}", color)
            rt = str(record.get("runtime_type") or "openrouter").lower()
            if rt == "hosted":
                rt = "openrouter"
            rows.append({
                "run_id": record.get("run_id") or re.sub(r"[^a-z0-9-]+", "-", name.lower()).strip("-"),
                "name": name,
                "thinking": str(record.get("thinking") or "default"),
                "runtime": rt,
                "archived": bool(record.get("archived", False)),
                "score": round(score * 100, 4),
                "cost_1k": round(cost / attempts * 1000, 4) if cost is not None else None,
                "billed_usd": round(cost, 6) if cost is not None else None,
                "attempts": attempts,
                "color": color,
                "median_s": med_s,
            })
    else:
        raise AssertionError(f"Unsupported schema_version: {schema_version}")
    assert len(rows) == len({(r["name"], r["runtime"], r["thinking"]) for r in rows})
    return rows


def render_unified_suite_page(suite_cfg, suite_tracks, combined_rows, tracks_meta):
    suite_slug = suite_cfg["slug"]
    is_weld = suite_slug == "weldbench"
    filter_param = "benchmark" if is_weld else "doc"
    filter_title = "Benchmark" if is_weld else "Doc type"
    all_label = "All"
    unit = suite_cfg["unit"]
    unit_singular = "drawing" if unit == "drawings" else "document"
    metric_label = suite_cfg["primary_metric_label"]
    default_filter = suite_cfg.get("default_filter", "all")

    # Initial pills (counts populated dynamically by JS so Show Archived updates counts live)
    pills_html = []
    if not is_weld:
        pills_html.append(
            f'<button type="button" class="pill" data-filter="all" aria-pressed="false">{all_label} <span class="cnt"></span></button>'
        )
    for m in tracks_meta:
        pills_html.append(
            f'<button type="button" class="pill" data-filter="{escape(m["key"])}" aria-pressed="false">'
            f'{escape(m["label"])} <span class="cnt"></span></button>'
        )
    if is_weld:
        pills_html.append(
            f'<button type="button" class="pill" data-filter="all" aria-pressed="false">{all_label} <span class="cnt"></span></button>'
        )

    payload = {
        "suite": suite_slug,
        "unit": unit,
        "unitSingular": unit_singular,
        "metricLabel": metric_label,
        "filterParam": filter_param,
        "defaultFilter": default_filter,
        "tracks": tracks_meta,
        "rows": combined_rows,
    }
    js_payload = json.dumps(payload).replace("<", r"\u003c")

    ui_script = f"""
const DATA={js_payload};
const trackByKey=Object.fromEntries(DATA.tracks.map(t=>[t.key,t]));
const hasArchived=DATA.rows.some(r=>r.archived);

// Selection model: selectedKeys holds explicit `model||filter_key` keys when custom-selected via modal,
// OR null when driven directly by the quick benchmark pill (`state.activePill`).
const defaultXAxis=DATA.rows.some(r=>r.cost_1k!==null)?'cost':'time';
const state={{
  activePill: DATA.defaultFilter,
  selectedKeys: null,
  showArchived: false,
  xAxis: defaultXAxis, // 'cost' | 'time'
  sort: 'f',     // 'f' | 'c' | 't'
  pinnedIds: new Set(),
  modalSearch: '',
}};

function rowGroupKey(r){{return r.name+'||'+r.runtime+'||'+r.thinking;}}
function rowKey(r){{return rowGroupKey(r)+'||'+r.filter_key;}}
function esc(s){{return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');}}
function fmtSec(t){{return t===null||t===undefined?'—':(t<10?t.toFixed(1)+'s':Math.round(t)+'s');}}
function fmtTime1k(medS){{
  if(medS===null||medS===undefined)return '—';
  const totalMin=Math.round((medS*1000)/60);
  const hr=Math.floor(totalMin/60);
  const mn=totalMin%60;
  if(hr<=0)return mn+'min';
  if(mn===0)return hr+'hr';
  return hr+'hr '+mn+'min';
}}
function estHours1k(medS){{return (medS===null||medS===undefined)?0:(medS*1000/3600);}}
function subtitleFor(r){{return `${{r.filter_key}}/${{r.runtime||'openrouter'}}`;}}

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
  const tip=`${{fmtSec(t)}} per ${{DATA.unitSingular}} (${{turns.toFixed(1)}} × 60s)`;
  return `<span class="clock-tip" title="${{esc(tip)}}"><svg class="clock-svg" viewBox="0 0 30 30" role="img" aria-label="${{esc(tip)}}"><title>${{esc(tip)}}</title><rect x="12.8" y="1.5" width="4.4" height="2" rx=".8" fill="#9aa6b8"/><line x1="15" y1="3.4" x2="15" y2="5" stroke="#9aa6b8" stroke-width="1.3"/><circle cx="${{cx}}" cy="${{cy}}" r="${{rDial}}" fill="#fff" stroke="#cfd7e3" stroke-width="1.2"/><path d="M15 6.4v1.4M15 25.2v1.4M4.9 16.5h1.4M23.7 16.5h1.4" stroke="#cfd7e3" stroke-width="1"/><path d="${{d}}" fill="none" stroke="${{col}}" stroke-width="1.35" stroke-linecap="round"/><path d="M${{a1x.toFixed(2)}} ${{a1y.toFixed(2)}}L${{lx.toFixed(2)}} ${{ly.toFixed(2)}}L${{a2x.toFixed(2)}} ${{a2y.toFixed(2)}}" fill="none" stroke="${{col}}" stroke-width="1.35" stroke-linecap="round" stroke-linejoin="round"/></svg></span>`;
}}

function visiblePool(){{
  return DATA.rows.filter(r=>state.showArchived||!r.archived);
}}

function isRowSelected(r){{
  if(state.selectedKeys!==null)return state.selectedKeys.has(rowKey(r));
  if(state.activePill==='all')return true;
  return r.filter_key===state.activePill;
}}

function readUrlState(){{
  try{{
    const sp=new URLSearchParams(window.location.search);
    if(sp.get('archived')==='1')state.showArchived=true;
    const f=sp.get(DATA.filterParam);
    if(f&&(f==='all'||trackByKey[f]))state.activePill=f;
    const m=sp.get('model');
    if(m&&DATA.rows.some(r=>r.name===m)){{
      state.activePill='custom';
      state.selectedKeys=new Set(DATA.rows.filter(r=>r.name===m).map(rowKey));
    }}
    const x=sp.get('x');
    if(x==='time'||x==='cost')state.xAxis=x;
  }}catch(_e){{}}
}}

function syncUrlState(){{
  try{{
    const sp=new URLSearchParams();
    if(state.selectedKeys===null&&state.activePill!==DATA.defaultFilter)sp.set(DATA.filterParam,state.activePill);
    if(state.showArchived)sp.set('archived','1');
    if(state.xAxis!==defaultXAxis)sp.set('x',state.xAxis);
    const qs=sp.toString();
    window.history.replaceState(null,'',window.location.pathname+(qs?'?'+qs:'')+window.location.hash);
  }}catch(_e){{}}
}}

function radiusFor(val,minV,maxV){{
  if(val===null||val===undefined)return 7.5;
  if(maxV<=minV)return 7.5;
  const u=Math.max(0,Math.min(1,(val-minV)/(maxV-minV)));
  return 5.0+Math.sqrt(u)*9.5;
}}
function fmtCostTip(r){{return r.cost_1k===null?'cost N/A (local)':`$${{r.cost_1k.toFixed(2)}}/1K`;}}

function renderChart(pool,selected){{
  const plotEl=document.querySelector('#plot');
  const keyEl=document.querySelector('#chart-key');
  const isTimeX=state.xAxis==='time';
  const L=56,T=26,W=870,H=282;

  const plotPool=isTimeX?pool.filter(r=>r.median_s!==null&&r.median_s!==undefined):pool.filter(r=>r.cost_1k!==null);
  const plotSelected=isTimeX?selected.filter(r=>r.median_s!==null&&r.median_s!==undefined):selected.filter(r=>r.cost_1k!==null);
  const omittedLocal=isTimeX?0:selected.filter(r=>r.cost_1k===null).length;

  const xVal=r=>isTimeX?estHours1k(r.median_s):r.cost_1k;
  const szVal=r=>isTimeX?r.cost_1k:estHours1k(r.median_s);

  const maxXRaw=plotPool.length?Math.max(...plotPool.map(xVal)):(isTimeX?60:100);
  const stepUnit=isTimeX?10:20;
  const xmax=Math.max(stepUnit,stepUnit*Math.ceil((maxXRaw*1.08)/stepUnit));
  const minFRaw=plotPool.length?Math.min(...plotPool.map(r=>r.score)):0;
  const fmin=plotPool.length?Math.max(0,Math.min(85,5*Math.floor(minFRaw/5))):0;

  const szVals=plotPool.map(szVal).filter(v=>v!==null&&v!==undefined);
  const minSz=szVals.length?Math.min(...szVals):0;
  const maxSz=szVals.length?Math.max(...szVals):1;

  const px=v=>L+W*v/xmax;
  const py=f=>T+H*(100-f)/(100-fmin);
  const s=[];

  const ytick=(100-fmin)<=40?5:10;
  for(let f=fmin;f<=100;f+=ytick){{
    const y=py(f);
    s.push(`<path d="M${{L}} ${{y.toFixed(1)}}h${{W}}" stroke="#e2e5eb" stroke-dasharray="2 4"/><text x="44" y="${{(y+4).toFixed(1)}}" text-anchor="end">${{f}}%</text>`);
  }}
  const stepX=Math.max(1,Math.round(xmax/6/5)*5||Math.max(1,Math.floor(xmax/5)));
  const xTicks=[];
  for(let v=0;v<=xmax;v+=stepX)xTicks.push(v);
  if(xTicks[xTicks.length-1]!==xmax)xTicks.push(xmax);
  for(const v of xTicks){{
    const x=px(v);
    const lbl=isTimeX?`${{v}}hr`:`$${{v}}`;
    s.push(`<path d="M${{x.toFixed(1)}} ${{T}}v${{H}}" stroke="#eceef2"/><text x="${{x.toFixed(1)}}" y="${{T+H+22}}" text-anchor="middle">${{lbl}}</text>`);
  }}
  s.push(`<path d="M${{L}} ${{T}}v${{H}}h${{W}}" fill="none" stroke="#bdc4cf"/>`);

  // Pareto frontier over selected plottable runs
  if(plotSelected.length>=2){{
    const front=[];
    for(const r of [...plotSelected].sort((a,b)=>xVal(a)-xVal(b)||b.score-a.score)){{
      if(!front.length||r.score>front[front.length-1].score)front.push(r);
    }}
    if(front.length>=2){{
      s.push(`<polyline points="${{front.map(r=>`${{px(xVal(r)).toFixed(1)}},${{py(r.score).toFixed(1)}}`).join(' ')}}" fill="none" stroke="#536174" stroke-width="1.4" stroke-dasharray="4 5"/>`);
    }}
  }}

  const hasPinned=state.pinnedIds.size>0;
  const unselected=plotPool.filter(r=>!isRowSelected(r));

  // 1. Background low-opacity unselected dots (all non-archived runs stay visible in context)
  for(const r of unselected){{
    const x=px(xVal(r)),y=py(r.score),rad=radiusFor(szVal(r),minSz,maxSz);
    const isPin=state.pinnedIds.has(r.run_id);
    const op=isPin?1.0:0.15;
    const tip=esc(`${{r.name}} (${{r.thinking}}) · ${{subtitleFor(r)}}: ${{r.score.toFixed(1)}}% ${{DATA.metricLabel}}, ${{fmtCostTip(r)}}, ${{fmtTime1k(r.median_s)}}/1K (${{fmtSec(r.median_s)}}/${{DATA.unitSingular}})`);
    s.push(`<circle cx="${{x.toFixed(1)}}" cy="${{y.toFixed(1)}}" r="${{rad.toFixed(1)}}" fill="${{r.color}}" fill-opacity="${{op}}" stroke="${{isPin?'#172135':'white'}}" stroke-width="${{isPin?2.2:1.2}}" stroke-opacity="${{isPin?1:0.4}}"><title>${{tip}}</title></circle>`);
  }}

  // 2. Active/selected dots (and any pinned unselected dots) with two-line labels
  const foreground=hasPinned
    ? [...plotSelected,...unselected.filter(r=>state.pinnedIds.has(r.run_id))]
    : plotSelected;
  const placed=[];
  for(const r of [...foreground].sort((a,b)=>b.score-a.score)){{
    const x=px(xVal(r)),y=py(r.score),rad=radiusFor(szVal(r),minSz,maxSz);
    const isPin=state.pinnedIds.has(r.run_id);
    const op=(!hasPinned||isPin)?0.92:0.22;
    const tip=esc(`${{r.name}} (${{r.thinking}}) · ${{subtitleFor(r)}}: ${{r.score.toFixed(1)}}% ${{DATA.metricLabel}}, ${{fmtCostTip(r)}}, ${{fmtTime1k(r.median_s)}}/1K (${{fmtSec(r.median_s)}}/${{DATA.unitSingular}})`);
    const localRing=(r.cost_1k===null&&(!hasPinned||isPin))?`<circle cx="${{x.toFixed(1)}}" cy="${{y.toFixed(1)}}" r="${{(rad+3.2).toFixed(1)}}" fill="none" stroke="${{r.color}}" stroke-width="1.4" stroke-dasharray="2.5 2"/>`:'';
    const ring=isPin?`<circle cx="${{x.toFixed(1)}}" cy="${{y.toFixed(1)}}" r="${{(rad+4.5).toFixed(1)}}" fill="none" stroke="${{r.color}}" stroke-width="2" stroke-opacity=".85"/>`:localRing;
    s.push(ring+`<circle cx="${{x.toFixed(1)}}" cy="${{y.toFixed(1)}}" r="${{rad.toFixed(1)}}" fill="${{r.color}}" fill-opacity="${{op}}" stroke="white" stroke-width="${{isPin?2.2:1.6}}"><title>${{tip}}</title></circle>`);

    // Show full labels for selected (or pinned) points
    if(!hasPinned||isPin){{
      const anchor=xVal(r)>0.74*xmax?'end':'start';
      const tx=x+(anchor==='end'?-(rad+6):(rad+6));
      let ty=y-2;
      for(let k=0;k<10;k++){{
        const conflict=placed.some(([ox,oy])=>Math.abs(ty-oy)<25&&Math.abs(tx-ox)<160);
        if(!conflict)break;
        ty+=(ty<=T+H-34)?25:-25;
      }}
      placed.push([tx,ty]);
      s.push(
        `<text class="point" x="${{tx.toFixed(1)}}" y="${{ty.toFixed(1)}}" text-anchor="${{anchor}}">`+
        `<tspan class="pt-name">${{esc(r.name)}}</tspan><tspan class="pt-think"> ${{esc(r.thinking)}}</tspan>`+
        `<tspan class="pt-sub" x="${{tx.toFixed(1)}}" dy="12">${{esc(subtitleFor(r))}}</tspan>`+
        `</text>`
      );
    }}
  }}

  if(!plotPool.length){{
    s.push(`<text x="${{(L+W/2).toFixed(0)}}" y="${{(T+H/2).toFixed(0)}}" text-anchor="middle" style="font-size:13px;fill:#64748b">No published runs yet — results will appear here once audited.</text>`);
  }}

  const xLabel=isTimeX
    ?`EST. TIME TO MAP · HOURS / 1,000 ${{DATA.unit.toUpperCase()}}`
    :`API SPEND · USD / 1,000 ${{DATA.unit.toUpperCase()}}`;
  s.push(`<text x="${{(L+W/2).toFixed(0)}}" y="${{T+H+46}}" text-anchor="middle" class="axis">${{esc(xLabel)}}</text>`);
  plotEl.innerHTML=`<svg viewBox="0 0 960 364" role="img" aria-label="${{esc(DATA.metricLabel)}} chart">${{s.join('')}}</svg>`;

  const hasLocalOnPlot=plotPool.some(r=>r.cost_1k===null);
  const szDesc=isTimeX?(hasLocalOnPlot?'spend (USD / 1K; dashed = local)':'spend (USD / 1K)'):'est. time / 1K';
  const keys=[
    `<span class="key-item"><span class="dash"></span>Pareto frontier</span>`,
    `<span class="key-item"><svg width="26" height="14" viewBox="0 0 26 14" aria-hidden="true"><circle cx="5" cy="7" r="3.5" fill="#516075" fill-opacity=".55"/><circle cx="17" cy="7" r="6.2" fill="#516075" fill-opacity=".55"/></svg>Dot size: ${{szDesc}}</span>`,
  ];
  if(unselected.length){{
    keys.push(`<span class="key-item"><svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"><circle cx="6" cy="6" r="4.5" fill="#516075" fill-opacity=".18"/></svg>Unselected benchmarks</span>`);
  }}
  if(omittedLocal>0){{
    keys.push(`<span class="key-item">${{omittedLocal}} local run${{omittedLocal===1?'':'s'}} (cost N/A) — <button type="button" class="switch-axis-link" id="switch-time-axis">view on Est. Time / 1K</button></span>`);
  }}
  keyEl.innerHTML=keys.join('');
  const sw=document.querySelector('#switch-time-axis');
  if(sw)sw.addEventListener('click',()=>{{state.xAxis='time';syncUrlState();update();}});
  const priced=pool.filter(r=>r.cost_1k!==null);
  return Math.max(20,20*Math.ceil(((priced.length?Math.max(...priced.map(r=>r.cost_1k)):100)*1.08)/20));
}}

function renderModalMatrix(){{
  const body=document.querySelector('#modal-matrix-body');
  const foot=document.querySelector('#modal-count');
  const pool=visiblePool();
  const q=state.modalSearch.trim().toLowerCase();
  const groupMap=new Map();
  for(const r of pool){{
    const gk=rowGroupKey(r);
    if(!groupMap.has(gk))groupMap.set(gk,{{gk,name:r.name,runtime:r.runtime,thinking:r.thinking,color:r.color,archived:r.archived}});
  }}
  const groups=[...groupMap.values()].sort((a,b)=>a.name.localeCompare(b.name)||a.runtime.localeCompare(b.runtime)||a.thinking.localeCompare(b.thinking));
  const filteredGroups=q?groups.filter(g=>(g.name+' '+g.runtime+' '+g.thinking).toLowerCase().includes(q)):groups;
  const byGroupTrack=new Map(pool.map(r=>[rowKey(r),r]));

  const curSet=new Set(pool.filter(isRowSelected).map(rowKey));
  const cols=DATA.tracks;

  let headHtml='<tr><th>Model</th>';
  for(const t of cols){{
    const colRuns=filteredGroups.map(g=>byGroupTrack.get(g.gk+'||'+t.key)).filter(Boolean);
    const allCol=colRuns.length>0&&colRuns.every(r=>curSet.has(rowKey(r)));
    headHtml+=`<th><label style="cursor:pointer;display:inline-flex;align-items:center;gap:4px"><input type="checkbox" class="mx-col" data-col="${{esc(t.key)}}" ${{allCol?'checked':''}} ${{colRuns.length?'':'disabled'}}> ${{esc(t.label)}}</label></th>`;
  }}
  headHtml+='</tr>';

  let rowsHtml='';
  for(const g of filteredGroups){{
    const mRuns=cols.map(t=>byGroupTrack.get(g.gk+'||'+t.key)).filter(Boolean);
    const allRow=mRuns.length>0&&mRuns.every(r=>curSet.has(rowKey(r)));
    const rtBadge=g.runtime==='local'?' <span class="thinking">/local</span>':'';
    rowsHtml+=`<tr><td><label class="m-row-label"><input type="checkbox" class="mx-row" data-group="${{esc(g.gk)}}" ${{allRow?'checked':''}}><span class="dot" style="--c:${{g.color}}"></span><b>${{esc(g.name)}}</b> <span class="thinking">${{esc(g.thinking)}}</span>${{rtBadge}}${{g.archived?' <span class="arch-badge">archived</span>':''}}</label></td>`;
    for(const t of cols){{
      const r=byGroupTrack.get(g.gk+'||'+t.key);
      if(!r){{
        rowsHtml+='<td style="color:#b6c0cf">—</td>';
      }}else{{
        const chk=curSet.has(rowKey(r))?'checked':'';
        rowsHtml+=`<td><input type="checkbox" class="mx-cell" data-key="${{esc(rowKey(r))}}" ${{chk}} title="${{esc(g.name)}} · ${{esc(t.label)}}/${{esc(g.runtime)}} (${{r.score.toFixed(1)}}%)"></td>`;
      }}
    }}
    rowsHtml+='</tr>';
  }}
  if(!filteredGroups.length){{
    rowsHtml=`<tr><td colspan="${{cols.length+1}}" style="text-align:center;color:#64748b;padding:18px">No matching models.</td></tr>`;
  }}
  body.innerHTML=`<table class="matrix"><thead>${{headHtml}}</thead><tbody>${{rowsHtml}}</tbody></table>`;
  foot.textContent=`${{curSet.size}} of ${{pool.length}} runs selected`;
}}

function ensureCustomSet(){{
  if(state.selectedKeys===null){{
    state.selectedKeys=new Set(visiblePool().filter(isRowSelected).map(rowKey));
    state.activePill='custom';
  }}
}}

function renderSkillChart(pool){{
  const plotEl=document.querySelector('#skill-plot');
  const statsEl=document.querySelector('#skill-stats');
  const keyEl=document.querySelector('#skill-key');
  const noteEl=document.querySelector('#skill-note');
  if(!plotEl)return;

  const methods=['oneshot','maploupe','mapflashcard'];
  const groupsMap=new Map();
  for(const r of pool){{
    if(!methods.includes(r.filter_key))continue;
    const gk=rowGroupKey(r);
    if(!groupsMap.has(gk))groupsMap.set(gk,{{gk,name:r.name,runtime:r.runtime,thinking:r.thinking,archived:!!r.archived,scores:{{}},ids:{{}}}});
    const g=groupsMap.get(gk);
    g.scores[r.filter_key]=r.score;
    g.ids[r.filter_key]=r.run_id;
  }}
  const rows=[...groupsMap.values()].filter(g=>Object.keys(g.scores).length>=2);
  rows.sort((a,b)=>{{
    const maxA=Math.max(...Object.values(a.scores));
    const maxB=Math.max(...Object.values(b.scores));
    return maxB-maxA||a.name.localeCompare(b.name);
  }});

  if(!rows.length){{
    if(statsEl)statsEl.innerHTML='';
    if(keyEl)keyEl.innerHTML='';
    plotEl.innerHTML='<p class="under">Need at least two evaluation methods per model to compare harnesses.</p>';
    if(noteEl)noteEl.textContent='';
    return;
  }}

  // Paired averages across models that have all 3 methods (falls back to all multi-method rows)
  const paired3=rows.filter(g=>g.scores.oneshot!==undefined&&g.scores.maploupe!==undefined&&g.scores.mapflashcard!==undefined);
  const avgSet=paired3.length?paired3:rows;
  const avgOf=k=>{{
    const vals=avgSet.map(g=>g.scores[k]).filter(v=>v!==undefined);
    return vals.length?vals.reduce((a,b)=>a+b,0)/vals.length:null;
  }};
  const aOS=avgOf('oneshot'), aML=avgOf('maploupe'), aFC=avgOf('mapflashcard');
  let fcWins=0, mlWins=0, osWins=0;
  for(const g of rows){{
    const best=Object.entries(g.scores).sort((a,b)=>b[1]-a[1])[0][0];
    if(best==='mapflashcard')fcWins++;
    else if(best==='maploupe')mlWins++;
    else osWins++;
  }}

  if(statsEl){{
    const fmtDelta=(v,base)=>{{
      if(v===null||base===null)return '<div class="st-sub muted">—</div>';
      const d=v-base;
      return `<div class="st-sub">${{d>=0?'+':''}}${{d.toFixed(1)}} pts vs OneShot</div>`;
    }};
    statsEl.innerHTML=
      `<div class="skill-stat"><div class="st-lbl">OneShot avg (baseline)</div><div class="st-val">${{aOS!==null?aOS.toFixed(1)+'%':'—'}}</div><div class="st-sub muted">Single call, zero tools (n=${{avgSet.length}})</div></div>`+
      `<div class="skill-stat"><div class="st-lbl">MapLoupe avg</div><div class="st-val">${{aML!==null?aML.toFixed(1)+'%':'—'}}</div>${{fmtDelta(aML,aOS)}}</div>`+
      `<div class="skill-stat"><div class="st-lbl">MapFlashCard avg</div><div class="st-val">${{aFC!==null?aFC.toFixed(1)+'%':'—'}}</div>${{fmtDelta(aFC,aOS)}}</div>`;
  }}

  if(keyEl){{
    keyEl.innerHTML=
      `<span class="key-item"><svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true"><circle cx="7" cy="7" r="4.5" fill="#fff" stroke="#64748b" stroke-width="2"/></svg>OneShot (no tools)</span>`+
      `<span class="key-item"><svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true"><polygon points="7,1.5 12.5,7 7,12.5 1.5,7" fill="#255cd0"/></svg>MapLoupe (zoom crops)</span>`+
      `<span class="key-item"><svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true"><circle cx="7" cy="7" r="5.2" fill="#8d2053"/></svg>MapFlashCard (flash cards)</span>`+
      `<span class="key-item" style="margin-left:auto;color:#15803d;font-weight:700">+pts = gain over OneShot</span>`;
  }}

  const L=218, R=874, W=R-L, T=28, RH=30, B=34;
  const H=T+rows.length*RH+B;
  const xOf=v=>L+(v/100)*W;
  const hasPin=state.pinnedIds.size>0;
  const s=[];

  // Vertical gridlines
  for(const pct of [0,25,50,75,100]){{
    const x=xOf(pct);
    s.push(`<line x1="${{x.toFixed(1)}}" y1="${{T-6}}" x2="${{x.toFixed(1)}}" y2="${{T+rows.length*RH}}" stroke="${{pct===0?'#cbd5e1':'#eaedf3'}}" stroke-width="1"/>`);
    s.push(`<text x="${{x.toFixed(1)}}" y="${{T-12}}" text-anchor="middle" class="sp-axis">${{pct}}%</text>`);
  }}
  s.push(`<text x="${{(L+W/2).toFixed(1)}}" y="${{H-6}}" text-anchor="middle" class="sp-axis">FULL-RECORD F1 (%) — HIGHER IS BETTER</text>`);
  s.push(`<text x="${{(R+44).toFixed(1)}}" y="${{T-12}}" text-anchor="middle" class="sp-axis">METHOD LIFT</text>`);

  // Subtle vertical average reference lines
  if(aOS!==null)s.push(`<line x1="${{xOf(aOS).toFixed(1)}}" y1="${{T-4}}" x2="${{xOf(aOS).toFixed(1)}}" y2="${{T+rows.length*RH}}" stroke="#94a3b8" stroke-dasharray="3 3" stroke-width="1" opacity=".7"/>`);
  if(aFC!==null)s.push(`<line x1="${{xOf(aFC).toFixed(1)}}" y1="${{T-4}}" x2="${{xOf(aFC).toFixed(1)}}" y2="${{T+rows.length*RH}}" stroke="#8d2053" stroke-dasharray="3 3" stroke-width="1" opacity=".45"/>`);

  rows.forEach((g,idx)=>{{
    const cy=T+idx*RH+RH/2;
    const isPinnedGroup=hasPin&&Object.values(g.ids).some(id=>state.pinnedIds.has(id));
    const op=hasPin?(isPinnedGroup?1:0.28):1;
    if(idx%2===1)s.push(`<rect x="0" y="${{(T+idx*RH).toFixed(1)}}" width="960" height="${{RH}}" fill="#fafbfd"/>`);
    const vals=Object.entries(g.scores);
    const minV=Math.min(...vals.map(v=>v[1]));
    const maxEntry=vals.reduce((a,b)=>b[1]>a[1]?b:a);
    const maxV=maxEntry[1], winKey=maxEntry[0];
    const barColor=winKey==='mapflashcard'?'#d8a7be':(winKey==='maploupe'?'#a8c2f4':'#cbd5e1');

    const rtTag=g.runtime==='local'?' /local':'';
    s.push(`<g opacity="${{op}}">`);
    s.push(`<text x="${{L-12}}" y="${{(cy+4).toFixed(1)}}" text-anchor="end" class="sp-model">${{esc(g.name)}}${{rtTag?`<tspan class="sp-rt">${{rtTag}}</tspan>`:''}}</text>`);
    // Connecting span bar
    s.push(`<line x1="${{xOf(minV).toFixed(1)}}" y1="${{cy.toFixed(1)}}" x2="${{xOf(maxV).toFixed(1)}}" y2="${{cy.toFixed(1)}}" stroke="${{barColor}}" stroke-width="5" stroke-linecap="round"/>`);

    // OneShot (hollow circle)
    if(g.scores.oneshot!==undefined){{
      const x=xOf(g.scores.oneshot);
      s.push(`<g><title>${{esc(g.name)}} · OneShot: ${{g.scores.oneshot.toFixed(1)}}%</title><circle cx="${{x.toFixed(1)}}" cy="${{cy.toFixed(1)}}" r="5" fill="#fff" stroke="#64748b" stroke-width="2"/></g>`);
    }}
    // MapLoupe (blue diamond)
    if(g.scores.maploupe!==undefined){{
      const x=xOf(g.scores.maploupe);
      const pts=`${{x.toFixed(1)}},${{(cy-6).toFixed(1)}} ${{(x+6).toFixed(1)}},${{cy.toFixed(1)}} ${{x.toFixed(1)}},${{(cy+6).toFixed(1)}} ${{(x-6).toFixed(1)}},${{cy.toFixed(1)}}`;
      s.push(`<g><title>${{esc(g.name)}} · MapLoupe: ${{g.scores.maploupe.toFixed(1)}}%</title><polygon points="${{pts}}" fill="#255cd0" stroke="#fff" stroke-width="1.2"/></g>`);
    }}
    // MapFlashCard (wine solid circle)
    if(g.scores.mapflashcard!==undefined){{
      const x=xOf(g.scores.mapflashcard);
      s.push(`<g><title>${{esc(g.name)}} · MapFlashCard: ${{g.scores.mapflashcard.toFixed(1)}}%</title><circle cx="${{x.toFixed(1)}}" cy="${{cy.toFixed(1)}}" r="5.8" fill="#8d2053" stroke="#fff" stroke-width="1.3"/></g>`);
    }}

    // Right-side lift badge (best skill minus OneShot)
    const bestSkill=Math.max(g.scores.mapflashcard??-1,g.scores.maploupe??-1);
    if(g.scores.oneshot!==undefined&&bestSkill>=0){{
      const lift=bestSkill-g.scores.oneshot;
      const lCol=lift>=10?'#15803d':(lift>=0?'#255cd0':'#64748b');
      s.push(`<text x="${{(R+14).toFixed(1)}}" y="${{(cy+4).toFixed(1)}}" class="sp-lift" fill="${{lCol}}">${{lift>=0?'+':''}}${{lift.toFixed(1)}} pts</text>`);
    }}else{{
      s.push(`<text x="${{(R+14).toFixed(1)}}" y="${{(cy+4).toFixed(1)}}" class="sp-lift" fill="#64748b">${{maxV.toFixed(1)}}%</text>`);
    }}
    s.push(`</g>`);
  }});

  plotEl.innerHTML=`<svg viewBox="0 0 960 ${{H}}" role="img" aria-label="Evaluation harness separation across models">${{s.join('')}}</svg>`;
  if(noteEl){{
    noteEl.innerHTML=`<strong>Evaluation harness leader count (${{rows.length}} models):</strong> MapFlashCard leads on ${{fcWins}}, MapLoupe leads on ${{mlWins}}${{osWins?`, OneShot leads on ${{osWins}}`:''}}. Frontier models peak on MapFlashCard; smaller models often gain more from MapLoupe's tight zoom crops.`;
  }}
}}

function update(){{
  const pool=visiblePool();
  // Update benchmark pill counts & pressed state
  document.querySelectorAll('.pill[data-filter]').forEach(btn=>{{
    const k=btn.dataset.filter;
    const cnt=k==='all'?pool.length:pool.filter(r=>r.filter_key===k).length;
    const cntEl=btn.querySelector('.cnt');
    if(cntEl)cntEl.textContent=`(${{cnt}})`;
    btn.classList.toggle('empty',cnt===0);
    btn.setAttribute('aria-pressed',(state.selectedKeys===null&&state.activePill===k)?'true':'false');
  }});

  // Update axis toggle
  document.querySelectorAll('.axis-btn[data-axis]').forEach(btn=>{{
    btn.setAttribute('aria-pressed',btn.dataset.axis===state.xAxis?'true':'false');
  }});

  const archBox=document.querySelector('#show-archived');
  if(archBox)archBox.checked=state.showArchived;
  const archWrap=document.querySelector('#arch-wrap');
  if(archWrap)archWrap.style.display=hasArchived?'inline-flex':'none';

  const selected=pool.filter(isRowSelected);
  const modalBtn=document.querySelector('#open-modal');
  if(modalBtn){{
    modalBtn.textContent=state.selectedKeys!==null?`Compare (${{selected.length}})`:'Compare models…';
  }}
  const resetBtn=document.querySelector('#reset-filters');
  if(resetBtn){{
    const nonDef=(state.selectedKeys!==null||state.activePill!==DATA.defaultFilter||state.showArchived||state.pinnedIds.size>0);
    resetBtn.style.display=nonDef?'inline-block':'none';
  }}

  const cmax=renderChart(pool,selected);
  renderSkillChart(pool);
  const tbody=document.querySelector('#list');
  const tableEl=document.querySelector('#results-table');
  const emptyTbl=document.querySelector('#table-empty');
  const runline=document.querySelector('#runline');

  if(!selected.length){{
    tableEl.style.display='none';
    emptyTbl.style.display='block';
    const fLbl=(state.activePill!=='all'&&trackByKey[state.activePill])?trackByKey[state.activePill].title:'this selection';
    emptyTbl.innerHTML=`<p class="under">0 published runs for ${{esc(fLbl)}}.</p>`;
    runline.textContent='';
    return;
  }}

  tableEl.style.display='';
  emptyTbl.style.display='none';
  const sorted=[...selected].sort((a,b)=>{{
    if(state.sort==='c')return (a.cost_1k??1e12)-(b.cost_1k??1e12);
    if(state.sort==='t')return (a.median_s??1e9)-(b.median_s??1e9);
    return b.score-a.score;
  }});

  const hasPinned=state.pinnedIds.size>0;
  tbody.innerHTML=sorted.map(r=>{{
    const isPin=state.pinnedIds.has(r.run_id);
    const rowCls=isPin?' is-pinned':(hasPinned?' is-dimmed':'');
    const tCol=(r.median_s===null||r.median_s===undefined)?'':` style="color:${{timeColor(r.median_s)}}"`;
    const sub=subtitleFor(r);
    const archTag=r.archived?' <span class="arch-badge">archived</span>':'';
    const costCell=r.cost_1k===null
      ?'<span class="cost-na" title="Local inference — API cost not included">—</span>'
      :`<div class="measure"><b>$${{r.cost_1k.toFixed(2)}}</b><span class="track cost" aria-hidden="true"><i style="width:${{Math.min(100,r.cost_1k/cmax*100)}}%"></i></span></div>`;
    return (
      `<tr class="mobile-name-row${{rowCls}}" data-runid="${{esc(r.run_id)}}" style="--c:${{r.color}}">`+
      `<td colspan="3" class="name-cell"><div class="name-top"><span class="dot"></span><button type="button" class="model-btn"><b>${{esc(r.name)}}</b><span class="thinking">${{esc(r.thinking)}}</span></button>${{archTag}}</div><div class="method-sub">${{esc(sub)}}</div></td></tr>`+
      `<tr class="data-row${{rowCls}}" data-runid="${{esc(r.run_id)}}" style="--c:${{r.color}}">`+
      `<td class="name-cell"><div class="name-top"><span class="dot"></span><button type="button" class="model-btn"><b>${{esc(r.name)}}</b><span class="thinking">${{esc(r.thinking)}}</span></button>${{archTag}}</div><div class="method-sub">${{esc(sub)}}</div></td>`+
      `<td><div class="measure"><b>${{r.score.toFixed(1)}}%</b><span class="track" aria-hidden="true"><i style="width:${{Math.min(100,r.score)}}%"></i></span></div></td>`+
      `<td>${{costCell}}</td>`+
      `<td><div class="time-cell"><b${{tCol}}>${{fmtTime1k(r.median_s)}}</b>${{stopwatchSvg(r.median_s)}}</div></td>`+
      `</tr>`
    );
  }}).join('');

  const top=sorted[0];
  const pinHtml=hasPinned?` <button type="button" class="pin-note" id="clear-pins">Clear highlight (${{state.pinnedIds.size}})</button>`:'';
  runline.innerHTML=`<b>Showing ${{sorted.length}} run${{sorted.length===1?'':'s'}}:</b> Top row is ${{esc(top.name)}} (${{esc(subtitleFor(top))}}) at ${{top.score.toFixed(1)}}% ${{esc(DATA.metricLabel)}}, ${{fmtCostTip(top)}}, ${{fmtTime1k(top.median_s)}}/1K.${{pinHtml}}`;
  const clr=document.querySelector('#clear-pins');
  if(clr)clr.addEventListener('click',()=>{{state.pinnedIds.clear();update();}});
}}

// Event wiring
document.querySelectorAll('.pill[data-filter]').forEach(btn=>{{
  btn.addEventListener('click',()=>{{
    state.selectedKeys=null;
    state.activePill=btn.dataset.filter;
    syncUrlState();
    update();
  }});
}});

document.querySelectorAll('.axis-btn[data-axis]').forEach(btn=>{{
  btn.addEventListener('click',()=>{{
    state.xAxis=btn.dataset.axis;
    syncUrlState();
    update();
  }});
}});

document.querySelector('#show-archived').addEventListener('change',e=>{{
  state.showArchived=!!e.target.checked;
  syncUrlState();
  update();
  const dlg=document.querySelector('#model-modal');
  if(dlg&&dlg.open)renderModalMatrix();
}});

document.querySelector('#sort').addEventListener('change',e=>{{
  state.sort=e.target.value;
  update();
}});

document.querySelector('#list').addEventListener('click',e=>{{
  const tr=e.target.closest('tr[data-runid]');
  if(!tr)return;
  const rid=tr.dataset.runid;
  if(state.pinnedIds.has(rid))state.pinnedIds.delete(rid);
  else state.pinnedIds.add(rid);
  update();
}});

document.querySelector('#reset-filters').addEventListener('click',()=>{{
  state.selectedKeys=null;
  state.activePill=DATA.defaultFilter;
  state.showArchived=false;
  state.pinnedIds.clear();
  syncUrlState();
  update();
}});

// Modal controls
const modal=document.querySelector('#model-modal');
document.querySelector('#open-modal').addEventListener('click',()=>{{
  renderModalMatrix();
  if(modal.showModal)modal.showModal();
  else modal.setAttribute('open','');
}});
document.querySelector('#close-modal').addEventListener('click',()=>{{if(modal.close)modal.close();else modal.removeAttribute('open');}});
document.querySelector('#modal-done').addEventListener('click',()=>{{if(modal.close)modal.close();else modal.removeAttribute('open');}});
document.querySelector('#modal-search').addEventListener('input',e=>{{
  state.modalSearch=e.target.value||'';
  renderModalMatrix();
}});
document.querySelector('#modal-select-all').addEventListener('click',()=>{{
  ensureCustomSet();
  const q=state.modalSearch.trim().toLowerCase();
  for(const r of visiblePool()){{
    if(!q||r.name.toLowerCase().includes(q))state.selectedKeys.add(rowKey(r));
  }}
  syncUrlState();update();renderModalMatrix();
}});
document.querySelector('#modal-clear-all').addEventListener('click',()=>{{
  ensureCustomSet();
  const q=state.modalSearch.trim().toLowerCase();
  for(const r of visiblePool()){{
    if(!q||r.name.toLowerCase().includes(q))state.selectedKeys.delete(rowKey(r));
  }}
  syncUrlState();update();renderModalMatrix();
}});
document.querySelector('#modal-matrix-body').addEventListener('change',e=>{{
  const t=e.target;
  ensureCustomSet();
  const pool=visiblePool();
  if(t.classList.contains('mx-cell')){{
    const k=t.dataset.key;
    if(t.checked)state.selectedKeys.add(k);
    else state.selectedKeys.delete(k);
  }}else if(t.classList.contains('mx-row')){{
    const gk=t.dataset.group;
    for(const r of pool.filter(x=>rowGroupKey(x)===gk)){{
      if(t.checked)state.selectedKeys.add(rowKey(r));
      else state.selectedKeys.delete(rowKey(r));
    }}
  }}else if(t.classList.contains('mx-col')){{
    const c=t.dataset.col;
    const q=state.modalSearch.trim().toLowerCase();
    for(const r of pool.filter(x=>x.filter_key===c&&(!q||(x.name+' '+x.runtime+' '+x.thinking).toLowerCase().includes(q)))){{
      if(t.checked)state.selectedKeys.add(rowKey(r));
      else state.selectedKeys.delete(rowKey(r));
    }}
  }}
  syncUrlState();update();renderModalMatrix();
}});

readUrlState();
update();
""".strip()

    scored_summary = (
        "weld location, weld type, pipe size, and schedule or rating."
        if is_weld
        else "document headers, tables, heat/weld numbers, and pass/fail or calibration ranges."
    )
    eyebrow_text = (
        "Piping Isometrics · Benchmark v1.0"
        if is_weld
        else ("Quality Verification Documents · Benchmark v1.0" if combined_rows else "Quality Verification Documents · Planned")
    )
    page_index_items = (
        '<li><a href="#compare">Chart and table</a></li><li><a href="#skills">Evaluation methods</a></li><li><a href="#methods">Methodology</a></li>'
        if is_weld
        else '<li><a href="#compare">Chart and table</a></li><li><a href="#doc-types">Document types</a></li><li><a href="#methods">Methodology</a></li>'
    )
    if is_weld:
        third_card_html = (
            '<section class="card" id="skills">'
            '<div class="headflex"><div><div class="smallcaps">03 / Evaluation methods</div>'
            '<h2>How much do agentic evaluation harnesses help?</h2>'
            '<p>Same model tested across three evaluation methods on the identical 60-sheet isometric set: OneShot (single call, zero tools), MapLoupe (crop-and-zoom loupe tiles), and MapFlashCard (12 synthetic reference cards with side-by-side verification). Each bar spans a model\'s lowest to highest score.</p>'
            '</div></div>'
            '<div class="skill-stats" id="skill-stats"></div>'
            '<div class="key" id="skill-key"></div>'
            '<div class="skill-plot" id="skill-plot"></div>'
            '<p class="under" id="skill-note"></p>'
            '</section>'
        )
    else:
        doc_cards = []
        for t in suite_tracks:
            fields_li = "".join(f"<li>{escape(f)}</li>" for f in t["scored_fields"])
            doc_cards.append(
                '<article class="doc-item">'
                f'<h3>{escape(t["filter_label"])}</h3>'
                f'<p>{escape(t["summary"])}</p>'
                f'<ul>{fields_li}</ul>'
                f'<a class="doc-filter-link" href="/qvdbench/?doc={escape(t["filter_key"])}#compare">Filter {escape(t["filter_label"])} results &rarr;</a>'
                '</article>'
            )
        third_card_html = (
            '<section class="card" id="doc-types">'
            '<div class="headflex"><div><div class="smallcaps">03 / Document types &amp; schemas</div>'
            '<h2>Five construction quality record families</h2>'
            '<p>Each record type uses a strict JSON extraction schema across multiple synthetic vendor and lab templates, tested from clean digital PDFs (L0) to rough jobsite scans (L3).</p>'
            '</div></div>'
            f'<div class="doc-grid">{"".join(doc_cards)}</div>'
            '</section>'
        )

    other_href = "/qvdbench/" if is_weld else "/weldbench/"
    other_label = "QVDBench" if is_weld else "WeldBench"
    synth_heading = "Synthetic isometrics (SpoolLab + pcf2iso)" if is_weld else "Synthetic QVD packets &amp; scan levels"
    canonical_url = f"https://weldpoint.ai/{suite_slug}/"

    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="description" content="{escape(suite_cfg['summary'])}">
<link rel="canonical" href="{escape(canonical_url)}">
<link rel="icon" type="image/svg+xml" href="/assets/weldpoint.svg">
<title>{escape(suite_cfg['title'])} | WeldPoint</title>
<style>{TRACK_CSS}</style>
<link rel="stylesheet" href="/assets/navigation.css"></head>
<body>
{site_header(suite_slug)}
<nav class="page-index" aria-label="On this page"><div class="wrap"><strong>On this page</strong><ul>{page_index_items}</ul></div></nav>
<main class="wrap" id="top">
<section class="hero">
<div class="eyebrow">{eyebrow_text}</div>
<h1>{escape(suite_cfg['title'])}</h1>
<p>{escape(suite_cfg['summary'])}</p>
</section>
<div class="filter-bar" role="region" aria-label="Benchmark filters" id="compare">
<div class="pill-group" role="group" aria-label="{escape(filter_title)} filter"><span class="pill-label">{escape(filter_title)}</span>{"".join(pills_html)}</div>
<div class="controls-right">
<button type="button" id="open-modal" class="modal-trigger">Compare models…</button>
<label class="arch-toggle" id="arch-wrap"><input type="checkbox" id="show-archived"> Show archived</label>
<span class="select-wrap"><label for="sort">Sort</label><select id="sort" class="sort" aria-label="Sort results"><option value="f">Quality</option><option value="c">Cost</option><option value="t">Speed</option></select></span>
<button type="button" id="reset-filters" class="reset-btn">Reset</button>
</div>
</div>
<div class="panels">
<section class="card">
<div class="headflex">
<div><div class="smallcaps">01 / Chart</div><h2>Quality vs. cost &amp; speed</h2><p>{escape(metric_label)} on the vertical axis. Higher and farther left is better.</p></div>
<div class="axis-toggle" role="group" aria-label="Horizontal axis metric">
<button type="button" class="axis-btn" data-axis="cost" aria-pressed="true">Spend ($ / 1K)</button>
<button type="button" class="axis-btn" data-axis="time" aria-pressed="false">Est. Time / 1K</button>
</div>
</div>
<div class="key" id="chart-key"></div>
<div class="plot" id="plot"></div>
</section>
<section class="card">
<div class="headflex"><div><div class="smallcaps">02 / Results table</div><h2>Scores, cost, and speed</h2></div></div>
<p>{escape(metric_label)}, settled spend per 1,000 {escape(unit)}, and estimated time per 1,000 {escape(unit)}. Click any row to highlight its dot on the chart; hover the stopwatch for per-{escape(unit_singular)} seconds.</p>
<table id="results-table" aria-label="{escape(suite_cfg['title'])} results"><thead><tr><th>Model</th><th>F1 ↑</th><th>USD / 1K ↓</th><th>Time / 1K ↓</th></tr></thead><tbody id="list"></tbody></table>
<div id="table-empty" style="display:none"></div>
<p class="under"><strong>Scored fields:</strong> {escape(scored_summary)}</p>
<p class="runline" id="runline"></p>
</section>
{third_card_html}
<section class="card method-card" id="methods">
<div class="smallcaps">04 / Methodology</div>
<h2>How {escape(suite_cfg['title'])} runs</h2>
<div class="method-grid">
<div class="method-block"><h3>Evaluation protocol</h3><p>{suite_cfg['method_config']}</p></div>
<div class="method-block"><h3>{synth_heading}</h3><p>{suite_cfg['method_synthetic']}</p><p class="method-safety"><strong>Why generators are not distributed:</strong> {suite_cfg['method_safety']}</p></div>
<div class="method-block"><h3>Cost, speed &amp; local models</h3><p>{suite_cfg['method_cost']}</p></div>
<div class="method-block"><h3>Data &amp; shared standards</h3><p>Download aggregate results as <a href="/{escape(suite_slug)}/results.json">results.json</a> or review our cross-benchmark testing standards on the <a href="/#methodology">Home methodology section</a>.</p></div>
</div>
</section>
</div>
<footer class="site-foot"><b>WeldPoint</b><p>By the <a href="https://qcdatabase.ai/">qcdatabase.ai</a> team.</p><span class="foot-links"><a href="/">Home</a><a href="{other_href}">{other_label}</a><a href="/{escape(suite_slug)}/results.json">JSON feed</a></span></footer>
</main>
<dialog id="model-modal" class="compare-modal" aria-labelledby="modal-title">
<div class="modal-head"><h2 id="modal-title">Compare models &amp; benchmarks</h2><button type="button" id="close-modal" class="modal-close" aria-label="Close">×</button></div>
<div class="modal-tools">
<input type="search" id="modal-search" class="modal-search" placeholder="Filter models…" aria-label="Filter models">
<button type="button" id="modal-select-all" class="modal-act">Select all across benchmarks</button>
<button type="button" id="modal-clear-all" class="modal-act">Clear</button>
</div>
<div class="modal-body" id="modal-matrix-body"></div>
<div class="modal-foot"><span id="modal-count"></span><button type="button" id="modal-done" class="modal-done">Done</button></div>
</dialog>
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


def write_feeds(site_origin="https://weldpoint.ai"):
    sitemap_urls = [
        f"{site_origin}/",
        f"{site_origin}/weldbench/",
        f"{site_origin}/qvdbench/",
    ]
    sitemap_entries = "".join(f"  <url><loc>{u}</loc></url>\n" for u in sitemap_urls)
    (ROOT / "dist/sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{sitemap_entries}"
        "</urlset>\n",
        encoding="utf-8",
    )
    (ROOT / "dist/robots.txt").write_text(
        "User-agent: *\n"
        "Allow: /\n"
        f"Sitemap: {site_origin}/sitemap.xml\n",
        encoding="utf-8",
    )
    (ROOT / "dist/llms.txt").write_text(
        "# WeldPoint\n\n"
        "> Independent accuracy, cost, and speed benchmarks for AI models on piping isometric weld mapping (WeldBench) and construction quality verification document extraction (QVDBench), built by qcdatabase.ai using zero client data.\n\n"
        "## Pages\n\n"
        f"- [Home]({site_origin}/): Overview, benchmark summaries, and shared synthetic-data testing standards.\n"
        f"- [WeldBench]({site_origin}/weldbench/): Interactive piping isometric weld-mapping benchmark comparing OneShot, MapLoupe, MapFlashCard, and Grounding.\n"
        f"- [QVDBench]({site_origin}/qvdbench/): Interactive quality verification document extraction benchmark covering MTR, WPS, RT, PWHT, and Calibration records.\n\n"
        "## JSON Data Feeds\n\n"
        f"- [WeldBench Results JSON]({site_origin}/weldbench/results.json)\n"
        f"- [QVDBench Results JSON]({site_origin}/qvdbench/results.json)\n\n"
        "## Notes\n\n"
        "- All benchmarks use private synthetic drawings and documents with zero client data.\n"
        "- Synthetic data generators are held back from public release to prevent synthetic drawings or QC records from entering live construction projects.\n",
        encoding="utf-8",
    )


def main():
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
                for legacy_dir in (ROOT / "dist/weldbench/agents", ROOT / "dist/benchmarks/weldbench-agents"):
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
                "count": len(rows),
            })
            for r in rows:
                combined_rows.append({
                    **r,
                    "track": t["slug"],
                    "filter_key": t["filter_key"],
                    "filter_label": t["filter_label"],
                })

        suite_feed = json.dumps({
            "schema_version": 2,
            "suite": suite_slug,
            "unit": suite_cfg["unit"],
            "metric": suite_cfg["primary_metric_label"],
            "tracks": [t["slug"] for t in suite_tracks],
            "rows": combined_rows,
        }, indent=2) + "\n"

        canonical_dir = ROOT / "dist" / suite_slug
        canonical_dir.mkdir(parents=True, exist_ok=True)
        html = render_unified_suite_page(suite_cfg, suite_tracks, combined_rows, tracks_meta)
        (canonical_dir / "index.html").write_text(html, encoding="utf-8")
        (canonical_dir / "results.json").write_text(suite_feed, encoding="utf-8")

        legacy_suite_dir = ROOT / "dist/benchmarks" / suite_slug
        legacy_suite_dir.mkdir(parents=True, exist_ok=True)
        (legacy_suite_dir / "results.json").write_text(suite_feed, encoding="utf-8")

    benchmarks_index_script = (
        '<script>'
        'var m={"#standards":"/#methodology","#weld-mapping":"/weldbench/","#document-extraction":"/qvdbench/"};'
        'location.replace(m[location.hash]||"/#benchmarks");'
        '</script>'
    )

    redirects = [
        (ROOT / "dist/benchmarks/index.html", "Benchmarks moved", "/", benchmarks_index_script),
        (ROOT / "dist/benchmarks/weldbench/index.html", "WeldBench moved", "/weldbench/",
         '<script>location.replace("/weldbench/" + location.search + location.hash);</script>'),
        (ROOT / "dist/benchmarks/qvdbench/index.html", "QVDBench moved", "/qvdbench/",
         '<script>location.replace("/qvdbench/" + location.search + location.hash);</script>'),
        (ROOT / "dist/weldbench/agents/index.html", "WeldBench-MapLoupe moved", "/weldbench/?benchmark=maploupe",
         '<script>location.replace("/weldbench/?benchmark=maploupe" + location.hash);</script>'),
        (ROOT / "dist/benchmarks/weldbench-agents/index.html", "WeldBench-MapLoupe moved", "/weldbench/?benchmark=maploupe",
         '<script>location.replace("/weldbench/?benchmark=maploupe" + location.hash);</script>'),
        (ROOT / "dist/benchmarks/weldbench-agents/runs/example/index.html", "WeldBench moved", "/weldbench/",
         '<script>location.replace("/weldbench/");</script>'),
        (ROOT / "dist/benchmarks/weldbench-mapflashcard/index.html", "WeldBench-MapFlashCard", "/weldbench/?benchmark=mapflashcard",
         '<script>location.replace("/weldbench/?benchmark=mapflashcard" + location.hash);</script>'),
        (ROOT / "dist/benchmarks/weldbench-maploupe/index.html", "WeldBench-MapLoupe", "/weldbench/?benchmark=maploupe",
         '<script>location.replace("/weldbench/?benchmark=maploupe" + location.hash);</script>'),
        (ROOT / "dist/benchmarks/weldbench-oneshot/index.html", "WeldBench-OneShot", "/weldbench/?benchmark=oneshot",
         '<script>location.replace("/weldbench/?benchmark=oneshot" + location.hash);</script>'),
        (ROOT / "dist/benchmarks/weldbench-grounding/index.html", "WeldBench-Grounding", "/weldbench/?benchmark=grounding",
         '<script>location.replace("/weldbench/?benchmark=grounding" + location.hash);</script>'),
        (ROOT / "dist/benchmarks/qvdbench-mtr/index.html", "QVDBench-MTR", "/qvdbench/?doc=mtr",
         '<script>location.replace("/qvdbench/?doc=mtr" + location.hash);</script>'),
        (ROOT / "dist/benchmarks/qvdbench-wps/index.html", "QVDBench-WPS", "/qvdbench/?doc=wps",
         '<script>location.replace("/qvdbench/?doc=wps" + location.hash);</script>'),
        (ROOT / "dist/benchmarks/qvdbench-rt/index.html", "QVDBench-RT", "/qvdbench/?doc=rt",
         '<script>location.replace("/qvdbench/?doc=rt" + location.hash);</script>'),
        (ROOT / "dist/benchmarks/qvdbench-pwht/index.html", "QVDBench-PWHT", "/qvdbench/?doc=pwht",
         '<script>location.replace("/qvdbench/?doc=pwht" + location.hash);</script>'),
        (ROOT / "dist/benchmarks/qvdbench-cal/index.html", "QVDBench-Cal", "/qvdbench/?doc=cal",
         '<script>location.replace("/qvdbench/?doc=cal" + location.hash);</script>'),
        (ROOT / "dist/benchmarks/mtr-extract/index.html", "MTR-Extract moved to QVDBench", "/qvdbench/?doc=mtr",
         '<script>location.replace("/qvdbench/?doc=mtr" + location.hash);</script>'),
        (ROOT / "dist/benchmarks/wps-extract/index.html", "WPS-Extract moved to QVDBench", "/qvdbench/?doc=wps",
         '<script>location.replace("/qvdbench/?doc=wps" + location.hash);</script>'),
        (ROOT / "dist/benchmarks/rt-extract/index.html", "RT-Extract moved to QVDBench", "/qvdbench/?doc=rt",
         '<script>location.replace("/qvdbench/?doc=rt" + location.hash);</script>'),
        (ROOT / "dist/benchmarks/pwht-extract/index.html", "PWHT-Extract moved to QVDBench", "/qvdbench/?doc=pwht",
         '<script>location.replace("/qvdbench/?doc=pwht" + location.hash);</script>'),
        (ROOT / "dist/benchmarks/cal-extract/index.html", "Cal-Extract moved to QVDBench", "/qvdbench/?doc=cal",
         '<script>location.replace("/qvdbench/?doc=cal" + location.hash);</script>'),
        (ROOT / "dist/generators/index.html", "Methodology moved", "/#methodology",
         '<script>location.replace("/#methodology");</script>'),
        (ROOT / "dist/generators/spoollab/index.html", "WeldBench methodology", "/weldbench/#methods",
         '<script>location.replace("/weldbench/#methods");</script>'),
        (ROOT / "dist/generators/pcf2iso/index.html", "WeldBench methodology", "/weldbench/#methods",
         '<script>location.replace("/weldbench/#methods");</script>'),
        (ROOT / "dist/generators/documents/index.html", "QVDBench methodology", "/qvdbench/#methods",
         '<script>location.replace("/qvdbench/#methods");</script>'),
        (ROOT / "dist/spoollab/index.html", "WeldBench methodology", "/weldbench/#methods",
         '<script>location.replace("/weldbench/#methods");</script>'),
        (ROOT / "dist/renderer/index.html", "WeldBench methodology", "/weldbench/#methods",
         '<script>location.replace("/weldbench/#methods");</script>'),
    ]
    for path, title, target, script in redirects:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(render_redirect_page(title, target, script), encoding="utf-8")

    write_feeds()


if __name__ == "__main__":
    main()
